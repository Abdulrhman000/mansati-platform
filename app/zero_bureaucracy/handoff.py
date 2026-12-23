"""منفذ T-204: المسار المعتمد ``agentic_handoff`` كما سُجل، لمواصفة وكيل في المصنع
(C25 الخطوة 4، C22؛ DS-04.R003، DS-04.R006، Q-330).

يُقرأ المسار من ``effective_paths`` وحده، ويُقارن خط أساسه بآخر خط أساس مجمّد. لا يُكتب هنا شيء.
كل الدوال داخل ``tenant_scope`` للمستدعي، والسياق المستدعي يصرّح للمستخدم."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.engines.api import EngineHub
from app.organization.api import step_accountable
from app.policy.api import Subject, require
from app.shared.tenancy import Connection
from app.zero_bureaucracy import triage_record as store
from app.zero_bureaucracy.base import READ, ProcedureNotFound, ZbConflict, find, resource_of
from app.zero_bureaucracy.triage import effective_paths
from app.zero_bureaucracy.view import frozen_baseline

PATH = "agentic_handoff"
SUPERSEDED = "أُعيد فرز الإجراء بعد هذا القرار، فلم يعد مساره سارياً؛ احكم على الفرز الأحدث أولاً"
REFUSALS = {
    "not_a_handoff": "مسار هذه الخطوة ليس التحويل لوكيل، فلا مواصفة وكيل منه",
    "path_replaced": SUPERSEDED,
    "path_not_approved": "مسار التحويل لوكيل لم يعتمده إنسان بعد، أو رُفض",
    "baseline_superseded": "بُني هذا المسار على خط أساس أقدم من آخر خط أساس مجمّد للإجراء؛ أعد الفرز "
                           "على خط الأساس الأحدث ثم اعتمد مساره",
}  # fmt: skip


@dataclass(frozen=True)
class Handoff:
    """مسار سارٍ وخطوته المجمّدة، ووظيفة A لخطوة الدليل الآن (``None`` إن لم تُسجل)."""

    decision_id: UUID
    decision_record_id: UUID
    procedure_id: UUID
    sop_id: UUID | None
    procedure: Mapping[str, Any]
    step: Mapping[str, Any]
    accountable: UUID | None


def handoff(conn: Connection, tenant_id: UUID, decision_id: UUID) -> Handoff:
    """``ProcedureNotFound`` لقرار ليس في المستأجر، و ``ZbConflict`` برمز من ``REFUSALS`` لمسار لا
    يسري الآن."""
    found = store.decision(conn, decision_id)
    if found is None:
        raise ProcedureNotFound("لا قرار فرز بهذا المعرّف")
    decision, run = found
    paths = effective_paths(conn, run.procedure_id)
    path = next((p for p in paths if p["decision_id"] == str(decision_id)), None)
    if decision.path != PATH:
        raise _refused("not_a_handoff")
    if path is None:
        newest = store.latest_runs(conn, run.procedure_id)[run.procedure_id]
        raise _refused("path_not_approved" if newest.id == run.id else "path_replaced")
    baseline = frozen_baseline(conn, tenant_id, run.procedure_id)
    if baseline is None or baseline["version"] != path["baseline_version"]:
        raise _refused("baseline_superseded")
    step = next(s for s in baseline["steps"] if s["step_no"] == path["step_no"])
    _, sop = find(conn, run.procedure_id)
    held = None if sop is None else step_accountable(conn, sop.id, step["step_no"],
                                                     step["title_ar"])  # fmt: skip
    return Handoff(decision_id, UUID(path["decision_record_id"]), run.procedure_id,
                   None if sop is None else sop.id, baseline, step, held)  # fmt: skip


def read_handoff(
    conn: Connection, subject: Subject, decision_id: UUID, hub: EngineHub
) -> tuple[Handoff, Mapping[str, Any]]:
    """المسار لمستخدم يقرأ إجراءه (``zb.procedure.read`` بوحدته)، ومعه ما سجله المحلل عن الخطوة كما
    دخل المحرك."""
    found = store.decision(conn, decision_id)
    row, sop = (None, None) if found is None else find(conn, found[1].procedure_id)
    require(subject, READ, resource_of(conn, subject, row, sop))
    place = handoff(conn, subject.tenant_id, decision_id)
    system = Subject.for_system(subject.tenant_id, subject.license_state)
    inputs = hub.get(conn, system, place.decision_record_id).inputs
    number = place.step["step_no"]
    return place, next(s["facts"] for s in inputs["steps"] if s["step_no"] == number)


def _refused(code: str) -> ZbConflict:
    return ZbConflict(code, REFUSALS[code])
