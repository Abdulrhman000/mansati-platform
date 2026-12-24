"""الوفر الذي يحمل وكيلاً بعينه (C31 ← C24؛ T-208-cont، DS-07.R008، Q-295 البند 3، Q-337 البند 5).

الصلة ما كتبه مسجل القيد: ``agent_id`` على مساهم من مساهميه، ثم اعتمده شخص آخر. حصته من سجل توزيع
القيد نفسه (``attribution.shapley``) بقيم موثقة بأدلتها. ولا يُنسب وفر إلى وكيل لأنه بُني على إجرائه:
وفر لا يسميه مساهماً لا يحمله.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.advisor.api import agent_history
from app.engines.api import EngineHub
from app.evidence.api import counted_items
from app.measurement import record, view
from app.measurement.base import READ, RoiConflict, RoiInvalid, require_units, uuid_field
from app.measurement.record import RoiEntry
from app.measurement.sources import DIRECT, HOUR_COST
from app.policy.api import PermissionDenied, Subject
from app.shared.tenancy import Connection
from app.studio.api import procedure_of


@dataclass(frozen=True)
class AgentSaving:
    entry_id: UUID
    hours: Decimal
    amount: Decimal | None
    currency: str | None


def hour_cost(conn: Connection, on: date) -> record.Reference | None:
    """تكلفة الساعة المعتمدة السارية يوم ``on`` ودليلها محتسب؛ وإلا ``None`` (T-209)."""
    found = record.effective(conn, HOUR_COST, HOUR_COST, on)
    ok = found is not None and counted_items(conn, [found.evidence_item_id])
    return found if ok else None


def agents_of(request: Mapping[str, Any]) -> dict[str, UUID]:
    """رمز المساهم ووكيله، لمن سُمي له وكيل."""
    given = [c for c in request.get("contributors") or () if c.get("agent_id") is not None]
    found = {c["key"]: uuid_field(c, "agent_id") for c in given}
    if len(set(found.values())) != len(given):
        raise RoiInvalid("agent_id", "الوكيل مساهم واحد في القيد")
    return found


def require_worked(conn: Connection, e: RoiEntry) -> None:
    """الوكيل المسمى بُني على إجراء القيد نفسه، وله تشغيل مسجل في فترته؛ وإلا فلا سجل لعمله فيه."""
    for agent_id in agents_of(e.request).values():
        if procedure_of(conn, agent_id) != e.procedure_id:
            raise RoiConflict("agent_not_on_procedure", "الوكيل لم يُبن على مسار هذا الإجراء",
                              [f"agent:{agent_id}"])  # fmt: skip
        if not agent_history(conn, agent_id, e.from_date, e.to_date)[0]:
            raise RoiConflict("agent_did_not_run", "لا تشغيل مسجلاً لهذا الوكيل في فترة القيد",
                              [f"agent:{agent_id}"])  # fmt: skip


def agent_savings(
    conn: Connection, subject: Subject, hub: EngineHub, agent_id: UUID, first: date, last: date
) -> list[AgentSaving] | None:
    """حصص الوكيل من الوفر المحتسب الآن الواقع كله في المدة، داخل ``tenant_scope``. ``None``: له قيد
    لا يقرؤه الفاعل. قيد يتجاوز حدّي المدة لا يُجزَّأ."""
    mine = [(e, key) for e in record.entries(conn)
            if e.kind == DIRECT and e.status == "approved" and first <= e.from_date
            and e.to_date <= last
            for key, agent in agents_of(e.request).items() if agent == agent_id]  # fmt: skip
    entries = [e for e, _ in mine]
    counted = counted_items(conn, {i for e in entries for i in e.evidence_item_ids})
    links = record.linked(conn, view.series_of(entries))
    system, found = Subject.for_system(subject.tenant_id, subject.license_state), []
    for e, key in mine:
        if view.lapsed(e, counted, links) or e.attribution_record_id is None:
            continue
        try:
            require_units(conn, subject, READ, e.unit_ids, e.id)
        except PermissionDenied:
            return None
        shares = hub.get(conn, system, e.attribution_record_id).output["shares"]
        share = next(s for s in shares if s["player"] == key)
        amount = None if share["amount"] is None else Decimal(share["amount"])
        found.append(AgentSaving(e.id, Decimal(share["hours"]), amount, e.currency))
    return found
