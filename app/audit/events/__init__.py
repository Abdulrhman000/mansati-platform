"""C18: عمود الأحداث S5 (T-013؛ الجداول في migrations/0019).

``EVENTS`` السجل الذي يعرّف فيه كل سياق أنواع أحداثه (``define``) ومشتركيه (``subscribe``)؛
``publish`` يكتب الحدث في معاملة الكتابة؛ ``BUS`` يوزع ويوصل عبر طابور C13 (``app/worker.py``).
"""

from app.audit.events.dispatch import DELIVER_JOB, DeliverPayload, EventBus, dispatch_in
from app.audit.events.envelope import (
    Aggregate,
    Event,
    EventContext,
    EventError,
    EventRegistry,
    InvalidEventPayload,
    UnknownEventType,
)
from app.audit.events.outbox import EVENT_PAYLOAD_COLUMN, Published, publish
from app.audit.events.settings import EventSettings

EVENTS = EventRegistry()
BUS = EventBus(EVENTS)

__all__ = [
    "BUS",
    "DELIVER_JOB",
    "EVENTS",
    "EVENT_PAYLOAD_COLUMN",
    "Aggregate",
    "DeliverPayload",
    "Event",
    "EventBus",
    "EventContext",
    "EventError",
    "EventRegistry",
    "EventSettings",
    "InvalidEventPayload",
    "Published",
    "UnknownEventType",
    "dispatch_in",
    "publish",
]
