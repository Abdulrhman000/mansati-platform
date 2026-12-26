"""``/sources`` (C19، T-410): ``source.manage`` للكتابة و ``source.read`` للقراءة، لمدير النظام.

- ``POST /sources``: مجلد فرعي نسبي تحت جذر من قائمة المشغّل باسمه، مع إقرار G5. مسار مطلق يُرفض.
- ``POST /sources/{id}/scan``: يدرج جرداً (202). جرد لم يكتمل ← 409.
- ``GET /sources/{id}/items``: حال الجرد، وعدد كل حالة، وصفحة من الملفات بمساراتها النسبية.
- ``GET /sources/{id}/coverage``: عدد كل حالة قراءة وسبب، ومجموعها، وعدد الجرد (T-411).
- ``GET /sources/{id}/coverage/{state}``: ملفات حالة، صفحة صفحة.
- ``POST /sources/{id}/items/{item_id}/exclude`` و ``.../include``: بسبب مكتوب.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.identity.api import ConnDep, SubjectDep, client_ip
from app.integration.port import ConnectorRefused
from app.integration.sources.coverage import EXCLUDE, INCLUDE, ItemNotFound
from app.integration.sources.record import SourceNotFound
from app.integration.sources.roots import MAX_FOLDER_CHARS, SourceInvalid
from app.integration.sources.service import SourceConflict, SourceService
from app.policy.api import PermissionDenied, denial_detail

router = APIRouter(prefix="/sources", tags=["integration"])
MAX_SEQ = 2**63 - 1


class SourceBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, Field(min_length=1, max_length=200, pattern=r"\S")]
    root: Annotated[str, Field(min_length=1, max_length=40)]
    folder: Annotated[str, Field(max_length=MAX_FOLDER_CHARS)] = ""
    not_from_previous_projects: Literal[True]
    """إقرار G5 بنص ``service.DECLARATION``. غيابه أو نفيه ← 422."""


class DecisionBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: Annotated[str, Field(min_length=1, max_length=500, pattern=r"\S")]


State = Literal["read", "partial", "failed", "duplicate", "excluded", "waiting"]


def _service(request: Request) -> SourceService:
    service: SourceService = request.app.state.sources
    return service


def _call(work: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    try:
        return work()
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except ConnectorRefused as exc:
        detail = {"code": exc.code, "message": "استيراد الملفات غير متاح في باقة المستأجر",
                  "upgrade_tier": exc.upgrade_tier}  # fmt: skip
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail) from exc
    except ItemNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except SourceNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "لا مصدر بهذا المعرّف") from exc
    except SourceConflict as exc:
        detail = {"code": exc.code, "message": exc.message}
        raise HTTPException(status.HTTP_409_CONFLICT, detail) from exc
    except SourceInvalid as exc:
        detail = {"code": exc.code, "field": exc.field, "message": exc.message}
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail) from exc


@router.post("", status_code=status.HTTP_201_CREATED)
def create(request: Request, subject: SubjectDep, conn: ConnDep,
           body: SourceBody) -> dict[str, Any]:  # fmt: skip
    return _call(lambda: _service(request).create(conn, subject, body.name, body.root, body.folder,
                                                  client_ip(request)))  # fmt: skip


@router.post("/{source_id}/scan", status_code=status.HTTP_202_ACCEPTED)
def scan(source_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _call(lambda: _service(request).scan(conn, subject, source_id, client_ip(request)))


@router.get("/{source_id}/items")
def items(
    source_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep,
    after: Annotated[int, Query(ge=0, le=MAX_SEQ)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict[str, Any]:  # fmt: skip
    return _call(lambda: _service(request).items(conn, subject, source_id, after, limit))


@router.get("/{source_id}/coverage")
def coverage(source_id: UUID, request: Request, subject: SubjectDep,
             conn: ConnDep) -> dict[str, Any]:  # fmt: skip
    return _call(lambda: _service(request).coverage(conn, subject, source_id))


@router.get("/{source_id}/coverage/{state}")
def covered(
    source_id: UUID, state: State, request: Request, subject: SubjectDep, conn: ConnDep,
    reason: Annotated[str | None, Query(pattern="^[a-z_]{1,50}$")] = None,
    after: Annotated[int, Query(ge=0, le=MAX_SEQ)] = 0,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict[str, Any]:  # fmt: skip
    return _call(lambda: _service(request).covered(conn, subject, source_id, state, reason, after,
                                                   limit))  # fmt: skip


@router.post("/{source_id}/items/{item_id}/exclude")
def exclude(source_id: UUID, item_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep,
            body: DecisionBody) -> dict[str, Any]:  # fmt: skip
    return _call(lambda: _service(request).decide(conn, subject, source_id, item_id, EXCLUDE,
                                                  body.reason, client_ip(request)))  # fmt: skip


@router.post("/{source_id}/items/{item_id}/include")
def include(source_id: UUID, item_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep,
            body: DecisionBody) -> dict[str, Any]:  # fmt: skip
    return _call(lambda: _service(request).decide(conn, subject, source_id, item_id, INCLUDE,
                                                  body.reason, client_ip(request)))  # fmt: skip
