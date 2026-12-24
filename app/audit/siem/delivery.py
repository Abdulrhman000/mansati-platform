"""الطابور والتسليم (C10، C13، T-210؛ CR-003 §1 و §6).

**الطابور هو السلسلة:** لا نسخة ثانية من الأحداث. ``audit.siem_state.position`` آخر ``seq`` أُرسل،
وما بعده ينتظر. فانقطاع الوجهة، مهما طال، لا يضيع حدثاً ولا يوقف كتابة التدقيق: الإرسال لا يمسك قفل
السلسلة، ولا يكتب فيها إلا بعد انتهائه من الشبكة.

**مرة على الأقل:** لا يتقدم الموضع إلا بعد التسليم. انقطاع بين التسليم وتثبيت الموضع يعيد الدفعة،
فيستقبلها SIEM مرتين بالمعرّف (``externalId``) والتسلسل (``cn1``) نفسيهما، ويُزال المكرر بهما. لا
نعد بمرة واحدة: syslog بلا تأكيد من التطبيق.

**المحاولة مهمة واحدة** في ``audit.jobs`` بمفتاح ``siem:<الجيل>:<رقم المحاولة>``، وفشل الوجهة حال
متوقعة تُسجل وتنجح مهمتها، فلا تنفد محاولات الطابور في انقطاع طويل. التراجع أسي، وبعد
``breaker_failures`` إخفاقات يُفتح القاطع: حدث واحد للتجربة كل ``backoff_max_seconds``.

**لا حلقة:** ``audit.siem_delivered`` و ``audit.siem_failed`` حدثان في السلسلة، فيجب أن يصلا، وإلا
رأى المستقبل فجوة. لكنهما **لا يطلقان إرسالاً**: يركبان مع أول حدث غيرهما. والأول يجمع كل ما سُلّم منذ
سابقه بحد أدنى للفاصل، والثاني عند فتح القاطع ثم كل ``failure_report_interval_seconds``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.audit.api import Actor, DeadJob, append
from app.audit.jobs import REGISTRY, JobContext, JobSettings, enqueue
from app.audit.jobs.registry import Registry
from app.audit.log import _row_to_event
from app.audit.siem.address import platform_endpoints
from app.audit.siem.destination import (
    DELIVERED,
    FAILED,
    OWN_ACTIONS,
    RESOURCE,
    destination,
    wired,
)
from app.audit.siem.message import message
from app.audit.siem.settings import SiemSettings
from app.audit.siem.transport import DeliveryFailed, Network, send
from app.shared.tenancy import Connection, tenant_scope

JOB_TYPE = "audit.siem_deliver"
ACTOR = Actor(type="system", id="audit.siem")
AIR_GAPPED = "air_gapped"
_SENDER = "SELECT pg_advisory_xact_lock(hashtextextended('siem-sender:' || %s::text, 0))"
_STATE = (
    "SELECT version, enabled, epoch, position, failures, circuit_open, failing_since,"
    " failure_reported_at, unreported_from, unreported_count, unreported_failures, reported_at"
    " FROM audit.siem_state"
)
_EVENTS = (
    "SELECT seq, id, tenant_id, occurred_at, actor, action, resource, outcome, details, prev_hash,"
    " hash FROM audit.events WHERE tenant_id = %s AND seq > %s ORDER BY seq LIMIT %s"
)
_WAITING = "SELECT 1 FROM audit.events WHERE tenant_id = %s AND seq > %s AND action <> ALL (%s)"

DeploymentOf = Callable[[UUID], str | None]


class NoPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")


class SiemNotConfigured(RuntimeError):  # noqa: N818 - اسم الحالة
    """العامل لم يهيئ التصدير بعد؛ المهمة تُعاد لاحقاً."""


@dataclass(frozen=True)
class State:
    version: int
    enabled: bool
    epoch: int
    position: int
    failures: int
    circuit_open: bool
    failing_since: datetime | None
    failure_reported_at: datetime | None
    unreported_from: int | None
    unreported_count: int
    unreported_failures: int
    reported_at: datetime | None


def _elapsed(since: datetime | None, now: datetime, seconds: int) -> bool:
    return since is None or now - since >= timedelta(seconds=seconds)


class Exporter:
    def __init__(self, settings: SiemSettings, deployment_of: DeploymentOf,
                 network: Network | None = None) -> None:  # fmt: skip
        self.settings, self._deployment_of = settings, deployment_of
        self._network = network or Network(denied=platform_endpoints)

    # --- الموزع ---

    def dispatch(self, conn: Connection, jobs: Registry, job_settings: JobSettings,
                 now: datetime) -> int:  # fmt: skip
        """يُدرج مهمة لكل جهة لها عمل الآن. إدراجان للمحاولة نفسها مهمة واحدة."""
        if not wired():
            return 0
        before = now - timedelta(seconds=self.settings.report_interval_seconds)
        with conn.transaction():
            due = conn.execute(
                "SELECT tenant_id FROM audit.siem_due(%s, %s, %s, %s)",
                (now, before, list(OWN_ACTIONS), self.settings.dispatch_batch),
            ).fetchall()
        created = 0
        for (tenant_id,) in due:
            with tenant_scope(conn, tenant_id):
                row = conn.execute("SELECT epoch, attempt_no FROM audit.siem_state").fetchone()
            if row is not None:
                created += enqueue(
                    conn, jobs, job_settings, tenant_id, JOB_TYPE, NoPayload(), now=now,
                    idempotency_key=f"siem:{row[0]}:{row[1]}",
                ).created  # fmt: skip
        return created

    # --- التسليم ---

    def deliver(self, ctx: JobContext) -> None:
        conn, tenant_id, now = ctx.conn, ctx.tenant_id, ctx.now
        # مرسل واحد لكل جهة: مهمة من جيل أقدم ما زالت ترسل تُنتظر، فلا يختلط ترتيبان.
        conn.execute(_SENDER, (tenant_id,))
        row = conn.execute(_STATE).fetchone()
        if row is None or not row[1]:
            return
        state = State(*row)
        waiting = conn.execute(_WAITING, (tenant_id, state.position, list(OWN_ACTIONS))).fetchone()
        if waiting is None:  # لا عمل إلا تقرير ما سُلّم
            self._advance(ctx, state, [])
            return
        rows = self._batch(conn, tenant_id, state)
        target = destination(conn, state.version).target(conn, tenant_id)
        internal = self._deployment_of(tenant_id) in (None, AIR_GAPPED)  # المجهول أشدّهما
        try:
            send(target, [body for _, body in rows], network=self._network, internal_only=internal,
                 connect_timeout=self.settings.connect_timeout_seconds,
                 total_timeout=self.settings.send_timeout_seconds)  # fmt: skip
        except DeliveryFailed as exc:
            self._failed(conn, tenant_id, state, exc.code, now)
            return
        self._advance(ctx, state, [seq for seq, _ in rows])

    def _batch(self, conn: Connection, tenant_id: UUID, state: State) -> list[tuple[int, bytes]]:
        limit = 1 if state.circuit_open else self.settings.batch_events
        found: list[tuple[int, bytes]] = []
        size = 0
        for row in conn.execute(_EVENTS, (tenant_id, state.position, limit)):
            body = message(_row_to_event(row), self.settings.max_message_bytes)
            size += len(body)
            if found and size > self.settings.batch_bytes:
                break
            found.append((int(row[0]), body))
        return found

    def _advance(self, ctx: JobContext, state: State, sent: Sequence[int]) -> None:
        """يقدّم الموضع إن لم يتغير الجيل أثناء الإرسال، ويكتب التقرير إن حان."""
        now = ctx.now
        count = state.unreported_count + len(sent)
        first = state.unreported_from or (sent[0] if sent else None)
        position = sent[-1] if sent else state.position
        recovered = bool(sent) and state.failing_since is not None
        report = count > 0 and (
            recovered or _elapsed(state.reported_at, now, self.settings.report_interval_seconds)
        )
        updated = ctx.conn.execute(
            "UPDATE audit.siem_state SET position = %s, attempt_no = attempt_no + 1,"
            " next_attempt_at = NULL, failures = CASE WHEN %s THEN 0 ELSE failures END,"
            " circuit_open = circuit_open AND NOT %s,"
            " failing_since = CASE WHEN %s THEN NULL ELSE failing_since END,"
            " last_delivered_at = CASE WHEN %s THEN %s ELSE last_delivered_at END,"
            " unreported_from = %s, unreported_count = %s, unreported_failures = %s,"
            " reported_at = CASE WHEN %s THEN %s ELSE reported_at END WHERE epoch = %s",
            (position, *[bool(sent)] * 4, now, None if report else first, 0 if report else count,
             0 if report else state.unreported_failures, report, now, state.epoch),
        ).rowcount  # fmt: skip
        if updated and report:
            append(ctx.conn, tenant_id=ctx.tenant_id, actor=ACTOR, action=DELIVERED,
                   resource_type=RESOURCE, resource_id=str(state.version), now=now,
                   details={"version": state.version, "from_seq": first, "to_seq": position,
                            "count": count, "failures": state.unreported_failures,
                            "failing_since": state.failing_since.isoformat()
                            if recovered and state.failing_since else None})  # fmt: skip

    def _failed(self, conn: Connection, tenant_id: UUID, state: State, code: str,
                now: datetime) -> None:  # fmt: skip
        failures = state.failures + 1
        opened = failures >= self.settings.breaker_failures
        report = opened and (
            not state.circuit_open
            or _elapsed(
                state.failure_reported_at, now, self.settings.failure_report_interval_seconds
            )
        )
        since = state.failing_since or now
        updated = conn.execute(
            "UPDATE audit.siem_state SET attempt_no = attempt_no + 1, failures = %s,"
            " circuit_open = %s, next_attempt_at = %s, failing_since = %s, last_error_code = %s,"
            " last_error_at = %s, unreported_failures = unreported_failures + 1,"
            " failure_reported_at = CASE WHEN %s THEN %s ELSE failure_reported_at END"
            " WHERE epoch = %s",
            (failures, opened, now + timedelta(seconds=self.settings.retry_after(failures)), since,
             code, now, report, now, state.epoch),
        ).rowcount  # fmt: skip
        if updated and report:
            append(conn, tenant_id=tenant_id, actor=ACTOR, action=FAILED, resource_type=RESOURCE,
                   resource_id=str(state.version), outcome="failure", now=now,
                   details={"version": state.version, "code": code, "failures": failures,
                            "failing_since": since.isoformat(),
                            "last_sent_seq": state.position})  # fmt: skip

    def on_dead(self, dead: DeadJob) -> None:
        """خطأ داخلي استنفد محاولات المهمة: يُسجل كفشل وينتظر، فلا يقف التصدير على مفتاحها."""
        row = dead.conn.execute(_STATE).fetchone()
        if row is not None:
            self._failed(dead.conn, dead.tenant_id, State(*row), "internal", dead.now)


_exporter: Exporter | None = None


def configure(exporter: Exporter | None) -> None:
    """يهيئ تصدير هذه العملية (``app/worker.py``)."""
    global _exporter
    _exporter = exporter


def _handle(ctx: JobContext, payload: NoPayload) -> None:
    if _exporter is None:
        raise SiemNotConfigured("تصدير SIEM غير مهيأ في العامل")
    _exporter.deliver(ctx)


def _dead(dead: DeadJob) -> None:
    exporter = _exporter or Exporter(SiemSettings.from_defaults(), lambda _: None)
    exporter.on_dead(dead)


def install(registry: Registry) -> None:
    """فئة ``export``: يستمر بعد انتهاء الرخصة كما يستمر التصدير (Q-71)، ويتأجل إن بطلت."""
    registry.register(JOB_TYPE, NoPayload, _handle, max_attempts=3, job_class="export",
                      on_dead=_dead)  # fmt: skip


def deployment_from(licensing: Any) -> DeploymentOf:
    """نمط النشر من الرخصة. رخصة لا تُقرأ أو لجهة أخرى: ``None``، ويُعامل كالمعزول."""

    def of(tenant_id: UUID) -> str | None:
        claims = licensing.status().claims
        if claims is None or claims.tenant_id != tenant_id:
            return None
        return str(claims.entitlement["deployment_mode"])

    return of


def step_from(
    licensing: Any, jobs: Registry, job_settings: JobSettings
) -> Callable[[Connection, datetime], int]:
    """يهيئ التصدير ويعيد خطوة العامل قبل الحجز."""
    exporter = Exporter(SiemSettings.from_defaults(), deployment_from(licensing))
    configure(exporter)
    return lambda conn, now: exporter.dispatch(conn, jobs, job_settings, now)


install(REGISTRY)
