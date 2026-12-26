"""أسماء أعضاء المشروع، والبحث عن شخص له، و ``/tasks/mine``، وأشرطة المشاريع (T-430).

يُسجَّل قبل ``routes.py``: ``/tasks/mine`` و ``/projects/bars`` قبل مساري المعرّف.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import Field

from app.identity.api import ConnDep, SubjectDep, client_ip, now
from app.policy.api import Subject
from app.shared.config import load_defaults
from app.shared.tenancy import Connection
from app.work.people import LookupLimited, People
from app.work.routes import Body, Limit, _http, _listed, _size

router = APIRouter(tags=["work"])


class LookupBody(Body):
    """البريد في الجسم لا في العنوان، فلا يصل إلى سجل الطلبات."""

    email: Annotated[str, Field(min_length=3, max_length=254, pattern=r"^\s*[^\s@]+@[^\s@]+\s*$")]


def _run[T](request: Request, subject: Subject, conn: Connection, ask: Callable[[People], T]) -> T:
    state = request.app.state
    with _http():
        return ask(People(conn, subject, now, state.source_names, client_ip(request),
                          directory=state.work_directory))  # fmt: skip


@router.get("/projects/{project_id}/members")
def list_members(
    project_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    return {"items": _run(request, subject, conn, lambda p: p.members(project_id))}


@router.post("/projects/{project_id}/member-lookup")
def find_person(project_id: UUID, request: Request, response: Response, subject: SubjectDep,
                conn: ConnDep, body: LookupBody) -> dict[str, str]:  # fmt: skip
    response.headers["Cache-Control"] = "no-store"
    try:
        return _run(request, subject, conn, lambda p: p.find(project_id, body.email))
    except HTTPException as exc:
        if isinstance(exc.__cause__, LookupLimited):
            exc.headers = {"Retry-After": str(exc.__cause__.retry_after)}
        raise


@router.get("/tasks/mine")
def list_my_tasks(request: Request, subject: SubjectDep, conn: ConnDep,
                  cursor: UUID | None = None, limit: Limit = None) -> dict[str, Any]:  # fmt: skip
    size = _size(limit)
    return _listed(_run(request, subject, conn, lambda p: p.my_tasks(cursor, size)))


def _bar(name: str) -> int:
    return int(load_defaults()[f"work.bar.{name}"].value)


@router.get("/projects/bars")
def list_bars(request: Request, subject: SubjectDep, conn: ConnDep,
              cursor: UUID | None = None) -> dict[str, Any]:  # fmt: skip
    """مسار مستقل عن قائمة المشاريع: عقد ``project`` مغلق الحقول، والقائمة لا تحتاج المهام."""
    projects, segments = _bar("projects"), _bar("segments")
    return _listed(_run(request, subject, conn, lambda p: p.bars(cursor, projects, segments)))


@router.get("/projects/{project_id}/bar")
def read_bar(
    project_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    return _run(request, subject, conn, lambda p: p.bar(project_id, _bar("segments")))
