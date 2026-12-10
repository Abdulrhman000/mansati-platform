"""C18: عمود الأحداث S5 (T-013؛ الجداول في migrations/0019).

``EVENTS`` السجل الذي يعرّف فيه كل سياق أنواع أحداثه (``define``) ومشتركيه (``subscribe``)؛
``publish`` يكتب الحدث في معاملة الكتابة؛ ``BUS`` يوزع ويوصل عبر طابور C13 (``app/worker.py``).
"""

from app.audit.events.dispatch import (
    DEAD_LETTERED,
    DELIVER_JOB,
    DeliverPayload,
    EventBus,
    dispatch_in,
)
from app.audit.events.envelope import (
    Aggregate,
    Event,
    EventContext,
    EventError,
    EventRegistry,
    InvalidEnvelope,
    InvalidEventPayload,
    UnknownEventType,
    check_envelope,
    envelope_document,
)
from app.audit.events.outbox import EVENT_PAYLOAD_COLUMN, Published, publish
from app.audit.events.retry import BlockedRetry, BlockedStream
from app.audit.events.settings import EventSettings

EVENTS = EventRegistry()
BUS = EventBus(EVENTS)

__all__ = [
    "BUS",
    "DEAD_LETTERED",
    "DELIVER_JOB",
    "EVENTS",
    "EVENT_PAYLOAD_COLUMN",
    "Aggregate",
    "BlockedRetry",
    "BlockedStream",
    "DeliverPayload",
    "Event",
    "EventBus",
    "EventContext",
    "EventError",
    "EventRegistry",
    "EventSettings",
    "InvalidEnvelope",
    "InvalidEventPayload",
    "Published",
    "UnknownEventType",
    "check_envelope",
    "dispatch_in",
    "envelope_document",
    "publish",
]
