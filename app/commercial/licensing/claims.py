"""مطالبات الرخصة بعد التحقق من توقيعها (C11، DS-12.R001، DS-12.R002، ADR-001 + CR-001؛ T-007a).

الحمولة = **الاستحقاق** (عقد ``capability-entitlement``، المنفذ S1) + **غلاف الرخصة**:
- ``installation_id``: يربط الرخصة بتثبيت واحد (``commercial.installation``، migrations/0011)؛
- ``environment``: ``production`` أو ``development`` (أداة التطوير). رخصة تطوير في الإنتاج مرفوضة
  ولو وقّعها مفتاح موثوق؛
- ``issued_at`` و ``valid_from``: تاريخا الإصدار وبدء السريان (``valid_until`` من العقد).

أي حقل غير معروف مرفوض (الاستحقاق ``additionalProperties: false``، والغلاف قائمة مغلقة). الرخصة لا
تحمل بيانات شخصية (ADR-001 §5). ``skill_learning_mode`` يقبل في V1.0 ``isolated_sovereign`` فقط
(وصف العقد؛ M-09 في V2.0).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, cast
from uuid import UUID

from app.commercial.licensing.signing import LicenseInvalid, TrustedKeys, verify
from app.shared.contracts import ContractError, validate

ENTITLEMENT_CONTRACT = "capability-entitlement"
ENVELOPE_FIELDS = frozenset({"installation_id", "environment", "issued_at", "valid_from"})
LICENSE_ENVIRONMENTS = frozenset({"production", "development"})
V1_SKILL_LEARNING_MODES = frozenset({"isolated_sovereign"})
LicenseEnvironment = Literal["production", "development"]


@dataclass(frozen=True)
class LicenseClaims:
    license_id: UUID
    tenant_id: UUID
    installation_id: UUID
    environment: LicenseEnvironment
    issued_at: datetime
    valid_from: datetime
    valid_until: datetime
    grace_period_days: int | None
    """``None`` = غير مذكور في الرخصة، فيُطبق ``licensing.grace_period_days`` من config/."""
    entitlement: Mapping[str, Any]
    """الاستحقاق كما يطابق عقد ``capability-entitlement``؛ يقرؤه ``capability`` (T-014)."""


def _timestamp(payload: Mapping[str, Any], name: str) -> datetime:
    raw = payload.get(name)
    try:
        value = datetime.fromisoformat(raw) if isinstance(raw, str) else None
    except ValueError:
        value = None
    if value is None or value.tzinfo is None:
        raise LicenseInvalid("invalid_claims", f"الحقل {name} ليس تاريخاً بمنطقة زمنية")
    return value


def _uuid(payload: Mapping[str, Any], name: str) -> UUID:
    try:
        return UUID(str(payload[name]))
    except (KeyError, ValueError) as exc:
        raise LicenseInvalid("invalid_claims", f"الحقل {name} ليس معرّفاً صالحاً") from exc


def parse_claims(payload: Mapping[str, Any]) -> LicenseClaims:
    """يتحقق من الحمولة (العقد + الغلاف) ويعيد المطالبات. أي مخالفة ← ``LicenseInvalid``."""
    missing = sorted(ENVELOPE_FIELDS - set(payload))
    if missing:
        raise LicenseInvalid("invalid_claims", f"حقول ناقصة في الرخصة: {', '.join(missing)}")
    entitlement = {k: v for k, v in payload.items() if k not in ENVELOPE_FIELDS}
    try:
        validate(ENTITLEMENT_CONTRACT, entitlement)
    except ContractError as exc:
        raise LicenseInvalid("invalid_claims", str(exc)) from exc
    environment = payload["environment"]
    if environment not in LICENSE_ENVIRONMENTS:
        raise LicenseInvalid("invalid_claims", f"بيئة رخصة غير معروفة: {environment!r}")
    if entitlement["skill_learning_mode"] not in V1_SKILL_LEARNING_MODES:
        raise LicenseInvalid("invalid_claims", "نمط تعلم المهارات غير مقبول في V1.0")
    claims = LicenseClaims(
        license_id=_uuid(payload, "license_id"),
        tenant_id=_uuid(payload, "tenant_id"),
        installation_id=_uuid(payload, "installation_id"),
        environment=cast(LicenseEnvironment, environment),
        issued_at=_timestamp(payload, "issued_at"),
        valid_from=_timestamp(payload, "valid_from"),
        valid_until=_timestamp(payload, "valid_until"),
        grace_period_days=entitlement.get("grace_period_days"),
        entitlement=entitlement,
    )
    if not claims.valid_from < claims.valid_until or claims.issued_at > claims.valid_until:
        raise LicenseInvalid("invalid_claims", "تواريخ الرخصة غير متسقة")
    return claims


def read_license(token: str, trusted: TrustedKeys, installation_id: UUID) -> LicenseClaims:
    """التوقيع، ثم المطالبات، ثم الربط بالبيئة والتثبيت. لا يفحص الزمن (state.py)."""
    kid, payload = verify(token, trusted)
    claims = parse_claims(payload)
    if trusted.environment == "production" and (
        claims.environment != "production" or kid != trusted.production_kid
    ):
        raise LicenseInvalid("development_license", "رخصة تطوير لا تُقبل في الإنتاج")
    if claims.installation_id != installation_id:
        raise LicenseInvalid("wrong_installation", "الرخصة صادرة لتثبيت آخر")
    return claims
