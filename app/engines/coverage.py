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

**بلا أوزان منشورة** (T-105-cont2، منذ 1.2.0): وزن غائب لا يُعامل صفراً ولا وزناً متساوياً، والإخوة
كلهم بأوزان أو كلهم بلا أوزان. بند متطلباته بلا أوزان تغطيته حصة المستوفى من عددها
(``basis = "count"``). وبند له أكثر من جزء بلا وزن لا رقم له: ``coverage = null`` مع
``basis = "unweighted"``، وهو **مقاس**، ونقصه في بنوده. البند غير المقاس ``basis = null``.
و ``covered_criteria`` من ``measured_criteria`` عدد البنود المستوفاة كل متطلباتها من البنود التي لها
متطلبات: عدد لا درجة ولا توقع نتيجة جائزة.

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

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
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
from app.engines.port import Engine, EngineResult, StatedRefusal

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


Basis = Literal["weighted", "count", "unweighted"]
"""أساس الرقم: أوزان منشورة، أو حصة عدد المستوفى، أو لا رقم لأن أجزاء البند بلا أوزان."""


def _uniform(weights: Sequence[Decimal | None], where: str) -> None:
    if any(w is None for w in weights) and any(w is not None for w in weights):
        raise StatedRefusal(f"{where}: بعضها بوزن وبعضها بلا وزن، فلا تُحسب معاً")


class RequirementFacts(Frozen):
    requirement_id: UUID
    weight: Weight | None = None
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
    weight: Weight | None = None
    requirements: Annotated[list[RequirementFacts], sorted_by("requirement_id")] = Field(
        default_factory=list
    )
    results_periods: Annotated[list[PeriodFacts], sorted_by("period")] = Field(default_factory=list)

    @field_validator("requirements")
    @classmethod
    def _weighted(cls, items: list[RequirementFacts]) -> list[RequirementFacts]:
        _uniform([r.weight for r in items], "متطلبات أدلة البند")
        weights = [r.weight for r in items if r.weight is not None]
        if weights and sum(weights, ZERO) == ZERO:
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
        for parent in {n.parent_code for n in self.nodes}:
            level = "المستوى الأعلى" if parent is None else f"أبناء البند {parent}"
            _uniform([n.weight for n in self.nodes if n.parent_code == parent], level)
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
    basis: Basis | None = None
    complete: bool
    requirements: list[RequirementOut]
    shortfalls: list[ShortfallOut]
    evidence_item_ids: EvidenceIds


class CoverageOutput(Frozen):
    framework_version_id: UUID
    coverage: Ratio | None
    basis: Basis | None = None
    covered_criteria: Annotated[int, Field(ge=0)] = 0
    measured_criteria: Annotated[int, Field(ge=0)] = 0
    nodes: list[NodeOut]
    evidence_item_ids: EvidenceIds


def _requirement(r: RequirementFacts) -> tuple[bool, list[UUID], Produced | None]:
    if not r.approved_evidence_ids:
        return False, [], "unapproved_evidence" if r.pending else "missing_evidence"
    if r.requires_baseline and not r.baseline_evidence_ids:
        return False, list(r.approved_evidence_ids), "kpi_without_baseline"
    return True, list(r.approved_evidence_ids), None


@dataclass(frozen=True)
class _Part:
    """جزء من بند: متطلب أو ابن مقاس. ``value = None``: ابن مقاس بلا رقم."""

    weight: Decimal | None
    value: Decimal | None
    basis: Basis | None = None


def _combine(requirements: Sequence[_Part], kids: Sequence[_Part], siblings: int) -> _Part:
    """رقم البند وأساسه من أجزائه؛ ``basis = None`` حين لا جزء مقاساً. ``kids`` المقاسون من
    ``siblings``: بند واحد مقاس بين إخوة بلا أوزان لا يصير رقم أصله، ومن لا أخ له لا يحتاج وزناً."""
    parts = [*requirements, *kids]
    if not parts:
        return _Part(None, None)
    values = [p.value for p in parts if p.value is not None]
    counted: Basis = "count" if any(p.basis == "count" for p in parts) else "weighted"
    if len(values) < len(parts):
        return _Part(None, None, "unweighted")
    weights = [p.weight for p in parts if p.weight is not None]
    if len(weights) == len(parts):  # كل الأوزان صفر: مقاس بلا استيفاء (0)، لا غير مقاس
        return _Part(None, weighted_mean(zip(weights, values, strict=True)) or ZERO, counted)
    if not kids:  # متطلبات بلا أوزان: حصة المستوفى من عددها
        return _Part(None, weighted_mean((ONE, v) for v in values) or ZERO, "count")
    if len(parts) == siblings == 1:
        return _Part(None, values[0], counted)
    return _Part(None, None, "unweighted")


class CoverageWeighted(Engine[CoverageInputs, CoverageOutput]):
    engine_id = "coverage.weighted"
    version = "1.2.0"  # 1.1.0: ترتيب طبيعي (Q-284 البند 10)؛ 1.2.0: بنود بلا أوزان منشورة
    determinism = "exact"
    inputs_model = CoverageInputs
    outputs_model = CoverageOutput

    def compute(self, inputs: CoverageInputs, seed: int | None) -> EngineResult[CoverageOutput]:
        children: dict[str | None, list[NodeFacts]] = {}
        for node in inputs.nodes:
            children.setdefault(node.parent_code, []).append(node)
        value: dict[str, _Part] = {}
        cited: dict[str, list[UUID]] = {}
        complete: dict[str, bool] = {}
        out: dict[str, NodeOut] = {}

        def visit(node: NodeFacts) -> None:
            kids = children.get(node.code, [])
            for kid in kids:
                visit(kid)
            reqs, shortfalls, groups = [], [], []
            parts: list[_Part] = []
            for r in node.requirements:
                ok, ids, short = _requirement(r)
                reqs.append(RequirementOut(requirement_id=r.requirement_id, satisfied=ok,
                                           evidence_item_ids=ids))  # fmt: skip
                if short is not None:
                    shortfalls.append(ShortfallOut(type=short, requirement_id=r.requirement_id))
                parts.append(_Part(r.weight, ONE if ok else ZERO))
                groups.append(ids)
            for p in node.results_periods:
                if p.evidence_item_ids:
                    groups.append(list(p.evidence_item_ids))
                else:
                    shortfalls.append(ShortfallOut(type="incomplete_results_period",
                                                   period=p.period))  # fmt: skip
            measured = [k for k in kids if value[k.code].basis is not None]
            groups += [cited[k.code] for k in measured]
            mine = value[node.code] = _combine(parts, [
                replace(value[k.code], weight=k.weight) for k in measured], len(kids))  # fmt: skip
            cited[node.code] = union(groups)
            complete[node.code] = (mine.basis is not None and not shortfalls
                                   and all(complete[k.code] for k in kids))  # fmt: skip
            out[node.code] = NodeOut(
                node_id=node.node_id, code=node.code, parent_code=node.parent_code,
                coverage=None if mine.value is None else ratio(mine.value), basis=mine.basis,
                complete=complete[node.code], requirements=reqs, shortfalls=shortfalls,
                evidence_item_ids=cited[node.code],
            )  # fmt: skip

        roots = children.get(None, [])
        for root in roots:
            visit(root)
        measured = [r for r in roots if value[r.code].basis is not None]
        total = _combine((), [replace(value[r.code], weight=r.weight) for r in measured],
                         len(roots))  # fmt: skip
        own = [n for n in out.values() if n.requirements]
        output = CoverageOutput(
            framework_version_id=inputs.framework_version_id,
            coverage=None if total.value is None else ratio(total.value),
            basis=total.basis,
            covered_criteria=sum(all(r.satisfied for r in n.requirements) for n in own),
            measured_criteria=len(own),
            nodes=[out[c] for c in sorted(out, key=natural_key)],
            evidence_item_ids=union(cited[r.code] for r in measured),
        )
        return EngineResult(output, _rationale(output, out))


def _rationale(output: CoverageOutput, nodes: Mapping[str, NodeOut]) -> tuple[str, ...]:
    """البنود غير المستوفاة بأنواع نقصها، بترتيب الرمز: العوامل الحاكمة للرقم."""
    keys = [f"{code}:{s.type}" for code, n in sorted(nodes.items(), key=lambda i: natural_key(i[0]))
            for s in n.shortfalls]  # fmt: skip
    return tuple(dict.fromkeys(keys))
