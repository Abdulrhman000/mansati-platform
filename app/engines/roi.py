"""محركات العائد ``roi.direct_saving`` و ``roi.hours_saved`` و ``roi.cost_avoidance``
و ``roi.net_saving`` و ``roi.net_without_model``
و ``roi.net_priced`` (C17 ← C31، T-205 و T-205-cost و T-207-cont؛
DS-07.R003، DS-07.R006، T-200 ZB-6).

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
from uuid import UUID

from pydantic import Field, StringConstraints, model_validator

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
TOKENS_PER_UNIT = Decimal(1_000_000)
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


class ModelCall(Frozen):
    """استدعاء نموذج مربوط بالإجراء. المحلي يُسعَّر بمرجع الجهة، وغيره بتكلفته المسجلة."""

    id: UUID
    local: bool
    tokens: Annotated[int, Field(ge=0)]
    cost: Annotated[Decimal, Field(ge=0, allow_inf_nan=False)] | None = None
    currency: Currency | None = None

    @model_validator(mode="after")
    def _priced(self) -> ModelCall:
        if self.local != (self.cost is None) or self.local != (self.currency is None):
            raise ValueError("التكلفة المسجلة وعملتها لغير المحلي وحده")
        if self.cost == ZERO and self.tokens:
            raise ValueError("استهلاك بتكلفة صفر لا سعر له")
        return self


class ExchangeRate(HourCost):
    """``value`` كم من عملة الوفر (``currency``) تساوي وحدة من ``base``."""

    base: Currency


class NetInputs(Frozen):
    entry_id: Key
    gross: Annotated[Decimal, Field(allow_inf_nan=False)]
    currency: Currency
    gross_record_id: UUID
    evidence_item_ids: Cited
    first: Key
    last: Key
    calls: Annotated[list[ModelCall], Field(min_length=1), sorted_by("id")]
    local_cost: HourCost | None
    """تكلفة تشغيل النموذج المحلي لكل مليون توكن، من مرجع معتمد."""
    rates: Annotated[list[ExchangeRate], sorted_by("base")]

    @model_validator(mode="after")
    def _complete(self) -> NetInputs:
        """لا رقم ناقص المدخل: كل محلي بمرجعه، وكل عملة أخرى بسعر صرفها، ولا مرجع لا يُستعمل."""
        used = {c.currency for c in self.calls if c.currency is not None}
        if any(c.local for c in self.calls) != (self.local_cost is not None):
            raise ValueError("مرجع تكلفة النموذج المحلي للاستدعاءات المحلية")
        if self.local_cost is not None:
            used.add(self.local_cost.currency)
        if used - {self.currency} != {r.base for r in self.rates}:
            raise ValueError("سعر صرف لكل عملة غير عملة الوفر، وحدها")
        if any(r.currency != self.currency for r in self.rates):
            raise ValueError("سعر الصرف إلى عملة الوفر")
        return self


class NetOutput(Frozen):
    gross: Fixed
    model_cost: Fixed
    amount: Fixed
    currency: Currency
    calls: int
    tokens: int
    evidence_item_ids: EvidenceIds


class NetSaving(Engine[NetInputs, NetOutput]):
    """الصافي = الوفر المباشر المعتمد − تكلفة تشغيل النماذج المربوطة بإجرائه في فترته
    (DS-07.R003). التكلفة تُقرَّب مرة واحدة بعد الجمع، فالصافي فرق رقمين معروضين."""

    engine_id = "roi.net_saving"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = NetInputs
    outputs_model = NetOutput

    def compute(self, inputs: NetInputs, seed: int | None) -> EngineResult[NetOutput]:
        local, rates = inputs.local_cost, {r.base: r.value for r in inputs.rates}
        with localcontext(CONTEXT):
            spent: dict[str, Decimal] = {}
            if local is not None:
                tokens = sum(c.tokens for c in inputs.calls if c.local)
                spent[local.currency] = tokens * local.value / TOKENS_PER_UNIT
            for c in inputs.calls:
                if c.cost is not None and c.currency is not None:
                    spent[c.currency] = spent.get(c.currency, ZERO) + c.cost
            cost = sum((spent[k] * rates.get(k, ONE) for k in sorted(spent)), ZERO)
            rounded = Decimal(money(cost))
            net = inputs.gross - rounded
        references = [*([local] if local else []), *inputs.rates]
        output = NetOutput(
            gross=money(inputs.gross), model_cost=money(rounded), amount=money(net),
            currency=inputs.currency, calls=len(inputs.calls),
            tokens=sum(c.tokens for c in inputs.calls),
            evidence_item_ids=union([inputs.evidence_item_ids,
                                     *(r.evidence_item_ids for r in references)]),
        )  # fmt: skip
        return EngineResult(output, ("gross", "calls", *(("local_cost",) if local else ()),
                                     *(f"rate:{r.base}" for r in inputs.rates)))  # fmt: skip


class StatedInputs(Frozen):
    entry_id: Key
    gross: Annotated[Decimal, Field(allow_inf_nan=False)]
    currency: Currency
    gross_record_id: UUID
    evidence_item_ids: Cited
    first: Key
    last: Key
    statement_id: UUID
    """الإقرار المعتمد بأن الإجراء لا يستعمل نموذجاً."""
    statement_evidence_ids: Cited


class NetWithoutModel(Engine[StatedInputs, NetOutput]):
    """الصافي لإجراء أُقر بدليل أنه لا يستعمل نموذجاً: هو الوفر المعتمد نفسه، وتكلفة النماذج صفر
    بالإقرار لا بغياب الاستدعاءات (DS-07.R003، Q-339). محرك مستقل، فبصمات ``roi.net_saving`` باقية.
    """

    engine_id = "roi.net_without_model"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = StatedInputs
    outputs_model = NetOutput

    def compute(self, inputs: StatedInputs, seed: int | None) -> EngineResult[NetOutput]:
        gross = money(inputs.gross)
        output = NetOutput(
            gross=gross, model_cost=money(ZERO), amount=gross, currency=inputs.currency, calls=0,
            tokens=0,
            evidence_item_ids=union([inputs.evidence_item_ids, inputs.statement_evidence_ids]),
        )  # fmt: skip
        return EngineResult(output, ("gross", "statement"))


ModelKey = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._:/-]{3,251}$")]
"""``المحول/النموذج`` كما في سجل الاستدعاءات ومفتاح المرجع."""


class TokenCall(Frozen):
    """استدعاء بتوكنزه؛ ``model`` مفتاح سعره المعتمد، و ``None`` للمحلي."""

    id: UUID
    model: ModelKey | None
    input_tokens: Annotated[int, Field(ge=0)]
    output_tokens: Annotated[int, Field(ge=0)]


class ModelPrice(HourCost):
    """``value`` لمليون توكن مدخلة و ``output_value`` لمليون مخرجة، من مرجع معتمد بدليله."""

    model: ModelKey
    output_value: Price


class PricedInputs(Frozen):
    entry_id: Key
    gross: Annotated[Decimal, Field(allow_inf_nan=False)]
    currency: Currency
    gross_record_id: UUID
    evidence_item_ids: Cited
    first: Key
    last: Key
    calls: Annotated[list[TokenCall], Field(min_length=1), sorted_by("id")]
    local_cost: HourCost | None
    prices: Annotated[list[ModelPrice], Field(min_length=1), sorted_by("model")]
    rates: Annotated[list[ExchangeRate], sorted_by("base")]

    @model_validator(mode="after")
    def _complete(self) -> PricedInputs:
        """لا رقم ناقص المدخل، ولا مرجع لا يُستعمل."""
        local = [self.local_cost] if self.local_cost else []
        if {c.model for c in self.calls if c.model is not None} != {p.model for p in self.prices}:
            raise ValueError("سعر معتمد لكل نموذج غير محلي، وحده")
        if any(c.model is None for c in self.calls) != bool(local):
            raise ValueError("مرجع تكلفة النموذج المحلي للاستدعاءات المحلية")
        used = {r.currency for r in (*local, *self.prices)}
        if used - {self.currency} != {r.base for r in self.rates}:
            raise ValueError("سعر صرف لكل عملة غير عملة الوفر، وحدها")
        if any(r.currency != self.currency for r in self.rates):
            raise ValueError("سعر الصرف إلى عملة الوفر")
        return self


class NetPriced(Engine[PricedInputs, NetOutput]):
    """الصافي حين يكون في الاستدعاءات نموذج غير محلي: توكنزه × سعره المعتمد، لا التكلفة المسجلة من
    إعداد التوجيه (DS-07.R003، Q-337). التقريب مرة واحدة بعد الجمع."""

    engine_id = "roi.net_priced"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = PricedInputs
    outputs_model = NetOutput

    def compute(self, inputs: PricedInputs, seed: int | None) -> EngineResult[NetOutput]:
        local, rates = inputs.local_cost, {r.base: r.value for r in inputs.rates}
        prices = {p.model: p for p in inputs.prices}
        with localcontext(CONTEXT):
            cost = ZERO
            for c in inputs.calls:
                ref: HourCost
                if c.model is None:
                    assert local is not None  # noqa: S101 - فحصه النموذج
                    ref, units = local, (c.input_tokens + c.output_tokens) * local.value
                else:
                    ref = price = prices[c.model]
                    units = c.input_tokens * price.value + c.output_tokens * price.output_value
                cost += units * rates.get(ref.currency, ONE)
            rounded = Decimal(money(cost / TOKENS_PER_UNIT))
            net = inputs.gross - rounded
        references = [*([local] if local else []), *inputs.prices, *inputs.rates]
        output = NetOutput(
            gross=money(inputs.gross), model_cost=money(rounded), amount=money(net),
            currency=inputs.currency, calls=len(inputs.calls),
            tokens=sum(c.input_tokens + c.output_tokens for c in inputs.calls),
            evidence_item_ids=union([inputs.evidence_item_ids,
                                     *(r.evidence_item_ids for r in references)]),
        )  # fmt: skip
        return EngineResult(output, ("gross", "calls", *(("local_cost",) if local else ()),
                                     *(f"price:{p.model}" for p in inputs.prices),
                                     *(f"rate:{r.base}" for r in inputs.rates)))  # fmt: skip
