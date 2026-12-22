"""واجهة الصياغة (C6، T-111؛ CLAUDE.md §3.4).

- ``POST /drafts`` (``draft.request``): 202 ومسودة ``requested``؛ الصياغة مهمة في الطابور.
- ``GET /drafts?status=&framework_id=&limit=&offset=`` (``draft.read``): مسودات نطاق القارئ
  وحده وعددها.
- ``GET /drafts/{id}`` و ``GET /drafts/{id}/trace`` (``draft.read``): النص بإسناد كل جملة والسطر
  والخطوات، ثم المسار الكامل.
- ``PATCH /drafts/{id}/text`` (``draft.request``): تحرير يعيد البوابات.
- ``POST /drafts/{id}/review`` (``draft.approve`` أو ``draft.review`` بفصل المهام). الاعتماد
  ينتظر الناقد التحريري (409 ``critique_pending``) إلا مع ``without_critique``.

الأخطاء بالعربية: 403، و 404، و 409 للحالة والعقد المعلّق، و 422 للمدخل، و 503 بلا خدمة.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.drafting.base import DraftConflict, DraftInvalid
from app.drafting.output import MAX_SUMMARY, MAX_TEXT
from app.drafting.record import DraftNotFound
from app.drafting.service import MAX_NOTES, DraftingService
from app.identity.api import ConnDep, SubjectDep, client_ip
from app.policy.api import PermissionDenied, denial_detail

router = APIRouter(tags=["drafts"])
Name = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{1,59}$")]
Revision = Annotated[int, Field(ge=1)]


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DraftRequest(_Body):
    subcriterion_id: UUID
    document_type: Name
    audience_level: Name | None = None
    reader_code: Annotated[str, Field(pattern=r"^[A-Za-z0-9._-]{1,40}$")] | None = None
    situation: Name | None = None


class TextEdit(_Body):
    text_ar: Annotated[str, Field(min_length=1, max_length=MAX_TEXT)]
    summary_ar: Annotated[str, Field(min_length=1, max_length=MAX_SUMMARY)] | None = None
    revision: Revision


class ReviewDecision(_Body):
    decision: Literal["approve", "request_changes"]
    notes_ar: Annotated[str, Field(max_length=MAX_NOTES)] | None = None
    revision: Revision
    without_critique: bool = False
    """إقرار صريح باعتماد نسخة لم ينته منها الناقد التحريري."""


def _call(request: Request, name: str, *args: Any) -> dict[str, Any]:
    service: DraftingService | None = getattr(request.app.state, "drafting", None)
    if service is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "خدمة الصياغة غير مهيأة")
    try:
        out: dict[str, Any] = getattr(service, name)(*args)
        return out
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except DraftNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except DraftConflict as exc:
        detail = {"code": exc.code, "message": exc.message}
        raise HTTPException(status.HTTP_409_CONFLICT, detail) from exc
    except DraftInvalid as exc:
        detail = {"code": exc.code, "message": exc.message}
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail) from exc


@router.post("/drafts", status_code=status.HTTP_202_ACCEPTED)
def request_draft(
    request: Request, subject: SubjectDep, conn: ConnDep, body: DraftRequest
) -> dict[str, Any]:
    return _call(request, "request", conn, subject, body.model_dump(), client_ip(request))


@router.get("/drafts")
def listing(
    request: Request, subject: SubjectDep, conn: ConnDep, status: str | None = None,
    limit: int | None = None, offset: int = 0, framework_id: UUID | None = None,
) -> dict[str, Any]:  # fmt: skip
    return _call(request, "drafts", conn, subject, status, limit, offset, framework_id)


@router.get("/drafts/{draft_id}")
def read(request: Request, subject: SubjectDep, conn: ConnDep, draft_id: UUID) -> dict[str, Any]:
    return _call(request, "get", conn, subject, draft_id)


@router.get("/drafts/{draft_id}/trace")
def trace(request: Request, subject: SubjectDep, conn: ConnDep, draft_id: UUID) -> dict[str, Any]:
    return _call(request, "trace", conn, subject, draft_id)


@router.patch("/drafts/{draft_id}/text")
def edit(
    request: Request, subject: SubjectDep, conn: ConnDep, draft_id: UUID, body: TextEdit
) -> dict[str, Any]:
    return _call(request, "edit", conn, subject, draft_id, body.model_dump(), client_ip(request))


@router.post("/drafts/{draft_id}/review")
def review(
    request: Request, subject: SubjectDep, conn: ConnDep, draft_id: UUID, body: ReviewDecision
) -> dict[str, Any]:
    return _call(request, "review", conn, subject, draft_id, body.model_dump(), client_ip(request))
