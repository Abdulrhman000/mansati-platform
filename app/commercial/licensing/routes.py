"""حالة الرخصة وتجديدها الحي: ``GET /admin/license`` و ``PUT /admin/license``
(C11، DS-12.R001؛ T-007d).

خلف ``authorize()`` بالإجراء ``license.manage`` (``system_admin``، ADR-003 §4). التجديد بلصق الرمز
يسري فوراً دون إعادة تشغيل (DS-12.R001، DS-12.R002). الخدمة من ``app.state.licensing`` (يضعها
الإقلاع في app/main.py)؛ غيابها ← 503.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.audit.api import Actor
from app.commercial.licensing.service import LicenseService
from app.commercial.licensing.signing import MAX_TOKEN_BYTES, LicenseInvalid
from app.commercial.licensing.state import LicenseStatus
from app.identity.api import SubjectDep, client_ip
from app.policy.api import Resource, Subject, authorize, denial_detail

router = APIRouter(prefix="/admin/license", tags=["license"])


class LicenseOut(BaseModel):
    state: str
    reason: str
    message: str
    warning: bool
    installation_id: UUID
    license_id: UUID | None = None
    valid_from: datetime | None = None
    valid_until: datetime | None = None
    grace_ends_at: datetime | None = None
    entitlement: dict[str, Any] | None = None

    @classmethod
    def of(cls, s: LicenseStatus, installation_id: UUID) -> LicenseOut:
        c = s.claims
        return cls(
            state=s.state.value,
            reason=s.reason,
            message=s.message,
            warning=s.warning,
            installation_id=installation_id,
            license_id=c.license_id if c else None,
            valid_from=c.valid_from if c else None,
            valid_until=c.valid_until if c else None,
            grace_ends_at=s.grace_ends_at,
            entitlement=dict(c.entitlement) if c else None,
        )


class LicenseIn(BaseModel):
    token: str = Field(min_length=1, max_length=MAX_TOKEN_BYTES)


def _service(request: Request) -> LicenseService:
    service: LicenseService | None = getattr(request.app.state, "licensing", None)
    if service is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "خدمة الرخصة غير مهيأة")
    return service


def _authorize(subject: Subject) -> None:
    decision = authorize(subject, "license.manage", Resource("license", subject.tenant_id))
    if not decision.allowed:  # الإجراء فئة LICENSE_RENEW: يمر في كل حالة رخصة
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(decision))


@router.get("", response_model=LicenseOut, response_model_exclude_none=True)
def get_license(request: Request, subject: SubjectDep) -> LicenseOut:
    service = _service(request)
    _authorize(subject)
    return LicenseOut.of(service.status(), service.installation_id())


@router.put("", response_model=LicenseOut, response_model_exclude_none=True)
def put_license(body: LicenseIn, request: Request, subject: SubjectDep) -> LicenseOut:
    service = _service(request)
    _authorize(subject)
    actor = Actor(type="user", id=str(subject.user_id), ip=client_ip(request))
    try:
        installed = service.install(body.token, actor, subject.tenant_id)
    except LicenseInvalid as exc:
        detail = {"code": exc.code, "message": str(exc)}
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail) from exc
    return LicenseOut.of(installed, service.installation_id())
