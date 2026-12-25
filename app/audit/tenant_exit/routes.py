"""``/audit/tenant-exit``: طلب تصدير الجهة أو حذفها واعتماده (C12، T-213-cont).

- ``GET`` (``audit.tenant_exit.read``): الطلبات وشهاداتها، وما يمنع كل نوع الآن.
- ``POST`` و ``/{id}/withdraw`` (``audit.tenant_exit.request``): طلب، أو إيقافه قبل تنفيذه.
- ``POST /{id}/approve`` (``audit.tenant_exit.approve``): غير من طلبه.

لا مسار هنا يصدّر ولا يحذف: ينفذ المعتمد أمر مشغّل (``__main__.py``). ولا شاشة في هذه المهمة.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.audit.jobs import utc_now
from app.audit.log import Actor
from app.audit.tenant_exit import rules, store
from app.audit.tenant_exit.awaiting import APPROVE
from app.identity.api import ConnDep, SubjectDep, client_ip
from app.policy.api import PermissionDenied, Resource, Subject, denial_detail, require
from app.shared.tenancy import Connection, tenant_scope

router = APIRouter(prefix="/audit/tenant-exit", tags=["audit"])
READ, REQUEST = "audit.tenant_exit.read", "audit.tenant_exit.request"
Text = Annotated[str, Field(min_length=1, max_length=500, pattern=r"\S")]


class RequestBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["export", "deletion"]
    reason_ar: Text
    waiver_ar: Text | None = None
    """مرجع وثيقة التنازل عن التصدير، لطلب الحذف وحده."""


def _view(conn: Connection, tenant_id: UUID) -> dict[str, Any]:
    found = rules.current()
    return {
        "exits": [e.view() for e in reversed(store.all_exits(conn, tenant_id))],
        "export_blocked_ar": found.export_blocked, "deletion_blocked_ar": found.deletion_blocked,
        "window_days": None if found.deletion_blocked else found.window_days,
        "note_ar": "الاعتماد لا يصدّر ولا يحذف: ينفذه المشغّل بأمر منفصل.",
    }  # fmt: skip


def _run(conn: Connection, subject: Subject, action: str,
         work: Callable[[], None] = lambda: None,
         author: Callable[[], UUID | None] = lambda: None) -> dict[str, Any]:  # fmt: skip
    try:
        with tenant_scope(conn, subject.tenant_id):
            by = author()
            require(subject, action, Resource(store.KIND, subject.tenant_id),
                    {} if by is None else {"submitted_by": by})  # fmt: skip
            work()
            return _view(conn, subject.tenant_id)
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except store.ExitRefused as exc:
        code = 404 if exc.code == "unknown_exit" else 409
        raise HTTPException(code, {"code": exc.code, "message": exc.message}) from exc


def _actor(request: Request, subject: Subject) -> Actor:
    return Actor(type="user", id=str(subject.user_id), ip=client_ip(request))


@router.get("")
def read(subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _run(conn, subject, READ)


@router.post("")
def request_exit(
    request: Request, subject: SubjectDep, conn: ConnDep, body: RequestBody
) -> dict[str, Any]:
    if body.kind == store.EXPORT and body.waiver_ar is not None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, {
            "code": "invalid_request", "field": "waiver_ar",
            "message": "التنازل عن التصدير لطلب الحذف وحده"})  # fmt: skip
    return _run(conn, subject, REQUEST, lambda: store.request(
        conn, subject.tenant_id, subject.user_id, _actor(request, subject), body.kind,
        body.reason_ar, body.waiver_ar, utc_now()))  # fmt: skip


@router.post("/{exit_id}/approve")
def approve(exit_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    def by() -> UUID | None:
        return next((e.requested_by for e in store.all_exits(conn, subject.tenant_id)
                     if e.id == exit_id), None)  # fmt: skip

    return _run(conn, subject, APPROVE, lambda: store.approve(
        conn, subject.tenant_id, subject.user_id, _actor(request, subject), exit_id, utc_now()),
        by)  # fmt: skip


@router.post("/{exit_id}/withdraw")
def withdraw(exit_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _run(conn, subject, REQUEST, lambda: store.withdraw(
        conn, subject.tenant_id, subject.user_id, _actor(request, subject), exit_id,
        utc_now()))  # fmt: skip
