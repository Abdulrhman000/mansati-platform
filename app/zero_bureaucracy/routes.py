"""واجهة خط الأساس لتصفير البيروقراطية (C25، T-201؛ DS-04.R002 إلى DS-04.R004).

- ``POST /zb/procedures`` (``zb.procedure.manage``): إجراء من نموذج، برقمه. يستبدل مسودته، أو يفتح
  نسخة تالية بعد التجميد.
- ``POST /zb/procedures/import``: بايتات XLSX واسم الملف في ``X-File-Name`` مرمَّزاً بالنسبة
  المئوية، كـ ``POST /org/import``.
- ``GET /zb/procedures?limit=&offset=`` و ``GET /zb/procedures/{id}?version=``
  (``zb.procedure.read``).
- ``POST /zb/procedures/{id}/freeze`` (``zb.baseline.freeze``): ``{"version", "content_sha256"}``
  كما قُرئا، بيد من لم يحرر المسودة.

الفرز (T-202؛ C25 الخطوتان 2 و 3):

- ``GET`` و ``POST /zb/rulesets`` (``zb.ruleset.manage``)، و ``POST /zb/rulesets/approve``
  (``zb.ruleset.approve``): نسخ القواعد واعتمادها.
- ``GET /zb/rulesets/review``: آخر نسخة وفرقها عن السارية وحساب ملفها، لمن يعتمدها. و ``GET`` و
  ``POST /zb/rulesets/platform`` (``zb.ruleset.manage``): نسخة منصة أحدث، وأخذها مسودة (T-203-cont).
- ``POST /zb/import-tool`` (``zb.ruleset.manage``): بايتات ملف الأداة كما في استيراد الإجراءات، و
  ``base_sha256`` بصمة آخر نسخة قواعد. ينتج مسودة بحساب ما في الملف، و ``GET`` يعيده لنسخة (T-203).
- ``POST /zb/procedures/{id}/triage`` (``zb.triage.run``) و ``GET`` لآخر فرز.
- ``POST /zb/decisions/{id}/approve`` و ``.../reject`` (``zb.decision.approve``): بيد غير من فرز.
- ``POST`` و ``GET /zb/portfolio``: ترتيب الإجراءات بمنحة المستأجر.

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
from app.zero_bureaucracy.api import ProcedureNotFound, ZbConflict, ZbInvalid

router = APIRouter(prefix="/zb", tags=["zero_bureaucracy"])
_422 = status.HTTP_422_UNPROCESSABLE_CONTENT
JsonBody = Annotated[dict[str, Any], Body()]
FileName = Annotated[str, Header(alias="X-File-Name", min_length=1, max_length=1024)]
Octets = Annotated[bytes, Body(media_type="application/octet-stream")]


def _triage(request: Request, name: str, *args: Any) -> dict[str, Any]:
    return _call(request, name, *args, service_name="zb_triage")


def _call(
    request: Request, name: str, *args: Any, service_name: str = "zero_bureaucracy"
) -> dict[str, Any]:
    service = getattr(request.app.state, service_name, None)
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


@router.post("/procedures/{procedure_id}/triage")
def triage(
    procedure_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _triage(request, "triage", conn, subject, procedure_id, body, client_ip(request))


@router.get("/procedures/{procedure_id}/triage")
def latest_triage(
    procedure_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep
) -> dict[str, Any]:
    return _triage(request, "latest", conn, subject, procedure_id)


@router.post("/decisions/{decision_id}/approve")
def approve(
    decision_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _triage(request, "approve", conn, subject, decision_id, body, client_ip(request))


@router.post("/decisions/{decision_id}/reject")
def reject(
    decision_id: UUID, request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _triage(request, "reject", conn, subject, decision_id, body, client_ip(request))


@router.get("/rulesets")
def rulesets(
    request: Request, subject: SubjectDep, conn: ConnDep,
    version: Annotated[int | None, Query(ge=1, le=2**31 - 1)] = None,
) -> dict[str, Any]:  # fmt: skip
    return _triage(request, "rules", conn, subject, version)


@router.post("/rulesets")
def save_ruleset(
    request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _triage(request, "save_rules", conn, subject, body, client_ip(request))


@router.post("/rulesets/approve")
def approve_ruleset(
    request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _triage(request, "approve_rules", conn, subject, body, client_ip(request))


@router.get("/rulesets/review")
def review_ruleset(request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _call(request, "review", conn, subject, service_name="zb_rules")


@router.get("/rulesets/platform")
def platform_ruleset(request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _call(request, "platform", conn, subject, service_name="zb_rules")


@router.post("/rulesets/platform")
def adopt_platform_ruleset(
    request: Request, subject: SubjectDep, conn: ConnDep, body: JsonBody
) -> dict[str, Any]:
    return _call(request, "adopt", conn, subject, body, client_ip(request), service_name="zb_rules")


@router.post("/import-tool")
def import_tool(
    request: Request, subject: SubjectDep, conn: ConnDep, data: Octets, file_name: FileName,
    base_sha256: Annotated[str | None, Query(pattern="^[0-9a-f]{64}$")] = None,
) -> dict[str, Any]:  # fmt: skip
    return _call(request, "import_tool", conn, subject, data, unquote(file_name), base_sha256,
                 client_ip(request), service_name="zb_tool")  # fmt: skip


@router.get("/import-tool")
def import_tool_report(
    request: Request, subject: SubjectDep, conn: ConnDep,
    version: Annotated[int | None, Query(ge=1, le=2**31 - 1)] = None,
) -> dict[str, Any]:  # fmt: skip
    return _call(request, "report", conn, subject, version, service_name="zb_tool")


@router.post("/portfolio")
def rank(request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _triage(request, "rank", conn, subject, client_ip(request))


@router.get("/portfolio")
def portfolio(request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    return _triage(request, "portfolio", conn, subject)
