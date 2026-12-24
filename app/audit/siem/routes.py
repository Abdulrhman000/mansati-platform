"""``/audit/siem``: وجهة التصدير وحاله (C10، T-210؛ CR-003). لا شاشة في هذه المهمة.

- ``GET /audit/siem`` (``audit.siem.read``): الوجهة السارية والمسودة والتأخر وآخر خطأ.
- ``PUT /audit/siem/destination`` (``audit.siem.manage``): المسودة كاملة. المفتاح يُكتب ولا يُقرأ.
- ``POST /audit/siem/approve`` (``audit.siem.approve``): غير من حررها.
- ``POST /audit/siem/resume`` (``audit.siem.manage``) و ``/stop`` (``audit.siem.stop``).
"""

from __future__ import annotations

from collections.abc import Callable, Coroutine
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field

from app.audit.jobs import utc_now
from app.audit.log import Actor
from app.audit.siem import destination as store
from app.audit.siem.status import status as read_status
from app.identity.api import ConnDep, SubjectDep, client_ip
from app.policy.api import PermissionDenied, Resource, Subject, denial_detail, require
from app.shared.tenancy import Connection, tenant_scope


class _NoEcho(APIRoute):
    """رد 422 بلا المدخل: خطأ في حقل واحد قد يعيد الجسم كله، ومعه المفتاح الخاص."""

    def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
        handler = super().get_route_handler()

        async def wrapped(request: Request) -> Response:
            try:
                return await handler(request)
            except RequestValidationError as exc:
                detail = [{k: e[k] for k in ("type", "loc", "msg")} for e in exc.errors()]
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail) from None

        return wrapped


router = APIRouter(prefix="/audit/siem", tags=["audit"], route_class=_NoEcho)
PEM_MAX = 100_000


class DestinationBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    host: str = Field(min_length=1, max_length=253)
    port: int = Field(ge=1, le=65535)
    trust_anchors: str = Field(min_length=1, max_length=PEM_MAX)
    client_certificate: str | None = Field(default=None, min_length=1, max_length=PEM_MAX)
    client_key: str | None = Field(default=None, min_length=1, max_length=PEM_MAX, repr=False)
    confirm_close: bool = True
    replay: bool = False
    base_version: int | None = Field(default=None, ge=1)


class ApproveBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: int = Field(ge=1)
    content_sha256: str = Field(pattern="^[0-9a-f]{64}$")


def _run(
    conn: Connection, subject: Subject, action: str,
    work: Callable[[], object] = lambda: None, **context: object,
) -> dict[str, Any]:  # fmt: skip
    """الصلاحية، ثم العمل في نطاق المستأجر، ثم الحال بعده."""
    try:
        with tenant_scope(conn, subject.tenant_id):
            require(subject, action, Resource(store.RESOURCE, subject.tenant_id), context)
            work()
            return read_status(conn, subject.tenant_id, utc_now())
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except store.SiemConflict as exc:
        detail = {"code": exc.code, "message": exc.message}
        raise HTTPException(status.HTTP_409_CONFLICT, detail) from exc
    except store.SiemInvalid as exc:
        detail = {"code": "invalid_request", "field": exc.field, "message": exc.message}
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail) from exc


def _actor(request: Request, subject: Subject) -> Actor:
    return Actor(type="user", id=str(subject.user_id), ip=client_ip(request))


@router.get("")
def read(subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _run(conn, subject, "audit.siem.read")


@router.put("/destination")
def save(
    request: Request, subject: SubjectDep, conn: ConnDep, body: DestinationBody
) -> dict[str, Any]:
    return _run(conn, subject, "audit.siem.manage", lambda: store.save(
        conn, subject.tenant_id, subject.user_id, _actor(request, subject), body.model_dump(),
        utc_now()))  # fmt: skip


@router.post("/approve")
def approve(
    request: Request, subject: SubjectDep, conn: ConnDep, body: ApproveBody
) -> dict[str, Any]:
    with tenant_scope(conn, subject.tenant_id):
        found = store.draft(conn)
    mine = found is not None and subject.user_id in found.editors
    context = {"submitted_by": subject.user_id} if mine else {}
    return _run(conn, subject, "audit.siem.approve", lambda: store.approve(
        conn, subject.tenant_id, subject.user_id, _actor(request, subject), body.version,
        body.content_sha256, utc_now()), **context)  # fmt: skip


@router.post("/resume")
def resume(request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _run(conn, subject, "audit.siem.manage", lambda: store.switch(
        conn, subject.tenant_id, _actor(request, subject), True, utc_now()))  # fmt: skip


@router.post("/stop")
def stop(request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _run(conn, subject, "audit.siem.stop", lambda: store.switch(
        conn, subject.tenant_id, _actor(request, subject), False, utc_now()))  # fmt: skip
