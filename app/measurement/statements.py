"""إقرار أن الإجراء لا يستعمل نموذجاً (C31، T-207-cont؛ Q-339 البند 2، DS-07.R003).

غياب الاستدعاءات المربوطة لا يعني أن الإجراء بلا نموذج، فلا يصير صافياً وحده. يسجل الإقرار من يدير
القيود (مالك المعيار أو مساهم الأدلة) بدليل معتمد، ويعتمده مراجع غير من سجله [يراجعه المالك]. ويسقط
بأول استدعاء نموذج مربوط بالإجراء: الاستدعاء وحده يسقطه، فلا حالة تُكتب ولا خطوة تُنسى. والقاعدة
تفرض ذلك كله (migrations/0064).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from typing import Any
from uuid import UUID, uuid4

from app.measurement import base, sources
from app.measurement.base import (
    APPROVE,
    LOCK,
    MANAGE,
    READ,
    REJECTIONS,
    Audited,
    RoiConflict,
    RoiNotFound,
    cited,
    require_units,
    require_wired,
)
from app.model_gateway.api import model_ran
from app.policy.api import Awaiting, Subject
from app.shared.tenancy import Connection, tenant_scope

RESOURCE = "roi_no_model_statement"
STATED = "roi.no_model_stated"
DECIDED = {"approved": "roi.no_model_approved", "rejected": "roi.no_model_rejected",
           "withdrawn": "roi.no_model_withdrawn"}  # fmt: skip
EVENTS = (STATED, *DECIDED.values())
"""مقترح ``audit-event`` 1.45.0؛ الإقرار وحده ينتظره."""
VOID_AR = "سقط الإقرار: شُغّل نموذج مربوط بهذا الإجراء"
_SELECT = (
    "SELECT id, procedure_id, evidence_item_id, status, created_by, created_at, decided_at,"
    " note_ar, withdrawn_at, withdrawn_note_ar FROM measurement.no_model_statements"
)


@dataclass(frozen=True)
class Statement:
    id: UUID
    procedure_id: UUID
    evidence_item_id: UUID
    status: str
    created_by: UUID
    created_at: datetime
    decided_at: datetime | None
    note_ar: str | None
    withdrawn_at: datetime | None
    withdrawn_note_ar: str | None

    def view(self, void: bool) -> dict[str, Any]:
        fallen = void and self.status in ("pending", "approved")
        return {
            "id": str(self.id), "procedure_id": str(self.procedure_id),
            "evidence_item_id": str(self.evidence_item_id), "status": self.status,
            "void": fallen, "void_ar": VOID_AR if fallen else None,
            "created_at": self.created_at.isoformat(), "decided_at": base.when(self.decided_at),
            "note_ar": self.note_ar, "withdrawn_at": base.when(self.withdrawn_at),
            "withdrawn_note_ar": self.withdrawn_note_ar,
        }  # fmt: skip


def _one(conn: Connection, statement_id: UUID) -> Statement | None:
    row = conn.execute(_SELECT + " WHERE id = %s", (statement_id,)).fetchone()
    return None if row is None else Statement(*row)


def approved(conn: Connection, procedure_id: UUID) -> Statement | None:
    """الإقرار المعتمد للإجراء. المستدعي يفحص سقوطه ودليله."""
    row = conn.execute(_SELECT + " WHERE procedure_id = %s AND status = 'approved'",
                       (procedure_id,)).fetchone()  # fmt: skip
    return None if row is None else Statement(*row)


def _waiting(conn: Connection, subject: Subject, s: Statement) -> dict[str, Any]:
    void = model_ran(conn, s.procedure_id)
    return {"id": str(s.id), "since": s.created_at.isoformat(),
            "title_ar": sources.procedure_title(conn, subject, s.procedure_id),
            "text_ar": f"{VOID_AR}، فلا يُعتمد" if void
            else "إقرار بأن هذا الإجراء لا يستعمل نموذج ذكاء اصطناعي",
            "evidence_item_ids": [str(s.evidence_item_id)]}  # fmt: skip


class NoModelStatements(Audited):
    def no_model(self, conn: Connection, subject: Subject, procedure_id: UUID) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            require_units(conn, subject, READ, sources.procedure_units(conn, subject, procedure_id))
            require_wired(EVENTS)
            sources.latest_baseline(conn, subject, procedure_id)
            rows = conn.execute(_SELECT + " WHERE procedure_id = %s ORDER BY created_at, id",
                                (procedure_id,)).fetchall()  # fmt: skip
            void = model_ran(conn, procedure_id)
            return {"procedure_id": str(procedure_id),
                    "items": [Statement(*r).view(void) for r in rows]}  # fmt: skip

    def state_no_model(
        self, conn: Connection, subject: Subject, procedure_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                units = sources.procedure_units(conn, subject, procedure_id)
                require_units(conn, subject, MANAGE, units)
                require_wired(EVENTS)
                sources.latest_baseline(conn, subject, procedure_id)
                base.only(body, "evidence_item_id")
                evidence = base.uuid_field(body, "evidence_item_id")
                self._stands(conn, subject, procedure_id, evidence)
                if conn.execute(
                    _SELECT + " WHERE procedure_id = %s AND status IN ('pending', 'approved')",
                    (procedure_id,),
                ).fetchone():
                    raise RoiConflict("already_stated", "للإجراء إقرار قائم؛ يُبت فيه أو يُسحب أولاً")
                made = uuid4()
                conn.execute(
                    "INSERT INTO measurement.no_model_statements (tenant_id, id, procedure_id,"
                    " evidence_item_id, created_by, created_at) VALUES (%s,%s,%s,%s,%s,%s)",
                    (subject.tenant_id, made, procedure_id, evidence, subject.user_id,
                     self._clock()),
                )  # fmt: skip
                return self._told(conn, subject, ip, STATED, made)
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, "no_model_state", RESOURCE, None, exc)
            raise

    def decide_no_model(
        self, conn: Connection, subject: Subject, statement_id: UUID, body: Mapping[str, Any],
        status: str, ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """``approved`` أو ``rejected`` للمعلق، و ``withdrawn`` للمعتمد. من سجله لا يبت فيه."""
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                found = _one(conn, statement_id)
                units = () if found is None else sources.procedure_units(
                    conn, subject, found.procedure_id)  # fmt: skip
                require_units(conn, subject, APPROVE, units, statement_id,
                              None if found is None else found.created_by)  # fmt: skip
                require_wired(EVENTS)
                if found is None:
                    raise RoiNotFound("لا إقرار بهذا المعرّف")
                if found.status != ("approved" if status == "withdrawn" else "pending"):
                    raise RoiConflict("not_decidable", "حالة الإقرار لا تسمح بهذا القرار")
                base.only(body, "note_ar")
                note = base.note_field(body, needed=status != "approved")
                if status == "approved":
                    self._stands(conn, subject, found.procedure_id, found.evidence_item_id)
                base.decide_row(conn, "no_model_statements", statement_id, status,
                                subject.user_id, self._clock(), note)  # fmt: skip
                return self._told(conn, subject, ip, DECIDED[status], statement_id)
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, f"no_model_{status}", RESOURCE, statement_id, exc)
            raise

    @staticmethod
    def statements_awaiting(conn: Connection, subject: Subject) -> Awaiting:
        """الإقرار المعلق الذي يبت فيه الفاعل. ``conn`` داخل ``tenant_scope``."""
        out = Awaiting()
        for row in conn.execute(_SELECT + " WHERE status = 'pending' ORDER BY created_at, id"):
            found = Statement(*row)
            units = sources.procedure_units(conn, subject, found.procedure_id)
            out.add(base.verdict(conn, subject, units, found.created_by, reads=False),
                    partial(_waiting, conn, subject, found))  # fmt: skip
        return out

    @staticmethod
    def _stands(conn: Connection, subject: Subject, procedure_id: UUID, evidence: UUID) -> None:
        """دليل محتسب يقرؤه الفاعل، ولا استدعاء مربوطاً بالإجراء."""
        cited(conn, subject, [evidence])
        if model_ran(conn, procedure_id):
            raise RoiConflict("model_ran", "شُغّل نموذج مربوط بهذا الإجراء، فلا يصح الإقرار")

    def _told(
        self, conn: Connection, subject: Subject, ip: str | None, event: str, statement_id: UUID
    ) -> dict[str, Any]:
        found = _one(conn, statement_id)
        assert found is not None  # noqa: S101 - كُتب تحت القفل نفسه
        self._audit(conn, subject, ip, event, RESOURCE, statement_id,
                    {"procedure_id": str(found.procedure_id),
                     "evidence_item_id": str(found.evidence_item_id)})  # fmt: skip
        return found.view(model_ran(conn, found.procedure_id))
