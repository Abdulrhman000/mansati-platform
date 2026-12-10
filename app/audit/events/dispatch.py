"""الموزع والتوصيل: مستهلكات بمؤشر فوق طابور C13 (C18، DS-10.R003، DS-10.R007، DS-10.R010،
DS-02.R005، DS-02.R006، DS-03.R025؛ T-013b).

لا آلية حجز ثانية: التوصيل مهمة ``events.deliver`` في ``audit.jobs``، فترث الحجز بـ SKIP LOCKED،
والإيجار وتمديده، و fencing، والتراجع، و dead مع ``job.dead_lettered``، وتشفير الحمولة.

**الموزع** (خطوة في العامل): لكل مشترك ومستأجر له أحداث من أنواعه بعد مؤشره، يُدرج مهمة توصيل
بمفتاح idempotency ``events:<المشترك>:<الموضع>:<آخر seq>:<آخر تحديث للمؤشر>``؛ عدة موزعين متزامنين
يُدرجون مهمة واحدة. وقت تحديث المؤشر (متزايد تماماً، ``_ADVANCE``) في المفتاح (T-027c) لأن نقل
المشغّل للمؤشر قد يعيده إلى موضع مرّ به من قبل، فلا يصطدم مفتاحه بمهمة قديمة فيتوقف التيار بلا مهمة.

**التوصيل** (معالج المهمة، في معاملتها): يقفل صف مؤشر (المستأجر، المشترك) ``FOR UPDATE``، فلا
يتقدم توصيلان للتيار نفسه معاً؛ يقرأ حتى ``events.deliver_batch`` حدثاً بعد الموضع بترتيب ``seq``؛
لكل حدث يُدرج صف صندوق الوارد ثم يستدعي المعالج إن كان الصف جديداً؛ ثم يقدّم المؤشر. كل ذلك يُثبَّت
مع إتمام المهمة أو يتراجع معه.

**الضمانات:**
- **الترتيب:** كل مشترك يتلقى أحداث المستأجر الواحد بترتيب ``seq`` تصاعدياً، وهو ترتيب الإثبات
  (outbox.py)؛ فترتيب أحداث التجميع الواحد محفوظ ضمناً. لا ترتيب بين المستأجرين ولا بين المشتركين.
- **مرة على الأقل:** سقوط العامل قبل الإثبات يتراجع بالمعاملة كلها، فيعيد الإيجار التوصيل.
- **أثر واحد في القاعدة:** صندوق الوارد والمؤشر وأثر المعالج في معاملة واحدة، وصف الوارد يمنع
  تكرار الأثر لو أُعيد المؤشر أو تداخل توصيلان. الأثر الخارجي idempotent بـ ``event.id`` (Q-68).
- **حدث لا يُعالَج** يوقف تيار ذلك المشترك لذلك المستأجر وحده (الترتيب يقتضيه): تُعاد المحاولة
  بتراجع، ثم ``dead`` بحدث تدقيق، ويُعاد التوصيل حين يصل حدث جديد للتيار نفسه، أو دورياً بلا حدث
  جديد (``retry.py``، T-027b)، أو يتخطاه المشغّل (``streams.py``، T-027c). لا تخطٍّ تلقائي (Q-120).
- **غلاف مخالف لعقد ``domain-event``** (قديم أو تالف، T-027a): لا يُسلَّم أبداً. يُكتب
  ``event.delivery_dead_lettered`` بالسبب ``invalid_envelope`` ومسارات الحقول المخالفة، ويتقدم
  المؤشر بعده في معاملة التوصيل نفسها، بلا صف في صندوق الوارد. هذا وحده ما يُتخطى تلقائياً، لأن
  الإعادة لا تصلحه والنشر يرفضه أصلاً (``outbox.py``).
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.audit.api import Actor, append
from app.audit.events.envelope import (
    Aggregate,
    Event,
    EventContext,
    EventError,
    EventRegistry,
    InvalidEnvelope,
    check_envelope,
    envelope_document,
)
from app.audit.events.outbox import EVENT_PAYLOAD_COLUMN
from app.audit.events.settings import EventSettings
from app.audit.jobs import JobContext, JobSettings, PermanentJobError, Registry, enqueue
from app.shared.keyring import decrypt_json
from app.shared.tenancy import Connection, tenant_scope

DELIVER_JOB = "events.deliver"
DEAD_LETTERED = "event.delivery_dead_lettered"
DELIVERY_ACTOR = Actor(type="system", id="audit.events")
STREAM_RESOURCE = "event_stream"
_PENDING = (
    "SELECT tenant_id, cursor_position, head_seq FROM audit.domain_events_pending(%s, %s, %s)"
)
_CURSOR = (
    "INSERT INTO audit.event_cursors (tenant_id, subscriber, position, updated_at)"
    " VALUES (%s, %s, 0, %s) ON CONFLICT (tenant_id, subscriber) DO NOTHING"
)
_EPOCH = "SELECT updated_at FROM audit.event_cursors WHERE tenant_id = %s AND subscriber = %s"
_LOCK_CURSOR = (
    "SELECT position FROM audit.event_cursors WHERE tenant_id = %s AND subscriber = %s FOR UPDATE"
)
_EVENTS = (
    "SELECT seq, id, event_type, schema_version, aggregate_type, aggregate_id, actor_type,"
    " actor_id, causation_id, occurred_at, payload_enc FROM audit.domain_events"
    " WHERE tenant_id = %s AND seq > %s AND event_type = ANY (%s) ORDER BY seq LIMIT %s"
)
_INBOX = (
    "INSERT INTO audit.event_inbox (tenant_id, subscriber, event_id, seq, handled_at)"
    " VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING"
)
# ``updated_at`` يتزايد تماماً مع كل تحديث للمؤشر ولو تكررت الساعة أو تراجعت: هو جيل المؤشر في مفتاح
# الموزع، فلا يتكرر مفتاح لموضع عاد إليه المؤشر (T-027c).
_ADVANCE = (
    "UPDATE audit.event_cursors SET position = %s,"
    " updated_at = greatest(%s, updated_at + interval '1 microsecond')"
    " WHERE tenant_id = %s AND subscriber = %s"
)


class DeliverPayload(BaseModel):
    """حمولة مهمة التوصيل: اسم المشترك وحده (معرّف لا محتوى)."""

    model_config = ConfigDict(extra="forbid")
    subscriber: str = Field(pattern=r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$", max_length=100)


class EventBus:
    def __init__(self, registry: EventRegistry, settings: EventSettings | None = None) -> None:
        self.registry = registry
        self._settings = settings

    @property
    def settings(self) -> EventSettings:
        if self._settings is None:
            self._settings = EventSettings.from_defaults()
        return self._settings

    def install(self, jobs: Registry) -> None:
        """يسجل نوع مهمة التوصيل في سجل المهام الذي ينفذه العامل."""
        jobs.register(DELIVER_JOB, DeliverPayload, self.deliver)

    def dispatch(
        self, conn: Connection, jobs: Registry, job_settings: JobSettings, *, now: datetime
    ) -> int:
        """يُدرج مهمة توصيل لكل (مستأجر، مشترك) له أحداث معلقة. يعيد عدد المهام الجديدة."""
        created = 0
        for subscriber in self.registry.subscribers():
            with conn.transaction():
                pending = conn.execute(
                    _PENDING,
                    (subscriber.name, list(subscriber.event_types), self.settings.dispatch_batch),
                ).fetchall()
            for tenant_id, position, head in pending:
                with tenant_scope(conn, tenant_id):
                    row = conn.execute(_EPOCH, (tenant_id, subscriber.name)).fetchone()
                epoch = "0" if row is None else row[0].strftime("%Y%m%dT%H%M%S%f")
                key = f"events:{subscriber.name}:{position}:{head}:{epoch}"
                created += enqueue(
                    conn, jobs, job_settings, tenant_id, DELIVER_JOB,
                    DeliverPayload(subscriber=subscriber.name), now=now, idempotency_key=key,
                ).created  # fmt: skip
        return created

    def deliver(self, ctx: JobContext, payload: DeliverPayload) -> None:
        """معالج ``events.deliver``: يوصل دفعة من تيار المشترك بالترتيب ويقدّم مؤشره."""
        try:
            subscriber = self.registry.subscriber(payload.subscriber)
        except EventError as exc:  # المشترك أُزيل من الكود: لا تُفيد الإعادة
            raise PermanentJobError(str(exc)) from exc
        conn, tenant_id = ctx.conn, ctx.tenant_id
        conn.execute(_CURSOR, (tenant_id, subscriber.name, ctx.now))
        locked = conn.execute(_LOCK_CURSOR, (tenant_id, subscriber.name)).fetchone()
        assert locked is not None  # noqa: S101 - أُدرج للتو أو كان قائماً
        rows = conn.execute(
            _EVENTS,
            (tenant_id, locked[0], list(subscriber.event_types), self.settings.deliver_batch),
        ).fetchall()
        context = EventContext(conn, tenant_id, subscriber.name, ctx.attempt, ctx.now,
                               _extend=ctx.extend_lease)  # fmt: skip
        for row in rows:
            seq, event_id = int(row[0]), row[1]
            data = decrypt_json(conn, tenant_id, EVENT_PAYLOAD_COLUMN, event_id, row[10])
            try:
                check_envelope(_document(tenant_id, row, data))
            except InvalidEnvelope as exc:  # لا يُسلَّم أبداً؛ يُدقَّق ويُتجاوز (T-027a)
                dead_lettered(conn, tenant_id, subscriber.name, row, "invalid_envelope",
                              DELIVERY_ACTOR, ctx.now, fields=exc.fields)  # fmt: skip
                continue
            fresh = conn.execute(
                _INBOX, (tenant_id, subscriber.name, event_id, seq, ctx.now)
            ).rowcount
            if fresh:
                subscriber.handler(context, self._event(tenant_id, row, data))
        if rows:
            conn.execute(_ADVANCE, (int(rows[-1][0]), ctx.now, tenant_id, subscriber.name))

    def _event(self, tenant_id: UUID, row: tuple[Any, ...], data: Any) -> Event:
        seq, event_id, event_type, version, agg_type, agg_id, actor_type, actor_id = row[:8]
        causation_id, occurred_at = row[8:10]
        try:
            definition = self.registry.get(event_type)
            if version > definition.schema_version:  # ناشر أحدث من المشترك
                raise EventError(f"إصدار حمولة {event_type} المخزن {version} أحدث من المعرّف")
            payload = definition.validate(data)
        except EventError as exc:  # لا تصلحه الإعادة؛ يحتاج ترحيلاً للمشترك
            raise PermanentJobError(str(exc)) from exc
        return Event(
            id=event_id, tenant_id=tenant_id, seq=int(seq), type=event_type,
            schema_version=int(version), aggregate=Aggregate(agg_type, agg_id),
            actor_type=actor_type, actor_id=actor_id, occurred_at=occurred_at,
            causation_id=causation_id, payload=payload,
        )  # fmt: skip


ADVANCE_CURSOR = _ADVANCE


def _document(tenant_id: UUID, row: tuple[Any, ...], data: Any) -> dict[str, Any]:
    """وثيقة ``domain-event`` من صف المخزن والحمولة بعد فكها (للتحقق وحده، لا تُسجَّل)."""
    return envelope_document(
        event_id=row[1], tenant_id=tenant_id, seq=int(row[0]), event_type=row[2],
        schema_version=int(row[3]), aggregate=(row[4], row[5]), actor=(row[6], row[7]),
        causation_id=row[8], occurred_at=row[9], payload=data,
    )  # fmt: skip


def dead_lettered(
    conn: Connection,
    tenant_id: UUID,
    subscriber: str,
    row: tuple[Any, ...],
    reason: str,
    actor: Actor,
    now: datetime,
    **extra: object,
) -> None:
    """``event.delivery_dead_lettered`` (``audit-event``): معرّفات الحدث والسبب، بلا حمولة."""
    details = {"subscriber": subscriber, "event_id": str(row[1]), "seq": int(row[0]),
               "event_type": row[2], "reason": reason, **extra}  # fmt: skip
    append(conn, tenant_id=tenant_id, actor=actor, action=DEAD_LETTERED,
           resource_type=STREAM_RESOURCE, resource_id=subscriber, details=details,
           now=now)  # fmt: skip


def dispatch_in(
    bus: EventBus, jobs: Registry, job_settings: JobSettings
) -> Callable[[Connection, datetime], int]:
    """خطوة الموزع بتوقيع خطوات العامل (``JobWorker.pre_steps``)."""

    def step(conn: Connection, now: datetime) -> int:
        return bus.dispatch(conn, jobs, job_settings, now=now)

    return step


__all__ = [
    "ADVANCE_CURSOR",
    "DEAD_LETTERED",
    "DELIVER_JOB",
    "DeliverPayload",
    "EventBus",
    "dead_lettered",
    "dispatch_in",
]
