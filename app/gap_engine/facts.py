"""لقطة مدخلات ``gap.detect`` (C5، T-108؛ DS-03.R026، DS-06.R007): حقائق من سياقاتها بلا نص دليل.

- **التغطية** (``coverage``): مخرج ``coverage.weighted`` كما هو؛ لا تعريف ثانٍ للاستيفاء هنا.
- **البنود** (``CriterionFacts``): النوع ومفتاح المعيار والفترات والمتطلبات و ``obligation`` (الغائب
  إلزامي) و ``intent_ar`` من ``framework-criterion`` 1.4.0 (CR-004 البند 2).
- **الأدلة** (``EvidenceFacts``): المعرّف والحالة والبند والمتطلب والوحدة والنوع.
- **المؤشرات** (``KpiFacts``): خط الأساس، والمستهدف (Q-297)، وهل وُثقت المنهجية (``kpi-series``
  1.1.0)، والقيم بفتراتها.
- **الممارسات** (``PracticeFacts``): إجراء أو اختصاص قائم، وما رُبط به من بنود.
- **الادعاءات** (``ClaimFacts``): ادعاء بأدلته المذكورة ونطاقه من الوحدات؛ مصدرها سجل الادعاء
  (T-111).

القوائم تُرتَّب عند التحقق، فترتيب المدخل لا يغيّر البصمة (A2).
"""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, field_validator, model_validator

from app.engines.api import Amount, CoverageOutput, EvidenceIds, Frozen, Key, sorted_by

Code = Annotated[str, StringConstraints(pattern=r"^[0-9A-Za-z.]{1,20}$")]
KpiPeriod = Annotated[str, StringConstraints(pattern=r"^\d{4}(-Q[1-4]|-H[12]|-(0[1-9]|1[0-2]))?$")]
Obligation = Literal["mandatory", "advisory"]
EvidenceStatus = Literal["approved", "suspended", "pending", "rejected", "superseded"]
"""``suspended``: معتمد تغيّر نص بنده فلا يُحتسب حتى يُراجع (Q-298)؛ ليس مرفوضاً ولا معلّقاً."""


class RequirementRef(Frozen):
    requirement_id: UUID
    type: str = Field(pattern=r"^[a-z_]{1,30}$")


class CriterionFacts(Frozen):
    node_id: UUID
    code: Code
    kind: str = Field(pattern=r"^[a-z_]{1,20}$")
    criterion_key: str = Field(min_length=3, max_length=61)
    obligation: Obligation | None = None
    intent_ar: Annotated[str, StringConstraints(max_length=2000)] | None = None
    results_periods: list[str] = Field(default_factory=list)
    requirements: Annotated[list[RequirementRef], sorted_by("requirement_id")] = Field(
        default_factory=list
    )


ReviewFlag = Literal["changed", "moved", "removed"]


class EvidenceFacts(Frozen):
    evidence_item_id: UUID
    status: EvidenceStatus
    node_id: UUID
    requirement_id: UUID | None = None
    unit_id: UUID | None = None
    kind: Literal["file", "kpi_series"] = "file"
    sub_evidence: bool = False
    """مرفق مستخرج: يُستشهد به في ادعاء، ولا يستوفي متطلباً ولا يُعد ممارسة (كما في التغطية)."""
    review: list[ReviewFlag] = Field(default_factory=list, max_length=3)
    """أعلام المراجعة المفتوحة بعد نشر نسخة إطار (T-106-cont): ``changed`` يوقف الاحتساب حين
    يتغير غير الوزن، فحالته ``suspended`` (Q-298)، و ``removed`` و ``moved`` على بند
    ليس في النسخة المنشورة."""


class KpiValue(Frozen):
    period: KpiPeriod
    value: Amount


class KpiFacts(Frozen):
    evidence_item_id: UUID
    series_id: UUID
    direction: Literal["higher_is_better", "lower_is_better"]
    has_baseline: bool
    target: Amount | None = None
    methodology_documented: bool
    values: Annotated[list[KpiValue], sorted_by("period")] = Field(default_factory=list)


class PracticeFacts(Frozen):
    practice: Annotated[str, StringConstraints(pattern=r"^(sop|mandate):[A-Za-z0-9._-]{1,40}$")]
    linked_node_codes: list[Code] = Field(default_factory=list)
    candidate_node_codes: list[Code] = Field(default_factory=list)
    """بنود تغطيها الممارسة دون ربط (اقتراح يُراجع): فجوة لكل بند. بلا مرشح: فجوة على الإطار."""

    @field_validator("linked_node_codes", "candidate_node_codes")
    @classmethod
    def _unique(cls, codes: list[str]) -> list[str]:
        return sorted(set(codes))


class ClaimFacts(Frozen):
    claim_key: Key
    node_code: Code
    evidence_item_ids: EvidenceIds = Field(default_factory=list)
    scope_unit_ids: EvidenceIds = Field(default_factory=list)
    """الوحدات التي يشملها الادعاء («مطبقة في كل الإدارات»)؛ فارغة: لا نطاق معلن."""


class GapInputs(Frozen):
    coverage: CoverageOutput
    coverage_with_suspended: CoverageOutput | None = None
    """التغطية لو احتُسب الموقوف؛ ``None`` حين لا موقوف."""
    criteria: Annotated[list[CriterionFacts], Field(min_length=1), sorted_by("code")]
    evidence: Annotated[list[EvidenceFacts], sorted_by("evidence_item_id")] = Field(
        default_factory=list
    )
    kpis: Annotated[list[KpiFacts], sorted_by("evidence_item_id")] = Field(default_factory=list)
    practices: Annotated[list[PracticeFacts], sorted_by("practice")] = Field(default_factory=list)
    claims: Annotated[list[ClaimFacts], sorted_by("claim_key")] = Field(default_factory=list)
    trend_periods: int = Field(ge=2, le=12)
    """عدد آخر الفترات التي يُحكم بها على تحسن المؤشر (``gap_engine.effectiveness.periods``)."""

    @model_validator(mode="after")
    def _consistent(self) -> GapInputs:
        codes = {c.code: c.node_id for c in self.criteria}
        for coverage in (self.coverage, self.coverage_with_suspended):
            if coverage and codes != {n.code: n.node_id for n in coverage.nodes}:
                raise ValueError("بنود التغطية غير بنود الإطار في اللقطة")
        if (self.coverage_with_suspended is None) == any(
            e.status == "suspended" for e in self.evidence
        ):
            raise ValueError("التغطية مع الموقوف تلزم حين يوجد دليل موقوف وحده")
        kinds = {e.evidence_item_id: e.kind for e in self.evidence}
        if any(kinds.get(k.evidence_item_id) != "kpi_series" for k in self.kpis):
            raise ValueError("مؤشر بلا دليل سلسلته في اللقطة")
        named = {c.node_code for c in self.claims}
        named |= {c for p in self.practices for c in p.candidate_node_codes}
        if not named <= set(codes):
            raise ValueError("ادعاء أو ممارسة على بند غير موجود في الإطار")
        return self
