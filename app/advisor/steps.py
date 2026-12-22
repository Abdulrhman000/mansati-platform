"""تشغيل مهارة استشارية خطوة خطوة (C23، T-115؛ DS-03.R014، DS-03.R017).

الخوارزمية أولاً: كل خطوة محرك من المركز بسجل قراره، على جداول العدسة وحدها. خطوة محركها أو مصدرها
غير مبني تُعلن ``unavailable`` بسببها: لا بديل ولا تقدير. لا خطوة هنا تستدعي نموذجاً لغوياً.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import asdict, dataclass, field
from typing import Any, Literal
from uuid import UUID

from app.advisor.base import AdvisorSettings
from app.advisor.lens import LensView
from app.engines.api import DecisionRecord, EngineBudgetExceeded, InvalidEngineInput
from app.framework.api import ReferenceRefused

StepStatus = Literal["done", "no_data", "not_permitted", "invalid_data", "too_large", "unavailable"]
Compute = Callable[[str, Mapping[str, Any]], DecisionRecord]
NOT_PERMITTED = "صلاحيتك لا تشمل بيانات هذه الخطوة في هذه العدسة"
NO_DATA = "لا بيانات معتمدة لهذه الخطوة في هذه العدسة"


@dataclass(frozen=True)
class Step:
    id: str
    name_ar: str
    engine_id: str | None
    status: StepStatus
    reason_ar: str | None = None
    decision_record_ids: tuple[UUID, ...] = ()

    def document(self) -> dict[str, Any]:
        return {**asdict(self), "decision_record_ids": [str(i) for i in self.decision_record_ids]}


@dataclass(frozen=True)
class Finding:
    """نتيجة تستحق نظر إنسان. ``key`` ما يميز موضوعها داخل المهارة والعدسة."""

    code: str
    key: str
    record: DecisionRecord
    sources: Sequence[Mapping[str, str]]
    evidence_item_ids: Sequence[str] = ()
    facts: Sequence[Mapping[str, Any]] = ()
    criterion_key: str | None = None
    node_code: str | None = None
    unit_id: str | None = None


@dataclass(frozen=True)
class Reference:
    """مقارنة خارجية يملكها العميل: سلسلة مؤشر معتمدة في سجل أدلته، لا رقم يكتبه الطالب."""

    series_id: str
    kind: Literal["competitive", "leading"]
    document: Mapping[str, Any]
    evidence_id: str


@dataclass
class SkillRun:
    view: LensView
    settings: AdvisorSettings
    compute: Compute
    load: Callable[[UUID], DecisionRecord]
    """سجل قرار قائم جاءت منه صفوف العدسة."""
    references: Mapping[str, Sequence[Reference]] = field(default_factory=dict)
    """معرّف سلسلة المؤشر ← مقارناتها الخارجية المعتمدة."""
    guide: Callable[[str, str, int], Mapping[str, Any]] | None = None
    """مرجع من سجل المراجع ضمن قائمة المهارة والوكيل، أو ``ReferenceRefused``."""
    citations: list[dict[str, Any]] = field(default_factory=list)
    steps: list[Step] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)

    def rows(self, step: str, name_ar: str, engine: str | None,
             *tables: str) -> list[tuple[dict[str, Any], ...]] | None:  # fmt: skip
        """صفوف الجداول المطلوبة، أو ``None`` بعد تسجيل سبب توقف الخطوة. الأول يلزمه صف."""
        found = [self.view.table(t) for t in tables]
        if any(t.status == "not_permitted" for t in found):
            self.stop(step, name_ar, engine, "not_permitted", NOT_PERMITTED)
            return None
        if found[0].status == "no_data":
            self.stop(step, name_ar, engine, "no_data", NO_DATA)
            return None
        return [t.rows for t in found]

    def cite(self, reference_id: str, purpose: str, page: int) -> None:
        """يذكر المرجع الذي تتبعه الخطوة. المرفوض يُذكر بسببه، ولا يُستبدل بمرجع آخر."""
        try:
            if self.guide is None:
                raise ReferenceRefused("reference_not_allowed", "لا قائمة مراجع لهذا التشغيل")
            found = {**self.guide(reference_id, purpose, page), "status": "cited"}
        except ReferenceRefused as exc:
            found = {"reference_id": reference_id, "purpose": purpose, "status": "refused",
                     "code": exc.code, "reason_ar": exc.message}  # fmt: skip
        self.citations.append(found)

    def stop(self, step: str, name_ar: str, engine: str | None, status: StepStatus,
             reason_ar: str) -> None:  # fmt: skip
        self.steps.append(Step(step, name_ar, engine, status, reason_ar))

    def engine(self, step: str, name_ar: str, engine: str,
               batch: Sequence[Mapping[str, Any]]) -> list[DecisionRecord]:  # fmt: skip
        """يشغّل المحرك على كل مدخل في ``batch``؛ مدخل يرفضه المحرك يوقف الخطوة بسببها."""
        records: list[DecisionRecord] = []
        try:
            for inputs in batch:
                records.append(self.compute(engine, inputs))
        except InvalidEngineInput:
            status, reason = "invalid_data", "البيانات الحالية لا يقبلها المحرك (حلقة أو نقص)"
        except EngineBudgetExceeded:
            status, reason = "too_large", "البيانات أكبر من حد المحرك؛ ضيّق العدسة"
        else:
            done = tuple(r.id for r in records)
            self.steps.append(Step(step, name_ar, engine, "done", None, done))
            return records
        self.steps.append(Step(step, name_ar, engine, status, reason,  # type: ignore[arg-type]
                               tuple(r.id for r in records)))  # fmt: skip
        return []


Runner = Callable[[SkillRun], None]


def supply_graph(
    units: Sequence[Mapping[str, Any]], links: Sequence[Mapping[str, Any]]
) -> dict[str, Any]:
    """رسم التوريد بين الوحدات: ``provides_to`` كما هي، و ``depends_on`` معكوسة (المعتمَد عليه يورّد).

    عقده الوحدات المترابطة، والوحدات المنعزلة: لا علاقة لها ولا لأصل لها ولا لفرع. قطاع تترابط
    إداراته، أو قسم ترتبط إدارته، ليس منعزلاً."""
    code = {u["unit_id"]: u["code"] for u in units}
    parent = {u["unit_id"]: u["parent_id"] for u in units}
    edges = set()
    for k in links:
        a, b = k["from_unit_id"], k["to_unit_id"]
        edges.add((a, b) if k["kind"] == "provides_to" else (b, a))
    linked = {u for e in edges for u in e}

    def line(unit: str | None) -> set[str]:
        found: set[str] = set()
        while unit in parent and unit not in found and unit is not None:
            found.add(unit)
            unit = parent[unit]
        return found

    above = set().union(*(line(u) for u in linked)) if linked else set()
    alone = {u for u in parent if u not in above and not line(u) & linked}
    top = {u for u in alone if parent[u] not in alone}
    names = sorted(code[u] for u in linked | top)
    return {
        "nodes": [{"id": f"unit:{c}", "kind": "unit"} for c in names],
        "edges": [{"source": f"unit:{a}", "target": f"unit:{b}", "kind": "supplies"}
                  for a, b in sorted((code[a], code[b]) for a, b in edges)],
    }  # fmt: skip


def unit_sources(units: Sequence[Mapping[str, Any]], names: Sequence[str]) -> list[dict[str, str]]:
    ids = {f"unit:{u['code']}": u["unit_id"] for u in units}
    return [{"kind": "organization_unit", "ref": ids[n]} for n in names]
