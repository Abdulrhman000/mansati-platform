"""بدء تشغيل مهمة وقراءته (T-421؛ DS-10.R007، DS-09.R003).

- **لا طابور ثانٍ:** التشغيل سجل، وكل خطوة مهمة واحدة في طابور ``audit``. الخطوة لا التشغيل وحدة
  الطابور لأن الانتظار والاستئناف والإلغاء (T-437) تقع بين خطوتين، ولأن إعادة خطوة لا تعيد ما قبلها.
- **الرفض قبل الكتابة:** ما فوق ``L2``، والوكيل الموقوف، واللقطة الناقصة تُرفض قبل لقطة أو مهمة،
  ويبقى ``run.refused`` في التدقيق برمزه.
- **تشغيل قائم واحد للمهمة** يفرضه فهرس القاعدة، و ``request_id`` يعيد التشغيل نفسه لمن أعاد طلبه.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from psycopg import errors

from app.audit.api import append
from app.shared.contracts import list_contracts, load_schema
from app.shared.tenancy import tenant_scope
from app.work import levels, snapshots, steps, store
from app.work.pipelines import PIPELINES, Pipeline, Pipelines
from app.work.service import RULES, Work, WorkRefused
from app.work.snapshots import AgentRefused, AgentSource, Capture

CONTRACTS = {"run", "run-step"}
ACTIONS = {"run.started", "run.refused", "run.finished"}


@dataclass(frozen=True)
class RunPorts:
    agents: AgentSource
    pipelines: Pipelines = field(default=PIPELINES)


@dataclass(frozen=True)
class RunRequest:
    request_id: UUID
    pipeline: str
    member: str | None = None
    autonomy: str | None = None


class RunRefused(WorkRefused):
    """رفض يُدقَّق: قرار على الوكيل أو مستواه أو نسخته، لا خطأ في الطلب."""

    def __init__(self, code: str, message: str, level: str | None = None) -> None:
        super().__init__(409, code, message)
        self.level = level


def wired() -> bool:
    return CONTRACTS <= set(list_contracts()) and ACTIONS <= set(
        load_schema("audit-event")["properties"]["action"]["enum"]
    )


def _allowed(level: str) -> None:
    if not levels.known(level):
        raise RunRefused("level_unreadable", "تعذّرت قراءة مستوى الوكيل، فلا يبدأ التشغيل")
    if level > levels.TOP:
        raise RunRefused("autonomy_above_limit",
                         f"لا يبدأ تشغيل فوق المستوى {levels.TOP}. اختر مستوى أدنى",
                         level)  # fmt: skip


@dataclass(frozen=True, kw_only=True)
class Runs(Work):
    ports: RunPorts

    @contextmanager
    def _scope(self) -> Iterator[None]:
        if not wired():
            raise WorkRefused(409, "contract_pending", "عقود التشغيل لم تُضم بعد")
        try:
            with super()._scope():
                yield
        except errors.UniqueViolation as exc:
            if exc.diag.constraint_name != "runs_one_active":
                raise
            raise _active() from exc

    def read(self, item: UUID) -> dict[str, Any]:
        with self._scope():
            place = store.run_place(self.conn, item, self.subject.user_id)
            self._require("run.read", "run", item, place)
            row = store.run_row(self.conn, item)
            assert row is not None  # noqa: S101 - _require رفض ما لا وجود له
            return store.run(self.conn, self.subject.tenant_id, row)

    def start(self, task: UUID, wanted: RunRequest) -> dict[str, Any]:
        with self._refusals("task", task, pipeline=wanted.pipeline), self._scope():
            return self._start(task, wanted)

    @contextmanager
    def _refusals(self, kind: str, item: UUID, **details: str) -> Iterator[None]:
        """يدقق ``RunRefused`` بعد تراجع معاملته."""
        try:
            yield
        except RunRefused as exc:
            with tenant_scope(self.conn, self.subject.tenant_id):
                append(self.conn, tenant_id=self.subject.tenant_id, action="run.refused",
                       actor=self._actor(), resource_type=kind, resource_id=str(item),
                       details={"code": exc.code, "level": exc.level, **details},
                       outcome="denied", now=self.clock())  # fmt: skip
            raise

    def _start(self, task: UUID, wanted: RunRequest) -> dict[str, Any]:
        tenant, now = self.subject.tenant_id, self.clock()
        project = self._task("run.start", task)
        if (again := self._repeated(task, wanted)) is not None:
            return again
        self._write(project)
        if (again := self._repeated(task, wanted)) is not None:  # الطلب نفسه سبقنا إلى القفل
            return again
        row = store.task_row(self.conn, task)
        if row["status"] != "assigned" or row["executor_kind"] != "agent":
            raise WorkRefused(409, "task_not_runnable", RULES["task_not_runnable"])
        if store.has_active_run(self.conn, task):
            raise _active()
        pipeline = self.ports.pipelines.latest(wanted.pipeline)
        if pipeline is None:
            raise WorkRefused(422, "unknown_pipeline", "لا مسار عمل بهذا الاسم")
        found, level, effective = self._agent(row["executor_agent_id"], pipeline, wanted)
        self._works_at(pipeline, effective)
        document = snapshots.document(found, pipeline, level, effective)
        item = uuid4()
        store.insert(self.conn, "runs", {
            "tenant_id": tenant, "id": item, "project_id": project, "task_id": task,
            "request_id": wanted.request_id, "started_by": self.subject.user_id,
            "started_at": now, "agent_kind": found.kind, "agent_id": found.agent_id,
            "agent_member": found.member, "agent_revision": found.revision,
            "pipeline_name": pipeline.name, "pipeline_version": pipeline.version,
            "pipeline_sha256": pipeline.sha256, "autonomy_requested": level,
            "autonomy_effective": effective,
            "snapshot_id": snapshots.keep(self.conn, tenant, document, now)})  # fmt: skip
        self._plan(item, pipeline, now)
        self._audit("run.started", item, task_id=str(task), agent_id=str(found.agent_id),
                    agent_kind=found.kind, agent_revision=found.revision,
                    pipeline=f"{pipeline.name}@{pipeline.version}", autonomy_requested=level,
                    autonomy_effective=effective)  # fmt: skip
        created = store.run_row(self.conn, item)
        assert created is not None  # noqa: S101 - كُتب الآن
        return store.run(self.conn, tenant, created)

    def _repeated(self, task: UUID, wanted: RunRequest) -> dict[str, Any] | None:
        row = store.run_of_request(self.conn, task, wanted.request_id)
        if row is None:
            return None
        if (
            row["pipeline_name"] != wanted.pipeline
            or wanted.autonomy not in (None, row["autonomy_requested"])
            or (row["agent_kind"] == "draft" and wanted.member not in (None, row["agent_member"]))
        ):
            raise WorkRefused(409, "request_reused", "معرّف الطلب مستعمل لتشغيل آخر")
        return store.run(self.conn, self.subject.tenant_id, row)

    def _agent(
        self, agent: UUID, pipeline: Pipeline, wanted: RunRequest
    ) -> tuple[Capture, str, str]:
        """الوكيل ومستواه المطلوب والفعلي. الفعلي أدنى المطلوب وسقوف الوكيل ومهاراته؛ ولا سقف
        للمهمة نفسها اليوم."""
        if wanted.autonomy is not None:
            _allowed(wanted.autonomy)
        try:
            found = self.ports.agents.capture(self.conn, self.subject, agent, wanted.member,
                                              pipeline.task_types)  # fmt: skip
        except AgentRefused as exc:
            raise RunRefused(exc.code, exc.message, wanted.autonomy) from exc
        level = wanted.autonomy or found.autonomy
        _allowed(level)
        if gone := snapshots.missing(found.parts):
            raise RunRefused("snapshot_incomplete",
                             f"لا يبدأ التشغيل ونسخة الوكيل ناقصة: {', '.join(gone)}",
                             level)  # fmt: skip
        if not levels.known(found.ceiling):
            raise RunRefused("level_unreadable", "تعذّرت قراءة مستوى الوكيل، فلا يبدأ التشغيل")
        return found, level, min(level, found.ceiling)

    @staticmethod
    def _works_at(pipeline: Pipeline, level: str) -> None:
        """يرفض مساراً لا تعمل منه خطوة بهذا المستوى: تشغيل كل خطواته متروكة لا نتيجة له."""
        if not levels.allows(level, pipeline.steps[0].needs):
            raise RunRefused("level_too_low",
                             f"لا خطوة في هذا المسار تعمل بالمستوى {level}، وهو مستوى هذا التشغيل",
                             level)  # fmt: skip
        if not levels.allows(level, pipeline.steps[-1].needs) and not levels.wired():
            raise WorkRefused(409, "contract_pending", "عقد الخطوة المتروكة لم يُضم بعد")

    def _plan(self, run: UUID, pipeline: Pipeline, now: datetime) -> None:
        tenant, first = self.subject.tenant_id, None
        for position, step in enumerate(pipeline.steps, 1):
            item = uuid4()
            store.insert(self.conn, "steps", {
                "tenant_id": tenant, "id": item, "run_id": run, "position": position,
                "name": step.name, "kind": step.kind, "needs": step.needs})  # fmt: skip
            first = first or item
        assert first is not None  # noqa: S101 - لا مسار بلا خطوات
        steps.enqueue(self.conn, tenant, run, first, now)


def _active() -> WorkRefused:
    return WorkRefused(409, "run_active", "للمهمة تشغيل قائم. انتظر انتهاءه، أو ألغه")
