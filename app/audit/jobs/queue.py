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

**الإيجار وتمديده (Q-70، T-024):** المهمة لا تُتم إلا والإيجار ساري؛ المعالج الذي يتجاوز إيجاره
يُعامل كمن فقد حجزه (``lease_lost``): تتراجع آثاره، ويعيد حجزها عامل بعد انتهاء الإيجار. المعالج
الطويل يستدعي ``ctx.extend_lease()`` دورياً (نبض) فيمد الإيجار ``jobs.lease_seconds`` من الآن، بسقف
إجمالي ``jobs.max_lease_seconds`` من لحظة الحجز. التمديد بعد انتهاء الإيجار أو بعد السقف، أو برمز
حجز لم يعد صالحاً، يرفع ``LeaseLost`` (fencing).

**dead والتدقيق (Q-73):** كل انتقال إلى ``dead`` يكتب ``job.dead_lettered`` مرة واحدة في معاملة
الانتقال نفسها: الفشل النهائي، واستنفاد المحاولات، وانتهاء إيجار آخر محاولة (``reap``، بدل 0012).

**أثر الموت على صاحب المهمة (T-118):** ``on_dead`` لنوع المهمة يُستدعى في معاملة الانتقال نفسها
لكل سبب، ومنه انتهاء الإيجار، ليُنهي حالة «جارٍ» بلا مهمة. إخفاقه لا يمنع الموت: يُسجل اسم خطئه وحده.
وكل محاولة فاشلة في سجل العامل باسم الخطأ وحده، بلا رسالته: قد تحمل محتوى.

**الرخصة (Q-71، T-014-cont):** قبل المعالج يُسأل ``authorize()`` بفئة النوع (``licence.py``)؛ الرفض
يعيد المهمة إلى ``queued`` بعد ``jobs.license_deferral_seconds`` دون احتساب المحاولة (``deferred``).

**الطابور (T-410):** ``queue`` من نوع المهمة، والعامل يحجز من طابوره وحده. العامل القائم ``main``.

**الحمولة مشفرة (DS-10.R031، T-024):** تُخزن في ``payload_enc`` بمفتاح بيانات المستأجر، والبيانات
المرتبطة المستأجر و ``audit.jobs.payload`` ومعرّف المهمة (app/shared/keyring.py). مفتاح idempotency
يبقى صريحاً لأنه قيد فريد، فلا يحمل بيانات حساسة: معرّف حدث أو موعد، لا محتوى.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import partial
from typing import Any, Literal
from uuid import UUID, uuid4

from pydantic import BaseModel

from app.audit.api import Actor, DeadJob, append
from app.audit.jobs.licence import LicenseStates, job_decision
from app.audit.jobs.registry import MAIN_QUEUE, JobContext, JobError, LeaseLost, Registry
from app.audit.jobs.settings import JobSettings
from app.shared.keyring import JOB_PAYLOAD_COLUMN, decrypt_json, encrypt_json
from app.shared.tenancy import Connection, tenant_scope

Clock = Callable[[], datetime]
Outcome = Literal["succeeded", "retry", "dead", "lease_lost", "deferred"]
_ERROR_MAX = 500
JOBS_ACTOR = Actor(type="system", id="audit.jobs")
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
            " max_attempts, run_at, schedule_id, created_at, queue)"
            " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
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
                registry.get(job_type).queue,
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
    claimed_at: datetime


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
        licensing: LicenseStates,
        clock: Clock = utc_now,
        queue: str = MAIN_QUEUE,
    ) -> None:
        self.queue = queue
        self.registry = registry
        self.settings = settings
        self.worker_id = worker_id
        self.licensing = licensing
        self.clock = clock

    def claim(self, conn: Connection) -> Claim | None:
        now = self.clock()
        row = conn.execute(
            "SELECT tenant_id, id, claim_token FROM audit.jobs_claim(%s, %s, %s, %s)",
            (self.worker_id, now, self.settings.lease_seconds, self.queue),
        ).fetchone()
        return None if row is None else Claim(row[0], row[1], row[2], now)

    def reap(self, conn: Connection) -> int:
        """ينقل إلى ``dead`` ما انتهى إيجار آخر محاولته (عامل مات)، بحدث تدقيق لكل مهمة."""
        now = self.clock()
        expired = conn.execute(
            "SELECT tenant_id, id FROM audit.jobs_expired(%s, %s)", (now, self.settings.due_batch)
        ).fetchall()
        reaped = 0
        for tenant_id, job_id in expired:
            with tenant_scope(conn, tenant_id):
                row = conn.execute(
                    "SELECT job_type, attempts, max_attempts FROM audit.jobs"
                    " WHERE tenant_id = %s AND id = %s AND status = 'running'"
                    " AND lease_until <= %s AND attempts >= max_attempts FOR UPDATE SKIP LOCKED",
                    (tenant_id, job_id, now),
                ).fetchone()
                if row is None:
                    continue  # عامل آخر نقلها للتو
                conn.execute(
                    "UPDATE audit.jobs SET status = 'dead', lease_until = NULL, claim_token = NULL,"
                    " finished_at = %s, last_error = 'lease_expired'"
                    " WHERE tenant_id = %s AND id = %s",
                    (now, tenant_id, job_id),
                )
                job_type, attempts, max_attempts = row
                self._dead_lettered(conn, tenant_id, job_id, job_type, attempts, max_attempts,
                                    "lease_expired")  # fmt: skip
                self._notify_owner(conn, tenant_id, job_id, job_type)
                log.warning("مهمة إلى dead: %s (%s، %d، lease_expired)", job_id, job_type, attempts)
                reaped += 1
        return reaped

    def run_once(self, conn: Connection) -> RunResult | None:
        """يحجز مهمة مستحقة واحدة من طابوره وينفذها. ``None`` إن لم تكن هناك مهمة."""
        if self.queue == MAIN_QUEUE:  # يدفن ميت كل طابور: قاعدة وحدها، ويعرف كل ``on_dead``
            self.reap(conn)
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
                decision = job_decision(self.licensing, claim.tenant_id, job_type)
                if not decision.allowed:  # الرخصة، أو تعذّر القرار نفسه (T-018d): تأجيل لا تخطٍّ
                    reason = decision.license_state
                    self._defer(conn, claim, f"license_{reason}" if reason else "policy_denied")
                    return RunResult(claim, "deferred")
                data = decrypt_json(conn, claim.tenant_id, JOB_PAYLOAD_COLUMN, claim.job_id, row[1])
                payload = job_type.validate(data)
                context = JobContext(
                    conn, claim.tenant_id, claim.job_id, row[0], row[2], self.clock(),
                    _extend=partial(self._extend_lease, conn, claim),
                )  # fmt: skip
                job_type.handler(context, payload)
                if not self._finish(conn, claim, "succeeded", None, require_lease=True):
                    raise LeaseLost("انتهى الإيجار قبل الإتمام")
            return RunResult(claim, "succeeded")
        except LeaseLost:  # آثار المعالج تراجعت مع المعاملة؛ لا يُكتب شيء
            return RunResult(claim, "lease_lost")
        except JobError as exc:  # نوع غير مسجل، أو حمولة لم تعد صالحة، أو فشل نهائي معلن
            return self._fail(conn, claim, exc, permanent=True)
        except Exception as exc:
            return self._fail(conn, claim, exc, permanent=False)

    def _defer(self, conn: Connection, claim: Claim, error: str) -> None:
        """تعود المهمة إلى الطابور بلا احتساب محاولة ولا فشل (القرار لا المعالج). ``error``:
        ``license_<الحالة>``، أو ``policy_denied`` إن تعذّر القرار نفسه (OPA متوقف مثلاً)."""
        retry_at = self.clock() + timedelta(seconds=self.settings.license_deferral_seconds)
        conn.execute(
            "UPDATE audit.jobs SET status = 'queued', attempts = attempts - 1, run_at = %s,"
            " lease_until = NULL, claim_token = NULL, locked_by = NULL, last_error = %s"
            " WHERE tenant_id = %s AND id = %s AND claim_token = %s",
            (retry_at, error, claim.tenant_id, claim.job_id, claim.token),
        )
        log.info("مهمة مؤجلة بقرار السياسة: %s (%s)", claim.job_id, error)

    def _extend_lease(self, conn: Connection, claim: Claim) -> datetime:
        """نبض المعالج: الإيجار ``lease_seconds`` من الآن بسقف ``max_lease_seconds`` من الحجز."""
        now = self.clock()
        limit = claim.claimed_at + timedelta(seconds=self.settings.max_lease_seconds)
        row = conn.execute(
            "UPDATE audit.jobs SET lease_until = %s"
            " WHERE tenant_id = %s AND id = %s AND claim_token = %s AND status = 'running'"
            " AND lease_until > %s RETURNING lease_until",
            (min(now + timedelta(seconds=self.settings.lease_seconds), limit),
             claim.tenant_id, claim.job_id, claim.token, now),
        ).fetchone()  # fmt: skip
        if row is None:
            raise LeaseLost("الإيجار انتهى أو بلغ سقفه أو فُقد الحجز")
        lease_until: datetime = row[0]
        return lease_until

    def _finish(
        self,
        conn: Connection,
        claim: Claim,
        status: str,
        error: str | None,
        *,
        require_lease: bool = False,
    ) -> bool:
        now = self.clock()
        return bool(
            conn.execute(
                "UPDATE audit.jobs SET status = %s, finished_at = %s, lease_until = NULL,"
                " claim_token = NULL, last_error = %s"
                " WHERE tenant_id = %s AND id = %s AND claim_token = %s"
                " AND (NOT %s OR lease_until > %s)",
                (status, now, error, claim.tenant_id, claim.job_id, claim.token, require_lease,
                 now),
            ).rowcount
        )  # fmt: skip

    def _notify_owner(self, conn: Connection, tenant_id: UUID, job_id: UUID, name: str) -> None:
        """``on_dead`` في نقطة حفظ: إخفاقه يُسجل، ولا يعيد مهمة ميتة إلى الحياة."""
        if name not in self.registry.names():
            return
        on_dead = self.registry.get(name).on_dead
        if on_dead is None:
            return
        try:
            with conn.transaction():
                row = conn.execute(
                    "SELECT payload_enc FROM audit.jobs WHERE tenant_id = %s AND id = %s",
                    (tenant_id, job_id),
                ).fetchone()
                assert row is not None  # noqa: S101 - المستدعي يقفل الصف
                payload = decrypt_json(conn, tenant_id, JOB_PAYLOAD_COLUMN, job_id, row[0])
                on_dead(DeadJob(conn, tenant_id, job_id, payload, self.clock()))
        except Exception as exc:
            log.error("تعذّر إغلاق طلب مهمة ميتة: %s (%s، %s)", job_id, name, type(exc).__name__)

    def _dead_lettered(
        self,
        conn: Connection,
        tenant_id: UUID,
        job_id: UUID,
        job_type: str,
        attempts: int,
        max_attempts: int,
        reason: str,
    ) -> None:
        """``job.dead_lettered`` (Q-73): النوع والمحاولات واسم السبب، بلا حمولة ولا رسالة خطأ."""
        details = {"job_type": job_type, "attempts": attempts, "max_attempts": max_attempts,
                   "reason": reason}  # fmt: skip
        append(conn, tenant_id=tenant_id, actor=JOBS_ACTOR, action="job.dead_lettered",
               resource_type="job", resource_id=str(job_id), details=details,
               now=self.clock())  # fmt: skip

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
                self._dead_lettered(conn, claim.tenant_id, claim.job_id, job_type, attempts,
                                    max_attempts, type(exc).__name__)  # fmt: skip
                self._notify_owner(conn, claim.tenant_id, claim.job_id, job_type)
                log.warning("مهمة إلى dead: %s (%s، %d، %s)", claim.job_id, job_type, attempts,
                            type(exc).__name__)  # fmt: skip
                return RunResult(claim, "dead")
            retry_at = self.clock() + timedelta(seconds=self.settings.backoff_seconds(attempts))
            conn.execute(
                "UPDATE audit.jobs SET status = 'queued', run_at = %s, lease_until = NULL,"
                " claim_token = NULL, last_error = %s"
                " WHERE tenant_id = %s AND id = %s AND claim_token = %s",
                (retry_at, error, claim.tenant_id, claim.job_id, claim.token),
            )
            log.warning("محاولة مهمة لم تنجح: %s (%s، %d، %s)", claim.job_id, job_type, attempts,
                        type(exc).__name__)  # fmt: skip
        return RunResult(claim, "retry")
