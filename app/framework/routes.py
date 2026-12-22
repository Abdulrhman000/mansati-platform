"""واجهة محرك الأطر (C3؛ DS-03.R027، DS-06.R002، DS-06.R003، DS-06.R004).

- ``GET /frameworks`` و ``GET /frameworks/{id}`` و ``GET /frameworks/{id}/versions/{n}`` و
  ``GET /frameworks/{id}/versions/{n}/criteria/{code}`` (منحة المعيار تكفي) و
  ``GET /frameworks/{id}/diff?from=&to=`` (``framework.read``). ومن منحته معيار أو إدارة يقرأ من
  ``GET /frameworks`` أسماء الأطر المنشورة وحدها (``framework.published.read``).
- ``GET /frameworks/{id}/versions/{n}/preparation-estimate?channel_type=`` (``framework.read`` على
  الجهة): حصص محاور نظام النجوم لنوع قناة، «تقدير للإعداد، ليس وزناً رسمياً» (Q-311).
- ``GET /criteria/{id}/changes?from=&to=`` (``framework.read``، ومنحة المعيار تكفي): نص بند واحد قبل
  التغيير وبعده بين نسختين منشورتين.
- ``POST /frameworks`` و ``POST /frameworks/{id}/versions`` و ``POST /frameworks/{id}/criteria`` و
  ``PATCH /criteria/{id}`` و ``DELETE /criteria/{id}`` و ``POST /criteria/{id}/review`` و
  ``PUT /frameworks/{id}/rubric`` و ``POST /frameworks/import`` (XLSX) (``framework.manage``).
- ``POST /frameworks/{id}/import/document`` (``framework.extract``): 202 بمعرّف مهمة في طابور المهام
  (Q-263)؛ العامل يكتب مسودة عقدها ``llm_assisted`` تنتظر المراجعة، وتُقرأ بقراءة النسخة.
- ``POST /frameworks/{id}/publish`` بجسم ``{"version_no": n}`` (``framework.publish``).
- ``GET /frameworks/{id}/clause-statuses`` (``framework.read``، ومنحة المعيار ترى بنوده) و
  ``PUT /frameworks/{id}/clause-statuses/{code}`` بجسم ``{"version_no", "status", "reason"}``
  (``framework.clause_assess``): حالة تطبيق بند أيزو بحكم إنسان، لا تغطية أدلة.
- ``GET /framework-packs`` (``framework.read``) و ``POST /framework-packs/{pack_id}/instantiate``
  (``framework.manage``، T-105): مسودة من حزمة مرجعية لا تُنشر؛ 403 إن كانت خارج ``enabled_packs``.
- ``GET /references`` و ``GET /references/{id}`` (``framework.read``): سجل المراجع بطبعاته وروابط
  ناشريه وما استحقت مراجعته. لا مسار يعيد ملف دليل ولا نصه.
- ``POST /references/{id}/reviews`` (``framework.reference_verify``) و
  ``POST /references/{id}/reviews/{review_id}/decision`` (``framework.reference_approve``): نتيجة
  تحقق إنسان، ثم اعتماد غيره للطبعة الجديدة.

الملفات بايتات الجسم (``application/octet-stream``) واسمها في ``X-File-Name`` مرمَّزاً بالنسبة المئوية،
كـ ``/org/import``. الأخطاء بالعربية: 422 بالورقة والسطر، و 409 للحالة (نسخة مقفلة، مسودة قائمة)،
و 409 ``separation_of_duties`` لمن حرّر النسخة إن حاول نشرها (Q-260)، و 404 لما ليس في مستأجر الفاعل،
و 503 حين لا خدمة أو لا طابور استخراج مهيأ.
"""

from __future__ import annotations

from typing import Annotated, Any
from urllib.parse import unquote
from uuid import UUID

from fastapi import APIRouter, Body, Header, HTTPException, Query, Request, Response, status

from app.framework.record import FrameworkNotFound
from app.framework.reviews import ReviewRejected
from app.framework.service import (
    ExtractionPending,
    ExtractionUnavailable,
    FrameworkConflict,
    FrameworkInvalid,
    FrameworkService,
    PackNotEntitled,
)
from app.identity.api import ConnDep, SubjectDep, client_ip
from app.integration.api import ConnectorRefused, FileRejected
from app.policy.api import PermissionDenied, denial_detail

router = APIRouter(tags=["framework"])
_422 = status.HTTP_422_UNPROCESSABLE_CONTENT
_503 = status.HTTP_503_SERVICE_UNAVAILABLE
_REVIEW = {"invalid": _422, "conflict": status.HTTP_409_CONFLICT,
           "missing": status.HTTP_404_NOT_FOUND}  # fmt: skip
Json = Annotated[dict[str, Any], Body()]
FileName = Annotated[str, Header(alias="X-File-Name", min_length=1, max_length=1024)]
Octets = Annotated[bytes, Body(media_type="application/octet-stream")]


def _service(request: Request) -> FrameworkService:
    service: FrameworkService | None = getattr(request.app.state, "frameworks", None)
    if service is None:
        raise HTTPException(_503, "خدمة الأطر غير مهيأة")
    return service


def _call(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except FrameworkNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except FrameworkInvalid as exc:
        detail = {"code": "invalid", "message": exc.message, "total": exc.total,
                  "errors": exc.errors}  # fmt: skip
        raise HTTPException(_422, detail) from exc
    except FrameworkConflict as exc:
        detail = {"code": exc.code, "message": exc.message}
        raise HTTPException(status.HTTP_409_CONFLICT, detail) from exc
    except ReviewRejected as exc:
        raise HTTPException(_REVIEW[exc.kind], {"code": exc.code, "message": exc.message}) from exc
    except FileRejected as exc:
        raise HTTPException(_422, {"code": exc.code, "message": str(exc)}) from exc
    except ConnectorRefused as exc:
        detail = {"code": exc.code, "message": "استيراد الملفات غير متاح في باقة المستأجر",
                  "upgrade_tier": exc.upgrade_tier}  # fmt: skip
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail) from exc
    except PackNotEntitled as exc:
        detail = {"code": "pack_not_enabled", "license_pack": exc.license_pack,
                  "message": "الحزمة غير مفعّلة في رخصة المستأجر وباقته"}  # fmt: skip
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail) from exc
    except ExtractionUnavailable as exc:
        raise HTTPException(_503, {"code": "extraction_unavailable", "message": str(exc)}) from exc
    except ExtractionPending as exc:
        retry = None if exc.retry_after is None else exc.retry_after.isoformat()
        detail = {"code": "drafting_pending", "message": exc.message, "retry_after": retry}
        raise HTTPException(_503, detail) from exc


@router.get("/frameworks")
def list_frameworks(request: Request, subject: SubjectDep, conn: ConnDep) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = _call(_service(request).frameworks, conn, subject)
    return found


@router.post("/frameworks", status_code=status.HTTP_201_CREATED)
def create_framework(
    request: Request, subject: SubjectDep, conn: ConnDep, body: Json
) -> dict[str, Any]:
    text = {k: str(body.get(k) or "") for k in ("code", "framework_type", "name_ar")}
    name_en = body.get("name_en")
    created: dict[str, Any] = _call(
        _service(request).create, conn, subject, text["code"], text["framework_type"],
        text["name_ar"], None if name_en is None else str(name_en), client_ip(request),
    )  # fmt: skip
    return created


@router.post("/frameworks/import")
def import_framework(
    request: Request, subject: SubjectDep, conn: ConnDep, data: Octets, file_name: FileName
) -> dict[str, Any]:
    result: dict[str, Any] = _call(_service(request).import_xlsx, conn, subject, data,
                                   unquote(file_name), client_ip(request))  # fmt: skip
    return result


@router.get("/framework-packs")
def list_packs(request: Request, subject: SubjectDep) -> list[dict[str, Any]]:
    found: list[dict[str, Any]] = _call(_service(request).packs, subject)
    return found


@router.post("/framework-packs/{pack_id}/instantiate", status_code=status.HTTP_201_CREATED)
def instantiate_pack(
    pack_id: str, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    created: dict[str, Any] = _call(_service(request).instantiate_pack, conn, subject, pack_id,
                                    client_ip(request))  # fmt: skip
    return created


@router.get("/references")
def list_references(request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    found: dict[str, Any] = _call(_service(request).references, conn, subject)
    return found


@router.get("/references/{reference_id}")
def get_reference(
    reference_id: str, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    found: dict[str, Any] = _call(_service(request).reference, conn, subject, reference_id)
    return found


@router.post("/references/{reference_id}/reviews", status_code=status.HTTP_201_CREATED)
def review_reference(
    reference_id: str, request: Request, subject: SubjectDep, conn: ConnDep, body: Json
) -> dict[str, Any]:
    done: dict[str, Any] = _call(_service(request).review_reference, conn, subject, reference_id,
                                 body, client_ip(request))  # fmt: skip
    return done


@router.post("/references/{reference_id}/reviews/{review_id}/decision")
def decide_reference(
    reference_id: str, review_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep,
    body: Json,
) -> dict[str, Any]:  # fmt: skip
    done: dict[str, Any] = _call(_service(request).decide_reference, conn, subject, reference_id,
                                 review_id, body, client_ip(request))  # fmt: skip
    return done


@router.get("/frameworks/{framework_id}")
def get_framework(
    framework_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    found: dict[str, Any] = _call(_service(request).get, conn, subject, framework_id)
    return found


@router.post("/frameworks/{framework_id}/versions", status_code=status.HTTP_201_CREATED)
def new_version(
    framework_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    created: dict[str, Any] = _call(_service(request).new_version, conn, subject, framework_id,
                                    client_ip(request))  # fmt: skip
    return created


@router.get("/frameworks/{framework_id}/versions/{version_no}")
def get_version(
    framework_id: UUID, version_no: int, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    found: dict[str, Any] = _call(_service(request).version, conn, subject, framework_id,
                                  version_no)  # fmt: skip
    return found


@router.get("/frameworks/{framework_id}/versions/{version_no}/preparation-estimate")
def get_preparation_estimate(
    request: Request, subject: SubjectDep, conn: ConnDep, framework_id: UUID, version_no: int,
    channel_type: Annotated[str, Query(max_length=60)],
) -> dict[str, Any]:  # fmt: skip
    found: dict[str, Any] = _call(_service(request).preparation_estimate, conn, subject,
                                  framework_id, version_no, channel_type)  # fmt: skip
    return found


@router.get("/frameworks/{framework_id}/versions/{version_no}/criteria/{code}")
def get_criterion(
    framework_id: UUID, version_no: int, code: str, request: Request, subject: SubjectDep,
    conn: ConnDep,
) -> dict[str, Any]:  # fmt: skip
    found: dict[str, Any] = _call(_service(request).criterion, conn, subject, framework_id,
                                  version_no, code)  # fmt: skip
    return found


@router.get("/frameworks/{framework_id}/diff")
def get_diff(
    framework_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep,
    old: Annotated[int, Query(alias="from")], new: Annotated[int, Query(alias="to")],
) -> dict[str, Any]:  # fmt: skip
    found: dict[str, Any] = _call(_service(request).diff, conn, subject, framework_id, old, new)
    return found


@router.get("/criteria/{node_id}/changes")
def get_node_changes(
    node_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep,
    old: Annotated[int, Query(alias="from")], new: Annotated[int, Query(alias="to")],
) -> dict[str, Any]:  # fmt: skip
    found: dict[str, Any] = _call(_service(request).node_changes, conn, subject, node_id, old, new)
    return found


@router.post("/frameworks/{framework_id}/criteria", status_code=status.HTTP_201_CREATED)
def add_criterion(
    framework_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: Json
) -> dict[str, Any]:
    created: dict[str, Any] = _call(_service(request).add_node, conn, subject, framework_id, body,
                                    client_ip(request))  # fmt: skip
    return created


@router.put("/frameworks/{framework_id}/rubric")
def put_rubric(
    framework_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: Json
) -> dict[str, Any] | None:
    rubric: dict[str, Any] | None = _call(_service(request).set_rubric, conn, subject,
                                          framework_id, body, client_ip(request))  # fmt: skip
    return rubric


@router.get("/frameworks/{framework_id}/clause-statuses")
def get_clause_statuses(
    framework_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    found: dict[str, Any] = _call(_service(request).clause_statuses, conn, subject, framework_id)
    return found


@router.put("/frameworks/{framework_id}/clause-statuses/{code}")
def put_clause_status(
    framework_id: UUID, code: str, request: Request, subject: SubjectDep, conn: ConnDep, body: Json
) -> dict[str, Any]:
    done: dict[str, Any] = _call(_service(request).set_clause_status, conn, subject, framework_id,
                                 code, body, client_ip(request))  # fmt: skip
    return done


@router.post("/frameworks/{framework_id}/publish")
def publish(
    framework_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: Json
) -> dict[str, Any]:
    number = body.get("version_no")
    if isinstance(number, bool) or not isinstance(number, int):
        detail = {"code": "version_no_required",
                  "message": "النشر يتطلب رقم النسخة التي رُوجعت (version_no)"}  # fmt: skip
        raise HTTPException(_422, detail)
    published: dict[str, Any] = _call(_service(request).publish, conn, subject, framework_id,
                                      number, client_ip(request))  # fmt: skip
    return published


@router.post("/frameworks/{framework_id}/import/document", status_code=status.HTTP_202_ACCEPTED)
def import_document(
    framework_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, data: Octets,
    file_name: FileName, classification: str = "internal",
) -> dict[str, Any]:  # fmt: skip
    result: dict[str, Any] = _call(_service(request).extract_document, conn, subject, framework_id,
                                   data, unquote(file_name), classification,
                                   client_ip(request))  # fmt: skip
    return result


@router.patch("/criteria/{node_id}")
def patch_criterion(
    node_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: Json
) -> dict[str, Any]:
    updated: dict[str, Any] = _call(_service(request).update_node, conn, subject, node_id, body,
                                    client_ip(request))  # fmt: skip
    return updated


@router.delete("/criteria/{node_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_criterion(
    node_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> Response:
    _call(_service(request).delete_node, conn, subject, node_id, client_ip(request))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/criteria/{node_id}/review")
def review_criterion(
    node_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    reviewed: dict[str, Any] = _call(_service(request).review_node, conn, subject, node_id,
                                     client_ip(request))  # fmt: skip
    return reviewed
