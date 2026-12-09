"""الإدراج والحجز والتنفيذ (C13، DS-10.R004، DS-10.R007، DS-10.R031؛ T-008c).

دورة المهمة: ``queued`` ← (حجز) ``running`` ← ``succeeded``، أو عند الفشل ``queued`` من جديد بعد
تراجع أسي، أو ``dead`` بعد استنفاد المحاولات أو لفشل نهائي.

ضمانات التنفيذ:
- **لا تنفيذ مزدوج:** الحجز بـ ``FOR UPDATE SKIP LOCKED`` (migrations/0012)، والتنفيذ يقفل صف المهمة
  طوال المعالج، فلا يحجزها عامل آخر ما دام المنفذ حياً ولو تجاوز إيجاره.
- **الاستئناف بعد إعادة التشغيل:** عامل مات بعد الحجز أو أثناء التنفيذ يُسقط اتصاله فيزول القفل
  وتتراجع آثاره؛ بعد انتهاء الإيجار يحجزها عامل آخر وينفذها من جديد.
- **رمز الحجز (fencing):** كل حجز يولّد ``claim_token``؛ الإتمام والفشل يشترطانه، فعامل فقد حجزه
  لا يكتب فوق حجز أحدث.

**الحمولة مشفرة (DS-10.R031، T-024):** تُخزن في ``payload_enc`` بمفتاح بيانات المستأجر، والبيانات
المرتبطة المستأجر و ``audit.jobs.payload`` ومعرّف المهمة (app/shared/keyring.py). مفتاح idempotency
يبقى صريحاً لأنه قيد فريد، فلا يحمل بيانات حساسة: معرّف حدث أو موعد، لا محتوى.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel

from app.audit.jobs.registry import JobContext, JobError, Registry
from app.audit.jobs.settings import JobSettings
from app.shared.keyring import JOB_PAYLOAD_COLUMN, decrypt_json, encrypt_json
from app.shared.tenancy import Connection, tenant_scope

Clock = Callable[[], datetime]
Outcome = Literal["succeeded", "retry", "dead", "lease_lost"]
_ERROR_MAX = 500
log = logging.getLogger(__name__)


def utc_now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Enqueued:
    job_id: UUID
    created: bool
    """``False`` إن وُجدت مهمة بمفتاح idempotency نفسه فأُعيد معرّفها دون إدراج."""


def enqueue(
    conn: Connection,
    registry: Registry,
    settings: JobSettings,
    tenant_id: UUID,
    job_type: str,
    payload: Mapping[str, Any] | BaseModel,
    *,
    now: datetime,
    run_at: datetime | None = None,
    idempotency_key: str | None = None,
    schedule_id: UUID | None = None,
) -> Enqueued:
    """يُدرج مهمة للمستأجر بعد التحقق من حمولتها. داخل معاملة المستدعي إن وُجدت (Outbox).

    ``idempotency_key`` يُخزن صريحاً: معرّف حدث أو موعد، لا بيانات حساسة.
    """
    data = registry.payload_json(job_type, payload)
    max_attempts = registry.get(job_type).max_attempts or settings.max_attempts
    job_id = uuid4()
    with tenant_scope(conn, tenant_id):
        row = conn.execute(
            "INSERT INTO audit.jobs (tenant_id, id, job_type, payload_enc, idempotency_key,"
            " max_attempts, run_at, schedule_id, created_at)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)"
            " ON CONFLICT (tenant_id, idempotency_key) DO NOTHING RETURNING id",
            (
                tenant_id,
                job_id,
                job_type,
                encrypt_json(conn, tenant_id, JOB_PAYLOAD_COLUMN, job_id, data),
                idempotency_key,
                max_attempts,
                run_at or now,
                schedule_id,
                now,
            ),
        ).fetchone()
        if row is not None:
            return Enqueued(row[0], True)
        existing = conn.execute(
            "SELECT id FROM audit.jobs WHERE tenant_id = %s AND idempotency_key = %s",
            (tenant_id, idempotency_key),
        ).fetchone()
    assert existing is not None  # noqa: S101 - التعارض لا يقع إلا مع صف قائم للمستأجر نفسه
    return Enqueued(existing[0], False)


@dataclass(frozen=True)
class Claim:
    tenant_id: UUID
    job_id: UUID
    token: UUID


@dataclass(frozen=True)
class RunResult:
    claim: Claim
    outcome: Outcome


def _describe(exc: BaseException) -> str:
    """وصف الخطأ المخزن: رسالة أخطاء المهام وحدها؛ غيرها اسم الصنف فقط كي لا يُخزَّن سر أو بيانات."""
    text = f"{type(exc).__name__}: {exc}" if isinstance(exc, JobError) else type(exc).__name__
    return text[:_ERROR_MAX]


class JobRunner:
    def __init__(
        self,
        registry: Registry,
        settings: JobSettings,
        *,
        worker_id: str,
        clock: Clock = utc_now,
    ) -> None:
        self.registry = registry
        self.settings = settings
        self.worker_id = worker_id
        self.clock = clock

    def claim(self, conn: Connection) -> Claim | None:
        row = conn.execute(
            "SELECT tenant_id, id, claim_token FROM audit.jobs_claim(%s, %s, %s)",
            (self.worker_id, self.clock(), self.settings.lease_seconds),
        ).fetchone()
        return None if row is None else Claim(row[0], row[1], row[2])

    def run_once(self, conn: Connection) -> RunResult | None:
        """يحجز مهمة مستحقة واحدة وينفذها. ``None`` إن لم تكن هناك مهمة."""
        claim = self.claim(conn)
        return None if claim is None else self.execute(conn, claim)

    def execute(self, conn: Connection, claim: Claim) -> RunResult:
        try:
            with tenant_scope(conn, claim.tenant_id):
                # يحدّ كل جملة SQL في المعالج بمدة الإيجار.
                conn.execute(
                    "SELECT set_config('statement_timeout', %s, true)",
                    (str(self.settings.lease_seconds * 1000),),
                )
                row = conn.execute(
                    "SELECT job_type, payload_enc, attempts FROM audit.jobs"
                    " WHERE tenant_id = %s AND id = %s AND claim_token = %s AND status = 'running'"
                    " FOR UPDATE",
                    (claim.tenant_id, claim.job_id, claim.token),
                ).fetchone()
                if row is None:
                    return RunResult(claim, "lease_lost")
                job_type = self.registry.get(row[0])
                data = decrypt_json(conn, claim.tenant_id, JOB_PAYLOAD_COLUMN, claim.job_id, row[1])
                payload = job_type.validate(data)
                context = JobContext(
                    conn, claim.tenant_id, claim.job_id, row[0], row[2], self.clock()
                )
                job_type.handler(context, payload)
                self._finish(conn, claim, "succeeded", None)
            return RunResult(claim, "succeeded")
        except JobError as exc:  # نوع غير مسجل، أو حمولة لم تعد صالحة، أو فشل نهائي معلن
            return self._fail(conn, claim, exc, permanent=True)
        except Exception as exc:
            return self._fail(conn, claim, exc, permanent=False)

    def _finish(self, conn: Connection, claim: Claim, status: str, error: str | None) -> None:
        conn.execute(
            "UPDATE audit.jobs SET status = %s, finished_at = %s, lease_until = NULL,"
            " claim_token = NULL, last_error = %s"
            " WHERE tenant_id = %s AND id = %s AND claim_token = %s",
            (status, self.clock(), error, claim.tenant_id, claim.job_id, claim.token),
        )

    def _fail(
        self, conn: Connection, claim: Claim, exc: Exception, *, permanent: bool
    ) -> RunResult:
        if conn.closed or conn.broken:
            raise exc  # الاتصال سقط: لا يُكتب شيء، والإيجار يعيد المهمة لعامل آخر
        error = _describe(exc)
        with tenant_scope(conn, claim.tenant_id):
            row = conn.execute(
                "SELECT attempts, max_attempts, job_type FROM audit.jobs"
                " WHERE tenant_id = %s AND id = %s AND claim_token = %s AND status = 'running'"
                " FOR UPDATE",
                (claim.tenant_id, claim.job_id, claim.token),
            ).fetchone()
            if row is None:
                return RunResult(claim, "lease_lost")
            attempts, max_attempts, job_type = row
            if permanent or attempts >= max_attempts:
                self._finish(conn, claim, "dead", error)
                log.warning("مهمة إلى dead: %s (%s، %d)", claim.job_id, job_type, attempts)
                return RunResult(claim, "dead")
            retry_at = self.clock() + timedelta(seconds=self.settings.backoff_seconds(attempts))
            conn.execute(
                "UPDATE audit.jobs SET status = 'queued', run_at = %s, lease_until = NULL,"
                " claim_token = NULL, last_error = %s"
                " WHERE tenant_id = %s AND id = %s AND claim_token = %s",
                (retry_at, error, claim.tenant_id, claim.job_id, claim.token),
            )
        return RunResult(claim, "retry")
