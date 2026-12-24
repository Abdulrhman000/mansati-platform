"""واجهة التقارير المميزة (C27، T-207).

- ``GET /reports/templates``: القوالب بإصدارها وبصمتها.
- ``POST /reports/{القالب}``: الملف (DOCX) وبصمته في ``X-Content-SHA256``.
- ``POST /reports/{القالب}/proof``: درج الإثبات وما ينقص، بلا ملف.

شهادة العائد بـ ``entry_id``، والملخص الربعي بـ ``period`` (``2026-Q1``)، وتقرير القيادة بـ
``period`` (``2026-03``) و ``situation``، وملف الترشح بـ ``framework_id`` ومعه ``draft_ids``
اختياراً. وحزمة أدلة التميز بـ
``framework_id`` و ``from_month`` و ``to_month``. والمحفظة والإنذار المبكر بلا معرّف.
والمتلقي ``reader_code`` أو ``audience_level``.
الأخطاء كواجهة التصدير.
"""

from __future__ import annotations

from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field

from app.advisor.api import AdvisorRejected
from app.evidence.api import EvidenceInvalid
from app.gap_engine.api import GapConflict
from app.identity.api import ConnDep, SubjectDep, client_ip
from app.measurement.api import RoiConflict, RoiInvalid, RoiNotFound
from app.policy.api import PermissionDenied, denial_detail
from app.register.api import RegisterUnresolved
from app.reports.export.routes import Format, file_response
from app.reports.export.service import MAX_DRAFTS, ExportInvalid, ExportNotFound, ExportRefused
from app.zero_bureaucracy.api import ProcedureNotFound, ZbConflict

router = APIRouter(prefix="/reports", tags=["reports"])
Code = Annotated[str, Field(min_length=1, max_length=60)]


class Recipient(BaseModel):
    model_config = ConfigDict(extra="forbid")
    format: Format = "docx"
    reader_code: Code | None = None
    audience_level: Code | None = None


class Certificate(Recipient):
    entry_id: UUID


class Quarter(Recipient):
    period: Code


class Monthly(Quarter):
    situation: Code | None = None


class Submission(Recipient):
    framework_id: UUID
    draft_ids: Annotated[list[UUID], Field(min_length=1, max_length=MAX_DRAFTS)] | None = None


class Pack(Recipient):
    framework_id: UUID
    from_month: Code
    to_month: Code


def _call(request: Request, name: str, *args: Any) -> Any:
    service = getattr(request.app.state, "reports", None)
    if service is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "خدمة التقارير غير مهيأة")
    try:
        return getattr(service, name)(*args)
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except (ExportNotFound, RoiNotFound, ProcedureNotFound) as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ExportRefused as exc:
        refused = {"code": exc.code, "message": exc.message, "items": exc.items}
        raise HTTPException(status.HTTP_409_CONFLICT, refused) from exc
    except (RoiConflict, ZbConflict, GapConflict, AdvisorRejected) as exc:
        conflict = {"code": exc.code, "message": str(exc), "items": []}
        raise HTTPException(status.HTTP_409_CONFLICT, conflict) from exc
    except (ExportInvalid, EvidenceInvalid, RoiInvalid, RegisterUnresolved) as exc:
        code = exc.reason if isinstance(exc, RegisterUnresolved) else exc.code
        invalid = {"code": code, "message": str(exc)}
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, invalid) from exc


@router.get("/templates")
def templates(request: Request, subject: SubjectDep, conn: ConnDep) -> dict[str, Any]:
    found: dict[str, Any] = _call(request, "templates", conn, subject)
    return found


def _add(template_id: str, model: type[Recipient]) -> None:
    def generate(request: Request, subject: SubjectDep, conn: ConnDep, body: Any) -> Response:
        args = (conn, subject, template_id, body.model_dump(), client_ip(request))
        return file_response(_call(request, "generate", *args))

    def proof(request: Request, subject: SubjectDep, conn: ConnDep, body: Any) -> dict[str, Any]:
        found: dict[str, Any] = _call(request, "proof", conn, subject, template_id,
                                      body.model_dump())  # fmt: skip
        return found

    for path, endpoint in ((f"/{template_id}", generate), (f"/{template_id}/proof", proof)):
        endpoint.__annotations__["body"] = model
        name = path.strip("/").replace("/", "_").replace("-", "_")
        router.add_api_route(path, endpoint, methods=["POST"], name=name)


for _id, _model in (("return-certificate", Certificate), ("quarterly-saving-summary", Quarter),
                    ("zb-portfolio", Recipient), ("monthly-leadership", Monthly),
                    ("early-warning", Recipient), ("submission-file", Submission),
                    ("excellence-evidence-pack", Pack)):  # fmt: skip
    _add(_id, _model)
