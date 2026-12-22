"""واجهة سجل الأدلة (C4، T-106؛ DS-07.R011، DS-06.R007، DS-10.R032).

- ``POST /evidence`` (``evidence.submit``): بايتات الملف (``application/octet-stream``) واسمه في
  ``X-File-Name`` مرمَّزاً بالنسبة المئوية، والحقول في ``X-Evidence-Fields`` (كائن JSON نصي القيم
  بترميز base64، لا في الرابط: الرابط يُكتب في سجلات الوصول): ``subcriterion_id`` و ``title_ar`` و
  ``description_ar`` و ``requirement_id`` و ``evidence_date`` و ``unit_id`` ← دليل ``draft``.
- ``POST /evidence/{id}/submit`` و ``/approve`` و ``/reject`` (جسم ``{"reason_ar": ...}`` إلزامي).
- ``POST /evidence/{id}/replace`` (``evidence.replace``): بديل لدليل معتمد بالحقول نفسها.
- ``GET /evidence`` (مصفى ومقصور على النطاق) و ``GET /evidence/{id}``.
- ``POST /evidence/locks`` (``evidence.lock``): ``{"framework_id", "criterion", "period"}``.
- ``POST /evidence/locks/release`` (``evidence.unlock``): الحقول نفسها و ``reason_ar`` إلزامي.
- ``POST /evidence/{id}/link`` (``evidence.link``): ``{"subcriterion_id", "requirement_id",
  "unit_id"}`` ← دليل ``draft`` بالملف نفسه بلا رفع.
- ``POST /evidence/{id}/review`` (``evidence.approve``): تأكيد صلاحية دليل تغيّر بنده أو حُذف.
- ``GET /evidence/readiness?framework_id=`` و ``GET /evidence/summary?criterion=``
  (``evidence.read``).
- ``POST /kpi-series`` و ``GET /kpi-series/{id}`` و ``POST /kpi-series/{id}/values`` و
  ``POST /kpi-series/{id}/import`` (CSV أو XLSX)، و ``PUT /kpi-series/{id}/methodology``.

الأخطاء بالعربية: 422 للمدخل والملف المرفوض، و 409 للحالة (ليس مسودة، فترة مقفلة، بديل بلا تدقيق)،
و 404 لما ليس في مستأجر الفاعل، و 403 بلا منحة، و 503 حين لا خدمة.
"""

from __future__ import annotations

import json
from base64 import b64decode
from typing import Annotated, Any
from urllib.parse import unquote
from uuid import UUID

from fastapi import APIRouter, Body, Header, HTTPException, Query, Request, status

from app.evidence.api import (
    EvidenceConflict,
    EvidenceInvalid,
    EvidenceNotFound,
    EvidenceService,
    IndexTooLarge,
)
from app.identity.api import ConnDep, SubjectDep, client_ip
from app.integration.api import ConnectorRefused, FileRejected
from app.policy.api import PermissionDenied, denial_detail

router = APIRouter(tags=["evidence"])
_422 = status.HTTP_422_UNPROCESSABLE_CONTENT
Json = Annotated[dict[str, Any], Body()]
FileName = Annotated[str, Header(alias="X-File-Name", min_length=1, max_length=1024)]
Octets = Annotated[bytes, Body(media_type="application/octet-stream")]
# أطول الحقول (الوصف 2000 محرف والعنوان 300) بترميزها أقل من 16 KiB.
Fields = Annotated[str, Header(alias="X-Evidence-Fields", min_length=1, max_length=16384)]
FIELDS = (
    "subcriterion_id",
    "title_ar",
    "description_ar",
    "requirement_id",
    "evidence_date",
    "unit_id",
)


def _service(request: Request) -> EvidenceService:
    service: EvidenceService | None = getattr(request.app.state, "evidence", None)
    if service is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "خدمة الأدلة غير مهيأة")
    return service


def _call(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except EvidenceNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except EvidenceInvalid as exc:
        detail = {
            "code": exc.code,
            "message": exc.message,
            "errors": exc.errors,
            "total": exc.total,
        }
        raise HTTPException(_422, detail) from exc
    except EvidenceConflict as exc:
        detail = {"code": exc.code, "message": exc.message}
        raise HTTPException(status.HTTP_409_CONFLICT, detail) from exc
    except FileRejected as exc:
        raise HTTPException(_422, {"code": exc.code, "message": str(exc)}) from exc
    except ConnectorRefused as exc:
        detail = {
            "code": exc.code,
            "message": "استيراد الملفات غير متاح في باقة المستأجر",
            "upgrade_tier": exc.upgrade_tier,
        }
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail) from exc
    except IndexTooLarge as exc:
        raise HTTPException(_422, {"code": "index_too_large", "message": str(exc)}) from exc


def _fields(request: Request, encoded: str) -> dict[str, str]:
    if any(name in request.query_params for name in FIELDS):
        raise HTTPException(
            _422,
            {
                "code": "fields_in_query",
                "message": "حقول الدليل تُرسل في X-Evidence-Fields لا في الرابط",
            },
        )
    try:
        fields = json.loads(b64decode(encoded, validate=True))
    except (ValueError, RecursionError):
        fields = None
    if not isinstance(fields, dict) or not all(isinstance(v, str) for v in fields.values()):
        raise HTTPException(
            _422, {"code": "fields_malformed", "message": "تعذرت قراءة حقول الدليل المرسلة"}
        )
    return {k: v for k, v in fields.items() if k in FIELDS}


@router.post("/evidence", status_code=status.HTTP_201_CREATED)
def create(
    request: Request,
    subject: SubjectDep,
    conn: ConnDep,
    data: Octets,
    file_name: FileName,
    fields: Fields,
) -> dict[str, Any]:
    out: dict[str, Any] = _call(
        _service(request).create,
        conn,
        subject,
        data,
        unquote(file_name),
        _fields(request, fields),
        client_ip(request),
    )
    return out


@router.get("/evidence")
def list_evidence(
    request: Request,
    subject: SubjectDep,
    conn: ConnDep,
    limit: Annotated[int | None, Query()] = None,
    offset: Annotated[int, Query()] = 0,
) -> dict[str, Any]:
    query = {k: v for k, v in request.query_params.items() if k not in ("limit", "offset")}
    out: dict[str, Any] = _call(
        _service(request).list_items, conn, subject, query, limit, offset, client_ip(request)
    )
    return out


@router.get("/evidence/readiness")
def readiness(
    request: Request, subject: SubjectDep, conn: ConnDep, framework_id: UUID
) -> dict[str, Any]:
    out: dict[str, Any] = _call(_service(request).readiness, conn, subject, framework_id)
    return out


@router.get("/evidence/summary")
def summary(
    request: Request,
    subject: SubjectDep,
    conn: ConnDep,
    criterion: Annotated[str, Query(min_length=3, max_length=61)],
) -> dict[str, Any]:
    out: dict[str, Any] = _call(_service(request).summary, conn, subject, criterion)
    return out


@router.post("/evidence/locks", status_code=status.HTTP_201_CREATED)
def lock(request: Request, subject: SubjectDep, conn: ConnDep, body: Json) -> dict[str, Any]:
    out: dict[str, Any] = _call(_service(request).lock, conn, subject, body, client_ip(request))
    return out


@router.post("/evidence/locks/release")
def unlock(request: Request, subject: SubjectDep, conn: ConnDep, body: Json) -> dict[str, Any]:
    out: dict[str, Any] = _call(_service(request).unlock, conn, subject, body, client_ip(request))
    return out


@router.get("/evidence/{item_id}")
def get_evidence(
    item_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    out: dict[str, Any] = _call(_service(request).get, conn, subject, item_id, client_ip(request))
    return out


@router.post("/evidence/{item_id}/submit")
def submit(item_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    out: dict[str, Any] = _call(
        _service(request).submit, conn, subject, item_id, client_ip(request)
    )
    return out


@router.post("/evidence/{item_id}/approve")
def approve(item_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    out: dict[str, Any] = _call(
        _service(request).approve, conn, subject, item_id, client_ip(request)
    )
    return out


@router.post("/evidence/{item_id}/reject")
def reject(
    item_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: Json
) -> dict[str, Any]:
    out: dict[str, Any] = _call(
        _service(request).reject, conn, subject, item_id, body.get("reason_ar"), client_ip(request)
    )
    return out


@router.post("/evidence/{item_id}/link", status_code=status.HTTP_201_CREATED)
def link(
    item_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: Json
) -> dict[str, Any]:
    out: dict[str, Any] = _call(
        _service(request).link, conn, subject, item_id, body, client_ip(request)
    )
    return out


@router.post("/evidence/{item_id}/review")
def confirm_review(
    item_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    out: dict[str, Any] = _call(
        _service(request).confirm_review, conn, subject, item_id, client_ip(request)
    )
    return out


@router.post("/evidence/{item_id}/replace", status_code=status.HTTP_201_CREATED)
def replace(
    item_id: UUID,
    request: Request,
    subject: SubjectDep,
    conn: ConnDep,
    data: Octets,
    file_name: FileName,
    fields: Fields,
) -> dict[str, Any]:
    out: dict[str, Any] = _call(
        _service(request).replace,
        conn,
        subject,
        item_id,
        data,
        unquote(file_name),
        _fields(request, fields),
        client_ip(request),
    )
    return out


@router.post("/kpi-series", status_code=status.HTTP_201_CREATED)
def create_series(
    request: Request, subject: SubjectDep, conn: ConnDep, body: Json
) -> dict[str, Any]:
    out: dict[str, Any] = _call(
        _service(request).create_series, conn, subject, body, client_ip(request)
    )
    return out


@router.get("/kpi-series/{series_id}")
def get_series(
    series_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    out: dict[str, Any] = _call(_service(request).series, conn, subject, series_id)
    return out


@router.post("/kpi-series/{series_id}/values")
def add_values(
    series_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: Json
) -> dict[str, Any]:
    out: dict[str, Any] = _call(
        _service(request).add_values, conn, subject, series_id, body, client_ip(request)
    )
    return out


@router.put("/kpi-series/{series_id}/methodology")
def set_methodology(
    series_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: Json
) -> dict[str, Any]:
    out: dict[str, Any] = _call(
        _service(request).set_methodology, conn, subject, series_id, body, client_ip(request)
    )
    return out


@router.post("/kpi-series/{series_id}/import")
def import_values(
    series_id: UUID,
    request: Request,
    subject: SubjectDep,
    conn: ConnDep,
    data: Octets,
    file_name: FileName,
) -> dict[str, Any]:
    out: dict[str, Any] = _call(
        _service(request).import_values,
        conn,
        subject,
        series_id,
        data,
        unquote(file_name),
        client_ip(request),
    )
    return out
