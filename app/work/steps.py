"""تنفيذ خطوات التشغيل على طابور المهام: مهمة لكل خطوة (T-421؛ DS-10.R004).

المهمة تثبت نتيجة خطوتها وتدرج مهمة التالية في معاملة واحدة. والإيجار والإعادة و dead-letter
للطابور؛ فإن ماتت المهمة فشل التشغيل برمز ``step_error``. ورمز الفشل ثابت لا رسالة خطأ.

**قبل كل خطوة** تُفحص من جديد صلاحية من بدأ التشغيل: حسابه، وعضويته، ودوره، والوكيل، والمهمة.
وما تعذّر قراره (الرخصة، أو محرك السياسة) لا يُفشل التشغيل: المهمة تعود إلى الطابور.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, Protocol
from uuid import UUID

from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict

from app.audit.api import Actor, DeadJob, append, enqueue_job, register_job
from app.identity.api import load_grants, user_status
from app.policy.api import FAILURE_REASONS, Resource, Subject, authorize
from app.shared.tenancy import Connection
from app.work import store
from app.work.pipelines import Pipeline, Reference, StepContext, StepFailed, StepResult, digest

if TYPE_CHECKING:
    from app.work.runs import RunPorts

JOB_TYPE = "work.run_step"
ACTOR = Actor(type="system", id="work.runs")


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


class RunsNotConfigured(RuntimeError):
    """العامل لم يُهيأ بعد؛ المهمة تُعاد ولا تضيع."""


class DecisionPostponed(RuntimeError):
    """تعذّر قرار الصلاحية (الرخصة أو محرك السياسة)؛ المهمة تُعاد."""


_provider: Callable[[], StepPorts] | None = None


def configure(provider: Callable[[], StepPorts] | None) -> None:
    global _provider
    _provider = provider


def enqueue(conn: Connection, tenant: UUID, run: UUID, step: UUID, now: datetime) -> None:
    enqueue_job(conn, tenant, JOB_TYPE, StepPayload(run_id=run, step_id=step), now=now)


def handle(ctx: Any, payload: StepPayload) -> None:
    if _provider is None:
        raise RunsNotConfigured("تشغيل المهام غير مهيأ في العامل")
    _Execution(ctx, _provider()).perform(payload)


def dead(job: DeadJob) -> None:
    """المهمة ماتت بعد محاولاتها أو بعامل لم يعد: يُغلق التشغيل ولا يبقى «جارياً»."""
    run = store.run_row(job.conn, UUID(job.payload["run_id"]))
    if run is not None and run["status"] == "running":
        _fail_step(job.conn, UUID(job.payload["step_id"]), "step_error", job.now)
        _finish(job.conn, job.tenant_id, run, "step_error", job.now)


register_job(JOB_TYPE, StepPayload, handle, on_dead=dead)


@dataclass(frozen=True)
class _Execution:
    job: Any
    ports: StepPorts

    def perform(self, payload: StepPayload) -> None:
        conn, tenant = self.job.conn, self.job.tenant_id
        run = store.run_row(conn, payload.run_id)
        if run is None or run["status"] != "running":
            return
        rows = store.step_rows(conn, run["id"])
        index = next(i for i, r in enumerate(rows) if r["id"] == payload.step_id)
        if rows[index]["status"] != "pending":
            return
        pipeline = self.ports.runs.pipelines.get(run["pipeline_name"], run["pipeline_version"])
        if pipeline is None or pipeline.sha256 != run["pipeline_sha256"]:
            _finish(conn, tenant, run, "pipeline_changed", self.job.now)
            return
        subject = Subject(run["started_by"], tenant, load_grants(conn, run["started_by"]),
                          self.ports.licensing.state_for(tenant))  # fmt: skip
        if (reason := self._stopped(run, subject)) is not None:
            _finish(conn, tenant, run, reason, self.job.now)
            return
        self._execute(run, rows, index, pipeline, subject)

    def _stopped(self, run: store.Row, subject: Subject) -> str | None:
        """ما يمنع الخطوة التالية، أو ``None``. الخطوة تبقى ``pending``: لم تُنفذ."""
        conn = self.job.conn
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
        return self.ports.runs.agents.stopped(conn, subject, run["agent_kind"], run["agent_id"],
                                              run["agent_member"])  # fmt: skip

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
        )  # fmt: skip
        done = {"attempt": self.job.attempt, "started_at": started,
                "inputs": Jsonb([r.document() for r in inputs])}  # fmt: skip
        try:
            with conn.transaction():  # ما كتبته الخطوة الفاشلة يتراجع وحده
                result = step.handler(context)
        except StepFailed as exc:
            ended = self.ports.clock()
            _fail_step(conn, context.step_id, exc.code, ended, **done)
            _finish(conn, tenant, run, exc.code, ended)
            return
        ended = self.ports.clock()
        store.update(conn, "steps", context.step_id, {
            **done, "finished_at": ended, "status": "succeeded",
            **self._outputs(context.step_id, result)})  # fmt: skip
        if index + 1 < len(rows):
            enqueue(conn, tenant, run["id"], rows[index + 1]["id"], ended)
        else:
            _finish(conn, tenant, run, None, ended)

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


def _finish(conn: Connection, tenant: UUID, run: store.Row, reason: str | None,
            now: datetime) -> None:  # fmt: skip
    status = "succeeded" if reason is None else "failed"
    store.update(conn, "runs", run["id"], {"status": status, "reason": reason,
                                           "finished_at": now})  # fmt: skip
    append(conn, tenant_id=tenant, actor=ACTOR, action="run.finished", resource_type="run",
           resource_id=str(run["id"]), now=now,
           details={"task_id": str(run["task_id"]), "status": status, "reason": reason,
                    "started_by": str(run["started_by"])})  # fmt: skip
