"""``POST /org/reconciliation`` (C35، T-116؛ DS-02.R003): تعارضات الحقائق بين المصادر.

الجسم ``{"claims": [...]}`` (اختياري): ``fact_ar`` و ``subject_ar`` و ``kind`` (``number`` أو
``date`` أو ``text``) و ``unit`` و ``period`` و ``value`` (نص) و ``source_evidence_item_id``؛ ومعها
دائماً سلاسل المؤشرات التي يراها الفاعل. قراءة فقط: لا حفظ ولا حسم.

الصلاحية ``evidence.read`` كما يفرضها سجل الأدلة: دليل خارج النطاق 403، وفي مستأجر آخر 404. و 422
لادعاء خطأ (كله أو لا شيء، برقم الادعاء)، و 409 إن تغيّر السجل أثناء القراءة، و 503 بلا خدمة.
"""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Body, HTTPException, Request, status

from app.evidence.api import EvidenceNotFound, EvidenceService
from app.identity.api import ConnDep, SubjectDep, client_ip
from app.organization.reconciliation import (
    LedgerChanged,
    Reconciliation,
    ReconciliationInvalid,
    ReconciliationSettings,
)
from app.policy.api import PermissionDenied, denial_detail

router = APIRouter(prefix="/org", tags=["organization"])


@router.post("/reconciliation")
def check(
    request: Request,
    subject: SubjectDep,
    conn: ConnDep,
    body: Annotated[dict[str, Any], Body()],
) -> dict[str, Any]:
    ledger: EvidenceService | None = getattr(request.app.state, "evidence", None)
    if ledger is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "خدمة الأدلة غير مهيأة")
    service = Reconciliation(ledger, ReconciliationSettings.from_defaults())
    try:
        return service.check(conn, subject, body, client_ip(request))
    except PermissionDenied as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision)) from exc
    except EvidenceNotFound as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except LedgerChanged as exc:
        detail = {"code": "ledger_changed", "message": str(exc)}
        raise HTTPException(status.HTTP_409_CONFLICT, detail) from exc
    except ReconciliationInvalid as exc:
        invalid = {"code": exc.code, "message": exc.message, "errors": exc.errors}
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, invalid) from exc
