"""عمليات المشغّل على تيارات الأحداث (C18، Q-120، Q-122، DS-10.R003، DS-10.R010؛ T-027c).

الواجهة ``python -m app.audit.events`` (``__main__.py``). لكل عملية مستأجر صريح وفاعل بشري يُبنى
``Subject`` له من القاعدة (منحه الحالية، والمستخدم ``active``) مع حالة رخصة المستأجر، ثم
``authorize()``: ``event.stream.read`` للعرض و ``event.stream.manage`` للتغيير (``system_admin``؛
الإدارة WRITE فتُحجب في ``expired`` و ``clock_rollback`` و ``invalid``).

- ``blocked``: التيارات المتوقفة للمستأجر (``retry.inspect``).
- ``head``: رأس تيار مشترك: الغلاف وحده (معرّفات ونوع ووقت)، **لا الحمولة المشفرة أبداً**.
- ``skip``: يتخطى الرأس، ويشترط ``seq`` الرأس الحالي (فلا يُتخطى حدث وصل بعد العرض): المؤشر إلى
  الرأس، و ``event.delivery_dead_lettered`` بالسبب ``operator_skip``.
- ``reset``: المؤشر إلى ``seq`` موجود للمستأجر (أو 0 أول التيار)، والرجوع يشترط ``allow_replay``؛
  و ``event.cursor_reset``. الإعادة idempotent بصندوق الوارد: لا يُسلَّم ثانيةً ما عولج؛ يُسلَّم ما
  لم يُعالج قط (ما تخطاه المشغّل أو تقدُّم المؤشر).

**التغيير تجربة افتراضاً:** يُنفذ كاملاً في معاملة واحدة (قفل المؤشر ``FOR UPDATE`` كالتوصيل، ثم
التحديث، ثم حدث التدقيق) ويتراجع إلا مع ``apply``؛ فحدث التدقيق يُثبَّت مع التغيير مرة واحدة أو لا
يُثبَّت.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

import psycopg

from app.audit.api import Actor, append
from app.audit.events.dispatch import ADVANCE_CURSOR, STREAM_RESOURCE, EventBus, dead_lettered
from app.audit.events.envelope import EventError, Subscriber
from app.audit.events.retry import BlockedStream, inspect
from app.audit.jobs import LicenseStates
from app.identity.users import load_grants
from app.policy.api import Resource, Subject, require
from app.shared.tenancy import Connection, tenant_scope

READ_ACTION = "event.stream.read"
MANAGE_ACTION = "event.stream.manage"
CURSOR_RESET = "event.cursor_reset"
_POSITION = "SELECT position FROM audit.event_cursors WHERE tenant_id = %s AND subscriber = %s"
_CURSOR = (
    "INSERT INTO audit.event_cursors (tenant_id, subscriber, position, updated_at)"
    " VALUES (%s, %s, 0, %s) ON CONFLICT (tenant_id, subscriber) DO NOTHING"
)
_HEAD = (
    "SELECT seq, id, event_type, schema_version, aggregate_type, aggregate_id, actor_type,"
    " actor_id, causation_id, occurred_at FROM audit.domain_events"
    " WHERE tenant_id = %s AND seq > %s AND event_type = ANY (%s) ORDER BY seq LIMIT 1"
)
_PENDING = (
    "SELECT count(*), max(seq) FROM audit.domain_events"
    " WHERE tenant_id = %s AND seq > %s AND event_type = ANY (%s)"
)
_EXISTS = "SELECT 1 FROM audit.domain_events WHERE tenant_id = %s AND seq = %s"


class OperatorRefused(EventError):
    """عملية لا تُنفذ (مستخدم غير صالح، أو حدود المؤشر، أو رأس تغيّر). الرسالة للمشغّل."""


def operator_subject(
    conn: Connection, tenant_id: UUID, user_id: UUID, licensing: LicenseStates
) -> Subject:
    """فاعل المشغّل من القاعدة: مستخدم ``active`` في المستأجر بمنحه الحالية وحالة الرخصة."""
    with tenant_scope(conn, tenant_id):
        row = conn.execute("SELECT status FROM identity.users WHERE id = %s", (user_id,)).fetchone()
        if row is None or row[0] != "active":
            raise OperatorRefused("المستخدم غير موجود في هذا المستأجر أو غير مفعّل")
        grants = load_grants(conn, user_id)
    return Subject(user_id, tenant_id, grants, licensing.state_for(tenant_id))


@dataclass(frozen=True)
class HeadEvent:
    """غلاف رأس التيار بلا حمولة."""

    seq: int
    id: UUID
    type: str
    schema_version: int
    aggregate: tuple[str, str]
    actor: tuple[str, str]
    causation_id: UUID | None
    occurred_at: datetime


@dataclass(frozen=True)
class StreamHead:
    subscriber: str
    position: int
    pending: int
    head: HeadEvent | None
    blocked: BlockedStream | None


@dataclass(frozen=True)
class Change:
    subscriber: str
    from_position: int
    to_position: int
    applied: bool


def _subscriber(bus: EventBus, name: str) -> Subscriber:
    try:
        return bus.registry.subscriber(name)
    except EventError as exc:
        raise OperatorRefused(str(exc)) from exc


def _resource(subject: Subject, subscriber: str | None = None) -> Resource:
    return Resource(STREAM_RESOURCE, subject.tenant_id, subscriber)


def _position(conn: Connection, tenant_id: UUID, name: str) -> int:
    row = conn.execute(_POSITION, (tenant_id, name)).fetchone()
    return 0 if row is None else int(row[0])


def _head(conn: Connection, tenant_id: UUID, sub: Subscriber, position: int) -> tuple[Any, ...]:
    row = conn.execute(_HEAD, (tenant_id, position, list(sub.event_types))).fetchone()
    return () if row is None else tuple(row)


def list_blocked(conn: Connection, bus: EventBus, subject: Subject) -> list[BlockedStream]:
    require(subject, READ_ACTION, _resource(subject))
    blocked: list[BlockedStream] = []
    with tenant_scope(conn, subject.tenant_id):
        for sub in bus.registry.subscribers():
            position = _position(conn, subject.tenant_id, sub.name)
            count, head = conn.execute(
                _PENDING, (subject.tenant_id, position, list(sub.event_types))
            ).fetchone() or (0, None)
            if count:
                found = inspect(conn, subject.tenant_id, sub.name, position, int(head))
                blocked += [found] if found is not None else []
    return blocked


def show_head(conn: Connection, bus: EventBus, subject: Subject, name: str) -> StreamHead:
    sub = _subscriber(bus, name)
    require(subject, READ_ACTION, _resource(subject, name))
    with tenant_scope(conn, subject.tenant_id):
        position = _position(conn, subject.tenant_id, name)
        count, last = conn.execute(
            _PENDING, (subject.tenant_id, position, list(sub.event_types))
        ).fetchone() or (0, None)
        row = _head(conn, subject.tenant_id, sub, position)
        blocked = inspect(conn, subject.tenant_id, name, position, int(last)) if count else None
    head = None
    if row:
        head = HeadEvent(int(row[0]), row[1], row[2], int(row[3]), (row[4], row[5]),
                         (row[6], row[7]), row[8], row[9])  # fmt: skip
    return StreamHead(name, position, int(count), head, blocked)


def _change(
    conn: Connection,
    subject: Subject,
    name: str,
    apply: bool,
    now: datetime,
    move: Any,
) -> Change:
    """قفل المؤشر ثم ``move(موضع) -> الموضع الجديد`` (يحدّث ويُدقّق)؛ تراجع إلا مع ``apply``."""
    with conn.transaction() as tx, tenant_scope(conn, subject.tenant_id):
        conn.execute(_CURSOR, (subject.tenant_id, name, now))
        locked = conn.execute(_POSITION + " FOR UPDATE", (subject.tenant_id, name)).fetchone()
        assert locked is not None  # noqa: S101 - أُدرج للتو أو كان قائماً
        position = int(locked[0])
        target = int(move(position))
        conn.execute(ADVANCE_CURSOR, (target, now, subject.tenant_id, name))
        if not apply:
            raise psycopg.Rollback(tx)
    return Change(name, position, target, apply)


def skip_head(
    conn: Connection,
    bus: EventBus,
    subject: Subject,
    name: str,
    *,
    seq: int,
    apply: bool,
    now: datetime,
) -> Change:
    """يتخطى رأس التيار إن كان ``seq``؛ ``event.delivery_dead_lettered`` (``operator_skip``)."""
    sub = _subscriber(bus, name)
    require(subject, MANAGE_ACTION, _resource(subject, name))

    def move(position: int) -> int:
        row = _head(conn, subject.tenant_id, sub, position)
        if not row:
            raise OperatorRefused("لا حدث معلق في هذا التيار")
        if int(row[0]) != seq:
            raise OperatorRefused(f"رأس التيار الآن {row[0]} لا {seq}؛ اعرضه من جديد")
        dead_lettered(conn, subject.tenant_id, name, row, "operator_skip", _actor(subject), now,
                      from_position=position)  # fmt: skip
        return seq

    return _change(conn, subject, name, apply, now, move)


def reset_cursor(
    conn: Connection,
    bus: EventBus,
    subject: Subject,
    name: str,
    *,
    to: int,
    allow_replay: bool,
    apply: bool,
    now: datetime,
) -> Change:
    """ينقل المؤشر إلى ``to`` (0 أو ``seq`` موجود) ويكتب ``event.cursor_reset``."""
    _subscriber(bus, name)
    require(subject, MANAGE_ACTION, _resource(subject, name))

    def move(position: int) -> int:
        if to < 0 or (to > 0 and conn.execute(_EXISTS, (subject.tenant_id, to)).fetchone() is None):
            raise OperatorRefused(f"لا حدث بالرقم {to} في هذا المستأجر")
        if to == position:
            raise OperatorRefused(f"المؤشر عند {to} أصلاً")
        if to < position and not allow_replay:
            raise OperatorRefused("الرجوع بالمؤشر إعادة توصيل؛ يلزم --allow-replay")
        details = {"subscriber": name, "from_position": position, "to_position": to,
                   "replay": to < position}  # fmt: skip
        append(conn, tenant_id=subject.tenant_id, actor=_actor(subject), action=CURSOR_RESET,
               resource_type=STREAM_RESOURCE, resource_id=name, details=details,
               now=now)  # fmt: skip
        return to

    return _change(conn, subject, name, apply, now, move)


def _actor(subject: Subject) -> Actor:
    return Actor(type="user", id=str(subject.user_id))


__all__: Sequence[str] = [
    "CURSOR_RESET",
    "MANAGE_ACTION",
    "READ_ACTION",
    "Change",
    "HeadEvent",
    "OperatorRefused",
    "StreamHead",
    "list_blocked",
    "operator_subject",
    "reset_cursor",
    "show_head",
    "skip_head",
]
