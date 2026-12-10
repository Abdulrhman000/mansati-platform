"""غلاف الحدث وسجل أنواعه ومشتركيه (C18، DS-10.R003، DS-03.R025؛ T-013a، T-027a).

الغلاف ``Event`` يطابق عقد ``domain-event`` (Q-121): ``envelope_document`` يبنيه وثيقةً بلا تحويل،
و ``check_envelope`` يتحقق منها عند النشر وعند التوصيل (دفاع في العمق). كل نوع حدث يُعرَّف مرة
بنموذج pydantic لحمولته (``define``)، وكل
مشترك معالج داخل العملية يُسجَّل باسم ثابت وقائمة أنواع (``subscribe``). اسم المشترك هو مفتاح مؤشره
في القاعدة، فتغييره يبدأ التيار من أوله (صندوق الوارد يمنع تكرار ما عولج باسمه القديم فقط).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

import psycopg
from pydantic import BaseModel, ValidationError

from app.shared.contracts import ContractError, validate

NAME = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
AGGREGATE_TYPE = re.compile(r"^[a-z][a-z0-9_]{0,49}$")
AGGREGATE_ID = re.compile(r"^[A-Za-z0-9_.:-]{1,100}$")
ActorType = Literal["user", "system", "job", "agent"]


class EventError(Exception):
    """خطأ في تعريف حدث أو نشره."""


class UnknownEventType(EventError):
    """نوع حدث غير معرّف."""


class InvalidEventPayload(EventError):
    """حمولة لا يقبلها نموذج النوع."""


class InvalidEnvelope(EventError):
    """غلاف لا يطابق عقد ``domain-event``. ``fields`` مسارات الحقول المخالفة وحدها، بلا قيمها."""

    def __init__(self, fields: list[str]) -> None:
        super().__init__(f"غلاف الحدث لا يطابق عقد {ENVELOPE_CONTRACT}: {', '.join(fields)}")
        self.fields = fields


ENVELOPE_CONTRACT = "domain-event"


def envelope_document(
    *,
    event_id: UUID,
    tenant_id: UUID,
    seq: int,
    event_type: str,
    schema_version: int,
    aggregate: tuple[str, str],
    actor: tuple[str, str],
    occurred_at: datetime,
    causation_id: UUID | None,
    payload: Mapping[str, Any],
) -> dict[str, Any]:
    """وثيقة ``domain-event`` كما يتلقاها المشترك. الوقت بـ ``isoformat`` فوقت بلا منطقة يُرفض."""
    return {
        "id": str(event_id), "tenant_id": str(tenant_id), "seq": seq, "type": event_type,
        "schema_version": schema_version,
        "aggregate": {"type": aggregate[0], "id": aggregate[1]},
        "actor": {"type": actor[0], "id": actor[1]},
        "causation_id": None if causation_id is None else str(causation_id),
        "occurred_at": occurred_at.isoformat(), "payload": payload,
    }  # fmt: skip


def check_envelope(document: Mapping[str, Any]) -> None:
    """يرفع ``InvalidEnvelope`` إن خالف الغلاف عقده."""
    try:
        validate(ENVELOPE_CONTRACT, document)
    except ContractError as exc:
        raise InvalidEnvelope(sorted({v.path for v in exc.violations})) from exc


@dataclass(frozen=True)
class Aggregate:
    """الكيان الذي يخصه الحدث: نوعه ومعرّفه (معرّف لا محتوى؛ يُخزن صريحاً للتوجيه)."""

    type: str
    id: str

    def __post_init__(self) -> None:
        if not AGGREGATE_TYPE.match(self.type):
            raise EventError(f"نوع التجميع غير صالح: {self.type!r}")
        if not AGGREGATE_ID.match(self.id):
            raise EventError("معرّف التجميع غير صالح: حروف لاتينية وأرقام و _.:- حتى 100")


@dataclass(frozen=True)
class Event:
    """الغلاف كما يتلقاه المشترك، والحمولة بنموذج نوعها بعد فك تشفيرها والتحقق منها."""

    id: UUID
    tenant_id: UUID
    seq: int
    type: str
    schema_version: int
    aggregate: Aggregate
    actor_type: ActorType
    actor_id: str
    occurred_at: datetime
    causation_id: UUID | None
    payload: BaseModel


@dataclass(frozen=True)
class EventContext:
    """ما يتلقاه المشترك. ``conn`` في معاملة المستأجر مع صف مؤشره مقفلاً؛ لا ``commit`` يدوياً.

    أثر المعالج في القاعدة وتقدم المؤشر وصندوق الوارد يُثبَّتون معاً أو يتراجعون معاً. الأثر الخارجي
    لا تحميه المعاملة: على المعالج أن يكون idempotent بـ ``event.id`` (Q-68).
    """

    conn: psycopg.Connection[tuple[Any, ...]]
    tenant_id: UUID
    subscriber: str
    attempt: int
    now: datetime
    _extend: Callable[[], datetime] = field(repr=False, compare=False)

    def extend_lease(self) -> datetime:
        """نبض المعالج الطويل: يمد إيجار مهمة التوصيل (Q-70)؛ يرفع ``LeaseLost`` إن فات."""
        return self._extend()


Handler = Callable[[EventContext, Event], None]


@dataclass(frozen=True)
class EventType:
    name: str
    payload_model: type[BaseModel]
    schema_version: int

    def validate(self, payload: Mapping[str, Any] | BaseModel) -> BaseModel:
        try:
            if isinstance(payload, BaseModel):
                payload = payload.model_dump(mode="json")
            return self.payload_model.model_validate(payload)
        except ValidationError as exc:
            fields = sorted({".".join(map(str, e["loc"])) or "." for e in exc.errors()})
            raise InvalidEventPayload(f"حمولة {self.name} غير صالحة: {', '.join(fields)}") from exc


@dataclass(frozen=True)
class Subscriber:
    name: str
    event_types: tuple[str, ...]
    handler: Handler


class EventRegistry:
    def __init__(self) -> None:
        self._types: dict[str, EventType] = {}
        self._subscribers: dict[str, Subscriber] = {}

    def define(
        self, name: str, payload_model: type[BaseModel], *, schema_version: int = 1
    ) -> EventType:
        if not NAME.match(name):
            raise ValueError(f"اسم نوع الحدث يجب أن يكون <سياق>.<اسم>: {name!r}")
        if name in self._types:
            raise ValueError(f"نوع الحدث معرّف مسبقاً: {name}")
        if schema_version < 1:
            raise ValueError("schema_version يجب أن يكون موجباً")
        event_type = EventType(name, payload_model, schema_version)
        self._types[name] = event_type
        return event_type

    def subscribe(self, name: str, event_types: Iterable[str], handler: Handler) -> Subscriber:
        if not NAME.match(name) or len(name) > 100:
            raise ValueError(f"اسم المشترك يجب أن يكون <سياق>.<اسم> حتى 100 حرف: {name!r}")
        if name in self._subscribers:
            raise ValueError(f"المشترك مسجل مسبقاً: {name}")
        types = tuple(sorted(set(event_types)))
        if not types:
            raise ValueError(f"المشترك {name} بلا أنواع أحداث")
        for event_type in types:
            self.get(event_type)
        subscriber = Subscriber(name, types, handler)
        self._subscribers[name] = subscriber
        return subscriber

    def get(self, name: str) -> EventType:
        try:
            return self._types[name]
        except KeyError:
            raise UnknownEventType(f"نوع حدث غير معرّف: {name}") from None

    def subscriber(self, name: str) -> Subscriber:
        try:
            return self._subscribers[name]
        except KeyError:
            raise EventError(f"مشترك غير مسجل: {name}") from None

    def subscribers(self) -> list[Subscriber]:
        return [self._subscribers[name] for name in sorted(self._subscribers)]
