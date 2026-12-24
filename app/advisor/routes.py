"""واجهة الاستشاري (C23، T-115؛ DS-03.R018): الصندوق وقراراته، والعدستان، والمهارات الخمس.

الأخطاء بالعربية: 403 بلا منحة أو قدرة، و 404 لما ليس في المستأجر، و 409 لمقترح بُتّ فيه أو عقد معلّق
أو عدسة خارج الوكيل، و 422 لمدخل غير صالح أو بيانات فوق الحد، و 503 بلا خدمة."""

from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.advisor.api import AdvisorRejected, AdvisorService, ProposalNotFound
from app.agents.api import AgentRejected
from app.evidence.api import IndexTooLarge
from app.identity.api import ConnDep, SubjectDep, client_ip
from app.policy.api import PermissionDenied, denial_detail

router = APIRouter(prefix="/advisor", tags=["advisor"])
LensName = Literal["micro", "macro"]
_STATUS = {
    "invalid": status.HTTP_422_UNPROCESSABLE_CONTENT, "conflict": status.HTTP_409_CONFLICT,
    "forbidden": status.HTTP_403_FORBIDDEN,
}  # fmt: skip


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class DecisionBody(_Body):
    decision: Literal["accepted", "rejected", "deferred"]
    reason: str = Field(min_length=3, max_length=500)


class ReferenceBody(_Body):
    """مقارنة خارجية: سلسلة معتمدة في سجل الأدلة. لا حقل لرقم."""

    series_id: UUID
    reference_series_id: UUID
    kind: Literal["competitive", "leading"]


class RunBody(_Body):
    framework_id: UUID
    lens: LensName
    unit_id: UUID | None = None
    agent_id: UUID | None = None
    references: list[ReferenceBody] = Field(default_factory=list, max_length=20)


def _call(request: Request, name: str, *args: Any, **kwargs: Any) -> Any:
    service: AdvisorService | None = getattr(request.app.state, "advisor", None)
    if service is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "خدمة الاستشاري غير مهيأة")
    try:
        return getattr(service, name)(*args, **kwargs)
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except ProposalNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except AdvisorRejected as exc:
        detail = {"code": exc.code, "message": exc.message, **exc.extra}
        raise HTTPException(_STATUS[exc.kind], detail) from exc
    except AgentRejected as exc:
        detail = {"code": exc.code, "message": exc.message}
        raise HTTPException(status.HTTP_409_CONFLICT, detail) from exc
    except IndexTooLarge as exc:
        detail = {"code": "snapshot_too_large", "message": str(exc)}
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail) from exc


@router.get("/proposals")
def proposals(
    request: Request, subject: SubjectDep, conn: ConnDep,
    state: Annotated[
        Literal["open", "accepted", "rejected", "deferred", "superseded", "closed"] | None,
        Query(alias="status")] = None,
    kind: Literal["gap_new", "gap_worsened", "gap_returned", "early_warning", "skill"]
    | None = None,
    lens: LensName | None = None, framework_id: UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict[str, Any]:  # fmt: skip
    where = {"status": state, "kind": kind, "lens": lens, "framework_id": framework_id}
    out: dict[str, Any] = _call(request, "proposals", conn, subject, where, limit, offset)
    return out


@router.get("/proposals/{proposal_id}")
def proposal(
    request: Request, subject: SubjectDep, conn: ConnDep, proposal_id: UUID
) -> dict[str, Any]:
    out: dict[str, Any] = _call(request, "proposal", conn, subject, proposal_id)
    return out


@router.post("/proposals/{proposal_id}/decision")
def decide(
    request: Request, subject: SubjectDep, conn: ConnDep, proposal_id: UUID, body: DecisionBody
) -> dict[str, Any]:
    out: dict[str, Any] = _call(request, "decide", conn, subject, proposal_id, body.decision,
                                body.reason, client_ip(request))  # fmt: skip
    return out


@router.get("/lens")
def lens_view(
    request: Request, subject: SubjectDep, conn: ConnDep, lens: LensName, framework_id: UUID,
    unit_id: UUID | None = None,
) -> dict[str, Any]:  # fmt: skip
    out: dict[str, Any] = _call(request, "lens", conn, subject, lens, framework_id, unit_id,
                                client_ip(request))  # fmt: skip
    return out


@router.get("/skills")
def skills(
    request: Request, subject: SubjectDep, conn: ConnDep, unit_id: UUID | None = None
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = _call(request, "skills", conn, subject, unit_id)
    return out


@router.post("/skills/{skill_id}/run")
def run(
    request: Request, subject: SubjectDep, conn: ConnDep, skill_id: str, body: RunBody
) -> dict[str, Any]:
    references = [r.model_dump(mode="json") for r in body.references]
    out: dict[str, Any] = _call(
        request, "run", conn, subject, skill_id, body.lens, body.framework_id,
        unit_id=body.unit_id, agent_id=body.agent_id, references=references,
        ip=client_ip(request))  # fmt: skip
    return out
