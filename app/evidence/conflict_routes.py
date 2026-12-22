"""واجهة تعارض أرقام المؤشرات (C4، C35؛ T-116-cont؛ DS-02.R003). شاشاتها T-117.

- ``GET /evidence/conflicts?state=open|resolved|all`` (``evidence.read``): تنبيهات الإدارة: ما
  له مصدر في نطاق القارئ وحده، بصفحات (``limit`` و ``offset``).
- ``GET /evidence/conflicts/{id}``: القيم بفتراتها ومصادرها، وتعريف كل سلسلة وما ينقصه بالعربية،
  والفروق، ومن يحسم (``decider``)، والقرار إن وُجد.
- ``POST /evidence/conflicts/{id}/decision`` (``evidence.conflict.resolve`` على كل المصادر):
  ``{"outcome": "merge", "revision", "reason_ar", "adopted_series_id", "values": [{"period",
  "value"}], "definition": {"formula_ar", "source_ar", "frequency", "owner_unit_id" أو
  "owner_position_id"}}`` أو ``{"outcome": "rename", "revision", "reason_ar", "names":
  [{"series_id", "name_ar"}]}``. ``revision`` كما قرأه المقرر.

422 لمدخل ناقص أو خطأ (الرسالة تسمي الناقص)، و 409 لتعارض محسوم أو تغيّر أو عقد لم يُضم، و 404 لما ليس
في مستأجر الفاعل، و 403 بلا منحة أو لمن قدّم رقماً.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Query, Request

from app.evidence.routes import Json, _call, _service
from app.identity.api import ConnDep, SubjectDep, client_ip

router = APIRouter(prefix="/evidence/conflicts", tags=["evidence"])


@router.get("")
def list_conflicts(
    request: Request, subject: SubjectDep, conn: ConnDep,
    state: Annotated[str, Query(max_length=20)] = "open",
    limit: Annotated[int | None, Query()] = None, offset: Annotated[int, Query()] = 0,
) -> dict[str, Any]:  # fmt: skip
    out: dict[str, Any] = _call(
        _service(request).list_conflicts, conn, subject, state, limit, offset
    )
    return out


@router.get("/{conflict_id}")
def get_conflict(
    request: Request, subject: SubjectDep, conn: ConnDep, conflict_id: UUID
) -> dict[str, Any]:
    out: dict[str, Any] = _call(_service(request).get_conflict, conn, subject, conflict_id)
    return out


@router.post("/{conflict_id}/decision")
def decide(
    request: Request, subject: SubjectDep, conn: ConnDep, conflict_id: UUID, body: Json
) -> dict[str, Any]:
    out: dict[str, Any] = _call(
        _service(request).decide_conflict, conn, subject, conflict_id, body, client_ip(request)
    )
    return out
