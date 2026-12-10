"""أدوات اختبار الرخصة (T-007): مفاتيح وحمولات ورموز موقعة بساعة محقونة."""

from __future__ import annotations

import copy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.commercial.licensing.signing import TrustedKeys, encode_public_key, sign
from app.commercial.licensing.state import LicenseState

T0 = datetime(2027, 1, 1, tzinfo=UTC)
ENTITLEMENT: dict[str, Any] = {
    "tier": "pilot",
    "deployment_mode": "on_premise",
    "enabled_packs": ["excellence"],
    "capabilities": [{"name": "excellence.draft", "activation": "always"}],
    "quotas": {"max_users": 50, "max_active_agents": 15, "max_monthly_tokens": 1000},
    "skill_learning_mode": "isolated_sovereign",
}


def iso(moment: datetime) -> str:
    return moment.isoformat().replace("+00:00", "Z")


def payload(
    tenant_id: UUID,
    installation_id: UUID,
    *,
    valid_from: datetime = T0,
    valid_until: datetime = T0 + timedelta(days=365),
    issued_at: datetime | None = None,
    environment: str = "development",
    **extra: Any,
) -> dict[str, Any]:
    """حمولة ``license-claims`` متداخلة؛ ``extra`` حقول الاستحقاق (مثل ``grace_period_days``)."""
    entitlement = copy.deepcopy(ENTITLEMENT) | {
        "license_id": str(uuid4()),
        "tenant_id": str(tenant_id),
        "valid_until": iso(valid_until),
    }
    return {
        "installation_id": str(installation_id),
        "environment": environment,
        "issued_at": iso(issued_at or valid_from),
        "valid_from": iso(valid_from),
        "entitlement": entitlement | extra,
    }


def dev_trust(key: Ed25519PrivateKey, environment: str = "test", **kw: Any) -> TrustedKeys:
    return TrustedKeys.load(
        environment,
        production_key_path=kw.pop("production_key_path", Path("/nonexistent/prod.pem")),
        dev_public_key=encode_public_key(key.public_key()),
    )


def write_production_key(key: Ed25519PrivateKey, path: Path) -> Path:
    path.write_bytes(
        key.public_key().public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    return path


def token(key: Ed25519PrivateKey, body: dict[str, Any]) -> str:
    return sign(key, body)


class StaticLicence:
    """حالة رخصة ثابتة لكل مستأجر (``LicenseService.state_for``) لاختبارات المسارات (Q-59)."""

    def __init__(self, state: LicenseState = LicenseState.ACTIVE) -> None:
        self.state = state

    def state_for(self, tenant_id: UUID) -> LicenseState:
        return self.state
