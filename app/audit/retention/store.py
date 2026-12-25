"""مدد الجهة بنسخ، والحجز القانوني (C12، T-213-cont؛ ADR-005).

المدد كبقية الإعدادات المعتمدة: مسودة، ثم اعتماد من غير محررها، والمعتمدة لا تتغير. الحجز يضعه شخص
واحد لأنه يمنع الحذف، ويرفعه غيره لأن رفعه يسمح به [افتراض].

كل ما يغيّر ما يجوز حذفه يأخذ ``lock`` الجهة، ودفعة الحذف تأخذه أيضاً: حجز رجع تأكيده لا تلحقه
دفعة بدأت قبله.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from psycopg import sql
from psycopg.types.json import Json

from app.audit.chain import canonical_json
from app.audit.log import Actor, Outcome, append
from app.audit.retention.classes import CLASSES, MAX_DAYS, MIN_DAYS
from app.shared.contracts import load_schema
from app.shared.tenancy import Connection

SAVED, APPROVED = "retention.policy_saved", "retention.policy_approved"
HELD, RELEASED = "retention.hold_placed", "retention.hold_released"
PREVIEWED, RUN_APPROVED = "retention.previewed", "retention.run_approved"
STOPPED, DELETED = "retention.stopped", "retention.deleted"
FILES_REMOVED = "retention.files_removed"
ACTIONS = (SAVED, APPROVED, HELD, RELEASED, PREVIEWED, RUN_APPROVED, STOPPED, DELETED,
           FILES_REMOVED)  # fmt: skip
POLICY, HOLD, RUN = "retention_policy", "retention_hold", "retention_run"
DECISION_LOG = "decision_log"
_LOCK = "SELECT pg_advisory_xact_lock(hashtextextended('retention:' || %s::text, 0))"
_POLICIES = ("SELECT id, version, status, periods, basis_ar, content_sha256, editors, updated_at,"
             " approved_at FROM audit.retention_policies")  # fmt: skip
_HOLDS = ("SELECT id, class, item_id, reason_ar, placed_by, placed_at, released_at"
          " FROM audit.retention_holds")  # fmt: skip


class RetentionConflict(Exception):  # noqa: N818 - حالة لا خطأ برمجة
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


class RetentionInvalid(Exception):  # noqa: N818 - رفض مدخل
    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field, self.message = field, message


@dataclass(frozen=True)
class Policy:
    id: UUID
    version: int
    status: str
    periods: dict[str, int]
    basis_ar: str
    content_sha256: str
    editors: tuple[UUID, ...]
    updated_at: datetime
    approved_at: datetime | None

    def view(self) -> dict[str, Any]:
        return {
            "version": self.version, "status": self.status, "periods": self.periods,
            "basis_ar": self.basis_ar, "content_sha256": self.content_sha256,
            "approved_at": None if self.approved_at is None else self.approved_at.isoformat(),
        }  # fmt: skip


def wired() -> bool:
    """هل يضم عقد ``audit-event`` أحداث الاحتفاظ؟ لا مدة ولا حذف قبلها."""
    return set(ACTIONS) <= set(load_schema("audit-event")["properties"]["action"]["enum"])


def require_wired() -> None:
    if not wired():
        raise RetentionConflict("contract_pending", "الاحتفاظ ينتظر ضم أحداث تدقيقه إلى العقد")


def lock(conn: Connection, tenant_id: UUID) -> None:
    conn.execute(_LOCK, (tenant_id,))


def record(conn: Connection, tenant_id: UUID, actor: Actor, action: str, kind: str, ref: object,
           now: datetime, outcome: Outcome = "success", **details: object) -> None:  # fmt: skip
    """أعداد ومعرّفات وحدها: لا عنوان ولا سبب مكتوب ولا محتوى."""
    append(conn, tenant_id=tenant_id, actor=actor, action=action, resource_type=kind,
           resource_id=str(ref), outcome=outcome, details=details, now=now)  # fmt: skip


# --- المدد ---


def policies(conn: Connection) -> list[Policy]:
    return [Policy(r[0], r[1], r[2], r[3], r[4], r[5], tuple(r[6]), r[7], r[8])
            for r in conn.execute(_POLICIES + " ORDER BY version").fetchall()]  # fmt: skip


def current(conn: Connection) -> Policy | None:
    """آخر نسخة معتمدة."""
    return next((p for p in reversed(policies(conn)) if p.status == "approved"), None)


def draft(conn: Connection) -> Policy | None:
    return next((p for p in policies(conn) if p.status == "draft"), None)


def _periods(values: Mapping[str, int]) -> dict[str, int]:
    for name, days in values.items():
        if name not in CLASSES:
            raise RetentionInvalid("periods", "فئة بيانات غير معروفة")
        if not MIN_DAYS <= days <= MAX_DAYS:
            raise RetentionInvalid("periods", f"المدة من {MIN_DAYS} إلى {MAX_DAYS} يوماً")
    return dict(sorted(values.items()))


def save(conn: Connection, tenant_id: UUID, user_id: UUID, actor: Actor, periods: Mapping[str, int],
         basis_ar: str, base_version: int | None, now: datetime) -> None:  # fmt: skip
    """يكتب المسودة كاملة. فئة لا تُذكر لا يُحذف منها شيء بعد اعتمادها."""
    require_wired()
    found = _periods(periods)
    lock(conn, tenant_id)
    known = policies(conn)
    latest = known[-1] if known else None
    if base_version != (None if latest is None else latest.version):
        raise RetentionConflict("policy_changed", "تغيّرت المدد بعد قراءتك؛ اقرأها من جديد")
    digest = hashlib.sha256(canonical_json({"periods": found, "basis_ar": basis_ar})).hexdigest()
    if latest is not None and latest.status == "draft":
        version = latest.version
        editors = list(dict.fromkeys((*latest.editors, user_id)))
        conn.execute(
            "UPDATE audit.retention_policies SET periods = %s, basis_ar = %s, content_sha256 = %s,"
            " editors = %s, updated_at = %s WHERE version = %s",
            (Json(found), basis_ar, digest, editors, now, version),
        )
    else:
        version = 1 if latest is None else latest.version + 1
        conn.execute(
            "INSERT INTO audit.retention_policies (tenant_id, id, version, periods, basis_ar,"
            " content_sha256, editors, updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
            (tenant_id, uuid4(), version, Json(found), basis_ar, digest, [user_id], now),
        )
    record(conn, tenant_id, actor, SAVED, POLICY, version, now, version=version, periods=found,
           content_sha256=digest)  # fmt: skip


def approve(conn: Connection, tenant_id: UUID, user_id: UUID, actor: Actor, version: int,
            content_sha256: str, now: datetime) -> None:  # fmt: skip
    require_wired()
    lock(conn, tenant_id)
    found = draft(conn)
    if found is None or (found.version, found.content_sha256) != (version, content_sha256):
        raise RetentionConflict("policy_changed", "هذه ليست المسودة الحالية؛ اقرأها ثم اعتمدها")
    conn.execute(
        "UPDATE audit.retention_policies SET status = 'approved', approved_by = %s,"
        " approved_at = %s WHERE version = %s",
        (user_id, now, version),
    )
    record(conn, tenant_id, actor, APPROVED, POLICY, version, now, version=version,
           periods=found.periods, content_sha256=content_sha256)  # fmt: skip


# --- الحجز ---


def holds(conn: Connection) -> list[dict[str, Any]]:
    """الحجوز القائمة، الأقدم أولاً."""
    rows = conn.execute(_HOLDS + " WHERE released_at IS NULL ORDER BY placed_at, id").fetchall()
    return [{"id": str(r[0]), "class": r[1], "item_id": None if r[2] is None else str(r[2]),
             "reason_ar": r[3], "placed_at": r[5].isoformat()} for r in rows]  # fmt: skip


def placer(conn: Connection, hold_id: UUID) -> UUID | None:
    row = conn.execute(_HOLDS + " WHERE id = %s", (hold_id,)).fetchone()
    return None if row is None else row[4]


def place_hold(conn: Connection, tenant_id: UUID, user_id: UUID, actor: Actor, name: str | None,
               item_id: UUID | None, reason_ar: str, now: datetime) -> None:  # fmt: skip
    """``name`` فارغ: كل بيانات الجهة. حجز على عنصر غير موجود يُرفض: لا يحمي شيئاً."""
    require_wired()
    if name is not None and name not in (*CLASSES, DECISION_LOG):
        raise RetentionInvalid("class", "فئة بيانات غير معروفة")
    if item_id is not None:
        if name is None or name == DECISION_LOG:
            raise RetentionInvalid("item_id", "حدد فئة العنصر")
        query = sql.SQL("SELECT 1 FROM {} WHERE id = %s").format(
            sql.Identifier(*CLASSES[name].table.split(".")))  # fmt: skip
        if conn.execute(query, (item_id,)).fetchone() is None:
            raise RetentionInvalid("item_id", "لا عنصر بهذا المعرّف في هذه الفئة")
    lock(conn, tenant_id)
    hold_id = uuid4()
    conn.execute(
        "INSERT INTO audit.retention_holds (tenant_id, id, class, item_id, reason_ar, placed_by,"
        " placed_at) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (tenant_id, hold_id, name, item_id, reason_ar, user_id, now),
    )
    record(conn, tenant_id, actor, HELD, HOLD, hold_id, now, **_scope(name, item_id))


def release_hold(conn: Connection, tenant_id: UUID, user_id: UUID, actor: Actor, hold_id: UUID,
                 reason_ar: str, now: datetime) -> None:  # fmt: skip
    require_wired()
    lock(conn, tenant_id)
    row = conn.execute(
        "UPDATE audit.retention_holds SET released_by = %s, released_at = %s,"
        " release_reason_ar = %s WHERE id = %s AND released_at IS NULL RETURNING class, item_id",
        (user_id, now, reason_ar, hold_id),
    ).fetchone()
    if row is None:
        raise RetentionConflict("no_hold", "لا حجز قائم بهذا المعرّف")
    record(conn, tenant_id, actor, RELEASED, HOLD, hold_id, now, **_scope(*row))


def _scope(name: str | None, item_id: UUID | None) -> dict[str, Any]:
    return {"class": name, "item_id": None if item_id is None else str(item_id)}


def digest(value: object) -> str:
    data = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(data).hexdigest()
