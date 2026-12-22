"""واجهة الرسم المؤسسي (C2، T-101e؛ DS-02.R008):

- ``POST /org/import`` (``org.import``، مدير النظام): جسم الطلب بايتات الملف
  (``application/octet-stream``)، واسمه في الرأس ``X-File-Name`` مرمَّزاً بالنسبة المئوية (UTF-8)،
  فالامتداد يُطابق نوعه من المحتوى. XLSX بأوراقه، و CSV كيان واحد يسمّيه ``?entity=``. كله أو لا شيء:
  أخطاء الصفوف 422 بالعربية وأرقام الأسطر، والملف غير الآمن 422 برمز الموصل، والقدرة غير المستحقة
  403 بـ ``upgrade_tier``.
- ``GET /org/graph`` (``?root=`` لشجرة وحدة)، و ``GET /org/units/{id}/chain``، و
  ``GET /org/positions/{id}/chain`` (``org.read``، كل الأدوار).

**T-101-cont:** ``GET /org/graph`` يخفي أسماء الأشخاص (``***``، و ``masked``) عمن لا يملك
``org.personal.read`` (Q-235)، ويستبعد الوحدات غير النشطة ووظائفها ما لم يُطلب
``?include_inactive=true`` (Q-237، و ``GET /org/sops`` كذلك). وواجهات الكتابة (``org.manage``،
Q-248): ``POST /org/mandates`` و ``POST /org/sops`` و ``POST /org/sops/{id}/raci``، بفحص الاستيراد
نفسه (422 ``invalid_request`` بالأخطاء العربية ورقم العنصر)، وبنطاق الإدارة على وحدة المورد.

- ``GET /org/units`` (``org.read``): أسماء الوحدات النشطة للاختيار منها؛ ومن منحته إدارة يقرأ وحدته
  وما تحتها وحدها، بلا أصلها (T-117).
- ``GET /org/units/{id}`` (الوحدة باختصاصاتها وأرقام إجراءاتها، ``organization-unit``)، و
  ``GET /org/sops`` (``?unit=`` لشجرة وحدة)، و ``GET /org/sops/{id}`` (الخطوات و ``task_class``
  و RACI بعلامات المراجعة) (``org.read``؛ T-102e، DS-02.R001).

القراءة لمورد في وحدة تقبل منحة نطاق الإدارة على الوحدة أو ما فوقها (Q-180)، والرسم كله لا يقبلها.
كلها خلف ``authorize()`` بحالة الرخصة وفي ``tenant_scope`` الفاعل؛ عقدة مستأجر آخر لا تُرى (404).
الخدمة من ``app.state.org`` (يضعها الإقلاع حين يُضبط ``MANSATI_FILES_DIR``)؛ غيابها ← 503.
لا واجهة رسومية هنا (T-117).
"""

from __future__ import annotations

from typing import Annotated, Any
from urllib.parse import unquote
from uuid import UUID

from fastapi import APIRouter, Body, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.identity.api import ConnDep, SubjectDep, client_ip
from app.integration.api import ConnectorRefused, FileRejected
from app.organization.graph import Entity
from app.organization.record import OrgNotFound
from app.organization.service import OrgImportInvalid, OrgService, OrgWriteInvalid
from app.policy.api import PermissionDenied, denial_detail

router = APIRouter(prefix="/org", tags=["organization"])
_422 = status.HTTP_422_UNPROCESSABLE_CONTENT


def _service(request: Request) -> OrgService:
    service: OrgService | None = getattr(request.app.state, "org", None)
    if service is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "خدمة الهيكل غير مهيأة")
    return service


def _call(fn: Any, *args: Any, **kwargs: Any) -> Any:
    try:
        return fn(*args, **kwargs)
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except OrgNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "لا عقدة بهذا المعرّف") from exc
    except OrgImportInvalid as exc:
        detail = {"code": "invalid_rows", "message": exc.message, "total": exc.total,
                  "errors": exc.errors}  # fmt: skip
        raise HTTPException(_422, detail) from exc
    except OrgWriteInvalid as exc:
        detail = {"code": "invalid_request", "message": exc.message, "total": exc.total,
                  "errors": exc.errors}  # fmt: skip
        raise HTTPException(_422, detail) from exc
    except FileRejected as exc:
        raise HTTPException(_422, {"code": exc.code, "message": str(exc)}) from exc
    except ConnectorRefused as exc:
        detail = {"code": exc.code, "message": "استيراد الملفات غير متاح في باقة المستأجر",
                  "upgrade_tier": exc.upgrade_tier}  # fmt: skip
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail) from exc


@router.post("/import")
def import_org(
    request: Request, subject: SubjectDep, conn: ConnDep,
    data: Annotated[bytes, Body(media_type="application/octet-stream")],
    file_name: Annotated[str, Header(alias="X-File-Name", min_length=1, max_length=1024)],
    entity: Annotated[Entity, Query()] = "units",
) -> dict[str, Any]:  # fmt: skip
    service = _service(request)
    result: dict[str, Any] = _call(service.import_file, conn, subject, data, unquote(file_name),
                                   entity, client_ip(request))  # fmt: skip
    return result


@router.get("/graph")
def get_graph(
    request: Request, subject: SubjectDep, conn: ConnDep, root: UUID | None = None,
    include_inactive: bool = False,
) -> dict[str, Any]:  # fmt: skip
    graph: dict[str, Any] = _call(_service(request).graph, conn, subject, root, include_inactive,
                                  client_ip(request))  # fmt: skip
    return graph


@router.get("/units")
def unit_names(request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return {"units": _call(_service(request).unit_names, conn, subject)}


@router.get("/units/{unit_id}/chain")
def unit_chain(
    unit_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> list[dict[str, Any]]:
    chain: list[dict[str, Any]] = _call(_service(request).unit_chain, conn, subject, unit_id)
    return chain


@router.get("/positions/{position_id}/chain")
def reporting_chain(
    position_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> list[dict[str, Any]]:
    service = _service(request)
    chain: list[dict[str, Any]] = _call(service.reporting_chain, conn, subject, position_id)
    return chain


@router.get("/units/{unit_id}")
def get_unit(unit_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    unit: dict[str, Any] = _call(_service(request).unit, conn, subject, unit_id)
    return unit


@router.get("/sops")
def list_sops(
    request: Request, subject: SubjectDep, conn: ConnDep, unit: UUID | None = None,
    include_inactive: bool = False,
) -> list[dict[str, Any]]:  # fmt: skip
    sops: list[dict[str, Any]] = _call(_service(request).sops, conn, subject, unit,
                                       include_inactive)  # fmt: skip
    return sops


@router.get("/sops/{sop_id}")
def get_sop(sop_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    sop: dict[str, Any] = _call(_service(request).sop, conn, subject, sop_id)
    return sop


# --- الكتابة (Q-248): الحقول نصوص، وفحصها (الرمز والطول والقيم العربية) فحص الاستيراد نفسه ---

_Text = Annotated[str, Field(max_length=2000)]


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MandateBody(_Body):
    code: _Text
    unit_code: _Text
    text_ar: _Text


class RaciBody(_Body):
    role: _Text
    position_code: _Text


class StepBody(_Body):
    step_no: int
    title_ar: _Text
    mandate_code: _Text
    task_class: _Text
    raci: list[RaciBody] | None = Field(default=None, max_length=200)


class SopBody(_Body):
    code: _Text
    title_ar: _Text
    unit_code: _Text
    owner_position_code: _Text | None = None
    steps: list[StepBody] | None = Field(default=None, max_length=999)


class StepRaci(_Body):
    step_no: int
    raci: list[RaciBody] = Field(min_length=1, max_length=200)


class RaciRequest(_Body):
    steps: list[StepRaci] = Field(min_length=1, max_length=999)


@router.post("/mandates")
def save_mandate(
    body: MandateBody, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    result: dict[str, Any] = _call(_service(request).save_mandate, conn, subject,
                                   body.model_dump(), client_ip(request))  # fmt: skip
    return result


@router.post("/sops")
def save_sop(body: SopBody, request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    result: dict[str, Any] = _call(_service(request).save_sop, conn, subject, body.model_dump(),
                                   client_ip(request))  # fmt: skip
    return result


@router.post("/sops/{sop_id}/raci")
def save_raci(
    sop_id: UUID, body: RaciRequest, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    result: dict[str, Any] = _call(_service(request).save_raci, conn, subject, sop_id,
                                   body.model_dump(), client_ip(request))  # fmt: skip
    return result
