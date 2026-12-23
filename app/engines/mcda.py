"""محرك الترتيب متعدد المعايير ``triage.mcda`` (C17 ← C25، T-202؛ DS-04.R004، DS-03.R010).

**الطريقة:** مجموع موزون شفاف، كأسبقية الإجراء في أداة المالك (zeroing-tool-extraction.md E4، AR6):

- درجة المقياس من 0 إلى 100: ``percentile`` (نسبة البدائل التي قيمتها ≤ قيمته)، أو ``direct`` كما هي
  محصورة بين 0 و 100. و ``lower_is_better`` تعكس الدرجة.
- درجة المعيار متوسط مقاييسه بأوزانها، والنتيجة متوسط المعايير بأوزانها.

**الناقص ليس درجة:** بديل ينقصه مقياس لمعيار موزون لا يُرتَّب، ويظهر بما ينقصه. ومعيار بلا وزن
(``null``) لا يدخل الحساب ويظهر في ``unset_criteria``. التعادل يأخذ الترتيب نفسه.

لا مكتبة TOPSIS أو AHP هنا: ليست بين الاعتماديات المقفلة، وأوزان المصدر لمجموع موزون [افتراض].
"""

from __future__ import annotations

from decimal import Decimal, localcontext
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from app.engines.numbers import (
    CONTEXT,
    HUNDRED,
    ZERO,
    Amount,
    Fixed,
    Frozen,
    Key,
    Weight,
    score,
    sorted_by,
    weighted_mean,
)
from app.engines.port import Engine, EngineResult

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class Measure(Frozen):
    key: Key
    weight: Annotated[Decimal, Field(gt=0, allow_inf_nan=False)]
    scale: Literal["percentile", "direct"]
    direction: Literal["higher_is_better", "lower_is_better"] = "higher_is_better"


class Criterion(Frozen):
    key: Key
    name_ar: Text
    weight: Weight | None
    """``null``: لا مصدر لوزنه بعد، فلا يدخل الحساب."""
    source_ar: Text
    measures: Annotated[list[Measure], sorted_by("key")]


class Alternative(Frozen):
    id: Key
    values: dict[Key, Amount | None]


class McdaInputs(Frozen):
    criteria: Annotated[list[Criterion], Field(min_length=1), sorted_by("key")]
    minimum: Annotated[int, Field(ge=1)] | None = None
    """أقل عدد بدائل يستقر عنده الترتيب المئيني؛ دونه يُرفع تنبيه."""
    alternatives: Annotated[list[Alternative], sorted_by("id")]


class Ranked(Frozen):
    id: Key
    rank: int
    score: Fixed
    criteria: dict[Key, Fixed]


class Unranked(Frozen):
    id: Key
    missing: list[Key]


class McdaOutput(Frozen):
    ranking: list[Ranked]
    unranked: list[Unranked]
    unset_criteria: list[Key]
    few_alternatives: bool


class TriageMcda(Engine[McdaInputs, McdaOutput]):
    engine_id = "triage.mcda"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = McdaInputs
    outputs_model = McdaOutput

    def compute(self, inputs: McdaInputs, seed: int | None) -> EngineResult[McdaOutput]:
        used = [c for c in inputs.criteria if c.weight and c.measures]
        needed = sorted({m.key for c in used for m in c.measures})
        gaps = {a.id: [k for k in needed if a.values.get(k) is None] for a in inputs.alternatives}
        ready = [a for a in inputs.alternatives if not gaps[a.id]] if used else []
        columns = {k: [v for a in ready if (v := a.values[k]) is not None] for k in needed}
        rows: list[tuple[Decimal, str, dict[str, str]]] = []
        with localcontext(CONTEXT):
            for a in ready:
                parts = {c.key: self._criterion(c, a, columns) for c in used}
                total = weighted_mean((c.weight or ZERO, parts[c.key]) for c in used)
                rows.append((total or ZERO, a.id, {k: score(v) for k, v in parts.items()}))
        rows.sort(key=lambda r: (-r[0], r[1]))
        ranking = [
            Ranked(id=id_, rank=1 + sum(other > total for other, _, _ in rows),
                   score=score(total), criteria=parts)
            for total, id_, parts in rows
        ]  # fmt: skip
        output = McdaOutput(
            ranking=ranking,
            unranked=[Unranked(id=i, missing=g) for i, g in gaps.items() if g or not used],
            unset_criteria=[c.key for c in inputs.criteria if c.weight is None or not c.measures],
            few_alternatives=inputs.minimum is not None and len(ready) < inputs.minimum,
        )
        return EngineResult(output, tuple(c.key for c in used))

    @staticmethod
    def _criterion(c: Criterion, a: Alternative, columns: dict[str, list[Decimal]]) -> Decimal:
        parts = []
        for m in c.measures:
            value = a.values[m.key] or ZERO
            if m.scale == "percentile":
                column = columns[m.key]
                if m.direction == "lower_is_better":
                    found = sum(v >= value for v in column)
                else:
                    found = sum(v <= value for v in column)
                points = HUNDRED * found / len(column)
            else:
                points = min(HUNDRED, max(ZERO, value))
                points = HUNDRED - points if m.direction == "lower_is_better" else points
            parts.append((m.weight, points))
        return weighted_mean(parts) or ZERO
