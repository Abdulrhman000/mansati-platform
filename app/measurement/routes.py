"""واجهة دفتر القياس والعائد (C31، T-205؛ DS-07.R003، DS-07.R006 إلى DS-07.R008).

- ``GET`` و ``POST /measurement/references`` (``roi.reference.manage``)، و ``.../approve`` و
  ``.../reject`` (``roi.reference.approve``): تكلفة ساعة الجهة والوسيط الإقليمي بمصدرهما.
- ``GET`` و ``POST /measurement/procedures/{id}/evidence``: أدلة أرقام خط الأساس المقيسة.
- ``GET`` و ``POST /measurement/procedures/{id}/series``، و ``POST /measurement/series-links/{id}``
  ``/approve`` و ``/reject`` و ``/withdraw``: سلسلة المؤشر التي تقيس الإجراء، باعتماد غير من ربطها.
- ``POST /measurement/entries/direct-saving`` و ``/cost-avoidance`` و ``/cascade``
  (``roi.entry.manage``): قيد معلق بسجل قراره.
- ``POST /measurement/entries/{id}/approve`` و ``/reject`` و ``/withdraw`` (``roi.entry.approve``).
- ``POST /measurement/entries/{id}/net-saving`` (``roi.entry.manage``): صافي وفر معتمد بعد تكلفة
  النماذج المربوطة، حين تكتمل مدخلاته.
- ``GET /measurement/entries`` و ``/entries/{id}`` (بدرج إثباته) و ``/entries/{id}/verification``
  (إعادة الحساب) و ``/measurement/summary?from=&to=`` (``roi.read``).

الأخطاء بالعربية: 403 بلا منحة، و 404 لما ليس في المستأجر، و 409 للحالة أو الازدواج أو العقد المعلّق،
و 422 لحقل في الطلب، و 503 حين لا خدمة.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Body, HTTPException, Query, Request, status

from app.identity.api import ConnDep, SubjectDep, client_ip
from app.measurement.api import RoiConflict, RoiInvalid, RoiNotFound
from app.measurement.sources import AVOIDANCE, CASCADE, DIRECT
from app.policy.api import PermissionDenied, denial_detail

router = APIRouter(prefix="/measurement", tags=["measurement"])
JsonBody = Annotated[dict[str, Any], Body()]


def _call(request: Request, name: str, *args: Any) -> dict[str, Any]:
    service = getattr(request.app.state, "measurement", None)
    if service is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "خدمة دفتر القياس غير مهيأة")
    try:
        result: dict[str, Any] = getattr(service, name)(*args)
        return result
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except RoiNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except RoiConflict as exc:
        conflict = {"code": exc.code, "message": exc.message, "items": exc.items}
        raise HTTPException(status.HTTP_409_CONFLICT, conflict) from exc
    except RoiInvalid as exc:
        invalid = {"code": exc.code, "field": exc.field, "message": exc.message}
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, invalid) from exc


@router.get("/references")
def references(request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _call(request, "references", conn, subject)


@router.post("/references")
def propose(request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody) -> dict[str, Any]:
    return _call(request, "propose", conn, subject, body, client_ip(request))


@router.post("/references/{reference_id}/approve")
def approve_reference(
    reference_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "decide_reference", conn, subject, reference_id, body, True,
                 client_ip(request))  # fmt: skip


@router.post("/references/{reference_id}/reject")
def reject_reference(
    reference_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "decide_reference", conn, subject, reference_id, body, False,
                 client_ip(request))  # fmt: skip


@router.get("/procedures/{procedure_id}/evidence")
def links(
    procedure_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    return _call(request, "links", conn, subject, procedure_id)


@router.post("/procedures/{procedure_id}/evidence")
def link(
    procedure_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "link", conn, subject, procedure_id, body, client_ip(request))


@router.post("/entries/direct-saving")
def direct_saving(
    request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "record", conn, subject, DIRECT, body, client_ip(request))


@router.post("/entries/cost-avoidance")
def cost_avoidance(
    request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "record", conn, subject, AVOIDANCE, body, client_ip(request))


@router.post("/entries/cascade")
def cascade(request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody) -> dict[str, Any]:
    return _call(request, "record", conn, subject, CASCADE, body, client_ip(request))


@router.get("/procedures/{procedure_id}/series")
def series(
    procedure_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    return _call(request, "series", conn, subject, procedure_id)


@router.post("/procedures/{procedure_id}/series")
def link_series(
    procedure_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "link_series", conn, subject, procedure_id, body, client_ip(request))


@router.post("/series-links/{link_id}/approve")
def approve_series(
    link_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "decide_series", conn, subject, link_id, body, "approved",
                 client_ip(request))  # fmt: skip


@router.post("/series-links/{link_id}/reject")
def reject_series(
    link_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "decide_series", conn, subject, link_id, body, "rejected",
                 client_ip(request))  # fmt: skip


@router.post("/series-links/{link_id}/withdraw")
def withdraw_series(
    link_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "decide_series", conn, subject, link_id, body, "withdrawn",
                 client_ip(request))  # fmt: skip


@router.get("/entries")
def entries(
    request: Request, subject: SubjectDep, conn: ConnDep,
    status: Literal["pending", "approved", "rejected", "withdrawn"] | None = None,
    kind: Literal["direct_saving", "cost_avoidance", "cascade"] | None = None,
    limit: int | None = None, offset: int = 0,
) -> dict[str, Any]:  # fmt: skip
    return _call(request, "entries", conn, subject, status, kind, limit, offset)


@router.get("/entries/{entry_id}")
def entry(entry_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _call(request, "entry", conn, subject, entry_id)


@router.get("/entries/{entry_id}/verification")
def verification(
    entry_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    return _call(request, "verification", conn, subject, entry_id)


@router.post("/entries/{entry_id}/approve")
def approve(
    entry_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "approve", conn, subject, entry_id, body, client_ip(request))


@router.post("/entries/{entry_id}/reject")
def reject(
    entry_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "reject", conn, subject, entry_id, body, client_ip(request))


@router.post("/entries/{entry_id}/withdraw")
def withdraw(
    entry_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "withdraw", conn, subject, entry_id, body, client_ip(request))


@router.post("/entries/{entry_id}/net-saving")
def net_saving(
    entry_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    return _call(request, "record_net", conn, subject, entry_id, client_ip(request))


@router.get("/summary")
def summary(
    request: Request, subject: SubjectDep, conn: ConnDep,
    first: Annotated[date, Query(alias="from")], last: Annotated[date, Query(alias="to")],
) -> dict[str, Any]:  # fmt: skip
    return _call(request, "summary", conn, subject, first, last)


@router.get("/procedures/{procedure_id}/no-model-statements")
def no_model(
    procedure_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    return _call(request, "no_model", conn, subject, procedure_id)


@router.post("/procedures/{procedure_id}/no-model-statements")
def state_no_model(
    procedure_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "state_no_model", conn, subject, procedure_id, body, client_ip(request))


@router.post("/no-model-statements/{statement_id}/approve")
def approve_no_model(
    statement_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "decide_no_model", conn, subject, statement_id, body, "approved",
                 client_ip(request))  # fmt: skip


@router.post("/no-model-statements/{statement_id}/reject")
def reject_no_model(
    statement_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "decide_no_model", conn, subject, statement_id, body, "rejected",
                 client_ip(request))  # fmt: skip


@router.post("/no-model-statements/{statement_id}/withdraw")
def withdraw_no_model(
    statement_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "decide_no_model", conn, subject, statement_id, body, "withdrawn",
                 client_ip(request))  # fmt: skip
