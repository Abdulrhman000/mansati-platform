"""منفذ بطاقة التبرير (C26، T-206؛ DS-05.R004): اقتراح خطوة كما سُجل، لمن يقرأ إجراءها. لا يُكتب هنا
شيء، ولا يُصاغ نص."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.engines.api import EngineHub
from app.policy.api import Subject, require
from app.shared.tenancy import Connection
from app.zero_bureaucracy import triage_record as store
from app.zero_bureaucracy.base import READ, ProcedureNotFound, find, resource_of
from app.zero_bureaucracy.content import VOLUME
from app.zero_bureaucracy.view import frozen_baseline

FIGURES = ("processing_minutes", "waiting_minutes", "repetitions")


@dataclass(frozen=True)
class StepProposal:
    procedure_id: UUID
    baseline_version: int
    step_no: int
    path: str
    status: str
    decision_record_id: UUID
    because: tuple[str, ...]
    """رموز أسباب المسار كما سجلها المحرك."""
    figures: Mapping[str, Mapping[str, Any]]
    """أرقام الخطوة في خط أساس الفرز، موسومة: ``measured`` أو ``estimated`` أو ``missing``."""
    current: bool
    """من آخر فرز وعلى آخر خط أساس مجمّد."""


def read_step_proposal(
    conn: Connection, subject: Subject, decision_id: UUID, hub: EngineHub
) -> StepProposal:
    """بـ ``zb.procedure.read`` على وحدة الإجراء. ``conn`` داخل ``tenant_scope``."""
    found = store.decision(conn, decision_id)
    row, sop = (None, None) if found is None else find(conn, found[1].procedure_id)
    require(subject, READ, resource_of(conn, subject, row, sop))
    if found is None:
        raise ProcedureNotFound("لا قرار فرز بهذا المعرّف")
    decision, run = found
    system = Subject.for_system(subject.tenant_id, subject.license_state)
    output = hub.get(conn, system, run.decision_record_id).output
    judged = next(s for s in output["steps"] if s["step_no"] == decision.step_no)
    rung = next(r for r in judged["ladder"] if r["path"] == decision.path)
    baseline = frozen_baseline(conn, subject.tenant_id, run.procedure_id, run.version)
    newest = frozen_baseline(conn, subject.tenant_id, run.procedure_id)
    if baseline is None or newest is None:  # pragma: no cover - الفرز على خط مجمّد لا يُحذف
        raise ProcedureNotFound("لا خط أساس لهذا الفرز")
    step = next(s for s in baseline["steps"] if s["step_no"] == decision.step_no)
    figures = {name: step[name] for name in FIGURES}
    if VOLUME in rung["because"]:
        figures[VOLUME] = baseline[VOLUME]
    latest = store.latest_runs(conn, run.procedure_id)[run.procedure_id]
    return StepProposal(
        run.procedure_id, run.version, decision.step_no, decision.path, decision.status,
        run.decision_record_id, tuple(rung["because"]), figures,
        latest.id == run.id and newest["version"] == run.version,
    )  # fmt: skip
