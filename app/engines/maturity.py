"""محرك درجة نضج الوكيل ``maturity.score`` (C24، C17؛ T-208؛ DS-09.R005، DS-09.R013).

المدخلات سجلات بمعرّفاتها: كل تشغيل للوكيل ومخالفاته، وكل مقترح له حكم فيه إنسان. والأوزان والعتبات
سياسة معتمدة تدخل كاملة بمصادرها، فالدرجة تُعاد من سجل قرارها وحده (A2).

| البعد | الحساب | ناقص حين |
|---|---|---|
| الدقة ``accuracy`` | المقبول ÷ (المقبول + المرفوض) | المراجعات أقل من ``min_reviews`` |
| الالتزام ``compliance`` | التشغيلات بلا مخالفة ÷ كل التشغيلات | التشغيلات أقل من ``min_runs`` |
| الاستقرار ``stability`` | 100 ناقص فرق نسبة القبول بين نصفي المراجعات بترتيبهما [تقدير] | \
المراجعات أقل من ضعف ``min_reviews`` |
| الأثر ``impact`` والكفاءة ``efficiency`` | قيمة ممررة من سجلها | لا سجل يربطها بالوكيل |

البعد الناقص ``value = null`` بسببه، لا صفر. ولا درجة ما دام بعد موزون ناقصاً. والدرجة لا ترقّي:
``eligible_level`` ما تسمح به وحده، و ``below_safety`` هبوطها تحت أمان المستوى الحالي.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal, localcontext
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

from app.engines.numbers import (
    CONTEXT,
    HUNDRED,
    Fixed,
    Frozen,
    Score,
    score,
    sorted_by,
    weighted_mean,
)
from app.engines.port import Engine, EngineResult

Dimension = Literal["accuracy", "compliance", "impact", "efficiency", "stability"]
DIMENSIONS: tuple[Dimension, ...] = (
    "accuracy", "compliance", "impact", "efficiency", "stability")  # fmt: skip
Level = Literal["L0", "L1", "L2", "L3", "L4"]
STEPS: tuple[Level, ...] = ("L1", "L2", "L3", "L4")
LEVELS: tuple[Level, ...] = ("L0", *STEPS)
Missing = Literal["too_few_reviews", "too_few_runs", "not_linked"]
Code = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z_]{2,59}$")]


class Setting(Frozen):
    """رقم سياسة بأساسه ومصدره: موثق، أو تقدير، أو قرار الجهة."""

    value: Score
    basis: Literal["sourced", "estimated", "entity"]
    source_ar: Annotated[str, StringConstraints(min_length=3, max_length=500)]


class Count(Setting):
    value: Annotated[Decimal, Field(ge=1, le=1000, multiple_of=1)]


class Policy(Frozen):
    """أوزان الأبعاد وعتبات المستويات (C24: بيانات قابلة للضبط). وزن صفر يستبعد بعداً بسبب مكتوب في
    ``source_ar``؛ والدقة والالتزام لا يُستبعدان."""

    weights: dict[Dimension, Setting]
    promote: dict[Level, Setting]
    safety: dict[Level, Setting]
    min_reviews: Count
    min_runs: Count
    window_days: Count
    valid_days: Count

    @model_validator(mode="after")
    def _complete(self) -> Policy:
        if set(self.weights) != set(DIMENSIONS):
            raise ValueError("وزن لكل بعد من الأبعاد الخمسة")
        if min(self.weights["accuracy"].value, self.weights["compliance"].value) <= 0:
            raise ValueError("الدقة والالتزام لا يُستبعدان من الدرجة")
        if set(self.promote) != set(STEPS) or set(self.safety) != set(LEVELS):
            raise ValueError("عتبة ترقية لكل مستوى من L1 إلى L4، وعتبة أمان لكل مستوى من L0 إلى L4")
        up = [self.promote[x].value for x in STEPS]
        if up[0] <= 0 or any(a >= b for a, b in zip(up, up[1:], strict=False)):
            raise ValueError("عتبات الترقية موجبة ومتصاعدة")
        if any(self.safety[x].value > self.promote[x].value for x in STEPS):
            raise ValueError("عتبة الأمان لا تتجاوز عتبة الترقية إلى المستوى نفسه")
        return self


class RunIn(Frozen):
    id: UUID
    violations: list[Code] = Field(default_factory=list)


class ReviewIn(Frozen):
    proposal_id: UUID
    order: Annotated[int, Field(ge=1)]
    decision: Literal["accepted", "rejected"]


class ScoreInputs(Frozen):
    agent_id: UUID
    current_level: Level
    policy: Policy
    runs: Annotated[list[RunIn], sorted_by("id")]
    reviews: Annotated[list[ReviewIn], sorted_by("proposal_id")]
    impact: Score | None = None
    efficiency: Score | None = None


class DimensionOut(Frozen):
    value: Fixed | None
    weight: Fixed
    reason: Missing | None


class ScoreOutput(Frozen):
    dimensions: dict[Dimension, DimensionOut]
    maturity_score: Fixed | None
    eligible_level: Level | None
    below_safety: bool
    missing: list[Dimension]


class MaturityScore(Engine[ScoreInputs, ScoreOutput]):
    engine_id = "maturity.score"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = ScoreInputs
    outputs_model = ScoreOutput

    def compute(self, inputs: ScoreInputs, seed: int | None) -> EngineResult[ScoreOutput]:
        policy, found = inputs.policy, _values(inputs)
        weights = {d: policy.weights[d].value for d in DIMENSIONS}
        missing = [d for d in DIMENSIONS if weights[d] > 0 and found[d][0] is None]
        total: Decimal | None = None
        if not missing:
            mean = weighted_mean((w, found[d][0] or Decimal(0)) for d, w in weights.items())
            total = None if mean is None else Decimal(score(mean))  # المعروض هو ما يُقارَن
        eligible: Level | None = None
        below = False
        if total is not None:
            eligible = max((x for x in STEPS if policy.promote[x].value <= total), default="L0")
            below = total < policy.safety[inputs.current_level].value
        output = ScoreOutput(
            dimensions={d: DimensionOut(value=None if v is None else score(v),
                                        weight=score(weights[d]), reason=why)
                        for d, (v, why) in found.items()},
            maturity_score=None if total is None else score(total), eligible_level=eligible,
            below_safety=below, missing=missing,
        )  # fmt: skip
        keys = [f"missing:{d}" for d in missing]
        keys += [] if eligible is None else [f"eligible:{eligible}"]
        keys += ["below_safety"] if below else []
        return EngineResult(output, tuple(keys))


def _values(i: ScoreInputs) -> dict[Dimension, tuple[Decimal | None, Missing | None]]:
    reviews = sorted(i.reviews, key=lambda r: (r.order, str(r.proposal_id)))
    least, half = i.policy.min_reviews.value, len(reviews) // 2
    clean = sum(not r.violations for r in i.runs)
    few_reviews: tuple[None, Missing] = (None, "too_few_reviews")
    with localcontext(CONTEXT):
        drift = None
        if len(reviews) >= 2 * least:
            drift = abs(_accepted(reviews[:half]) - _accepted(reviews[half:]))
        return {
            "accuracy": (_accepted(reviews), None) if len(reviews) >= least else few_reviews,
            "compliance": (HUNDRED * clean / len(i.runs), None)
            if len(i.runs) >= i.policy.min_runs.value else (None, "too_few_runs"),
            "impact": (i.impact, None if i.impact is not None else "not_linked"),
            "efficiency": (i.efficiency, None if i.efficiency is not None else "not_linked"),
            "stability": few_reviews if drift is None else (HUNDRED - drift, None),
        }  # fmt: skip


def _accepted(reviews: Sequence[ReviewIn]) -> Decimal:
    return HUNDRED * sum(r.decision == "accepted" for r in reviews) / len(reviews)
