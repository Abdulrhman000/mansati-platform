"""طلب التصدير أو الحذف: يطلبه شخص ويعتمده غيره، وكل خطوة تُدقَّق (C12، T-213-cont).

الاعتماد هنا لا يصدّر ولا يحذف: ينفذ ``python -m app.audit.tenant_exit`` ما اعتُمد، بأمر مشغّل.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from psycopg.types.json import Json

from app.audit.log import Actor, append
from app.audit.tenant_exit import rules
from app.shared.contracts import load_schema
from app.shared.tenancy import Connection

REQUESTED, APPROVED = "tenant.exit_requested", "tenant.exit_approved"
WITHDRAWN, EXPORTED = "tenant.exit_withdrawn", "tenant.exported"
ERASED, CERTIFIED = "tenant.data_erased", "tenant.deletion_certified"
ACTIONS = (REQUESTED, APPROVED, WITHDRAWN, EXPORTED, ERASED, CERTIFIED)
EXPORT, DELETION, KIND = "export", "deletion", "tenant_exit"
OPERATOR = Actor(type="system", id="audit.tenant_exit")
_LOCK = "SELECT pg_advisory_xact_lock(hashtextextended('tenant_exit:' || %s::text, 0))"
_SELECT = ("SELECT id, kind, status, reason_ar, waiver_ar, requested_by, requested_at, approved_by,"
           " approved_at, finished_at, result, certificate FROM audit.tenant_exits"
           " WHERE tenant_id = %s")  # fmt: skip


class ExitRefused(Exception):  # noqa: N818 - حالة لا خطأ برمجة
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


@dataclass(frozen=True)
class Exit:
    id: UUID
    kind: str
    status: str
    reason_ar: str
    waiver_ar: str | None
    requested_by: UUID
    requested_at: datetime
    approved_by: UUID | None
    approved_at: datetime | None
    finished_at: datetime | None
    result: dict[str, Any] | None
    certificate: str | None

    def view(self) -> dict[str, Any]:
        found = {k: str(v) if isinstance(v, UUID) else v for k, v in vars(self).items()}
        for name in ("requested_at", "approved_at", "finished_at"):
            moment = getattr(self, name)
            found[name] = None if moment is None else moment.isoformat()
        found["result"] = {k: v for k, v in (self.result or {}).items() if k != "tables"} or None
        return found


def require_wired() -> None:
    if not set(ACTIONS) <= set(load_schema("audit-event")["properties"]["action"]["enum"]):
        raise ExitRefused("contract_pending", "خروج الجهة ينتظر ضم أحداث تدقيقه إلى العقد")


def require_decided(kind: str) -> rules.Rules:
    found = rules.current()
    blocked = found.export_blocked if kind == EXPORT else found.deletion_blocked
    if blocked is not None:
        raise ExitRefused("decision_pending", blocked)
    return found


def lock(conn: Connection, tenant_id: UUID) -> None:
    conn.execute(_LOCK, (tenant_id,))


def record(conn: Connection, tenant_id: UUID, actor: Actor, action: str, ref: UUID, now: datetime,
           **details: object) -> None:  # fmt: skip
    """أعداد وبصمات ومعرّفات وحدها: لا سبب مكتوب ولا اسم."""
    append(conn, tenant_id=tenant_id, actor=actor, action=action, resource_type=KIND,
           resource_id=str(ref), details=details, now=now)  # fmt: skip


def all_exits(conn: Connection, tenant_id: UUID) -> list[Exit]:
    """من الأقدم إلى الأحدث، بترتيب القاعدة."""
    return [Exit(*r) for r in conn.execute(_SELECT + " ORDER BY order_seq", (tenant_id,))]


def find(conn: Connection, tenant_id: UUID, exit_id: UUID) -> Exit:
    row = conn.execute(_SELECT + " AND id = %s", (tenant_id, exit_id)).fetchone()
    if row is None:
        raise ExitRefused("unknown_exit", "لا طلب بهذا المعرّف لهذه الجهة")
    return Exit(*row)


def awaiting(conn: Connection, tenant_id: UUID) -> list[Exit]:
    return [e for e in all_exits(conn, tenant_id) if e.status == "requested"]


def last_export(conn: Connection, tenant_id: UUID) -> Exit | None:
    done = [e for e in all_exits(conn, tenant_id) if e.kind == EXPORT and e.status == "done"]
    return done[-1] if done else None


def request(conn: Connection, tenant_id: UUID, user_id: UUID, actor: Actor, kind: str,
            reason_ar: str, waiver_ar: str | None, now: datetime) -> None:  # fmt: skip
    require_wired()
    require_decided(kind)
    lock(conn, tenant_id)
    if any(e.kind == kind and e.status in ("requested", "approved", "erased")
           for e in all_exits(conn, tenant_id)):  # fmt: skip
        raise ExitRefused("exit_open", "طلب من النوع نفسه لم ينته بعد")
    exit_id = uuid4()
    conn.execute(
        "INSERT INTO audit.tenant_exits (tenant_id, id, kind, status, reason_ar, waiver_ar,"
        " requested_by, requested_at) VALUES (%s, %s, %s, 'requested', %s, %s, %s, %s)",
        (tenant_id, exit_id, kind, reason_ar, waiver_ar, user_id, now),
    )
    record(conn, tenant_id, actor, REQUESTED, exit_id, now, kind=kind,
           waiver=waiver_ar is not None)  # fmt: skip


def approve(conn: Connection, tenant_id: UUID, user_id: UUID, actor: Actor, exit_id: UUID,
            now: datetime) -> None:  # fmt: skip
    require_wired()
    lock(conn, tenant_id)
    found = find(conn, tenant_id, exit_id)
    require_decided(found.kind)
    if found.status != "requested":
        raise ExitRefused("not_awaiting", "الطلب ليس في انتظار الاعتماد")
    conn.execute(
        "UPDATE audit.tenant_exits SET status = 'approved', approved_by = %s, approved_at = %s"
        " WHERE tenant_id = %s AND id = %s", (user_id, now, tenant_id, exit_id))  # fmt: skip
    record(conn, tenant_id, actor, APPROVED, exit_id, now, kind=found.kind)


def withdraw(conn: Connection, tenant_id: UUID, user_id: UUID, actor: Actor, exit_id: UUID,
             now: datetime) -> None:  # fmt: skip
    """يوقف طلباً لم يُنفذ. لا ينتظر قراراً ولا شخصاً ثانياً: الإيقاف لا يحذف شيئاً."""
    require_wired()
    lock(conn, tenant_id)
    found = find(conn, tenant_id, exit_id)
    if found.status not in ("requested", "approved"):
        raise ExitRefused("not_open", "الطلب نُفذ أو أُلغي من قبل")
    conn.execute(
        "UPDATE audit.tenant_exits SET status = 'withdrawn', withdrawn_by = %s, finished_at = %s"
        " WHERE tenant_id = %s AND id = %s", (user_id, now, tenant_id, exit_id))  # fmt: skip
    record(conn, tenant_id, actor, WITHDRAWN, exit_id, now, kind=found.kind)


def ready(conn: Connection, tenant_id: UUID, exit_id: UUID, kind: str) -> Exit:
    """الطلب المعتمد الذي سينفذه أمر المشغّل، بعد فحص العقد والقرار من جديد."""
    require_wired()
    require_decided(kind)
    lock(conn, tenant_id)
    found = find(conn, tenant_id, exit_id)
    if found.kind != kind or found.status not in ("approved", "erased"):
        raise ExitRefused("not_approved", "لا طلب معتمداً من هذا النوع بهذا المعرّف")
    return found


def finish_export(conn: Connection, tenant_id: UUID, exit_id: UUID, result: dict[str, Any],
                  now: datetime) -> None:  # fmt: skip
    conn.execute(
        "UPDATE audit.tenant_exits SET status = 'done', finished_at = %s, result = %s"
        " WHERE tenant_id = %s AND id = %s", (now, Json(result), tenant_id, exit_id))  # fmt: skip
    record(
        conn,
        tenant_id,
        OPERATOR,
        EXPORTED,
        exit_id,
        now,
        **{k: result[k] for k in ("manifest_sha256", "rows", "evidence", "bytes", "complete")},
    )


def erased(conn: Connection, tenant_id: UUID, exit_id: UUID, result: dict[str, Any],
           now: datetime) -> None:  # fmt: skip
    conn.execute(
        "UPDATE audit.tenant_exits SET status = 'erased', result = %s"
        " WHERE tenant_id = %s AND id = %s", (Json(result), tenant_id, exit_id))  # fmt: skip
    record(conn, tenant_id, OPERATOR, ERASED, exit_id, now, rows=result["rows"],
           tables=len(result["tables"]), basis=result["basis"]["kind"])  # fmt: skip


def erased_more(conn: Connection, tenant_id: UUID, found: Exit, more: dict[str, int]) -> None:
    """ما كُتب للجهة بين المرحلتين وحُذف عند الإكمال يُضاف إلى عدد ما زال."""
    assert found.result is not None  # noqa: S101 - قيد الجدول
    tables = dict(found.result["tables"])
    for name, rows in more.items():
        tables[name] = tables.get(name, 0) + rows
    result = found.result | {"tables": tables, "rows": sum(tables.values())}
    conn.execute("UPDATE audit.tenant_exits SET result = %s WHERE tenant_id = %s AND id = %s",
                 (Json(result), tenant_id, found.id))  # fmt: skip


def certified(conn: Connection, tenant_id: UUID, exit_id: UUID, token: str, digest: str,
              files: int, now: datetime) -> None:  # fmt: skip
    conn.execute(
        "UPDATE audit.tenant_exits SET status = 'done', finished_at = %s, certificate = %s"
        " WHERE tenant_id = %s AND id = %s", (now, token, tenant_id, exit_id))  # fmt: skip
    record(conn, tenant_id, OPERATOR, CERTIFIED, exit_id, now, certificate_sha256=digest,
           files=files)  # fmt: skip
