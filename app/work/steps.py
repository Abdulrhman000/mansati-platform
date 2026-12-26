"""تنفيذ خطوات التشغيل على طابور المهام: مهمة لكل خطوة (T-421؛ DS-10.R004).

المهمة تثبت نتيجة خطوتها وتدرج مهمة التالية في معاملة واحدة. والإيجار والإعادة و dead-letter
للطابور؛ فإن ماتت المهمة فشل التشغيل برمز ``step_error``. ورمز الفشل ثابت لا رسالة خطأ.

**قبل كل خطوة** تُفحص من جديد صلاحية من بدأ التشغيل: حسابه، وعضويته، ودوره، والوكيل، والمهمة.
وما تعذّر قراره (الرخصة، أو محرك السياسة) لا يُفشل التشغيل: المهمة تعود إلى الطابور.

**المستوى يُفرض هنا (T-435):** بعد آخر خطوة يسمح بها مستوى التشغيل تُترك البقية ``skipped`` ويكتمل.
ومستوى الوكيل يُقرأ من جديد قبل كل خطوة: إن انخفض عما بدأ به التشغيل، أو سقط تفويضه، توقف قبلها.

**بين خطوتين** يُنفذ طلب الإيقاف أو الإلغاء (T-437). والانتظار صف لا مهمة: تنتهي المهمة، فلا إيجار
ولا معاملة مفتوحة، والاستئناف يدرج مهمة جديدة بدور جديد (``turn``).
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import TYPE_CHECKING, Any, Protocol
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict

from app.audit.api import DeadJob, enqueue_job, register_job
from app.identity.api import load_grants, user_status
from app.policy.api import FAILURE_REASONS, Resource, Subject, authorize
from app.shared.config import load_defaults
from app.shared.tenancy import Connection
from app.work import levels, moves, store
from app.work.pipelines import (
    PersonNeeded,
    Pipeline,
    Reference,
    StepContext,
    StepFailed,
    StepResult,
    digest,
)
from app.work.snapshots import AgentRefused

if TYPE_CHECKING:
    from app.work.runs import RunPorts

JOB_TYPE = "work.run_step"
REMINDER = "work.wait_reminder"


class LicenseStates(Protocol):
    """``LicenseService.state_for`` من ``app.commercial.api``."""

    def state_for(self, tenant_id: UUID) -> Any: ...


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class StepPorts:
    runs: RunPorts
    licensing: LicenseStates
    clock: Callable[[], datetime] = utcnow


class StepPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: UUID
    step_id: UUID
    turn: int = 0


class ReminderPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    wait_id: UUID


class RunsNotConfigured(RuntimeError):
    """العامل لم يُهيأ بعد؛ المهمة تُعاد ولا تضيع."""


class DecisionPostponed(RuntimeError):
    """تعذّر قرار الصلاحية (الرخصة أو محرك السياسة)؛ المهمة تُعاد."""


_provider: Callable[[], StepPorts] | None = None


def configure(provider: Callable[[], StepPorts] | None) -> None:
    global _provider
    _provider = provider


def enqueue(conn: Connection, tenant: UUID, run: UUID, step: UUID, now: datetime,
            turn: int = 0) -> None:  # fmt: skip
    enqueue_job(conn, tenant, JOB_TYPE, StepPayload(run_id=run, step_id=step, turn=turn), now=now)


def handle(ctx: Any, payload: StepPayload) -> None:
    if _provider is None:
        raise RunsNotConfigured("تشغيل المهام غير مهيأ في العامل")
    _Execution(ctx, _provider()).perform(payload)


def dead(job: DeadJob) -> None:
    """المهمة ماتت بعد محاولاتها أو بعامل لم يعد: يُغلق التشغيل ولا يبقى «جارياً»."""
    payload = StepPayload.model_validate(job.payload)
    if (run := _current(job.conn, payload)) is not None:
        _fail_step(job.conn, payload.step_id, "step_error", job.now)
        moves.finish(job.conn, run, "step_error", job.now)


def remind(ctx: Any, payload: ReminderPayload) -> None:
    """سؤال تأخر جوابه: حدث واحد ووقته على السؤال. لا يغير التشغيل ولا يلغيه."""
    found = store.wait_row(ctx.conn, payload.wait_id)
    if found is None:
        return
    run = store.hold_run(ctx.conn, found["run_id"])  # الجواب يقفله أولاً أيضاً
    found = store.wait_row(ctx.conn, payload.wait_id)
    if found is None or run["status"] != "waiting" or found["answered_at"] or found["reminded_at"]:
        return
    store.update(ctx.conn, "run_waits", found["id"], {"reminded_at": ctx.now})
    moves.audit(ctx.conn, run, "run.wait_overdue", ctx.now, wait_id=str(found["id"]),
                step_id=str(found["step_id"]), for_user=_text(found["for_user"]))  # fmt: skip


register_job(JOB_TYPE, StepPayload, handle, on_dead=dead)
register_job(REMINDER, ReminderPayload, remind)


def _text(value: UUID | None) -> str | None:
    return None if value is None else str(value)


def _current(conn: Connection, payload: StepPayload) -> store.Row | None:
    """التشغيل إن كان يعمل وكانت المهمة من دوره الحالي."""
    run = store.run_row(conn, payload.run_id)
    live = run is not None and run["status"] == "running" and run["turn"] == payload.turn
    return run if live else None


def blocked(conn: Connection, ports: RunPorts, run: store.Row, licence: Any) -> str | None:
    """رمز ما يمنع التشغيل من خطوة أخرى، أو ``None``. الفحص نفسه قبل كل خطوة وعند كل استئناف:
    المسار كما بدأ، ثم حق من بدأ التشغيل الآن، والمهمة، والوكيل."""
    pipeline = ports.pipelines.get(run["pipeline_name"], run["pipeline_version"])
    if pipeline is None or pipeline.sha256 != run["pipeline_sha256"]:
        return "pipeline_changed"
    subject = _starter(conn, run, licence)
    if user_status(conn, subject.user_id) != "active":
        return "account_inactive"
    place = store.task_place(conn, run["task_id"], subject.user_id)
    if place is None:
        return "membership_lost"
    decision = authorize(subject, "run.start", Resource(
        "task", subject.tenant_id, str(run["task_id"]), project_role=place[1]))  # fmt: skip
    if not decision.allowed:
        if decision.license_state or decision.reason in FAILURE_REASONS.values():
            raise DecisionPostponed("قرار الصلاحية غير متاح الآن")
        return "role_lost"
    if store.task_row(conn, run["task_id"])["status"] != "assigned":
        return "task_closed"
    agent = (run["agent_kind"], run["agent_id"], run["agent_member"])
    return ports.agents.stopped(conn, subject, *agent) or _lowered(conn, ports, run, subject, agent)


def _lowered(conn: Connection, ports: RunPorts, run: store.Row, subject: Subject,
             agent: tuple[str, UUID, str | None]) -> str | None:  # fmt: skip
    """رمز سقوط المستوى الذي بدأ به التشغيل. مستوى لا يُقرأ كمستوى انخفض."""
    try:
        now = ports.agents.ceiling(conn, subject, *agent)
    except AgentRefused as exc:
        return exc.code
    held = levels.known(now) and now >= run["autonomy_effective"]
    return None if held else "autonomy_lowered"


def _starter(conn: Connection, run: store.Row, licence: Any) -> Subject:
    user = run["started_by"]
    return Subject(user, run["tenant_id"], load_grants(conn, user), licence)


@dataclass(frozen=True)
class _Execution:
    job: Any
    ports: StepPorts

    def perform(self, payload: StepPayload) -> None:
        conn, now = self.job.conn, self.job.now
        if _current(conn, payload) is None:
            return
        store.hold_step(conn, payload.step_id)
        run = _current(conn, payload)  # إيقاف سبقنا إلى قفل الخطوة
        rows = store.step_rows(conn, payload.run_id)
        index = next(i for i, r in enumerate(rows) if r["id"] == payload.step_id)
        if run is None or rows[index]["status"] != "pending":
            return
        if run["stop_request"] is not None:  # وصل الطلب ثم ماتت محاولة الخطوة قبل أن تنفذه
            self._stop(store.hold_run(conn, run["id"]), now)
            return
        licence = self.ports.licensing.state_for(self.job.tenant_id)
        if (reason := blocked(conn, self.ports.runs, run, licence)) is not None:
            moves.finish(conn, run, reason, now)
            return
        if not levels.allows(run["autonomy_effective"], rows[index]["needs"]):
            moves.finish(conn, run, "step_above_level", now)  # مهمة لم يدرجها هذا المنفذ
            return
        pipeline = self.ports.runs.pipelines.get(run["pipeline_name"], run["pipeline_version"])
        assert pipeline is not None  # noqa: S101 - blocked() فحصه
        self._execute(run, rows, index, pipeline, _starter(conn, run, licence))

    def _stop(self, run: store.Row, now: datetime) -> None:
        (moves.cancel if run["stop_request"] == "cancel" else moves.pause)(self.job.conn, run, now)

    def _execute(self, run: store.Row, rows: list[store.Row], index: int, pipeline: Pipeline,
                 subject: Subject) -> None:  # fmt: skip
        conn, tenant, started = self.job.conn, self.job.tenant_id, self.job.now
        step, before = pipeline.steps[index], rows[index - 1] if index else None
        task = store.task_texts(conn, tenant, run["task_id"])
        inputs = ((Reference("task", run["task_id"], digest(task)),) if before is None else
                  tuple(Reference(o["type"], UUID(o["id"]), o["sha256"])
                        for o in before["outputs"]))  # fmt: skip
        context = StepContext(
            conn=conn, subject=subject, project_id=run["project_id"], task_id=run["task_id"],
            run_id=run["id"], step_id=rows[index]["id"], attempt=self.job.attempt,
            autonomy=run["autonomy_effective"], now=started,
            snapshot=store.snapshot(conn, tenant, run["snapshot_id"])[1], task=task,
            inputs=inputs, heartbeat=self.job.extend_lease,
            previous=None if before is None else store.step_data(conn, tenant, before),
            answers=store.answers(conn, tenant, rows[index]["id"]),
        )  # fmt: skip
        done = {"attempt": self.job.attempt, "started_at": started,
                "inputs": Jsonb([r.document() for r in inputs])}  # fmt: skip
        try:
            with conn.transaction():  # ما كتبته الخطوة الفاشلة يتراجع وحده
                result = step.handler(context)
        except PersonNeeded as exc:
            if (code := self._ask(run, context, exc)) is not None:
                self._fail(run, context.step_id, code, done)
            return
        except StepFailed as exc:
            self._fail(run, context.step_id, exc.code, done)
            return
        ended = self.ports.clock()
        store.update(conn, "steps", context.step_id, {
            **done, "finished_at": ended, "status": "succeeded",
            **self._outputs(context.step_id, result)})  # fmt: skip
        run = store.hold_run(conn, run["id"])  # طلب وصل أثناء الخطوة يُقرأ هنا، وبعده لا تبدأ تالية
        rest = rows[index + 1 :]
        last = not rest or not levels.allows(run["autonomy_effective"], rest[0]["needs"])
        if run["stop_request"] == "cancel" or (run["stop_request"] and not last):
            self._stop(run, ended)
        elif last:
            for row in rest:  # حاجة الخطوات لا تنقص على طول المسار، فالبقية كلها فوق المستوى
                store.update(conn, "steps", row["id"], {
                    "status": "skipped", "reason": levels.SKIPPED,
                    "finished_at": ended})  # fmt: skip
            moves.finish(conn, run, None, ended)
        else:
            enqueue(conn, tenant, run["id"], rows[index + 1]["id"], ended, run["turn"])

    def _fail(self, run: store.Row, step: UUID, code: str, done: dict[str, Any]) -> None:
        ended = self.ports.clock()
        _fail_step(self.job.conn, step, code, ended, **done)
        moves.finish(self.job.conn, store.hold_run(self.job.conn, run["id"]), code, ended)

    def _ask(self, run: store.Row, ctx: StepContext, need: PersonNeeded) -> str | None:
        """يحفظ السؤال ويقف التشغيل، أو يعيد رمز سؤال لا يصح. الخطوة تبقى ``pending``."""
        conn, tenant, now = ctx.conn, run["tenant_id"], self.ports.clock()
        run = store.hold_run(conn, run["id"])
        if run["stop_request"] == "cancel":
            self._stop(run, now)
            return None
        if not moves.wired():
            return "contract_pending"
        if need.key in ctx.answers:
            return "question_repeated"
        if need.for_user and store.project_role(conn, ctx.project_id, need.for_user) is None:
            return "answerer_not_member"
        item, hours = uuid4(), load_defaults()["work.waits.remind_after_hours"].value
        due = now + timedelta(hours=float(hours))
        store.insert(conn, "run_waits", {
            "tenant_id": tenant, "id": item, "run_id": run["id"], "step_id": ctx.step_id,
            "key": need.key, "for_user": need.for_user, "asked_at": now, "remind_at": due,
            **store.sealed(conn, tenant, "run_waits", item,
                           {"question": need.question})})  # fmt: skip
        moves.audit(conn, run, "run.wait_opened", now, wait_id=str(item),
                    step_id=str(ctx.step_id), for_user=_text(need.for_user))  # fmt: skip
        if run["stop_request"]:
            self._stop(run, now)
        else:
            moves.wait(conn, run)
        enqueue_job(conn, tenant, REMINDER, ReminderPayload(wait_id=item), now=now, run_at=due)
        return None

    def _outputs(self, step: UUID, result: StepResult) -> dict[str, Any]:
        outputs, sealed = list(result.outputs), {}
        if result.data is not None:
            outputs.append(Reference("work_step", step, digest(result.data)))
            text = json.dumps(result.data, ensure_ascii=False)
            sealed = store.sealed(self.job.conn, self.job.tenant_id, "steps", step,
                                  {"output": text})  # fmt: skip
        return {"outputs": Jsonb([o.document() for o in outputs]), **sealed}


def _fail_step(conn: Connection, step: UUID, code: str, now: datetime, **values: Any) -> None:
    store.update(conn, "steps", step, {"finished_at": now, **values, "status": "failed",
                                       "reason": code})  # fmt: skip
