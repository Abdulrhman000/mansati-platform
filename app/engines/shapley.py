"""محرك الإسناد ``attribution.shapley`` (C17 ← C31، T-205-cont؛ DS-07.R008، A-11): يوزع وفراً واحداً
على من اشتركوا فيه، فلا يُحسب مرتين.

**المدخل:** المساهمون، وقيمة موثقة بدليل لكل تحالف منهم (ساعات موفرة حين يعمل هؤلاء وحدهم)، ومبلغ
الوفر إن وُجد. لا تُستنتج قيمة تحالف ناقصة ولا تُفترض مساواة: الناقص يُرفض. وقيمة تحالف أكبر من
تحالف يحويه تناقض في التوثيق ويُرفض، فلا حصة سالبة.

**الناتج:** لكل مساهم نصيبه من الساعات ومن المبلغ وحصته من عشرة آلاف جزء، بقيمة شابلي. مجموع كل منها
الأصل نفسه تماماً: باقي التقريب وحدةً وحدة لأكبر الكسور، ثم للأصغر معجمياً (``split``).
"""

from __future__ import annotations

from decimal import Decimal
from fractions import Fraction
from itertools import combinations
from math import factorial
from typing import Annotated

from pydantic import AfterValidator, Field, model_validator

from app.engines.graph import Cited, fixed
from app.engines.numbers import ZERO, EvidenceIds, Fixed, Frozen, Key, union
from app.engines.port import Engine, EngineResult, StatedRefusal
from app.engines.roi import Quantity, money

WHOLE = 10_000
"""وحدات الحصة، ووحدات الساعة (أربع خانات عشرية)."""
CENTS = 100
MAX_PLAYERS = 8
"""255 تحالفاً موثقاً؛ ما فوقه لا يُوثَّق عملياً [تقدير]."""


def _unique(items: list[str]) -> list[str]:
    if len(set(items)) != len(items):
        raise StatedRefusal("مساهم مكرر")
    return sorted(items)


Players = Annotated[list[Key], AfterValidator(_unique)]


class Coalition(Frozen):
    members: Annotated[Players, Field(min_length=1)]
    value: Quantity
    evidence_item_ids: Cited


class ShapleyInputs(Frozen):
    players: Annotated[Players, Field(min_length=2, max_length=MAX_PLAYERS)]
    coalitions: Annotated[
        list[Coalition], AfterValidator(lambda v: sorted(v, key=lambda c: c.members))
    ]
    amount: Quantity | None
    """``null`` لوفر بالساعات وحدها؛ لا يصير صفراً."""

    @model_validator(mode="after")
    def _documented(self) -> ShapleyInputs:
        value = {frozenset(c.members): c.value for c in self.coalitions}
        expected = {frozenset(s) for n in range(1, len(self.players) + 1)
                    for s in combinations(self.players, n)}  # fmt: skip
        if len(value) != len(self.coalitions) or set(value) != expected:
            raise StatedRefusal("لكل تحالف من المساهمين قيمة موثقة واحدة، لا ناقص ولا زائد")
        for members, own in value.items():
            if any(value[members - {m}] > own for m in members if len(members) > 1):
                raise StatedRefusal("قيمة تحالف أكبر من قيمة تحالف يحويه")
        if value[frozenset(self.players)] == ZERO:
            raise StatedRefusal("لا وفر يُوزَّع")
        return self


class Share(Frozen):
    player: Key
    hours: Fixed
    share: Annotated[int, Field(ge=0, le=WHOLE)]
    """أجزاء من عشرة آلاف."""
    amount: Fixed | None


class ShapleyOutput(Frozen):
    total_hours: Fixed
    amount: Fixed | None
    shares: list[Share]
    evidence_item_ids: EvidenceIds


def split(units: int, weights: list[Fraction]) -> list[int]:
    """يوزع ``units`` وحدة صحيحة بنسبة ``weights``، ومجموع الناتج ``units`` تماماً. الحساب بكسور
    تامة: لا تقريب قبل الباقي."""
    total = sum(weights)
    exact = [units * w / total for w in weights]
    whole = [int(e) for e in exact]
    order = sorted(range(len(weights)), key=lambda i: (whole[i] - exact[i], i))
    for i in order[: units - sum(whole)]:
        whole[i] += 1
    return whole


class AttributionShapley(Engine[ShapleyInputs, ShapleyOutput]):
    engine_id = "attribution.shapley"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = ShapleyInputs
    outputs_model = ShapleyOutput

    def compute(self, inputs: ShapleyInputs, seed: int | None) -> EngineResult[ShapleyOutput]:
        players, n = inputs.players, len(inputs.players)
        value = {frozenset(c.members): Fraction(c.value) for c in inputs.coalitions}
        value[frozenset()] = Fraction(0)
        weights = [
            sum((factorial(len(s)) * factorial(n - len(s) - 1) * (value[s | {p}] - value[s])
                 for s in value if p not in s), Fraction(0))
            for p in players
        ]  # fmt: skip
        whole = next(c.value for c in inputs.coalitions if len(c.members) == n)
        total = fixed(whole)
        hours = split(int(Decimal(total) * WHOLE), weights)
        parts = split(WHOLE, weights)
        amount = None if inputs.amount is None else money(inputs.amount)
        cents = None if amount is None else split(int(Decimal(amount) * CENTS), weights)
        shares = [
            Share(player=p, hours=fixed(Decimal(hours[i]) / WHOLE), share=parts[i],
                  amount=None if cents is None else money(Decimal(cents[i]) / CENTS))
            for i, p in enumerate(players)
        ]  # fmt: skip
        output = ShapleyOutput(
            total_hours=total, amount=amount, shares=shares,
            evidence_item_ids=union(c.evidence_item_ids for c in inputs.coalitions),
        )  # fmt: skip
        return EngineResult(output, tuple(f"{s.player}:{s.share}" for s in shares))
