"""واجهة البحث والتطوير (C24، T-209؛ DS-09.R007، DS-09.R010)، بأخطاء بوابة النضج نفسها.

- ``GET`` و ``POST /rnd/policy``، و ``.../approve``: عتبات الإشارات والجدوى.
- ``POST /rnd/scans`` (``rnd.scan.run``): رصد الآن، ويعيد أعداده لكل إشارة.
- ``GET /rnd/studies`` و ``/rnd/studies/{id}`` (``rnd.study.read``): القائم، والساقط بـ
  ``?status=dropped``.
- ``POST /rnd/studies/{id}/assessments`` (``rnd.study.assess``): الأثر الصافي وحكمه.
- ``POST /rnd/studies/{id}/build`` (``rnd.study.read`` و ``studio.design``): مسودة مصنع من دراسة
  مجتازة. وما بعدها من ``/studio/builds``.
- ``POST /rnd/studies/{id}/closure`` (``rnd.study.assess``): إغلاق بسبب مكتوب.
- ``GET /rnd/agents/{id}/figures`` (``rnd.study.read``): اكتُشف واقتُرح ونُفّذ وثبت أثره.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Body, Request

from app.identity.api import ConnDep, SubjectDep, client_ip
from app.maturity.policy import RndPolicyService
from app.maturity.rnd_factory import RndFactory

router = APIRouter(prefix="/rnd")
JsonBody = Annotated[dict[str, Any], Body()]


def _call(request: Request, on: str, name: str, *args: Any) -> dict[str, Any]:
    from app.maturity.routes import _call as call  # الأخطاء نفسها بلا نسخة ثانية

    state = request.app.state
    if getattr(state, "rnd", None) is None:
        state.rnd, state.rnd_policy = RndFactory(), RndPolicyService()
        state.rnd.studio = getattr(state, "studio", None)
    return call(request, name, *args, on=on)


@router.get("/policy")
def policy(request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _call(request, "rnd_policy", "policy", conn, subject)


@router.post("/policy")
def save(request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody) -> dict[str, Any]:
    return _call(request, "rnd_policy", "save_policy", conn, subject, body, client_ip(request))


@router.post("/policy/approve")
def approve(request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody) -> dict[str, Any]:
    return _call(request, "rnd_policy", "approve_policy", conn, subject, body, client_ip(request))


@router.post("/scans")
def scan(request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _call(request, "rnd", "scan", conn, subject, client_ip(request))


@router.get("/studies")
def studies(
    request: Request, subject: SubjectDep, conn: ConnDep, status: str | None = None,
    agent_id: UUID | None = None,
) -> dict[str, Any]:  # fmt: skip
    return _call(request, "rnd", "studies", conn, subject, status, agent_id)


@router.get("/studies/{study_id}")
def study(study_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _call(request, "rnd", "study", conn, subject, study_id)


@router.post("/studies/{study_id}/assessments")
def assess(
    study_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "rnd", "assess", conn, subject, study_id, body, client_ip(request))


@router.post("/studies/{study_id}/build", status_code=201)
def build(
    study_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "rnd", "request_build", conn, subject, study_id, body, client_ip(request))


@router.post("/studies/{study_id}/closure")
def close(
    study_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "rnd", "close", conn, subject, study_id, body, client_ip(request))


@router.get("/agents/{agent_id}/figures")
def figures(agent_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _call(request, "rnd", "figures", conn, subject, agent_id)
