"""واجهة المصنع (C22، T-114؛ DS-03.R008، DS-09.R001): كل خطوة قرار بشري بصلاحيته، ولا نموذج في طلب.

الأخطاء بالعربية: 403 بلا منحة أو حصة، و 404 لما ليس في المستأجر، و 409 لحالة لا تسمح أو عقد معلّق أو
فصل أيدٍ، و 422 لمدخل أو فرقة رفضها المحمّل، و 503 بلا خدمة."""

from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.agents.api import AgentRejected
from app.identity.api import ConnDep, SubjectDep, client_ip
from app.policy.api import PermissionDenied, denial_detail
from app.studio.api import BuildNotFound, StudioRejected, StudioService

router = APIRouter(prefix="/studio", tags=["studio"])
Key = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_.]{1,60}$")]
SkillId = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_.]{1,100}$")]
CaseId = Annotated[str, StringConstraints(pattern=r"^[a-z][A-Za-z0-9_.]{1,60}$")]
_STATUS = {
    "invalid": status.HTTP_422_UNPROCESSABLE_CONTENT, "conflict": status.HTTP_409_CONFLICT,
    "forbidden": status.HTTP_403_FORBIDDEN, "unavailable": status.HTTP_503_SERVICE_UNAVAILABLE,
}  # fmt: skip


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class GoalBody(_Body):
    source: Literal["goal"]
    goal_ar: str = Field(min_length=5, max_length=500)
    domain: Key | None = None
    subtasks: list[Key] | None = Field(default=None, min_length=1, max_length=10)
    supervisor_user_id: UUID


class AdvisorBody(_Body):
    source: Literal["institutional_advisor"]
    framework_id: UUID
    supervisor_user_id: UUID
    specialists: list[Key] = Field(default_factory=list, max_length=10)


class SpecBody(_Body):
    """مسار تحويل معتمد (T-204). لا هدف ولا مشرف ولا أداة هنا: كلها من مصادرها المسجلة."""

    source: Literal["agent_spec"]
    decision_id: UUID
    domain: Key


Line = Annotated[str, StringConstraints(min_length=2, max_length=300)]
Lines = Annotated[list[Line], Field(max_length=20)]


class SpecEdit(_Body):
    """ما لا مصدر مسجل له. قائمة فارغة تمحو ما كُتب."""

    domain: Key | None = None
    inputs: Lines | None = None
    outputs: Lines | None = None
    success_indicators: Lines | None = None
    decision_limits: Lines | None = None
    skills: list[SkillId] | None = Field(default=None, max_length=20)


class ReferenceEdit(_Body):
    reference_id: Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9.-]{0,59}$")]
    purposes: list[Key] = Field(min_length=1, max_length=20)


class MemberEdit(_Body):
    key: Key
    skills: list[SkillId] | None = Field(default=None, min_length=1, max_length=20)
    supervisor_user_id: UUID | None = None
    name_ar: str | None = Field(default=None, min_length=2, max_length=200)
    goal_ar: str | None = Field(default=None, min_length=2, max_length=2000)
    references: list[ReferenceEdit] | None = Field(default=None, max_length=40)


class UpdateBody(_Body):
    answers: dict[Key, Key] = Field(default_factory=dict, max_length=10)
    adopt_recommended: bool = False
    decisions: dict[CaseId, Literal["review", "stop"]] = Field(default_factory=dict,
                                                               max_length=500)  # fmt: skip
    subtasks: list[Key] | None = Field(default=None, min_length=1, max_length=10)
    members: list[MemberEdit] = Field(default_factory=list, max_length=50)
    spec: SpecEdit | None = None


class DecisionBody(_Body):
    decision: Literal["approved", "rejected"]
    reason: str | None = Field(default=None, min_length=3, max_length=500)


class ProposalDecision(_Body):
    """``text``: نص المقترح كما عدّله القارئ قبل قبوله؛ وبلا ``text`` يُقبل كما كتبه النموذج."""

    accept: bool
    proposal_id: UUID | None = None
    text: dict[str, Any] | None = None

    @model_validator(mode="after")
    def _edited_is_accepted(self) -> ProposalDecision:
        if self.text is not None and not self.accept:
            raise ValueError("النص المعدّل مع القبول وحده")
        return self


def _call(request: Request, name: str, *args: Any, **kwargs: Any) -> Any:
    service: StudioService | None = getattr(request.app.state, "studio", None)
    if service is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "خدمة المصنع غير مهيأة")
    try:
        return getattr(service, name)(*args, **kwargs)
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except BuildNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except StudioRejected as exc:
        detail = {"code": exc.code, "message": exc.message, **exc.extra}
        raise HTTPException(_STATUS[exc.kind], detail) from exc
    except AgentRejected as exc:
        detail = {"code": exc.code, "message": exc.message, "rule": exc.rule,
                  "upgrade_tier": exc.upgrade_tier, "limit": exc.limit}  # fmt: skip
        raise HTTPException(_STATUS[exc.kind], detail) from exc


@router.get("/reference")
def reference(request: Request, subject: SubjectDep) -> dict[str, Any]:
    out: dict[str, Any] = _call(request, "reference", subject)
    return out


@router.get("/supervisors")
def supervisors(
    request: Request, subject: SubjectDep, conn: ConnDep, unit_id: UUID | None = None
) -> dict[str, Any]:
    out: dict[str, Any] = _call(request, "supervisors", conn, subject, unit_id, client_ip(request))
    return out


@router.get("/agents/{agent_id}/references")
def agent_references(
    request: Request, subject: SubjectDep, conn: ConnDep, agent_id: UUID
) -> dict[str, Any]:
    out: dict[str, Any] = _call(request, "agent_references", conn, subject, agent_id)
    return out


@router.get("/agents/{agent_id}/references/{reference_id}")
def agent_reference(
    request: Request, subject: SubjectDep, conn: ConnDep, agent_id: UUID, reference_id: str,
    purpose: Annotated[str, Query(max_length=40)],
    page: Annotated[int | None, Query(ge=1, le=9999)] = None,
    edition: Annotated[str | None, Query(max_length=60)] = None,
) -> dict[str, Any]:  # fmt: skip
    out: dict[str, Any] = _call(request, "agent_reference", conn, subject, agent_id, reference_id,
                                purpose, page, edition)  # fmt: skip
    return out


@router.post("/builds", status_code=status.HTTP_201_CREATED)
def create(
    request: Request, subject: SubjectDep, conn: ConnDep,
    body: Annotated[GoalBody | AdvisorBody | SpecBody, Field(discriminator="source")],
) -> dict[str, Any]:  # fmt: skip
    out: dict[str, Any]
    if isinstance(body, GoalBody):
        out = _call(request, "create_from_goal", conn, subject, body.goal_ar,
                    body.supervisor_user_id, domain=body.domain, subtasks=body.subtasks,
                    ip=client_ip(request))  # fmt: skip
    elif isinstance(body, SpecBody):
        out = _call(request, "create_from_spec", conn, subject, body.decision_id, body.domain,
                    client_ip(request))  # fmt: skip
    else:
        out = _call(request, "create_advisor", conn, subject, body.framework_id,
                    body.supervisor_user_id, ip=client_ip(request),
                    specialists=body.specialists)  # fmt: skip
    return out


@router.get("/builds")
def list_builds(
    request: Request, subject: SubjectDep, conn: ConnDep,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
) -> list[dict[str, Any]]:  # fmt: skip
    out: list[dict[str, Any]] = _call(request, "list_builds", conn, subject, limit)
    return out


@router.get("/builds/{build_id}")
def get(request: Request, subject: SubjectDep, conn: ConnDep, build_id: UUID) -> dict[str, Any]:
    out: dict[str, Any] = _call(request, "get", conn, subject, build_id)
    return out


@router.patch("/builds/{build_id}")
def update(
    request: Request, subject: SubjectDep, conn: ConnDep, build_id: UUID, body: UpdateBody
) -> dict[str, Any]:
    members = [m.model_dump(exclude_none=True) for m in body.members]
    out: dict[str, Any] = _call(
        request, "update", conn, subject, build_id, answers=body.answers,
        decisions=body.decisions, subtasks=body.subtasks, members=members,
        adopt_recommended=body.adopt_recommended, ip=client_ip(request),
        spec=None if body.spec is None else body.spec.model_dump(exclude_none=True))  # fmt: skip
    return out


def _step(name: str) -> Any:
    def step(
        request: Request, subject: SubjectDep, conn: ConnDep, build_id: UUID
    ) -> dict[str, Any]:
        out: dict[str, Any] = _call(request, name, conn, subject, build_id, client_ip(request))
        return out

    step.__name__ = name
    return step


router.post("/builds/{build_id}/dry-run")(_step("test"))
router.post("/builds/{build_id}/submit")(_step("submit"))
router.post("/builds/{build_id}/deploy")(_step("deploy"))
router.post("/builds/{build_id}/proposal", status_code=status.HTTP_202_ACCEPTED)(
    _step("request_proposal"))  # fmt: skip


@router.post("/builds/{build_id}/proposal/decision")
def decide_proposal(
    request: Request, subject: SubjectDep, conn: ConnDep, build_id: UUID, body: ProposalDecision
) -> dict[str, Any]:
    out: dict[str, Any] = _call(request, "decide_proposal", conn, subject, build_id, body.accept,
                                client_ip(request), proposal_id=body.proposal_id,
                                text=body.text)  # fmt: skip
    return out


@router.post("/builds/{build_id}/supervisor-decision")
def supervise(
    request: Request, subject: SubjectDep, conn: ConnDep, build_id: UUID, body: DecisionBody
) -> dict[str, Any]:
    out: dict[str, Any] = _call(request, "supervise", conn, subject, build_id, body.decision,
                                body.reason, client_ip(request))  # fmt: skip
    return out


@router.post("/builds/{build_id}/management-decision")
def approve(
    request: Request, subject: SubjectDep, conn: ConnDep, build_id: UUID, body: DecisionBody
) -> dict[str, Any]:
    out: dict[str, Any] = _call(request, "approve", conn, subject, build_id, body.decision,
                                body.reason, client_ip(request))  # fmt: skip
    return out
