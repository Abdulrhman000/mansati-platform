"""واجهة البحث في مكتبة المراجع (C3، T-120؛ CR-005 البند 3).

``POST /library/search`` بجسم ``{"query", "purpose", "framework_id"?, "reference_id"?, "edition"?,
"limit"?}`` (``library.search``). POST لا GET: السؤال لا يدخل عنواناً ولا سجل وصول. لا مسار يعيد ملفاً
ولا صفحة. 403 بلا منحة، و 404 لإطار ليس في المستأجر، و 409 لعقد معلّق، و 422 لسؤال غير صالح.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from app.framework.library.search import LibraryRejected, LibraryService, Query
from app.framework.record import FrameworkNotFound
from app.identity.api import ConnDep, SubjectDep, client_ip
from app.policy.api import PermissionDenied, denial_detail

router = APIRouter(prefix="/library", tags=["library"])
_STATUS = {"invalid": status.HTTP_422_UNPROCESSABLE_CONTENT, "conflict": status.HTTP_409_CONFLICT}


class SearchBody(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    query: str = Field(min_length=1, max_length=2000)
    purpose: str = Field(min_length=1, max_length=40)
    framework_id: UUID | None = None
    reference_id: Annotated[str, StringConstraints(max_length=60)] | None = None
    edition: str | None = Field(default=None, min_length=1, max_length=60)
    limit: int | None = Field(default=None, ge=1, le=100)


@router.post("/search")
def search(
    request: Request, subject: SubjectDep, conn: ConnDep, body: SearchBody
) -> dict[str, Any]:
    service: LibraryService | None = getattr(request.app.state, "library", None)
    if service is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "خدمة المكتبة غير مهيأة")
    query = Query(body.query, body.purpose, body.reference_id, body.edition, body.limit)
    try:
        return service.search(conn, subject, query, framework_id=body.framework_id,
                              ip=client_ip(request))  # fmt: skip
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except FrameworkNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except LibraryRejected as exc:
        raise HTTPException(_STATUS[exc.kind], {"code": exc.code, "message": exc.message}) from exc
