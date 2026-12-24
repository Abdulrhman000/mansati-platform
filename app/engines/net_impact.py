"""الأثر المؤسسي الصافي ``roi.net_institutional`` (C24، C17؛ T-209؛ DS-09.R007 البند 3، DS-09.R008).

``(الوقت الموفر + التكلفة الموفرة + كسب مستوى الخدمة)`` ناقص ``(الاحتكاك عبر الوحدات + مخاطر
الامتثال + كلفة التنفيذ)``، وكل مدخل مجموع المدة نفسها بأدلته. المصدر لا يذكر وزناً فلا وزن هنا.

- **الناقص ليس صفراً:** مدخل بلا قيمة سببه مكتوب، ولا صافي ما دام واحد ناقصاً (``incomplete``).
- **الساعات والمبالغ لا تُجمع** إلا بتكلفة ساعة معتمدة. بدونها لكل منهما صافٍ مستقل، ولا يمر المقترح
  وأحدهما سالب، ولا ما لم يتجاوز أحدهما عتبته.
- **التعارض مع اختصاص قانوني** يسقط المقترح مهما كان صافيه، وقبل اكتمال أرقامه.
"""

from __future__ import annotations

from decimal import Decimal, localcontext
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, Field, StringConstraints, model_validator

from app.engines.numbers import CONTEXT, ZERO, EvidenceIds, Fixed, Frozen, Key, score, union
from app.engines.port import Engine, EngineResult

Component = Literal["time_saved", "cost_saved", "sla_gain", "friction", "compliance_risk",
                    "execution_cost"]  # fmt: skip
GAINS: tuple[Component, ...] = ("time_saved", "cost_saved", "sla_gain")
LOSSES: tuple[Component, ...] = ("friction", "compliance_risk", "execution_cost")
COMPONENTS = (*GAINS, *LOSSES)
FIXED_UNIT = {"time_saved": "hours", "cost_saved": "amount"}
Value = Annotated[Decimal, Field(ge=0, le=1_000_000_000_000, allow_inf_nan=False)]
Currency = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
Verdict = Literal["incomplete", "passed", "dropped"]


class Figure(Frozen):
    """مدخل بقيمته ووحدته وأدلته، أو بلا قيمة وبسبب."""

    value: Value | None
    unit: Literal["hours", "amount"] | None = None
    basis: Literal["measured", "estimated"] | None = None
    evidence_item_ids: EvidenceIds = Field(default_factory=list)
    reason_ar: Annotated[str, StringConstraints(min_length=3, max_length=500)] | None = None

    @model_validator(mode="after")
    def _whole(self) -> Figure:
        if self.value is None:
            if self.reason_ar is None or self.unit or self.basis or self.evidence_item_ids:
                raise ValueError("مدخل غير مقيس: سببه وحده")
        elif self.unit is None or self.basis is None or not self.evidence_item_ids:
            raise ValueError("القيمة بوحدتها وأساسها ودليلها")
        return self


class HourRate(Frozen):
    """تكلفة ساعة معتمدة من الدفتر (C31)."""

    reference_id: UUID
    value: Value
    evidence_item_ids: Annotated[EvidenceIds, Field(min_length=1)]


class NetImpactInputs(Frozen):
    study_id: UUID
    months: Annotated[int, Field(ge=1, le=60)]
    currency: Currency
    figures: dict[Component, Figure]
    mandates_reviewed: bool
    conflicts: Annotated[list[Key], AfterValidator(lambda v: sorted(set(v)))]
    hour_rate: HourRate | None = None
    min_hours: Value
    min_amount: Value

    @model_validator(mode="after")
    def _complete(self) -> NetImpactInputs:
        if set(self.figures) != set(COMPONENTS):
            raise ValueError("مدخلات المعادلة الستة كلها، والناقص بسببه")
        for name, unit in FIXED_UNIT.items():
            f = self.figures[name]  # type: ignore[index]
            if f.unit not in (None, unit):
                raise ValueError("الوقت الموفر بالساعات والتكلفة الموفرة بالمبلغ")
        if self.conflicts and not self.mandates_reviewed:
            raise ValueError("تعارض بلا مراجعة اختصاصات")
        return self


class NetImpactOutput(Frozen):
    verdict: Verdict
    reason: Literal["not_measured", "mandate_conflict", "below_threshold"] | None
    net_hours: Fixed | None
    net_amount: Fixed | None
    """مبلغ المدخلات المالية وحدها."""
    net_total: Fixed | None
    """المبلغ والساعات معاً بتكلفة الساعة المعتمدة؛ فارغ بدونها."""
    missing: list[Component]
    estimated: list[Component]
    evidence_item_ids: EvidenceIds


class NetInstitutional(Engine[NetImpactInputs, NetImpactOutput]):
    engine_id = "roi.net_institutional"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = NetImpactInputs
    outputs_model = NetImpactOutput

    def compute(self, inputs: NetImpactInputs, seed: int | None) -> EngineResult[NetImpactOutput]:
        i, rate = inputs, inputs.hour_rate
        missing = [c for c in COMPONENTS if i.figures[c].value is None]
        hours = amount = total = None
        if not missing:
            hours, amount = _net(i, "hours"), _net(i, "amount")
            if rate is not None and hours is not None:
                with localcontext(CONTEXT):
                    total = hours * rate.value + (amount or ZERO)
        shown = [None if v is None else score(v) for v in (hours, amount, total)]
        verdict, reason = _verdict(i, bool(missing), *map(_decimal, shown))
        cited = [f.evidence_item_ids for f in i.figures.values()]
        cited += [] if total is None or rate is None else [rate.evidence_item_ids]
        out = NetImpactOutput.model_validate({
            "verdict": verdict, "reason": reason,
            "net_hours": shown[0], "net_amount": shown[1], "net_total": shown[2],
            "missing": missing,
            "estimated": [c for c in COMPONENTS if i.figures[c].basis == "estimated"],
            "evidence_item_ids": union(cited),
        })  # fmt: skip
        keys = [f"verdict:{verdict}", *([] if reason is None else [f"reason:{reason}"])]
        keys += [f"missing:{c}" for c in missing] + [f"conflict:{c}" for c in i.conflicts]
        return EngineResult(out, tuple(keys))


def _decimal(value: str | None) -> Decimal | None:
    return None if value is None else Decimal(value)


def _net(i: NetImpactInputs, unit: str) -> Decimal | None:
    """صافي مدخلات الوحدة، أو ``None`` إن لم يكن منها شيء."""
    if all(f.unit != unit for f in i.figures.values()):
        return None

    def total(names: tuple[Component, ...]) -> Decimal:
        return sum((i.figures[c].value or ZERO for c in names if i.figures[c].unit == unit), ZERO)

    with localcontext(CONTEXT):
        return total(GAINS) - total(LOSSES)


def _verdict(
    i: NetImpactInputs, missing: bool, hours: Decimal | None, amount: Decimal | None,
    total: Decimal | None,
) -> tuple[Verdict, str | None]:  # fmt: skip
    """المعروض بخانتين هو ما يُقارَن، والمساوي للعتبة لا يتجاوزها."""
    if i.conflicts:
        return "dropped", "mandate_conflict"
    if missing or not i.mandates_reviewed:
        return "incomplete", "not_measured"
    if total is not None:
        good = total > i.min_amount
    else:
        lines = [(v, least) for v, least in ((hours, i.min_hours), (amount, i.min_amount))
                 if v is not None]  # fmt: skip
        good = all(v >= 0 for v, _ in lines) and any(v > least for v, least in lines)
    return ("passed", None) if good else ("dropped", "below_threshold")
