"""لوحة مفاتيح القدرات لمدير النظام: ``GET /admin/capabilities`` و
``PATCH /admin/capabilities/{name}`` (C15، G-04، DS-09.R011، DS-12.R014؛ T-014d).

خلف ``authorize()``: ``capability.read`` و ``capability.manage`` (``system_admin``)، وفي
``tenant_scope`` الفاعل فلا يرى مستأجر إعدادات غيره (RLS). التعديل ضمن حدود الباقة والرخصة فقط
(``CapabilityService.update``): خارج الباقة ← 403 بـ ``upgrade_tier`` (زر "ترقية الباقة")، وقيمة
خارج الحدود ← 422. كل تعديل غيّر شيئاً يكتب ``capability.updated`` (Q-127). الخدمة من
``app.state.capabilities`` (يضعها الإقلاع)؛ غيابها ← 503.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Path, Request, status
from pydantic import BaseModel, ConfigDict, Field

from app.audit.api import Actor
from app.identity.api import ConnDep, SubjectDep, client_ip
from app.policy.authorize import Resource, Subject, authorize, denial_detail
from app.policy.capability.entitlement import Capability, Entitlements, ThresholdRule
from app.policy.capability.service import CapabilityRefused, CapabilityService
from app.shared.tenancy import tenant_scope

router = APIRouter(prefix="/admin/capabilities", tags=["capabilities"])
Activation = Literal["always", "on_demand", "scheduled", "threshold"]
NamePath = Annotated[str, Path(pattern=r"^[a-z][a-z0-9_.]{2,80}$")]
MESSAGES = {
    "not_entitled": "القدرة غير مستحقة في الرخصة",
    "outside_tier": "القدرة خارج الباقة الحالية؛ رقِّ الباقة لتفعيلها",
    "activation_outside_tier": "نمط التفعيل غير مسموح لهذه القدرة في الباقة",
    "cap_above_tier": "السقف أعلى من سقف الرخصة والباقة",
    "threshold_rule": "قاعدة العتبة مطلوبة مع نمط العتبة وحده",
    "unknown_field": "حقل غير قابل للتعديل",
}


class ThresholdBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    metric: str = Field(pattern=r"^[a-z][a-z0-9_.]{2,80}$")
    direction: Literal["above", "below"]
    value: Decimal = Field(allow_inf_nan=False, max_digits=20)


class CapabilityOut(BaseModel):
    name: str
    enabled: bool
    activation: str
    activations: list[str]
    monthly_token_cap: int | None
    cap_ceiling: int | None
    threshold: ThresholdBody | None

    @classmethod
    def of(cls, c: Capability) -> CapabilityOut:
        rule = c.threshold
        threshold = None if rule is None else ThresholdBody(
            metric=rule.metric, direction=rule.direction, value=rule.value)  # fmt: skip
        return cls(name=c.name, enabled=c.enabled, activation=c.activation,
                   activations=list(c.activations), monthly_token_cap=c.monthly_token_cap,
                   cap_ceiling=c.cap_ceiling, threshold=threshold)  # fmt: skip


class CapabilitiesOut(BaseModel):
    license_state: str
    problem: str | None
    tier: str | None
    tier_name_ar: str | None
    tier_catalog_version: str
    quotas: dict[str, int | None]
    packs: list[str]
    connectors: list[str]
    deployment: list[str]
    capabilities: list[CapabilityOut]
    outside_tier: list[str]

    @classmethod
    def of(cls, ent: Entitlements, version: str) -> CapabilitiesOut:
        tier = ent.tier
        return cls(
            license_state=ent.license_state,
            problem=ent.problem,
            tier=tier.tier if tier else None,
            tier_name_ar=tier.name_ar if tier else None,
            tier_catalog_version=version,
            quotas=dict(ent.quotas),
            packs=sorted(ent.packs),
            connectors=list(tier.connectors) if tier else [],
            deployment=list(tier.deployment) if tier else [],
            capabilities=[CapabilityOut.of(c) for _, c in sorted(ent.capabilities.items())],
            outside_tier=sorted(ent.outside_tier),
        )


class CapabilityPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool | None = None
    activation: Activation | None = None
    monthly_token_cap: int | None = Field(default=None, ge=0, le=10**15)
    threshold: ThresholdBody | None = None


def _service(request: Request) -> CapabilityService:
    service: CapabilityService | None = getattr(request.app.state, "capabilities", None)
    if service is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "خدمة القدرات غير مهيأة")
    return service


def _authorize(subject: Subject, action: str) -> None:
    decision = authorize(subject, action, Resource("capability", subject.tenant_id))
    if not decision.allowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(decision))


@router.get("", response_model=CapabilitiesOut)
def get_capabilities(request: Request, subject: SubjectDep, conn: ConnDep) -> CapabilitiesOut:
    _authorize(subject, "capability.read")
    service = _service(request)
    with tenant_scope(conn, subject.tenant_id):
        ent = service.entitlements(conn, subject.tenant_id)
    return CapabilitiesOut.of(ent, service.catalog.version)


@router.patch("/{name}", response_model=CapabilitiesOut)
def patch_capability(
    name: NamePath, body: CapabilityPatch, request: Request, subject: SubjectDep, conn: ConnDep
) -> CapabilitiesOut:
    _authorize(subject, "capability.manage")
    service = _service(request)
    changes = {field: getattr(body, field) for field in body.model_fields_set}
    if any(changes.get(f, True) is None for f in ("enabled", "activation")):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "التفعيل ونمطه لا يكونان فارغين")
    if isinstance(body.threshold, ThresholdBody):
        t = body.threshold
        changes["threshold"] = ThresholdRule(t.metric, t.direction, t.value)
    try:
        with tenant_scope(conn, subject.tenant_id):
            actor = Actor(type="user", id=str(subject.user_id), ip=client_ip(request))
            ent = service.update(conn, subject.tenant_id, actor, name, changes)
    except CapabilityRefused as exc:
        code = status.HTTP_422_UNPROCESSABLE_CONTENT if exc.invalid else status.HTTP_403_FORBIDDEN
        message = MESSAGES.get(exc.code, "التعديل مرفوض بحالة الرخصة أو الاستحقاق")
        detail = {"code": exc.code, "message": message, "upgrade_tier": exc.upgrade_tier}
        raise HTTPException(code, detail) from exc
    return CapabilitiesOut.of(ent, service.catalog.version)
