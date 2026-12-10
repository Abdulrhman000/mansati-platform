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
- **المنطقة الزمنية (Q-66، T-024):** لكل جدول منطقة IANA (``timezone``)، افتراضها منطقة المستأجر
  ثم UTC، ويُقيَّم cron بوقتها المحلي (قواعد التوقيت الصيفي في ``cron.py``). الفاصل الثابت ثوانٍ
  مطلقة لا تتأثر بالمنطقة.
- **الرخصة (Q-71):** موعد نوع لا تسمح به حالة رخصة المستأجر (``licence.py``) يُتخطى ولا يُلحق، كمواعيد
  الجدول المعطَّل؛ القراءة والتصدير والاحتفاظ تستمر عند الانتهاء.
- **التدقيق (Q-73):** ``job.schedule_created`` عند الإنشاء، و ``job.schedule_updated`` عند كل تعديل
  أو تعطيل أو إعادة تفعيل بأسماء الحقول المتغيرة وحدها، في معاملة التغيير نفسها.
"""

from __future__ import annotations

import logging
from collections import deque
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta, tzinfo
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel

from app.audit.api import Actor, append
from app.audit.jobs.cron import CronExpression, load_zone
from app.audit.jobs.licence import LicenseStates, job_decision
from app.audit.jobs.queue import JOBS_ACTOR, enqueue
from app.audit.jobs.registry import JobError, Registry
from app.audit.jobs.settings import JobSettings
from app.shared.crypto import CryptoError
from app.shared.keyring import SCHEDULE_PAYLOAD_COLUMN, decrypt_json, encrypt_json
from app.shared.tenancy import Connection, tenant_scope

Catchup = Literal["latest", "all"]
# ترتيب أعمدة القراءة في update_schedule؛ payload آخرها لأنه لا يُقارن نصاً مشفراً.
UPDATABLE = ("cron", "interval_seconds", "timezone", "catchup", "enabled", "payload")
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


def _audit(
    conn: Connection,
    tenant_id: UUID,
    actor: Actor,
    action: str,
    schedule_id: UUID,
    details: Mapping[str, object],
    now: datetime,
) -> None:
    append(conn, tenant_id=tenant_id, actor=actor, action=action, resource_type="job_schedule",
           resource_id=str(schedule_id), details=details, now=now)  # fmt: skip


def _zone_name(conn: Connection, tenant_id: UUID, timezone: str | None) -> str:
    """المنطقة المطلوبة، وإلا منطقة المستأجر (``identity.tenants.timezone``)، وإلا UTC."""
    if timezone is None:
        row = conn.execute("SELECT timezone FROM identity.tenants WHERE id = %s", (tenant_id,))
        found = row.fetchone()
        timezone = found[0] if found is not None and found[0] else "UTC"
    load_zone(timezone)
    return timezone


def _trigger(cron: str | None, interval_seconds: int | None) -> tuple[str | None, int | None]:
    if (cron is None) == (interval_seconds is None):
        raise ScheduleError("الجدول يحتاج cron أو فاصلاً، لا كليهما")
    if interval_seconds is not None:
        _interval(interval_seconds)
    return (None if cron is None else CronExpression.parse(cron).text), interval_seconds


def _catchup(catchup: str) -> str:
    if catchup not in ("latest", "all"):
        raise ScheduleError(f"سياسة لحاق غير معروفة: {catchup!r}")
    return catchup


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
    timezone: str | None = None,
    actor: Actor = JOBS_ACTOR,
) -> UUID:
    """ينشئ جدولاً للمستأجر ويكتب ``job.schedule_created``؛ الحمولة يُتحقق منها الآن.

    ``timezone`` اسم IANA لتقييم cron؛ إن غاب فمنطقة المستأجر، وإلا UTC.
    """
    cron, interval_seconds = _trigger(cron, interval_seconds)
    _catchup(catchup)
    if timezone is not None:
        load_zone(timezone)
    data = registry.payload_json(job_type, payload)
    schedule_id = uuid4()
    with tenant_scope(conn, tenant_id):
        zone = _zone_name(conn, tenant_id, timezone)
        first = next_slot(cron, interval_seconds, now, now, load_zone(zone))
        conn.execute(
            "INSERT INTO audit.job_schedules (tenant_id, id, name, job_type, payload_enc, cron,"
            " interval_seconds, timezone, anchor_at, catchup, next_run_at, created_at, updated_at)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (tenant_id, schedule_id, name, job_type,
             encrypt_json(conn, tenant_id, SCHEDULE_PAYLOAD_COLUMN, schedule_id, data), cron,
             interval_seconds, zone, now, catchup, first, now, now),
        )  # fmt: skip
        details = {"name": name, "job_type": job_type, "timezone": zone, "catchup": catchup,
                   "trigger": "cron" if cron is not None else "interval"}  # fmt: skip
        _audit(conn, tenant_id, actor, "job.schedule_created", schedule_id, details, now)
    return schedule_id


def update_schedule(
    conn: Connection,
    tenant_id: UUID,
    schedule_id: UUID,
    *,
    now: datetime,
    registry: Registry | None = None,
    actor: Actor = JOBS_ACTOR,
    **changes: Any,
) -> list[str] | None:
    """يعدّل الجدول ويعيد أسماء الحقول التي تغيرت فعلاً (``None`` إن لم يوجد للمستأجر).

    الحقول: ``cron`` و ``interval_seconds`` (أحدهما يلغي الآخر) و ``timezone`` و ``catchup``
    و ``payload`` (يحتاج ``registry``) و ``enabled``. تغيير الموعد أو المنطقة أو التفعيل يعيد
    حساب الموعد التالي من الآن، فلا تُلحق مواعيد فائتة. ما لم يتغير شيء: لا كتابة ولا حدث؛ وإلا
    حدث ``job.schedule_updated`` واحد بأسماء الحقول المتغيرة وحدها، لا قيمها.
    """
    unknown = set(changes) - set(UPDATABLE)
    if unknown:
        raise ScheduleError(f"حقول جدول غير قابلة للتعديل: {', '.join(sorted(unknown))}")
    if "timezone" in changes:
        load_zone(changes["timezone"])
    if "catchup" in changes:
        _catchup(changes["catchup"])
    with tenant_scope(conn, tenant_id):
        row = conn.execute(
            "SELECT job_type, payload_enc, cron, interval_seconds, timezone, catchup, enabled,"
            " anchor_at FROM audit.job_schedules WHERE tenant_id = %s AND id = %s FOR UPDATE",
            (tenant_id, schedule_id),
        ).fetchone()
        if row is None:
            return None
        job_type, blob, *values, anchor_at = row
        old = dict(zip(UPDATABLE[:-1], values, strict=True))
        new = old | {k: v for k, v in changes.items() if k != "payload"}
        if "cron" in changes and "interval_seconds" not in changes and changes["cron"] is not None:
            new["interval_seconds"] = None
        if "interval_seconds" in changes and "cron" not in changes:
            new["cron"] = None
        new["cron"], new["interval_seconds"] = _trigger(new["cron"], new["interval_seconds"])
        changed = [name for name in UPDATABLE[:-1] if new[name] != old[name]]
        payload_enc = bytes(blob)
        if "payload" in changes:
            if registry is None:
                raise ScheduleError("تعديل الحمولة يحتاج سجل أنواع المهام")
            data = registry.payload_json(job_type, changes["payload"])
            if data != decrypt_json(conn, tenant_id, SCHEDULE_PAYLOAD_COLUMN, schedule_id, blob):
                changed.append("payload")
                payload_enc = encrypt_json(conn, tenant_id, SCHEDULE_PAYLOAD_COLUMN, schedule_id,
                                           data)  # fmt: skip
        if not changed:
            return []
        if "interval_seconds" in changed:
            anchor_at = now
        next_run_at = next_slot(new["cron"], new["interval_seconds"], anchor_at, now,
                                load_zone(new["timezone"]))  # fmt: skip
        reschedule = {"cron", "interval_seconds", "timezone", "enabled"} & set(changed)
        conn.execute(
            "UPDATE audit.job_schedules SET cron = %s, interval_seconds = %s, timezone = %s,"
            " catchup = %s, enabled = %s, anchor_at = %s, payload_enc = %s,"
            " next_run_at = CASE WHEN %s THEN %s ELSE next_run_at END, updated_at = %s"
            " WHERE tenant_id = %s AND id = %s",
            (new["cron"], new["interval_seconds"], new["timezone"], new["catchup"],
             new["enabled"], anchor_at, payload_enc, bool(reschedule), next_run_at, now,
             tenant_id, schedule_id),
        )  # fmt: skip
        details = {"fields": sorted(changed)}
        _audit(conn, tenant_id, actor, "job.schedule_updated", schedule_id, details, now)
    return sorted(changed)


def set_schedule_enabled(
    conn: Connection,
    tenant_id: UUID,
    schedule_id: UUID,
    enabled: bool,
    *,
    now: datetime,
    actor: Actor = JOBS_ACTOR,
) -> bool:
    """يعطّل الجدول أو يعيد تفعيله (من أول موعد بعد الآن). ``False`` إن لم يوجد للمستأجر."""
    return update_schedule(conn, tenant_id, schedule_id, now=now, actor=actor,
                           enabled=enabled) is not None  # fmt: skip


def fire_due(
    conn: Connection,
    registry: Registry,
    settings: JobSettings,
    *,
    now: datetime,
    licensing: LicenseStates,
) -> int:
    """يدرج مهام الجداول المستحقة لكل المستأجرين. يعيد عدد المهام المدرجة."""
    due = conn.execute(
        "SELECT tenant_id, id FROM audit.job_schedules_due(%s, %s)", (now, settings.due_batch)
    ).fetchall()
    return sum(_fire(conn, registry, settings, licensing, row[0], row[1], now) for row in due)


def _fire(
    conn: Connection,
    registry: Registry,
    settings: JobSettings,
    licensing: LicenseStates,
    tenant_id: UUID,
    schedule_id: UUID,
    now: datetime,
) -> int:
    with tenant_scope(conn, tenant_id):
        row = conn.execute(
            "SELECT job_type, payload_enc, cron, interval_seconds, anchor_at, catchup, next_run_at,"
            " timezone FROM audit.job_schedules WHERE tenant_id = %s AND id = %s AND enabled"
            " AND next_run_at <= %s FOR UPDATE SKIP LOCKED",
            (tenant_id, schedule_id, now),
        ).fetchone()
        if row is None:
            return 0  # عامل آخر يعالجه الآن، أو عالجه للتو
        job_type, blob, cron, interval_seconds, anchor_at, catchup, first, timezone = row
        zone = load_zone(timezone)
        keep = 1 if catchup == "latest" else settings.max_catchup_slots
        slots = missed_slots(cron, interval_seconds, anchor_at, first, now, keep, zone)
        created = 0
        try:
            payload = decrypt_json(conn, tenant_id, SCHEDULE_PAYLOAD_COLUMN, schedule_id, blob)
            registry.payload_json(job_type, payload)
            decision = job_decision(licensing, tenant_id, registry.get(job_type))
        except (JobError, CryptoError) as exc:  # نوع غير مسجل، أو حمولة لم تعد صالحة أو لا تُفك
            log.warning("جدول %s لم يُدرج موعده: %s", schedule_id, type(exc).__name__)
        else:
            if not decision.allowed and decision.license_state is None:
                # تعذّر القرار نفسه (OPA متوقف، أو مهلة، أو منح ناقصة؛ T-018d) لا حالة رخصة: لا يُدرج
                # ولا يُستهلك الموعد، فيُعاد في الدورة التالية (فشل مغلق لا تخطٍّ صامت).
                log.error("جدول %s لم يُدرج موعده: تعذّر القرار (%s)", schedule_id, decision.reason)
                return 0
            if not decision.allowed:
                log.info("جدول %s تخطى موعده بحالة الرخصة: %s", schedule_id, decision.license_state)
            for slot in slots if decision.allowed else ():
                created += enqueue(
                    conn, registry, settings, tenant_id, job_type, payload, now=now,
                    run_at=slot, idempotency_key=f"schedule:{schedule_id}:{slot.isoformat()}",
                    schedule_id=schedule_id,
                ).created  # fmt: skip
        conn.execute(
            "UPDATE audit.job_schedules SET next_run_at = %s, last_slot_at = %s, updated_at = %s"
            " WHERE tenant_id = %s AND id = %s",
            (next_slot(cron, interval_seconds, anchor_at, now, zone), slots[-1], now, tenant_id,
             schedule_id),
        )  # fmt: skip
    return created
