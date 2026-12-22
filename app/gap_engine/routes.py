"""واجهة محرك الفجوات (C5، T-108؛ DS-03.R026، DS-06.R007).

- ``POST /frameworks/{id}/gaps`` (``gap.run``، نطاق المستأجر): تشغيل على آخر نسخة منشورة.
- ``GET /frameworks/{id}/gaps`` (``gap.read``): آخر تشغيل مقصوراً على معايير القارئ.
- ``PUT`` و ``DELETE /frameworks/{id}/practice-links?practice=sop:X&node_code=1.2`` (``gap.link``):
  ومنه تأكيد بند مقترح؛ و ``PUT /frameworks/{id}/practice-rejections`` بالمعاملات نفسها يرفضه.
- ``POST /frameworks/{id}/kpi-assessments`` (``gap.link`` على معيار المؤشر): حكم إنسان على جانب من
  فاعلية المؤشر.

الأخطاء بالعربية: 403 بلا منحة، و 404 لما ليس في المستأجر، و 409 للعقد المعلّق، و 422 للحجم، و 503
بلا خدمة.
"""

from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.engines.api import EngineBudgetExceeded
from app.evidence.api import IndexTooLarge
from app.gap_engine.api import GapConflict, GapNotFound, GapService
from app.gap_engine.effectiveness import Aspect
from app.identity.api import ConnDep, SubjectDep, client_ip
from app.policy.api import PermissionDenied, denial_detail

router = APIRouter(tags=["gaps"])
Practice = Annotated[str, Query(pattern=r"^(sop|mandate):[A-Za-z0-9._-]{1,40}$")]
NodeCode = Annotated[str, Query(pattern=r"^[0-9A-Za-z.]{1,20}$")]


def _call(request: Request, name: str, *args: Any, **kwargs: Any) -> Any:
    service: GapService | None = getattr(request.app.state, "gaps", None)
    if service is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "خدمة الفجوات غير مهيأة")
    try:
        return getattr(service, name)(*args, **kwargs)
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except GapNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except GapConflict as exc:
        detail = {"code": exc.code, "message": exc.message}
        raise HTTPException(status.HTTP_409_CONFLICT, detail) from exc
    except (IndexTooLarge, EngineBudgetExceeded) as exc:
        detail = {"code": "snapshot_too_large", "message": str(exc)}
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail) from exc


@router.post("/frameworks/{framework_id}/gaps", status_code=status.HTTP_201_CREATED)
def run(request: Request, subject: SubjectDep, conn: ConnDep, framework_id: UUID) -> dict[str, Any]:
    out: dict[str, Any] = _call(request, "run", conn, subject, framework_id, ip=client_ip(request))
    return out


@router.get("/frameworks/{framework_id}/gaps")
def latest(
    request: Request, subject: SubjectDep, conn: ConnDep, framework_id: UUID
) -> dict[str, Any]:
    out: dict[str, Any] = _call(request, "latest", conn, subject, framework_id)
    return out


@router.put("/frameworks/{framework_id}/practice-links")
def link(
    request: Request, subject: SubjectDep, conn: ConnDep, framework_id: UUID,
    practice: Practice, node_code: NodeCode,
) -> dict[str, Any]:  # fmt: skip
    out: dict[str, Any] = _call(request, "link", conn, subject, framework_id, practice, node_code,
                                client_ip(request))  # fmt: skip
    return out


@router.put("/frameworks/{framework_id}/practice-rejections")
def reject(
    request: Request, subject: SubjectDep, conn: ConnDep, framework_id: UUID,
    practice: Practice, node_code: NodeCode,
) -> dict[str, Any]:  # fmt: skip
    out: dict[str, Any] = _call(request, "reject", conn, subject, framework_id, practice, node_code,
                                client_ip(request))  # fmt: skip
    return out


class AssessmentBody(BaseModel):
    model_config = ConfigDict(extra="forbid")

    evidence_item_id: UUID
    """دليل المؤشر."""
    aspect: Aspect
    outcome: Literal["confirmed", "rejected"]
    note_ar: Annotated[str, Field(max_length=1000)] | None = None
    supporting_evidence_ids: Annotated[list[UUID], Field(max_length=50)] = Field(
        default_factory=list
    )


@router.post("/frameworks/{framework_id}/kpi-assessments", status_code=status.HTTP_201_CREATED)
def assess(
    request: Request, subject: SubjectDep, conn: ConnDep, framework_id: UUID, body: AssessmentBody
) -> dict[str, Any]:
    out: dict[str, Any] = _call(
        request, "assess", conn, subject, framework_id, body.evidence_item_id, aspect=body.aspect,
        outcome=body.outcome, note_ar=body.note_ar,
        evidence_item_ids=body.supporting_evidence_ids, ip=client_ip(request),
    )  # fmt: skip
    return out


@router.delete("/frameworks/{framework_id}/practice-links", status_code=204)
def unlink(
    request: Request, subject: SubjectDep, conn: ConnDep, framework_id: UUID,
    practice: Practice, node_code: NodeCode,
) -> None:  # fmt: skip
    _call(request, "unlink", conn, subject, framework_id, practice, node_code, client_ip(request))
