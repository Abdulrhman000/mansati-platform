"""محرك التغطية الموزونة ``coverage.weighted`` (C17 ← C5، T-107؛ DS-10.R004، DS-10.R032، DS-06.R004،
DS-06.R007، DS-01.R005).

**المدخل** لقطة بنود نسخة إطار منشورة مع حقائق أدلتها **المعتمدة** وحدها
(``sources.coverage_inputs`` يبنيها من فهرس الأدلة بتعابير Polars، Q-281): لكل بند وزنه وأصله،
ولكل متطلب أدلة وزنه ومعرّفات أدلته المعتمدة ومعرّفات ما له منها خط أساس وعدد المعلّق، ولكل فترة
نتائج مطلوبة معرّفات الأدلة التي تغطيها. البنود والقوائم تُرتَّب عند التحقق، فالترتيب لا يغيّر
البصمة (02 C5: لقطة مرتبة حتمياً).

**الاستيفاء** (لكل متطلب، 0 أو 1): دليل معتمد واحد على الأقل، وإن تطلب المتطلب خط أساس فدليل
معتمد بخط أساس. غير المستوفى يحمل نوع نقصه من أنواع ``coverage-result``: ``missing_evidence``
(لا معتمد ولا معلّق)، و ``unapproved_evidence`` (معلّق بلا معتمد)، و ``kpi_without_baseline``.

**التغطية** ``Σ(وزن × استيفاء) ÷ Σ(أوزان)`` (02 C5 §2–3) على أجزاء البند: متطلباته بأوزانها،
وأبناؤه المُقاسون بأوزانهم. البند بلا متطلبات في شجرته **غير مُقاس** (``coverage = null``) ولا
يدخل حساب أصله. التغطية الكلية على البنود العليا بالقاعدة نفسها. الحساب بلا تقريب، والإخراج
بأربع خانات نصف للأعلى (§4).

**فترات النتائج** لا تغيّر الرقم: الفترة غير المغطاة نقص ``incomplete_results_period`` والبند غير
مكتمل (``complete = false``) (Q-284). البند المكتمل مُقاس بلا نقص، وأبناؤه
مكتملون؛ فالبند غير المقاس غير مكتمل.

**ترتيب المخرج** طبيعي بالرمز (``1.2`` قبل ``1.10``؛ Q-284 البند 10، منذ الإصدار 1.1.0). ترتيب لقطة
المدخل نصي كما كان، فبصمة المدخل لم تتغير؛ سجلات 1.0.0 تُعاد بإصدارها لا بهذا.

**الإسناد** (CLAUDE.md §3.1): كل بند يحمل معرّفات الأدلة المعتمدة التي بُني عليها رقمه (متطلباته
وأبنائه المقاسين)، والتغطية الكلية كذلك. ترتيب أنواع الفجوات وتجميعها في ``coverage-result`` لـ C5
(T-108)؛ هذا المحرك يحسب الحقائق فقط.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import Field, StringConstraints, field_validator, model_validator

from app.engines.numbers import (
    ONE,
    ZERO,
    EvidenceIds,
    Frozen,
    Ratio,
    Weight,
    natural_key,
    ratio,
    sorted_by,
    union,
    weighted_mean,
)
from app.engines.port import Engine, EngineResult

Code = Annotated[str, StringConstraints(pattern=r"^[0-9A-Za-z.]{1,20}$")]
FrameworkCode = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._-]{1,40}$")]
Period = Annotated[str, StringConstraints(pattern=r"^\d{4}(-Q[1-4]|-H[12])?$")]
Produced = Literal[
    "missing_evidence", "unapproved_evidence", "kpi_without_baseline", "incomplete_results_period"
]
"""ما يُنتجه هذا الإصدار من أنواع النقص (أنواع ``coverage-result`` 1.0.0)."""
Shortfall = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{1,59}$")]
"""نوع النقص في المخرج نمط مفتوح لا قائمة مغلقة: أنواع الفجوات الإضافية في C5 (CR-004، T-108)
تُضاف بلا كسر لمخطط المخرج ولا لمستهلكيه."""


class RequirementFacts(Frozen):
    requirement_id: UUID
    weight: Weight
    requires_baseline: bool = False
    approved_evidence_ids: EvidenceIds = Field(default_factory=list)
    baseline_evidence_ids: EvidenceIds = Field(default_factory=list)
    pending: Annotated[int, Field(ge=0)] = 0

    @model_validator(mode="after")
    def _baseline_is_approved(self) -> RequirementFacts:
        if not set(self.baseline_evidence_ids) <= set(self.approved_evidence_ids):
            raise ValueError("أدلة خط الأساس من الأدلة المعتمدة للمتطلب")
        return self


class PeriodFacts(Frozen):
    period: Period
    evidence_item_ids: EvidenceIds = Field(default_factory=list)


class NodeFacts(Frozen):
    node_id: UUID
    code: Code
    kind: str = Field(pattern=r"^[a-z_]{1,20}$")
    parent_code: Code | None = None
    weight: Weight
    requirements: Annotated[list[RequirementFacts], sorted_by("requirement_id")] = Field(
        default_factory=list
    )
    results_periods: Annotated[list[PeriodFacts], sorted_by("period")] = Field(default_factory=list)

    @field_validator("requirements")
    @classmethod
    def _weighted(cls, items: list[RequirementFacts]) -> list[RequirementFacts]:
        if items and sum((r.weight for r in items), ZERO) == ZERO:
            raise ValueError("مجموع أوزان متطلبات البند يجب أن يكون موجباً")
        return items


class CoverageInputs(Frozen):
    framework_version_id: UUID
    framework_code: FrameworkCode
    nodes: Annotated[list[NodeFacts], Field(min_length=1), sorted_by("code")]

    @model_validator(mode="after")
    def _tree(self) -> CoverageInputs:
        parents = {n.code: n.parent_code for n in self.nodes}
        for code, parent in parents.items():
            if parent is not None and parent not in parents:
                raise ValueError(f"رمز الأصل {parent} غير موجود")
            seen, current = {code}, parent
            while current is not None:
                if current in seen:
                    raise ValueError("تسلسل الأصول يعود إلى البند نفسه")
                seen.add(current)
                current = parents[current]
        return self


class ShortfallOut(Frozen):
    type: Shortfall
    requirement_id: UUID | None = None
    period: Period | None = None


class RequirementOut(Frozen):
    requirement_id: UUID
    satisfied: bool
    evidence_item_ids: EvidenceIds


class NodeOut(Frozen):
    node_id: UUID
    code: Code
    parent_code: Code | None
    coverage: Ratio | None
    complete: bool
    requirements: list[RequirementOut]
    shortfalls: list[ShortfallOut]
    evidence_item_ids: EvidenceIds


class CoverageOutput(Frozen):
    framework_version_id: UUID
    coverage: Ratio | None
    nodes: list[NodeOut]
    evidence_item_ids: EvidenceIds


def _requirement(r: RequirementFacts) -> tuple[bool, list[UUID], Produced | None]:
    if not r.approved_evidence_ids:
        return False, [], "unapproved_evidence" if r.pending else "missing_evidence"
    if r.requires_baseline and not r.baseline_evidence_ids:
        return False, list(r.approved_evidence_ids), "kpi_without_baseline"
    return True, list(r.approved_evidence_ids), None


class CoverageWeighted(Engine[CoverageInputs, CoverageOutput]):
    engine_id = "coverage.weighted"
    version = "1.1.0"  # 1.1.0: ترتيب بنود المخرج طبيعي (Q-284 البند 10)
    determinism = "exact"
    inputs_model = CoverageInputs
    outputs_model = CoverageOutput

    def compute(self, inputs: CoverageInputs, seed: int | None) -> EngineResult[CoverageOutput]:
        children: dict[str | None, list[NodeFacts]] = {}
        for node in inputs.nodes:
            children.setdefault(node.parent_code, []).append(node)
        value: dict[str, Decimal | None] = {}
        cited: dict[str, list[UUID]] = {}
        complete: dict[str, bool] = {}
        out: dict[str, NodeOut] = {}

        def visit(node: NodeFacts) -> None:
            kids = children.get(node.code, [])
            for kid in kids:
                visit(kid)
            reqs, shortfalls, parts, groups = [], [], [], []
            for r in node.requirements:
                ok, ids, short = _requirement(r)
                reqs.append(RequirementOut(requirement_id=r.requirement_id, satisfied=ok,
                                           evidence_item_ids=ids))  # fmt: skip
                if short is not None:
                    shortfalls.append(ShortfallOut(type=short, requirement_id=r.requirement_id))
                parts.append((r.weight, ONE if ok else ZERO))
                groups.append(ids)
            for p in node.results_periods:
                if p.evidence_item_ids:
                    groups.append(list(p.evidence_item_ids))
                else:
                    shortfalls.append(ShortfallOut(type="incomplete_results_period",
                                                   period=p.period))  # fmt: skip
            measured = [k for k in kids if value[k.code] is not None]
            parts += [(k.weight, value[k.code] or ZERO) for k in measured]
            groups += [cited[k.code] for k in measured]
            has_measure = bool(node.requirements) or bool(measured)
            # كل الأجزاء بوزن صفر: مقاس بلا استيفاء (0)، لا غير مقاس.
            value[node.code] = (weighted_mean(parts) or ZERO) if has_measure else None
            cited[node.code] = union(groups)
            complete[node.code] = (has_measure and not shortfalls
                                   and all(complete[k.code] for k in kids))  # fmt: skip
            out[node.code] = NodeOut(
                node_id=node.node_id, code=node.code, parent_code=node.parent_code,
                coverage=None if value[node.code] is None else ratio(value[node.code] or ZERO),
                complete=complete[node.code], requirements=reqs, shortfalls=shortfalls,
                evidence_item_ids=cited[node.code],
            )  # fmt: skip

        roots = children.get(None, [])
        for root in roots:
            visit(root)
        measured = [r for r in roots if value[r.code] is not None]
        total = weighted_mean((r.weight, value[r.code] or ZERO) for r in measured)
        total = (total or ZERO) if measured else None
        output = CoverageOutput(
            framework_version_id=inputs.framework_version_id,
            coverage=None if total is None else ratio(total),
            nodes=[out[c] for c in sorted(out, key=natural_key)],
            evidence_item_ids=union(cited[r.code] for r in measured),
        )
        return EngineResult(output, _rationale(output, out))


def _rationale(output: CoverageOutput, nodes: Mapping[str, NodeOut]) -> tuple[str, ...]:
    """البنود غير المستوفاة بأنواع نقصها، بترتيب الرمز: العوامل الحاكمة للرقم."""
    keys = [f"{code}:{s.type}" for code, n in sorted(nodes.items(), key=lambda i: natural_key(i[0]))
            for s in n.shortfalls]  # fmt: skip
    return tuple(dict.fromkeys(keys))
