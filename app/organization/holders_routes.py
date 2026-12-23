"""واجهة ربط المستخدم بوظيفته (C2، C25، T-202-cont؛ DS-02.R008، DS-04.R006).

- ``GET /org/position-links?status=&position_id=&limit=&offset=`` و ``GET
  /org/positions/{id}/holder?on=YYYY-MM-DD`` (``org.read``): الربط، وشاغل الوظيفة في يوم أو شغورها.
  المستخدم واسمه ``***`` لمن لا يملك ``org.personal.read``.
- ``POST /org/position-links`` و ``POST /org/position-links/{id}/endings``
  (``org.position_link.manage``): ربط جديد، وإنهاء ربط معتمد؛ كلاهما معلق.
- ``POST /org/position-links/{id}/decision`` و ``POST /org/position-endings/{id}/decision``
  (``org.position_link.approve``): ``approve`` أو ``reject`` من غير من سجل وغير صاحب الربط.
"""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Request, status

from app.identity.api import ConnDep, SubjectDep, client_ip
from app.organization.holders import HolderService
from app.organization.knowledge import KnowledgeSettings
from app.organization.knowledge_routes import JsonBody, answered

router = APIRouter(prefix="/org", tags=["organization"])


def _call(name: str, *args: Any) -> dict[str, Any]:
    service = HolderService(KnowledgeSettings.from_defaults())
    return answered(getattr(service, name), *args)


@router.get("/position-links")
def links(
    request: Request, subject: SubjectDep, conn: ConnDep, status: str = "approved",
    position_id: UUID | None = None, limit: int | None = None, offset: int = 0,
) -> dict[str, Any]:  # fmt: skip
    return _call("links", conn, subject, status, position_id, limit, offset, client_ip(request))


@router.get("/positions/{position_id}/holder")
def holder(
    position_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, on: date | None = None
) -> dict[str, Any]:
    return _call("on", conn, subject, position_id, on, client_ip(request))


@router.post("/position-links", status_code=status.HTTP_201_CREATED)
def record(request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody) -> dict[str, Any]:
    return _call("record", conn, subject, body, client_ip(request))


@router.post("/position-links/{link_id}/decision")
def decide(
    link_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call("decide", conn, subject, link_id, body, client_ip(request))


@router.post("/position-links/{link_id}/endings", status_code=status.HTTP_201_CREATED)
def end(
    link_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call("end", conn, subject, link_id, body, client_ip(request))


@router.post("/position-endings/{ending_id}/decision")
def decide_ending(
    ending_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call("decide_ending", conn, subject, ending_id, body, client_ip(request))
