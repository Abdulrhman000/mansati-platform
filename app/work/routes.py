"""``/projects`` و ``/tasks`` (T-420) و ``/runs`` (T-421، T-437) و ``/artifacts`` (T-426).
الصلاحية والتدقيق في ``service.py`` و ``runs.py`` و ``control.py`` و ``artifacts.py``، وهنا شكل
الطلب والرد.

- لا عدد إجمالي في قائمة، والمؤشر معرّف آخر صف في الصفحة.
- لا مسار حذف: المشروع يؤرشف، والمهمة تُلغى، والحذف لفئة الاحتفاظ وخروج الجهة.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import Annotated, Any, Literal, Self
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.identity.api import ConnDep, SubjectDep, client_ip, now
from app.policy.api import PermissionDenied, Subject, denial_detail
from app.shared.config import load_defaults
from app.shared.tenancy import Connection
from app.work.artifacts import Artifacts
from app.work.control import Control
from app.work.runs import RunPorts, RunRequest, Runs
from app.work.service import Page, Work, WorkRefused

router = APIRouter(tags=["work"])
Title = Annotated[str, Field(min_length=1, max_length=200, pattern=r"\S")]
Goal = Annotated[str, Field(min_length=1, max_length=4000, pattern=r"\S")]
RequestText = Annotated[str, Field(min_length=1, max_length=20000, pattern=r"\S")]
Dependencies = Annotated[set[UUID], Field(max_length=100)]
Limit = Annotated[int | None, Query(ge=1)]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ProjectBody(Body):
    name: Title
    goal: Goal | None = None


class Executor(Body):
    kind: Literal["human", "agent"]
    user_id: UUID | None = None
    agent_id: UUID | None = None

    @model_validator(mode="after")
    def _matches_its_kind(self) -> Self:
        if (self.agent_id if self.kind == "human" else self.user_id) is not None:
            raise ValueError("مرجع المنفذ يخالف نوعه")
        return self


class TaskBody(Body):
    title: Title
    request: RequestText
    goal: Goal | None = None
    owner_id: UUID | None = None
    """من ينشئها إن غاب."""
    executor: Executor | None = None
    """مالكها إن غاب."""
    depends_on: Dependencies = Field(default_factory=set)


class Change(Body):
    """تعديل جزئي: ما لم يُذكر يبقى، و ``goal`` وحده يُمحى بقيمة ``null``."""

    @model_validator(mode="after")
    def _says_something(self) -> Self:
        empty = {n for n in self.model_fields_set if getattr(self, n) is None and n != "goal"}
        if not self.model_fields_set or empty:
            raise ValueError("اذكر حقلاً واحداً على الأقل بقيمة")
        return self


class ProjectChange(Change):
    name: Title | None = None
    goal: Goal | None = None
    status: Literal["active", "archived"] | None = None


class TaskChange(Change):
    title: Title | None = None
    request: RequestText | None = None
    goal: Goal | None = None
    owner_id: UUID | None = None
    executor: Executor | None = None
    depends_on: Dependencies | None = None


class MemberBody(Body):
    role: Literal["owner", "member"]


class MoveBody(Body):
    to: Literal["assigned", "completed", "cancelled"]


class RunBody(Body):
    request_id: UUID
    """يولّده الطالب: إعادة الطلب به تعيد التشغيل نفسه."""
    pipeline: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_.]{0,63}$")]
    member: Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")] | None = None
    """عضو المسودة، إن كان منفذ المهمة مسودة فرقة بأكثر من عضو."""
    autonomy: Literal["L0", "L1", "L2", "L3", "L4"] | None = None
    """المستوى المطلوب؛ مستوى الوكيل المعلن إن غاب."""


class AnswerBody(Body):
    answer: Goal


@contextmanager
def _http() -> Iterator[None]:
    try:
        yield
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except WorkRefused as exc:
        raise HTTPException(exc.status, {"code": exc.code, "message": exc.message}) from exc


def _run[T](request: Request, subject: Subject, conn: Connection, work: Callable[[Work], T]) -> T:
    with _http():
        return work(Work(conn, subject, now, request.app.state.source_names, client_ip(request)))


def _runs(request: Request, subject: Subject, conn: Connection) -> Runs:
    ports: RunPorts = request.app.state.runs
    return Runs(conn, subject, now, request.app.state.source_names, client_ip(request),
                ports=ports)  # fmt: skip


def _control(request: Request, subject: Subject, conn: Connection) -> Control:
    ports: RunPorts = request.app.state.runs
    return Control(conn, subject, now, request.app.state.source_names, client_ip(request),
                   ports=ports)  # fmt: skip


def _size(limit: int | None) -> int:
    settings = load_defaults()
    top = int(settings["work.api.page_max"].value)
    if limit is not None and limit > top:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, {
            "code": "page_too_large", "message": f"حجم الصفحة أكبر من السقف {top}"})  # fmt: skip
    return limit or int(settings["work.api.page_default"].value)


def _listed(page: Page) -> dict[str, Any]:
    return {"items": page.items, "next_cursor": page.next_cursor}


@router.post("/projects", status_code=status.HTTP_201_CREATED)
def create_project(
    request: Request, subject: SubjectDep, conn: ConnDep, body: ProjectBody
) -> dict[str, Any]:
    return _run(request, subject, conn, lambda w: w.create_project(body.name, body.goal))


@router.get("/projects")
def list_projects(request: Request, subject: SubjectDep, conn: ConnDep,
                  cursor: UUID | None = None, limit: Limit = None) -> dict[str, Any]:  # fmt: skip
    size = _size(limit)
    return _listed(_run(request, subject, conn, lambda w: w.projects(cursor, size)))


@router.get("/projects/{project_id}")
def read_project(
    project_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    return _run(request, subject, conn, lambda w: w.project(project_id))


@router.patch("/projects/{project_id}")
def change_project(project_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep,
                   body: ProjectChange) -> dict[str, Any]:  # fmt: skip
    changes = body.model_dump(exclude_unset=True)
    return _run(request, subject, conn, lambda w: w.update_project(project_id, changes))


@router.put("/projects/{project_id}/members/{user_id}")
def put_member(project_id: UUID, user_id: UUID, request: Request, subject: SubjectDep,
               conn: ConnDep, body: MemberBody) -> dict[str, Any] | None:  # fmt: skip
    return _run(request, subject, conn, lambda w: w.set_member(project_id, user_id, body.role))


@router.delete("/projects/{project_id}/members/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(project_id: UUID, user_id: UUID, request: Request, subject: SubjectDep,
                  conn: ConnDep) -> None:  # fmt: skip
    _run(request, subject, conn, lambda w: w.set_member(project_id, user_id, None))


@router.get("/projects/{project_id}/sources")
def list_sources(
    project_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    return {"items": _run(request, subject, conn, lambda w: w.sources(project_id))}


@router.put("/projects/{project_id}/sources/{source_id}")
def link_source(project_id: UUID, source_id: UUID, request: Request, subject: SubjectDep,
                conn: ConnDep) -> dict[str, Any]:  # fmt: skip
    return {"items": _run(request, subject, conn, lambda w: w.link_source(project_id, source_id))}


@router.delete("/projects/{project_id}/sources/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
def unlink_source(project_id: UUID, source_id: UUID, request: Request, subject: SubjectDep,
                  conn: ConnDep) -> None:  # fmt: skip
    _run(request, subject, conn, lambda w: w.unlink_source(project_id, source_id))


@router.post("/projects/{project_id}/tasks", status_code=status.HTTP_201_CREATED)
def create_task(project_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep,
                body: TaskBody) -> dict[str, Any]:  # fmt: skip
    return _run(request, subject, conn, lambda w: w.create_task(project_id, body.model_dump()))


@router.get("/projects/{project_id}/tasks")
def list_tasks(project_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep,
               cursor: UUID | None = None, limit: Limit = None) -> dict[str, Any]:  # fmt: skip
    size = _size(limit)
    return _listed(_run(request, subject, conn, lambda w: w.tasks(project_id, cursor, size)))


@router.get("/tasks/{task_id}")
def read_task(
    task_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    return _run(request, subject, conn, lambda w: w.task(task_id))


@router.patch("/tasks/{task_id}")
def change_task(task_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep,
                body: TaskChange) -> dict[str, Any]:  # fmt: skip
    changes = body.model_dump(exclude_unset=True)
    return _run(request, subject, conn, lambda w: w.update_task(task_id, changes))


@router.post("/tasks/{task_id}/status")
def move_task(task_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep,
              body: MoveBody) -> dict[str, Any]:  # fmt: skip
    return _run(request, subject, conn, lambda w: w.move_task(task_id, body.to))


@router.post("/tasks/{task_id}/runs", status_code=status.HTTP_201_CREATED)
def start_run(task_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep,
              body: RunBody) -> dict[str, Any]:  # fmt: skip
    with _http():
        return _runs(request, subject, conn).start(task_id, RunRequest(**body.model_dump()))


@router.get("/runs/{run_id}")
def read_run(run_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    with _http():
        return _runs(request, subject, conn).read(run_id)


@router.post("/runs/{run_id}/pause")
def pause_run(run_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    with _http():
        return _control(request, subject, conn).pause(run_id)


@router.post("/runs/{run_id}/resume")
def resume_run(
    run_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    with _http():
        return _control(request, subject, conn).resume(run_id)


@router.post("/runs/{run_id}/cancel")
def cancel_run(
    run_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    with _http():
        return _control(request, subject, conn).cancel(run_id)


@router.post("/runs/{run_id}/waits/{wait_id}/answer")
def answer_wait(run_id: UUID, wait_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep,
                body: AnswerBody) -> dict[str, Any]:  # fmt: skip
    with _http():
        return _control(request, subject, conn).answer(run_id, wait_id, body.answer)


def _artifacts(request: Request, subject: Subject, conn: Connection) -> Artifacts:
    return Artifacts(conn, subject, now, request.app.state.source_names, client_ip(request))


@router.get("/artifacts/{artifact_id}")
def read_artifact(artifact_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep,
                  version: Annotated[int | None, Query(ge=1, le=2**31 - 1)] = None,
                  ) -> dict[str, Any]:  # fmt: skip
    """أحدث نسخة، أو ``version`` بعينها."""
    with _http():
        return _artifacts(request, subject, conn).read(artifact_id, version)


@router.get("/artifacts/{artifact_id}/versions")
def list_versions(artifact_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep,
                  cursor: UUID | None = None, limit: Limit = None) -> dict[str, Any]:  # fmt: skip
    size = _size(limit)
    with _http():
        return _listed(_artifacts(request, subject, conn).versions(artifact_id, cursor, size))
