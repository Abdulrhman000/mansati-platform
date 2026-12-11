"""الواجهة العامة لسياق audit: ما يستورده غيره من السياقات (لا الوحدات الداخلية).

أحداث النطاق (C18، T-102d): ``define_event`` يعرّف نوعاً في سجل الأحداث، و ``publish_event`` يكتبه
في معاملة الكتابة (Outbox). الاستيراد داخل الدالتين: ``app.audit.events`` يستورد هذه الواجهة نفسها
(وسياقات تستوردها)، فاستيراده هنا عند التحميل يصنع حلقة.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel

from app.audit.log import Actor, VerifyResult, append, check_chain, verify
from app.shared.tenancy import Connection

__all__ = [
    "Actor",
    "VerifyResult",
    "append",
    "check_chain",
    "define_event",
    "publish_event",
    "verify",
]


def define_event(name: str, payload_model: type[BaseModel], *, schema_version: int = 1) -> None:
    """يعرّف نوع حدث نطاق بنموذج حمولته (مرة واحدة لكل اسم)."""
    from app.audit.events import EVENTS

    EVENTS.define(name, payload_model, schema_version=schema_version)


def publish_event(
    conn: Connection, tenant_id: UUID, event_type: str, payload: BaseModel | dict[str, Any], *,
    aggregate: tuple[str, str], actor: Actor, now: datetime,
) -> UUID:  # fmt: skip
    """يكتب الحدث في معاملة المستدعي ويعيد معرّفه (``app.audit.events.publish``)."""
    from app.audit.events import EVENTS, Aggregate, publish

    published = publish(conn, EVENTS, tenant_id, event_type, payload,
                        aggregate=Aggregate(*aggregate), actor=actor, now=now)  # fmt: skip
    return published.id
