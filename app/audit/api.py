"""الواجهة العامة لسياق audit: ما يستورده غيره من السياقات (لا الوحدات الداخلية).

أحداث النطاق (C18، T-102d): ``define_event`` يعرّف نوعاً في سجل الأحداث، و ``publish_event`` يكتبه
في معاملة الكتابة (Outbox)، و ``subscribe_event`` يسجل معالج سياق يستهلكه (T-106-cont). الاستيراد
داخل الدوال: ``app.audit.events`` يستورد هذه الواجهة نفسها (وسياقات تستوردها)، فاستيراده هنا عند
التحميل يصنع حلقة.

طابور المهام (C13، T-104-cont): ``register_job`` يسجل نوع مهمة لسياق في ``REGISTRY`` الذي ينفذه
العامل، و ``enqueue_job`` يدرجها في معاملة المستدعي. الاستيراد داخلهما للسبب نفسه.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel

from app.audit.log import Actor, VerifyResult, append, check_chain, verify
from app.shared.tenancy import Connection

__all__ = [
    "Actor",
    "DeadJob",
    "VerifyResult",
    "append",
    "check_chain",
    "define_event",
    "enqueue_job",
    "ensure_schedule",
    "permanent_failure",
    "publish_event",
    "register_job",
    "subscribe_event",
    "subscribe_in",
    "verify",
]


@dataclass(frozen=True)
class DeadJob:
    """ما يتلقاه ``on_dead`` في معاملة الانتقال إلى ``dead`` (سياق المستأجر مضبوط)."""

    conn: Connection = field(repr=False)
    tenant_id: UUID
    job_id: UUID
    payload: Mapping[str, Any] = field(repr=False)
    """الحمولة كما خُزنت، بلا تحقق: قد يكون عدم صلاحها سبب الموت."""
    now: datetime


def define_event(name: str, payload_model: type[BaseModel], *, schema_version: int = 1) -> None:
    """يعرّف نوع حدث نطاق بنموذج حمولته (مرة واحدة لكل اسم)."""
    from app.audit.events import EVENTS

    EVENTS.define(name, payload_model, schema_version=schema_version)


def subscribe_event(name: str, event_types: list[str], handler: Callable[[Any, Any], None]) -> None:
    """يسجل مشتركاً في سجل الأحداث مرة واحدة لكل اسم؛ المعالج يتلقى ``EventContext`` و ``Event``."""
    from app.audit.events import EVENTS

    EVENTS.subscribe(name, event_types, handler)


def publish_event(
    conn: Connection, tenant_id: UUID, event_type: str, payload: BaseModel | dict[str, Any], *,
    aggregate: tuple[str, str], actor: Actor, now: datetime,
) -> UUID:  # fmt: skip
    """يكتب الحدث في معاملة المستدعي ويعيد معرّفه (``app.audit.events.publish``)."""
    from app.audit.events import EVENTS, Aggregate, publish

    published = publish(conn, EVENTS, tenant_id, event_type, payload,
                        aggregate=Aggregate(*aggregate), actor=actor, now=now)  # fmt: skip
    return published.id


def subscribe_in(
    registry: Any, name: str, event_types: tuple[str, ...], handler: Callable[[Any, Any], None]
) -> None:
    """يسجل مشتركاً في ``registry`` (``EVENTS`` في العامل وأداة المشغّل؛ Q-206)."""
    registry.subscribe(name, event_types, handler)


def register_job(
    name: str, payload_model: type[BaseModel], handler: Callable[[Any, Any], None], *,
    max_attempts: int | None = None,
    job_class: Literal["read", "export", "retention", "other"] = "other",
    on_dead: Callable[[DeadJob], None] | None = None, queue: str = "main",
) -> None:  # fmt: skip
    """يسجل نوع مهمة في سجل الطابور (``app.audit.jobs.REGISTRY``) مرة واحدة لكل اسم. المعالج
    يتلقى ``JobContext`` والحمولة بعد التحقق منها. ``on_dead`` ينهي حالة «جارٍ» لصاحب المهمة إن
    ماتت لأي سبب، في معاملة موتها وبلا خدمة. ``queue``: عمال هذا الطابور وحدهم يحجزونه."""
    from app.audit.jobs import REGISTRY

    REGISTRY.register(name, payload_model, handler, max_attempts=max_attempts, job_class=job_class,
                      on_dead=on_dead, queue=queue)  # fmt: skip


def enqueue_job(
    conn: Connection, tenant_id: UUID, job_type: str, payload: BaseModel, *, now: datetime,
    run_at: datetime | None = None,
) -> UUID:  # fmt: skip
    """يدرج مهمة في معاملة المستدعي (حمولتها مشفرة، DS-10.R031) ويعيد معرّفها. ``run_at``: لا
    تُحجز قبله (إعادة صياغة معلقة، A8)."""
    from app.audit.jobs import REGISTRY, JobSettings, enqueue

    return enqueue(conn, REGISTRY, JobSettings.from_defaults(), tenant_id, job_type, payload,
                   now=now, run_at=run_at).job_id  # fmt: skip


def ensure_schedule(
    conn: Connection, tenant_id: UUID, job_type: str, payload: BaseModel, *, now: datetime,
    cron: str | None = None, interval_seconds: int | None = None,
) -> UUID | None:  # fmt: skip
    """جدول دائم للمستأجر باسم نوع المهمة، يُنشأ مرة في معاملة المستدعي؛ ``None`` إن وُجد من
    قبل، ولو عُطّل أو عُدّل موعده. المستدعي يقفل ما يمنع إنشاءين معاً."""
    from app.audit.jobs import REGISTRY, create_schedule

    found = conn.execute("SELECT 1 FROM audit.job_schedules WHERE tenant_id = %s AND name = %s",
                         (tenant_id, job_type)).fetchone()  # fmt: skip
    if found is not None:
        return None
    return create_schedule(conn, REGISTRY, tenant_id, name=job_type, job_type=job_type,
                           payload=payload, cron=cron, interval_seconds=interval_seconds,
                           now=now)  # fmt: skip


def permanent_failure(message: str) -> Exception:
    """استثناء يرفعه معالج مهمة أو حدث لفشل لا تصلحه الإعادة: تنتقل المهمة إلى dead فوراً."""
    from app.audit.jobs import PermanentJobError

    return PermanentJobError(message)
