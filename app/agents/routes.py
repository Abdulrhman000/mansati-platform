"""واجهة سجل الوكلاء لمدير النظام (C16، T-017e؛ DS-09.R001، DS-12.R005، DS-12.R014):

- ``GET /agents`` (``?status=``) و ``GET /agents/{id}``: ``agent.read``.
- ``POST /agents/{id}/deploy|retire``: ``agent.manage``؛ و ``POST /agents/{id}/suspend``:
  ``agent.suspend`` (لا تحجبه الرخصة، Q-165).
- ``PATCH /agents/{id}/supervisor``: ``agent.supervisor.assign``.

كلها خلف ``authorize()`` بحالة الرخصة (``AgentRegistry``) وفي ``tenant_scope`` الفاعل؛ وكيل مستأجر
آخر لا يُرى (404). التسجيل داخلي من قوالب الحزمة (المصنع T-114)، فلا ``POST /agents`` في V1.0.
الرفض: قيمة أو قاعدة محمّل ← 422، واستحقاق أو حصة ← 403 بـ ``upgrade_tier`` (زر "ترقية الباقة")،
وانتقال غير مسموح أو كود مستخدم ← 409. الخدمة من ``app.state.agents`` (يضعها الإقلاع)؛ غيابها ← 503.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict

from app.agents.record import AgentDefinition, AgentNotFound
from app.agents.registry import AgentRegistry, AgentRejected
from app.identity.api import ConnDep, SubjectDep, client_ip
from app.policy.api import PermissionDenied, denial_detail

router = APIRouter(prefix="/agents", tags=["agents"])
Status = Literal["created", "validated", "deployed", "suspended", "retired"]
Step = Literal["deploy", "suspend", "retire"]
HTTP = {"invalid": status.HTTP_422_UNPROCESSABLE_CONTENT, "forbidden": status.HTTP_403_FORBIDDEN,
        "conflict": status.HTTP_409_CONFLICT}  # fmt: skip


class SupervisorBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    supervisor_user_id: UUID


def _registry(request: Request) -> AgentRegistry:
    registry: AgentRegistry | None = getattr(request.app.state, "agents", None)
    if registry is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "سجل الوكلاء غير مهيأ")
    return registry


def _call(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except AgentNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "لا وكيل بهذا المعرّف") from exc
    except AgentRejected as exc:
        detail = {"code": exc.code, "message": exc.message, "rule": exc.rule, "skill": exc.skill,
                  "upgrade_tier": exc.upgrade_tier, "limit": exc.limit}  # fmt: skip
        raise HTTPException(HTTP[exc.kind], detail) from exc


def _out(agent: AgentDefinition) -> dict[str, Any]:
    return agent.to_contract()


@router.get("")
def list_agents(
    request: Request, subject: SubjectDep, conn: ConnDep,
    status_filter: Annotated[Status | None, Query(alias="status")] = None,
) -> list[dict[str, Any]]:  # fmt: skip
    agents = _call(_registry(request).list_agents, conn, subject, status_filter)
    return [_out(a) for a in agents]


@router.get("/{agent_id}")
def get_agent(
    agent_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    return _out(_call(_registry(request).get, conn, subject, agent_id))


@router.post("/{agent_id}/{step}")
def change_status(
    agent_id: UUID, step: Step, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    registry = _registry(request)
    return _out(_call(registry.transition, conn, subject, agent_id, step, client_ip(request)))


@router.patch("/{agent_id}/supervisor")
def assign_supervisor(
    agent_id: UUID, body: SupervisorBody, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    registry = _registry(request)
    agent = _call(registry.assign_supervisor, conn, subject, agent_id, body.supervisor_user_id,
                  client_ip(request))  # fmt: skip
    return _out(agent)
