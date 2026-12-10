"""C18: عمود الأحداث S5 (T-013؛ الجداول في migrations/0019).

``EVENTS`` السجل الذي يعرّف فيه كل سياق أنواع أحداثه (``define``) ومشتركيه (``subscribe``)؛
``publish`` يكتب الحدث في معاملة الكتابة.
"""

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

EVENTS = EventRegistry()

__all__ = [
    "EVENTS",
    "EVENT_PAYLOAD_COLUMN",
    "Aggregate",
    "Event",
    "EventContext",
    "EventError",
    "EventRegistry",
    "InvalidEventPayload",
    "Published",
    "UnknownEventType",
    "publish",
]
