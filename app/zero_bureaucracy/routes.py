"""واجهة خط الأساس لتصفير البيروقراطية (C25، T-201؛ DS-04.R002 إلى DS-04.R004).

- ``POST /zb/procedures`` (``zb.procedure.manage``): إجراء من نموذج، برقمه. يستبدل مسودته، أو يفتح
  نسخة تالية بعد التجميد.
- ``POST /zb/procedures/import``: بايتات XLSX واسم الملف في ``X-File-Name`` مرمَّزاً بالنسبة
  المئوية، كـ ``POST /org/import``.
- ``GET /zb/procedures?limit=&offset=`` و ``GET /zb/procedures/{id}?version=``
  (``zb.procedure.read``).
- ``POST /zb/procedures/{id}/freeze`` (``zb.baseline.freeze``): ``{"version", "content_sha256"}``
  كما قُرئا، بيد من لم يحرر المسودة.

الأخطاء بالعربية: 403 بلا منحة، و 404 لما ليس في المستأجر، و 409 للحالة أو العقد المعلّق، و 422
للمحتوى بمواضعه (حقل الطلب، أو الورقة والسطر)، و 503 حين لا خدمة.
"""

from __future__ import annotations

from typing import Annotated, Any
from urllib.parse import unquote
from uuid import UUID

from fastapi import APIRouter, Body, Header, HTTPException, Query, Request, status

from app.identity.api import ConnDep, SubjectDep, client_ip
from app.integration.api import ConnectorRefused, FileRejected
from app.policy.api import PermissionDenied, denial_detail
from app.zero_bureaucracy.api import BaselineService, ProcedureNotFound, ZbConflict, ZbInvalid

router = APIRouter(prefix="/zb", tags=["zero_bureaucracy"])
_422 = status.HTTP_422_UNPROCESSABLE_CONTENT
JsonBody = Annotated[dict[str, Any], Body()]
FileName = Annotated[str, Header(alias="X-File-Name", min_length=1, max_length=1024)]
Octets = Annotated[bytes, Body(media_type="application/octet-stream")]


def _call(request: Request, name: str, *args: Any) -> dict[str, Any]:
    service: BaselineService | None = getattr(request.app.state, "zero_bureaucracy", None)
    if service is None:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE, "خدمة تصفير البيروقراطية غير مهيأة"
        )
    try:
        result: dict[str, Any] = getattr(service, name)(*args)
        return result
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except ProcedureNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ZbConflict as exc:
        conflict = {"code": exc.code, "message": exc.message}
        raise HTTPException(status.HTTP_409_CONFLICT, conflict) from exc
    except ZbInvalid as exc:
        invalid = {"code": "invalid_request", "message": exc.message, "errors": exc.errors,
                   "total": exc.total}  # fmt: skip
        raise HTTPException(_422, invalid) from exc
    except FileRejected as exc:
        raise HTTPException(_422, {"code": exc.code, "message": str(exc)}) from exc
    except ConnectorRefused as exc:
        refused = {"code": exc.code, "upgrade_tier": exc.upgrade_tier,
                   "message": "استيراد الملفات غير متاح في باقة المستأجر"}  # fmt: skip
        raise HTTPException(status.HTTP_403_FORBIDDEN, refused) from exc


@router.post("/procedures")
def save(request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody) -> dict[str, Any]:
    return _call(request, "save", conn, subject, body, client_ip(request))


@router.post("/procedures/import")
def import_procedures(
    request: Request, subject: SubjectDep, conn: ConnDep, data: Octets, file_name: FileName
) -> dict[str, Any]:
    return _call(request, "import_file", conn, subject, data, unquote(file_name),
                 client_ip(request))  # fmt: skip


@router.get("/procedures")
def procedures(
    request: Request, subject: SubjectDep, conn: ConnDep, limit: int | None = None, offset: int = 0
) -> dict[str, Any]:
    return _call(request, "procedures", conn, subject, limit, offset)


@router.get("/procedures/{procedure_id}")
def procedure(
    procedure_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep,
    version: Annotated[int | None, Query(ge=1, le=2**31 - 1)] = None,
) -> dict[str, Any]:  # fmt: skip
    return _call(request, "procedure", conn, subject, procedure_id, version)


@router.post("/procedures/{procedure_id}/freeze")
def freeze(
    procedure_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "freeze", conn, subject, procedure_id, body, client_ip(request))
