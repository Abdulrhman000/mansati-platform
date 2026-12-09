"""الجدولة الدائمة: cron أو فاصل ثابت، مخزنة في القاعدة (C13، DS-10.R010؛ T-008d).

- **حتمية:** الموعد التالي دالة من (التعبير أو الفاصل، ونقطة الارتكاز، والوقت) فقط.
- **إدراج واحد لكل موعد:** صف الجدول يُقفل بـ ``FOR UPDATE SKIP LOCKED`` فلا يعالجه عاملان
  معاً، ومفتاح idempotency ``schedule:<id>:<الموعد>`` فريد لكل مستأجر، فلا يتكرر الموعد ولو
  أعيدت المعالجة.
- **سياسة اللحاق بعد التوقف** (``catchup``):
  - ``latest`` (الافتراضي): مهما فات من مواعيد، تُدرج مهمة واحدة لأحدثها. يناسب التقارير والمراجعات
    الدورية حيث يغني التشغيل الأحدث عما قبله.
  - ``all``: تُدرج كل المواعيد الفائتة بالترتيب، بحد أقصى ``jobs.schedule.max_catchup_slots`` من
    أحدثها؛ ما قبلها يُتخطى.
  وفي الحالتين يصير الموعد التالي أول موعد بعد الآن، ولا يُدرج موعد مستقبلي مقدماً.
- **التعطيل وإعادة التفعيل:** المواعيد أثناء التعطيل لا تُلحق؛ إعادة التفعيل تبدأ من أول موعد بعدها.
"""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta, tzinfo
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel

from app.audit.jobs.cron import CronExpression
from app.audit.jobs.queue import enqueue
from app.audit.jobs.registry import JobError, Registry
from app.audit.jobs.settings import JobSettings
from app.shared.crypto import CryptoError
from app.shared.keyring import SCHEDULE_PAYLOAD_COLUMN, decrypt_json, encrypt_json
from app.shared.tenancy import Connection, tenant_scope

Catchup = Literal["latest", "all"]
log = logging.getLogger(__name__)


class ScheduleError(ValueError):
    """تعريف جدول غير صالح."""


def next_slot(
    cron: str | None,
    interval_seconds: int | None,
    anchor_at: datetime,
    after: datetime,
    zone: tzinfo = UTC,
) -> datetime:
    """أول موعد بعد ``after`` تماماً. ``zone`` لـ cron وحده؛ الفاصل ثوانٍ ثابتة لا تتأثر بالمنطقة."""
    if cron is not None:
        return CronExpression.parse(cron).next_after(after, zone)
    step = _interval(interval_seconds)
    count = max((after - anchor_at) // step + 1, 0)
    return anchor_at + count * step


def missed_slots(
    cron: str | None,
    interval_seconds: int | None,
    anchor_at: datetime,
    first: datetime,
    now: datetime,
    keep: int,
    zone: tzinfo = UTC,
) -> list[datetime]:
    """أحدث ``keep`` مواعيد في المدى [first, now]، و ``first`` موعد."""
    if first > now:
        return []
    if cron is not None:
        recent: deque[datetime] = deque([first], maxlen=keep)
        recent.extend(CronExpression.parse(cron).slots(first, now, zone))
        return list(recent)
    step = _interval(interval_seconds)
    last = anchor_at + ((now - anchor_at) // step) * step
    count = min((last - first) // step + 1, keep)
    return [last - index * step for index in reversed(range(count))]


def _interval(interval_seconds: int | None) -> timedelta:
    if interval_seconds is None or interval_seconds < 1:
        raise ScheduleError("الفاصل يجب أن يكون ثانية واحدة على الأقل")
    return timedelta(seconds=interval_seconds)


def create_schedule(
    conn: Connection,
    registry: Registry,
    tenant_id: UUID,
    *,
    name: str,
    job_type: str,
    payload: Mapping[str, Any] | BaseModel,
    now: datetime,
    cron: str | None = None,
    interval_seconds: int | None = None,
    catchup: Catchup = "latest",
) -> UUID:
    """ينشئ جدولاً للمستأجر؛ الحمولة يُتحقق منها الآن بنموذج نوع المهمة."""
    if (cron is None) == (interval_seconds is None):
        raise ScheduleError("الجدول يحتاج cron أو فاصلاً، لا كليهما")
    if catchup not in ("latest", "all"):
        raise ScheduleError(f"سياسة لحاق غير معروفة: {catchup!r}")
    if cron is not None:
        cron = CronExpression.parse(cron).text
    data = registry.payload_json(job_type, payload)
    schedule_id = uuid4()
    first = next_slot(cron, interval_seconds, now, now)
    with tenant_scope(conn, tenant_id):
        conn.execute(
            "INSERT INTO audit.job_schedules (tenant_id, id, name, job_type, payload_enc, cron,"
            " interval_seconds, anchor_at, catchup, next_run_at, created_at, updated_at)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (tenant_id, schedule_id, name, job_type,
             encrypt_json(conn, tenant_id, SCHEDULE_PAYLOAD_COLUMN, schedule_id, data), cron,
             interval_seconds, now, catchup, first, now, now),
        )  # fmt: skip
    return schedule_id


def set_schedule_enabled(
    conn: Connection, tenant_id: UUID, schedule_id: UUID, enabled: bool, *, now: datetime
) -> bool:
    """يعطّل الجدول أو يعيد تفعيله (من أول موعد بعد الآن). ``False`` إن لم يوجد للمستأجر."""
    with tenant_scope(conn, tenant_id):
        row = conn.execute(
            "SELECT cron, interval_seconds, anchor_at FROM audit.job_schedules"
            " WHERE tenant_id = %s AND id = %s FOR UPDATE",
            (tenant_id, schedule_id),
        ).fetchone()
        if row is None:
            return False
        conn.execute(
            "UPDATE audit.job_schedules SET enabled = %s, next_run_at = %s, updated_at = %s"
            " WHERE tenant_id = %s AND id = %s",
            (enabled, next_slot(row[0], row[1], row[2], now), now, tenant_id, schedule_id),
        )
    return True


def fire_due(conn: Connection, registry: Registry, settings: JobSettings, *, now: datetime) -> int:
    """يدرج مهام الجداول المستحقة لكل المستأجرين. يعيد عدد المهام المدرجة."""
    due = conn.execute(
        "SELECT tenant_id, id FROM audit.job_schedules_due(%s, %s)", (now, settings.due_batch)
    ).fetchall()
    return sum(_fire(conn, registry, settings, row[0], row[1], now) for row in due)


def _fire(
    conn: Connection,
    registry: Registry,
    settings: JobSettings,
    tenant_id: UUID,
    schedule_id: UUID,
    now: datetime,
) -> int:
    with tenant_scope(conn, tenant_id):
        row = conn.execute(
            "SELECT job_type, payload_enc, cron, interval_seconds, anchor_at, catchup, next_run_at"
            " FROM audit.job_schedules WHERE tenant_id = %s AND id = %s AND enabled"
            " AND next_run_at <= %s FOR UPDATE SKIP LOCKED",
            (tenant_id, schedule_id, now),
        ).fetchone()
        if row is None:
            return 0  # عامل آخر يعالجه الآن، أو عالجه للتو
        job_type, blob, cron, interval_seconds, anchor_at, catchup, first = row
        keep = 1 if catchup == "latest" else settings.max_catchup_slots
        slots = missed_slots(cron, interval_seconds, anchor_at, first, now, keep)
        created = 0
        try:
            payload = decrypt_json(conn, tenant_id, SCHEDULE_PAYLOAD_COLUMN, schedule_id, blob)
            registry.payload_json(job_type, payload)
        except (JobError, CryptoError) as exc:  # نوع غير مسجل، أو حمولة لم تعد صالحة أو لا تُفك
            log.warning("جدول %s لم يُدرج موعده: %s", schedule_id, type(exc).__name__)
        else:
            for slot in slots:
                created += enqueue(
                    conn, registry, settings, tenant_id, job_type, payload, now=now,
                    run_at=slot, idempotency_key=f"schedule:{schedule_id}:{slot.isoformat()}",
                    schedule_id=schedule_id,
                ).created  # fmt: skip
        conn.execute(
            "UPDATE audit.job_schedules SET next_run_at = %s, last_slot_at = %s, updated_at = %s"
            " WHERE tenant_id = %s AND id = %s",
            (next_slot(cron, interval_seconds, anchor_at, now), slots[-1], now, tenant_id,
             schedule_id),
        )  # fmt: skip
    return created
