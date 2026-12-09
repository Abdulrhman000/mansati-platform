"""سجل التدقيق الإلحاقي (C10، T-005): الإلحاق والتحقق على ``audit.events``.

الاتصال المتوقع بدور التطبيق (SELECT و INSERT فقط)، داخل ``tenant_scope`` للمستأجر نفسه:
الجدول تحت RLS (migrations/0002)، فلا يُرى ولا يُكتب إلا سجل ذلك المستأجر. يُحفظ الحدث مع
معاملة المستدعي، فيُحفظ التغيير وحدث تدقيقه معاً أو يُتراجع عنهما معاً.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID, uuid4

import psycopg
from psycopg.types.json import Jsonb

from app.audit.chain import GENESIS_HASH, event_hash, format_timestamp
from app.shared.contracts import validate

ActorType = Literal["user", "system", "job", "agent"]
Outcome = Literal["success", "denied", "failure"]
Connection = psycopg.Connection[tuple[Any, ...]]

_LOCK = "SELECT pg_advisory_xact_lock(audit.chain_lock_key(%s))"
_LAST = "SELECT seq, hash FROM audit.events WHERE tenant_id = %s ORDER BY seq DESC LIMIT 1"
_INSERT = """
INSERT INTO audit.events
    (tenant_id, seq, id, occurred_at, actor, action, resource, outcome, details, prev_hash, hash)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""
_ROWS = """
SELECT seq, id, tenant_id, occurred_at, actor, action, resource, outcome, details, prev_hash, hash
  FROM audit.events
 WHERE tenant_id = %s
 ORDER BY seq
"""


@dataclass(frozen=True)
class Actor:
    """الفاعل (S9): مستخدم، أو مكوّن نظام، أو مهمة، أو وكيل بمعرّف تعريفه."""

    type: ActorType
    id: str
    ip: str | None = None
    agent_id: UUID | None = None

    def as_dict(self) -> dict[str, str]:
        result = {"type": self.type, "id": self.id}
        if self.ip is not None:
            result["ip"] = self.ip
        if self.agent_id is not None:
            result["agent_id"] = str(self.agent_id)
        return result


@dataclass(frozen=True)
class VerifyResult:
    tenant_id: UUID
    checked: int
    first_broken_seq: int | None

    @property
    def intact(self) -> bool:
        return self.first_broken_seq is None


def append(
    conn: Connection,
    *,
    tenant_id: UUID,
    actor: Actor,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    outcome: Outcome = "success",
    details: Mapping[str, object] | None = None,
    now: datetime | None = None,
) -> dict[str, object]:
    """يلحق حدثاً بسلسلة المستأجر ويعيده كما كُتب (بـ ``seq`` و ``hash``).

    يُتحقق من الحدث بعقد ``audit-event`` قبل الكتابة؛ و trigger القاعدة يعيد فحص التسلسل والتجزئة.
    """
    occurred_at = now if now is not None else datetime.now(UTC)
    with conn.transaction(), conn.cursor() as cur:
        cur.execute(_LOCK, (tenant_id,))
        cur.execute(_LAST, (tenant_id,))
        last = cur.fetchone()
        seq, prev_hash = (int(last[0]) + 1, str(last[1])) if last else (1, GENESIS_HASH)
        event: dict[str, object] = {
            "seq": seq,
            "id": str(uuid4()),
            "tenant_id": str(tenant_id),
            "occurred_at": format_timestamp(occurred_at),
            "actor": actor.as_dict(),
            "action": action,
            "resource": {"type": resource_type, "id": resource_id},
            "outcome": outcome,
            "details": dict(details or {}),
            "prev_hash": prev_hash,
        }
        event["hash"] = event_hash(event)
        validate("audit-event", event)
        cur.execute(
            _INSERT,
            (
                tenant_id,
                seq,
                event["id"],
                occurred_at,
                Jsonb(event["actor"]),
                action,
                Jsonb(event["resource"]),
                outcome,
                Jsonb(event["details"]),
                prev_hash,
                event["hash"],
            ),
        )
    return event


def _row_to_event(row: tuple[Any, ...]) -> dict[str, object]:
    seq, id_, tenant_id, occurred_at, actor, action, resource, outcome, details, prev, hash_ = row
    return {
        "seq": int(seq),
        "id": str(id_),
        "tenant_id": str(tenant_id),
        "occurred_at": format_timestamp(occurred_at),
        "actor": actor,
        "action": action,
        "resource": resource,
        "outcome": outcome,
        "details": details,
        "prev_hash": prev,
        "hash": hash_,
    }


def check_chain(conn: Connection, tenant_id: UUID) -> VerifyResult:
    """يعيد أول ``seq`` مكسور، أو ``None`` إن كانت السلسلة سليمة.

    الكسر: فجوة أو حذف، أو ``prev_hash`` لا يطابق سابقه، أو ``hash`` لا يطابق المحتوى.

    حدود معروفة: حذف آخر الأحداث (من الذيل) لا تكشفه السلسلة وحدها؛ يحتاج مرساة خارجية لآخر hash.
    """
    expected_seq, prev_hash, checked = 1, GENESIS_HASH, 0
    with conn.transaction(), conn.cursor(name="audit_verify") as cur:
        cur.execute(_ROWS, (tenant_id,))
        for row in cur:
            event = _row_to_event(row)
            seq = int(row[0])
            if seq != expected_seq:
                return VerifyResult(tenant_id, checked, expected_seq)
            if event["prev_hash"] != prev_hash or event_hash(event) != event["hash"]:
                return VerifyResult(tenant_id, checked, seq)
            prev_hash, expected_seq, checked = str(event["hash"]), seq + 1, checked + 1
    return VerifyResult(tenant_id, checked, None)


def verify(conn: Connection, tenant_id: UUID, *, actor: Actor) -> VerifyResult:
    """يتحقق من سلسلة المستأجر ويسجل حدث ``audit.verified`` بنتيجته (``failure`` إن كانت مكسورة)."""
    result = check_chain(conn, tenant_id)
    append(
        conn,
        tenant_id=tenant_id,
        actor=actor,
        action="audit.verified",
        resource_type="audit_chain",
        resource_id=str(tenant_id),
        outcome="success" if result.intact else "failure",
        details={
            "intact": result.intact,
            "checked": result.checked,
            "first_broken_seq": result.first_broken_seq,
        },
    )
    return result
