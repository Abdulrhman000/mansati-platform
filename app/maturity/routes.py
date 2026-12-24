"""واجهة بوابة النضج (C24، T-208؛ DS-09.R003، DS-09.R005، DS-09.R013).

- ``GET /agents/{id}/performance`` و ``.../scorecards/verification``: البطاقة، وإعادة حساب آخر درجة.
- ``POST /agents/{id}/scorecards`` (``agent.score``)، و ``.../delegations``
  (``maturity.delegation.record``)، و ``.../promotion-requests`` (``agent.promotion.request``).
- ``POST /delegations/{id}/withdrawal`` (``maturity.delegation.withdraw``): سحب تفويض بسبب مكتوب.
- ``POST /promotion-requests/{id}/decision``: مشرف الوكيل، أو الإدارة (``agent.promotion.approve``).
- ``GET /maturity/inbox`` و ``POST /agent-notices/{id}/decision``: ما ينتظر المشرف وقراره.
- ``GET`` و ``POST /maturity/policy``، و ``.../approve``: الأوزان والعتبات.

الأخطاء بالعربية: 403 بلا منحة، و 404 لما ليس في المستأجر، و 409 لشرط ناقص أو العقد المعلّق، و 422
لحقل في الطلب، و 503 حين لا خدمة.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Body, HTTPException, Request, status

from app.identity.api import ConnDep, SubjectDep, client_ip
from app.maturity.api import (
    AgentNotFound,
    EvidenceNotFound,
    MaturityConflict,
    MaturityInvalid,
    MaturityNotFound,
)
from app.maturity.rnd_routes import router as rnd_router
from app.policy.api import PermissionDenied, denial_detail

router = APIRouter(tags=["maturity"])
JsonBody = Annotated[dict[str, Any], Body()]


def _call(request: Request, name: str, *args: Any, on: str = "maturity") -> dict[str, Any]:
    service = getattr(request.app.state, on, None)
    if service is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "خدمة بوابة النضج غير مهيأة")
    try:
        result: dict[str, Any] = getattr(service, name)(*args)
        return result
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except (MaturityNotFound, AgentNotFound, EvidenceNotFound) as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except MaturityConflict as exc:
        conflict = {"code": exc.code, "message": exc.message}
        raise HTTPException(status.HTTP_409_CONFLICT, conflict) from exc
    except MaturityInvalid as exc:
        invalid = {"code": "invalid_request", "field": exc.field, "message": exc.message}
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, invalid) from exc


@router.get("/agents/{agent_id}/performance")
def performance(
    agent_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    return _call(request, "performance", conn, subject, agent_id)


@router.get("/agents/{agent_id}/scorecards/verification")
def verification(
    agent_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    return _call(request, "verify", conn, subject, agent_id)


@router.post("/agents/{agent_id}/scorecards")
def score(agent_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _call(request, "score", conn, subject, agent_id, client_ip(request))


@router.post("/agents/{agent_id}/delegations")
def delegate(
    agent_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "record_delegation", conn, subject, agent_id, body, client_ip(request))


@router.post("/delegations/{delegation_id}/withdrawal")
def withdraw(
    delegation_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "withdraw_delegation", conn, subject, delegation_id, body,
                 client_ip(request))  # fmt: skip


@router.post("/agents/{agent_id}/promotion-requests")
def promote(
    agent_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "request_promotion", conn, subject, agent_id, body, client_ip(request))


@router.post("/promotion-requests/{request_id}/decision")
def decide(
    request_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "decide_promotion", conn, subject, request_id, body, client_ip(request))


@router.get("/maturity/inbox")
def inbox(request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _call(request, "inbox", conn, subject)


@router.post("/agent-notices/{notice_id}/decision")
def decide_notice(
    notice_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "decide_notice", conn, subject, notice_id, body, client_ip(request))


@router.get("/maturity/policy")
def policy(request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _call(request, "policy", conn, subject, on="maturity_policy")


@router.post("/maturity/policy")
def save(request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody) -> dict[str, Any]:
    return _call(request, "save_policy", conn, subject, body, client_ip(request),
                 on="maturity_policy")  # fmt: skip


@router.post("/maturity/policy/approve")
def approve(request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody) -> dict[str, Any]:
    return _call(request, "approve_policy", conn, subject, body, client_ip(request),
                 on="maturity_policy")  # fmt: skip


router.include_router(rnd_router)  # البحث والتطوير (T-209)
