"""واجهة التصدير (C8، T-113): كل مسار يعيد الملف نفسه وبصمته في ``X-Content-SHA256``.

- ``POST /frameworks/{id}/exports/drafts``: المسودات المعتمدة (DOCX).
- ``POST /frameworks/{id}/exports/gaps``: الفجوات والتغطية والأدلة (XLSX).
- ``POST /frameworks/{id}/exports/audit-report``: ملاحظات تدقيق على معيار أيزو (DOCX).

``format=pdf`` يعيد 422 ``pdf_unavailable``. والرفض بالعربية: 403، و 404، و 409 ومعه ``items``
بالبنود المخالفة، و 422 للمدخل، و 503 بلا خدمة.
"""

from __future__ import annotations

from datetime import date
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field

from app.drafting.api import DraftNotFound
from app.identity.api import ConnDep, SubjectDep, client_ip
from app.policy.api import PermissionDenied, denial_detail
from app.reports.export.service import (
    MAX_DRAFTS,
    MAX_FINDINGS,
    ExportFile,
    ExportInvalid,
    ExportNotFound,
    ExportRefused,
    ExportService,
)

router = APIRouter(prefix="/frameworks/{framework_id}/exports", tags=["exports"])
Format = Annotated[str, Field(pattern=r"^[a-z]{2,10}$")]
Prose = Annotated[str, Field(min_length=1, max_length=4000)]


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DraftsExport(_Body):
    format: Format = "docx"
    draft_ids: Annotated[list[UUID], Field(min_length=1, max_length=MAX_DRAFTS)] | None = None


class GapsExport(_Body):
    format: Format = "xlsx"


class Finding(_Body):
    clause_code: Annotated[str, Field(pattern=r"^[0-9A-Za-z.]{1,20}$")]
    category: Literal["A", "B", "C"]
    statement_ar: Prose
    evidence_item_ids: Annotated[list[UUID], Field(min_length=1, max_length=50)]
    cause_ar: Prose
    correction_ar: Prose
    corrective_action_ar: Prose
    due_on: date
    closed_on: date | None = None


class AuditReport(_Body):
    format: Format = "docx"
    report_date: date
    findings: Annotated[list[Finding], Field(max_length=MAX_FINDINGS)]


def file_response(file: ExportFile) -> Response:
    headers = {
        "Content-Disposition": f'attachment; filename="{file.name}"',
        "X-Content-SHA256": file.sha256,
        "X-Data-Classification": file.classification,
        "Cache-Control": "no-store",
    }
    return Response(file.data, media_type=file.media_type, headers=headers)


def _call(
    request: Request, name: str, conn: Any, subject: Any, framework_id: UUID, body: BaseModel
) -> Response:
    service: ExportService | None = getattr(request.app.state, "exports", None)
    if service is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "خدمة التصدير غير مهيأة")
    try:
        file: ExportFile = getattr(service, name)(
            conn, subject, framework_id, body.model_dump(), client_ip(request)
        )
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except (ExportNotFound, DraftNotFound) as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ExportRefused as exc:
        detail = {"code": exc.code, "message": exc.message, "items": exc.items}
        raise HTTPException(status.HTTP_409_CONFLICT, detail) from exc
    except ExportInvalid as exc:
        invalid = {"code": exc.code, "message": exc.message}
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, invalid) from exc
    return file_response(file)


@router.post("/drafts")
def drafts(
    request: Request, subject: SubjectDep, conn: ConnDep, framework_id: UUID, body: DraftsExport
) -> Response:
    return _call(request, "drafts", conn, subject, framework_id, body)


@router.post("/gaps")
def gaps(
    request: Request, subject: SubjectDep, conn: ConnDep, framework_id: UUID, body: GapsExport
) -> Response:
    return _call(request, "gaps", conn, subject, framework_id, body)


@router.post("/audit-report")
def audit_report(
    request: Request, subject: SubjectDep, conn: ConnDep, framework_id: UUID, body: AuditReport
) -> Response:
    return _call(request, "audit_report", conn, subject, framework_id, body)
