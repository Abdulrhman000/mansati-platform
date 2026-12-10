"""النشر في الـ Outbox داخل معاملة الكتابة (C18 §القبول: لا حدث بلا معاملة، ولا معاملة تُفقد
حدثها؛ DS-10.R003، DS-10.R007، DS-10.R031؛ T-013a).

``publish`` يكتب صف الحدث على اتصال المستدعي وفي معاملته: يُثبَّت مع التغيير أو يتراجع معه. لا
توصيل هنا؛ الموزع يقرأ الصفوف المُثبَّتة وحدها (``dispatch.py``).

``seq`` يُخصَّص تحت قفل سلسلة التدقيق للمستأجر (migrations/0019)، فترتيبه ترتيب الإثبات.
الغلاف كاملاً (بالحمولة الصريحة) يُتحقق منه بعقد ``domain-event`` قبل الكتابة (T-027a): ما يخالفه
يُرفض بـ ``InvalidEnvelope`` ولا يُكتب. الحمولة تُتحقق بنموذج نوعها ثم تُشفَّر بمفتاح بيانات
المستأجر، والبيانات المرتبطة المستأجر و
``audit.domain_events.payload`` ومعرّف الحدث (app/shared/keyring.py).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from pydantic import BaseModel

from app.audit.api import Actor
from app.audit.events.envelope import (
    Aggregate,
    EventError,
    EventRegistry,
    check_envelope,
    envelope_document,
)
from app.shared.keyring import encrypt_json
from app.shared.tenancy import Connection, tenant_scope

EVENT_PAYLOAD_COLUMN = "audit.domain_events.payload"
_LOCK = "SELECT pg_advisory_xact_lock(audit.chain_lock_key(%s))"
_NEXT = "SELECT coalesce(max(seq), 0) + 1 FROM audit.domain_events WHERE tenant_id = %s"
_INSERT = """
INSERT INTO audit.domain_events
    (tenant_id, seq, id, event_type, schema_version, aggregate_type, aggregate_id, actor_type,
     actor_id, causation_id, occurred_at, payload_enc)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""


@dataclass(frozen=True)
class Published:
    id: UUID
    seq: int


def publish(
    conn: Connection,
    registry: EventRegistry,
    tenant_id: UUID,
    event_type: str,
    payload: Mapping[str, Any] | BaseModel,
    *,
    aggregate: Aggregate,
    actor: Actor,
    now: datetime,
    causation_id: UUID | None = None,
) -> Published:
    """يكتب الحدث في معاملة المستدعي. إن كانت المعاملة في نطاق مستأجر آخر يُرفض النشر."""
    definition = registry.get(event_type)
    data = definition.validate(payload).model_dump(mode="json")
    if not conn.info.transaction_status:  # IDLE: لا معاملة مفتوحة
        raise EventError("النشر يجب أن يكون داخل معاملة الكتابة (Outbox)")
    scope = conn.execute("SELECT current_setting('app.tenant_id', true)").fetchone()
    if scope is not None and scope[0] not in (None, "", str(tenant_id)):
        raise EventError("النشر لمستأجر غير مستأجر المعاملة")
    event_id = uuid4()
    with tenant_scope(conn, tenant_id):
        conn.execute(_LOCK, (tenant_id,))
        row = conn.execute(_NEXT, (tenant_id,)).fetchone()
        assert row is not None  # noqa: S101 - max() يعيد صفاً دائماً
        seq = int(row[0])
        check_envelope(envelope_document(
            event_id=event_id, tenant_id=tenant_id, seq=seq, event_type=event_type,
            schema_version=definition.schema_version, aggregate=(aggregate.type, aggregate.id),
            actor=(actor.type, actor.id), occurred_at=now, causation_id=causation_id,
            payload=data,
        ))  # fmt: skip
        blob = encrypt_json(conn, tenant_id, EVENT_PAYLOAD_COLUMN, event_id, data)
        conn.execute(
            _INSERT,
            (tenant_id, seq, event_id, event_type, definition.schema_version, aggregate.type,
             aggregate.id, actor.type, actor.id, causation_id, now, blob),
        )  # fmt: skip
    return Published(event_id, seq)
