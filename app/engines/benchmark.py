"""محرك المقارنة المعيارية ``benchmark.gap`` (C17 ← C5 «benchmark»، T-107؛ DS-03.R026، DS-03.R014،
DS-01.R005).

يقارن قيمة فعلية لمؤشر بمقارنات معيارية من ثلاثة أنواع (02 C5): ``internal`` (داخلية: فترة أو
وحدة أخرى)، و ``competitive`` (تنافسية: جهة مماثلة)، و ``leading`` (ريادية: أفضل ممارسة). مثال
DS-03.R026: «فجوة 18% في زمن الاستجابة».

- **الاتجاه** من المدخل: ``higher_is_better`` أو ``lower_is_better``.
- **الفجوة** موجبة حين يتأخر الفعلي: ``معياري − فعلي`` للأعلى أفضل، و ``فعلي − معياري`` للأقل أفضل.
- **الفجوة النسبية** ``فجوة ÷ |معياري|`` بأربع خانات، و ``null`` إن كان المعياري صفراً.
- **الحالة** ``behind`` أو ``at_par`` أو ``ahead`` بتسامح مطلق ``tolerance`` (افتراضه 0).
- **الإسناد:** الفعلي وكل معياري بأدلة معتمدة (لا قيمة بلا دليل)، وكل فجوة تحمل اتحاد أدلة طرفيها.

لا يختار المحرك المقارنات ولا يجلبها: المصادر بيانات في سجل الأدلة، ونطاقها قرار C5 (T-108).
"""

from __future__ import annotations

from decimal import Decimal, localcontext
from typing import Annotated, Literal

from pydantic import Field, StringConstraints

from app.engines.numbers import (
    CONTEXT,
    Amount,
    EvidenceIds,
    Frozen,
    Key,
    SignedRatio,
    signed_ratio,
    sorted_by,
    union,
)
from app.engines.port import Engine, EngineResult

Kind = Literal["internal", "competitive", "leading"]
KIND_ORDER = {"internal": 0, "competitive": 1, "leading": 2}
Status = Literal["behind", "at_par", "ahead"]
Cited = Annotated[EvidenceIds, Field(min_length=1)]


class Measured(Frozen):
    value: Amount
    evidence_item_ids: Cited


class Benchmark(Frozen):
    benchmark_id: Key
    kind: Kind
    value: Amount
    evidence_item_ids: Cited


class BenchmarkInputs(Frozen):
    metric_key: Key
    unit: Annotated[str, StringConstraints(min_length=1, max_length=40)] | None = None
    direction: Literal["higher_is_better", "lower_is_better"]
    tolerance: Annotated[Decimal, Field(ge=0, allow_inf_nan=False)] = Decimal(0)
    actual: Measured
    benchmarks: Annotated[list[Benchmark], Field(min_length=1), sorted_by("benchmark_id")]


class GapOut(Frozen):
    benchmark_id: Key
    kind: Kind
    gap: str
    relative_gap: SignedRatio | None
    status: Status
    evidence_item_ids: EvidenceIds


class BenchmarkOutput(Frozen):
    metric_key: Key
    unit: str | None
    actual: str
    gaps: list[GapOut]
    largest_gap: Key | None
    """المعياري ذو أكبر فجوة نسبية بين المتأخر عنه (ثم المطلقة، ثم المعرّف)؛ ``null`` إن لم يتأخر."""


def _plain(value: Decimal) -> str:
    return format(value.normalize(), "f") if value else "0"


class BenchmarkGap(Engine[BenchmarkInputs, BenchmarkOutput]):
    engine_id = "benchmark.gap"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = BenchmarkInputs
    outputs_model = BenchmarkOutput

    def compute(self, inputs: BenchmarkInputs, seed: int | None) -> EngineResult[BenchmarkOutput]:
        actual = inputs.actual.value
        rows: list[tuple[GapOut, Decimal, Decimal | None]] = []
        with localcontext(CONTEXT):
            for b in sorted(inputs.benchmarks, key=lambda b: (KIND_ORDER[b.kind], b.benchmark_id)):
                higher = inputs.direction == "higher_is_better"
                gap = b.value - actual if higher else actual - b.value
                rel = None if b.value == 0 else gap / abs(b.value)
                status: Status = (
                    "behind" if gap > inputs.tolerance
                    else "ahead" if -gap > inputs.tolerance else "at_par"
                )  # fmt: skip
                out = GapOut(
                    benchmark_id=b.benchmark_id, kind=b.kind, gap=_plain(gap),
                    relative_gap=None if rel is None else signed_ratio(rel), status=status,
                    evidence_item_ids=union([inputs.actual.evidence_item_ids, b.evidence_item_ids]),
                )  # fmt: skip
                rows.append((out, gap, rel))
        behind = [(g, gap, rel) for g, gap, rel in rows if g.status == "behind"]
        largest = min(
            behind,
            key=lambda r: (-(r[2] if r[2] is not None else Decimal(0)), -r[1], r[0].benchmark_id),
            default=None,
        )
        output = BenchmarkOutput(
            metric_key=inputs.metric_key, unit=inputs.unit, actual=_plain(actual),
            gaps=[g for g, _, _ in rows],
            largest_gap=None if largest is None else largest[0].benchmark_id,
        )  # fmt: skip
        keys = tuple(f"{g.kind}:{g.benchmark_id}:{g.status}" for g, _, _ in rows)
        return EngineResult(output, keys)
