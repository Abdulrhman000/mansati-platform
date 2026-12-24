"""واجهة غرفة القيادة (C30، T-211؛ DS-08.R001، DS-08.R004 إلى DS-08.R007). قراءة كلها.

- ``GET /cockpit/cards?period=``: بطاقات العائد والجاهزية، كل رقم بقيوده أو سجل قراره.
- ``GET /cockpit/map``: الوحدات والوكلاء والفجوات المنسوبة إليها.
- ``GET /cockpit/what-if/units/{id}``: الوحدات المرتبطة، محاكاة بلا سجل.
- ``POST /cockpit/what-if/readiness``: جاهزية إطار لو اعتُمد دليل لمتطلبات مختارة، محاكاة بلا سجل.
  الطلب ``POST`` لقائمة المتطلبات، ولا يكتب شيئاً.
- ``GET /cockpit/inbox``: ما ينتظر قرار القارئ؛ والبت في مسار كل نوع.

كل قسم بصلاحية سياقه: غير المتاح يعود بسببه (``available: false``) لا بصفر. 403 لمن لا يقرأ الهيكل
أو الفجوات، و 409 لما لا يُحاكى الآن، و 422 لمدخل خطأ، و 503 حين لا خدمة.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.cockpit.api import CockpitConflict, CockpitInvalid
from app.framework.api import FrameworkNotFound
from app.gap_engine.api import GapConflict
from app.identity.api import ConnDep, SubjectDep
from app.policy.api import PermissionDenied, denial_detail

router = APIRouter(prefix="/cockpit", tags=["cockpit"])


class ReadinessBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    framework_id: UUID
    requirement_ids: list[UUID] = Field(min_length=1, max_length=200)


def _call(request: Request, name: str, *args: Any) -> dict[str, Any]:
    service = getattr(request.app.state, "cockpit", None)
    if service is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "خدمة غرفة القيادة غير مهيأة")
    try:
        result: dict[str, Any] = getattr(service, name)(*args)
        return result
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except FrameworkNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except (CockpitConflict, GapConflict) as exc:
        detail = {"code": exc.code, "message": exc.message}
        raise HTTPException(status.HTTP_409_CONFLICT, detail) from exc
    except CockpitInvalid as exc:
        detail = {"code": exc.code, "message": exc.message}
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail) from exc


@router.get("/cards")
def cards(
    request: Request, subject: SubjectDep, conn: ConnDep,
    period: Annotated[str | None, Query(max_length=7)] = None,
) -> dict[str, Any]:  # fmt: skip
    return _call(request, "cards", conn, subject, period)


@router.get("/map")
def atlas(request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _call(request, "map", conn, subject)


@router.get("/what-if/units/{unit_id}")
def ripple(unit_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _call(request, "ripple", conn, subject, unit_id)


@router.post("/what-if/readiness")
def readiness(
    request: Request, subject: SubjectDep, conn: ConnDep, body: ReadinessBody
) -> dict[str, Any]:
    return _call(request, "what_if_readiness", conn, subject, body.framework_id,
                 body.requirement_ids)  # fmt: skip


@router.get("/inbox")
def inbox(request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _call(request, "inbox", conn, subject)
