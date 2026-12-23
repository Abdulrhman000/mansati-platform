"""محركات العائد ``roi.direct_saving`` و ``roi.hours_saved`` و ``roi.cost_avoidance`` (C17 ← C31،
T-205؛ DS-07.R003، DS-07.R006، T-200 ZB-6).

- **الوفر المباشر:** (خط الأساس − الفعلي) × عدد المعاملات × تكلفة الساعة من لوائح الجهة. خط الأساس
  مجموع (دقائق المعالجة × التكرار) على خطوات الموظف. الناتج بإشارته: زمن زاد يعطي رقماً سالباً ولا
  يصير صفراً، فلا يُخفى تراجع. قبل خصم تكلفة تشغيل النماذج.
- **الساعات الموفرة:** الحساب نفسه بلا تكلفة ولا مبلغ، لجهة لم تعتمد تكلفة ساعتها (Q-331).
- **تجنب التكلفة:** الوسيط الإقليمي نفسه، ومعه حدا السماحية. تقدير بمرجع، لا قياس.

كل رقم داخل يحمل أدلته (``Cited``)، والناتج اتحادها. لا قيمة افتراضية لتكلفة ولا لوسيط.
"""

from __future__ import annotations

from decimal import Decimal, localcontext
from typing import Annotated

from pydantic import Field, StringConstraints

from app.engines.graph import Cited, fixed
from app.engines.numbers import (
    CONTEXT,
    ONE,
    SCORE_PLACES,
    ZERO,
    EvidenceIds,
    Fixed,
    Frozen,
    Key,
    SignedRatio,
    signed_ratio,
    sorted_by,
    union,
)
from app.engines.port import Engine, EngineResult

MINUTES_PER_HOUR = Decimal(60)
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
Quantity = Annotated[Decimal, Field(ge=0, le=10**15, allow_inf_nan=False)]
Price = Annotated[Decimal, Field(gt=0, le=10**15, allow_inf_nan=False)]


def money(value: Decimal) -> str:
    """مبلغ بخانتين، نصف للأعلى، بلا صفر سالب."""
    with localcontext(CONTEXT):
        return str(value.quantize(SCORE_PLACES) + ZERO)


class BaselineStep(Frozen):
    step_no: Annotated[int, Field(ge=1)]
    minutes: Quantity
    repetitions: Quantity
    evidence_item_ids: Cited


class Observed(Frozen):
    value: Quantity
    evidence_item_ids: Cited


class HourCost(Frozen):
    reference_id: Key
    value: Price
    currency: Currency
    evidence_item_ids: Cited


class HoursInputs(Frozen):
    procedure_id: Key
    baseline_version: Annotated[int, Field(ge=1)]
    period: Key
    outputs: Annotated[list[Key], Field(min_length=1)]
    """قرارات الفرز المعتمدة التي أنتجت التغيير."""
    steps: Annotated[list[BaselineStep], Field(min_length=1), sorted_by("step_no")]
    actual_hours: Observed
    """متوسط ساعات المعاملة الواحدة في الفترة."""
    volume: Observed


class HoursOutput(Frozen):
    baseline_hours: Fixed
    actual_hours: Fixed
    reduction: SignedRatio | None
    """نسبة الخفض من خط الأساس؛ ``null`` إن كان خط الأساس صفراً."""
    hours_saved: Fixed
    evidence_item_ids: EvidenceIds


def _hours(inputs: HoursInputs) -> tuple[Decimal, HoursOutput]:
    """الساعات الموفرة بلا تقريب، ومخرجها المعروض."""
    actual, volume = inputs.actual_hours, inputs.volume
    with localcontext(CONTEXT):
        minutes = sum((s.minutes * s.repetitions for s in inputs.steps), ZERO)
        per_transaction = (minutes - actual.value * MINUTES_PER_HOUR) / MINUTES_PER_HOUR
        hours = per_transaction * volume.value
        baseline = minutes / MINUTES_PER_HOUR
        reduction = None if minutes == ZERO else per_transaction / baseline
    return hours, HoursOutput(
        baseline_hours=fixed(baseline), actual_hours=fixed(actual.value),
        reduction=None if reduction is None else signed_ratio(reduction), hours_saved=fixed(hours),
        evidence_item_ids=union([*(s.evidence_item_ids for s in inputs.steps),
                                 actual.evidence_item_ids, volume.evidence_item_ids]),
    )  # fmt: skip


class HoursSaved(Engine[HoursInputs, HoursOutput]):
    engine_id = "roi.hours_saved"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = HoursInputs
    outputs_model = HoursOutput

    def compute(self, inputs: HoursInputs, seed: int | None) -> EngineResult[HoursOutput]:
        return EngineResult(_hours(inputs)[1], ("baseline", "actual_hours", "volume"))


class DirectInputs(HoursInputs):
    hour_cost: HourCost


class DirectOutput(HoursOutput):
    amount: Fixed
    currency: Currency


class DirectSaving(Engine[DirectInputs, DirectOutput]):
    engine_id = "roi.direct_saving"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = DirectInputs
    outputs_model = DirectOutput

    def compute(self, inputs: DirectInputs, seed: int | None) -> EngineResult[DirectOutput]:
        cost = inputs.hour_cost
        hours, shown = _hours(inputs)
        with localcontext(CONTEXT):
            amount = hours * cost.value
        evidence = union([shown.evidence_item_ids, cost.evidence_item_ids])
        output = DirectOutput(**{**shown.model_dump(), "evidence_item_ids": evidence},
                              amount=money(amount), currency=cost.currency)  # fmt: skip
        return EngineResult(output, ("baseline", "actual_hours", "volume", "hour_cost"))


class AvoidanceInputs(Frozen):
    reference_id: Key
    reference_key: Key
    median: Price
    tolerance: Annotated[Decimal, Field(ge=0, lt=1, allow_inf_nan=False)]
    currency: Currency
    median_evidence_ids: Cited
    output_evidence_ids: Cited
    """المخرج المعتمد الذي أغنى عن الاستشارة."""


class AvoidanceOutput(Frozen):
    amount: Fixed
    low: Fixed
    high: Fixed
    currency: Currency
    evidence_item_ids: EvidenceIds


class CostAvoidance(Engine[AvoidanceInputs, AvoidanceOutput]):
    engine_id = "roi.cost_avoidance"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = AvoidanceInputs
    outputs_model = AvoidanceOutput

    def compute(self, inputs: AvoidanceInputs, seed: int | None) -> EngineResult[AvoidanceOutput]:
        with localcontext(CONTEXT):
            low = inputs.median * (ONE - inputs.tolerance)
            high = inputs.median * (ONE + inputs.tolerance)
        output = AvoidanceOutput(
            amount=money(inputs.median), low=money(low), high=money(high),
            currency=inputs.currency,
            evidence_item_ids=union([inputs.median_evidence_ids, inputs.output_evidence_ids]),
        )  # fmt: skip
        return EngineResult(output, (f"median:{inputs.reference_key}", "tolerance"))
