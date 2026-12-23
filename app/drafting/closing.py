"""إغلاق مسودة أو تمريرة ناقد بنتيجة فشل نهائية (C6 و C7 في C13؛ A8).

الدوال هنا قاعدة بيانات وحدها، بلا بوابة نماذج ولا خدمة: يستدعيها منفذ الصياغة، ويستدعيها الطابور في
معاملة موت المهمة (``DeadJob``) حتى حين يتعذر بناء خدمة الصياغة نفسها.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any
from uuid import UUID

from app.audit.api import Actor, DeadJob, append
from app.drafting import critique_record, record
from app.drafting.assess import TG_REFUSED, finding
from app.drafting.base import RESOURCE, audit_wired
from app.drafting.critique_record import CritiqueRow
from app.shared.tenancy import Connection

SYSTEM = Actor(type="system", id="drafting")
CRITIC, CRITIQUED = Actor(type="system", id="arabic_critic"), "draft.critiqued"
JOB_FAILED = "job_failed"
JOB_FAILED_AR = (
    "تعذرت صياغة هذه المسودة وتوقفت مهمتها. اطلب مسودة جديدة، وإن تكرر ذلك فأبلغ مدير النظام."
)


def _audit(
    conn: Connection, tenant: UUID, actor: Actor, action: str, draft_id: UUID,
    details: Mapping[str, object], now: datetime,
) -> None:  # fmt: skip
    if audit_wired(action):
        append(conn, tenant_id=tenant, actor=actor, action=action, resource_type=RESOURCE,
               resource_id=str(draft_id), outcome="failure", details=details, now=now)  # fmt: skip


def stop_draft(
    conn: Connection, tenant: UUID, draft_id: UUID, now: datetime, rule: str, code: str,
    message: str,
) -> None:  # fmt: skip
    record.update(conn, tenant, draft_id, now, {"status": "gate_failed", "pending_until": None},
                  {"gate_findings": [finding(rule, message)]})  # fmt: skip
    _audit(conn, tenant, SYSTEM, "draft.gate_failed", draft_id, {"code": code}, now)


def stop_critique(
    conn: Connection, tenant: UUID, row: CritiqueRow, now: datetime, code: str,
    invocation: UUID | None = None,
) -> None:  # fmt: skip
    critique_record.update(
        conn, tenant, row.id,
        {"status": "failed", "code": code, "model_invocation_id": invocation,
         "pending_until": None, "finished_at": now},
    )  # fmt: skip
    _audit(conn, tenant, CRITIC, CRITIQUED, row.draft_id,
           {"critique_id": str(row.id), "revision": row.revision, "status": "failed",
            "code": code}, now)  # fmt: skip


def dead_draft(dead: DeadJob) -> None:
    """ماتت مهمة الصياغة لأي سبب: لا تبقى مسودتها «جارية» بلا مهمة."""
    draft_id = UUID(dead.payload["draft_id"])
    if record.get(dead.conn, draft_id, lock=True).status in ("requested", "generating"):
        stop_draft(dead.conn, dead.tenant_id, draft_id, dead.now, TG_REFUSED, JOB_FAILED,
                   JOB_FAILED_AR)  # fmt: skip


def dead_critique(dead: DeadJob) -> None:
    row: Any = critique_record.get(dead.conn, UUID(dead.payload["critique_id"]), lock=True)
    if row is not None and row.status == "requested":
        stop_critique(dead.conn, dead.tenant_id, row, dead.now, JOB_FAILED)
