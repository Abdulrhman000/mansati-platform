"""أدوات اختبار كتالوج الباقات (T-014): نسخة من الكتالوج في مجلد مؤقت وتوقيعها بمفتاح اختبار."""

from __future__ import annotations

import shutil
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.commercial.api import LicenseClaims, LicenseState, LicenseStatus, encode_public_key
from app.policy.capability.catalog import (
    DEV_PUBLIC_KEY_ENV,
    SIGNATURE_NAME,
    TIERS_DIR,
    TierCatalog,
    load_catalog,
    read_files,
)
from app.policy.capability.devtool import sign_catalog

CATALOG_KEY = Ed25519PrivateKey.generate()


def copy_tiers(target: Path) -> Path:
    target.mkdir(parents=True, exist_ok=True)
    for path in TIERS_DIR.glob("*.yaml"):
        shutil.copy(path, target / path.name)
    return target


def sign_dir(
    directory: Path, key: Ed25519PrivateKey = CATALOG_KEY, env: str = "development"
) -> Path:
    path = directory / SIGNATURE_NAME
    path.write_text(sign_catalog(key, read_files(directory), env), encoding="utf-8")
    return path


def dev_env(key: Ed25519PrivateKey = CATALOG_KEY, environment: str = "test") -> dict[str, str]:
    return {
        "MANSATI_ENVIRONMENT": environment,
        DEV_PUBLIC_KEY_ENV: encode_public_key(key.public_key()),
    }


def signed_catalog(tmp: Path) -> TierCatalog:
    directory = copy_tiers(tmp / "tiers")
    sign_dir(directory)
    return load_catalog(dev_env(), directory, production_key_path=Path("/nonexistent/prod.pem"))


BIG = 10**12
_T0 = datetime(2027, 1, 1, tzinfo=UTC)


def tier_entitlement(catalog: TierCatalog, tier: str = "core", **over: Any) -> dict[str, Any]:
    """استحقاق رخصة يملأ الباقة: كل قدراتها بأول نمط تفعيل، وحزمها حتى سقفها، وحصص واسعة."""
    spec = catalog.tiers[tier]
    base: dict[str, Any] = {
        "tier": tier,
        "deployment_mode": spec.deployment[0],
        "enabled_packs": list(spec.packs.allowed[: spec.packs.max_enabled or None]),
        "capabilities": [{"name": f.name, "activation": f.activations[0]} for f in spec.features],
        "quotas": {"max_users": 10_000, "max_active_agents": None, "max_monthly_tokens": BIG},
        "skill_learning_mode": "isolated_sovereign",
    }
    return base | over


def licence_status(
    ent: dict[str, Any] | None, tenant: UUID, state: LicenseState = LicenseState.ACTIVE
) -> LicenseStatus:
    claims = None
    if ent is not None:
        extra = {"license_id": str(uuid4()), "tenant_id": str(tenant),
                 "valid_until": "2028-01-01T00:00:00Z"}  # fmt: skip
        claims = LicenseClaims(uuid4(), tenant, uuid4(), "development", _T0, _T0,
                               _T0 + timedelta(days=365), None, ent | extra)  # fmt: skip
    return LicenseStatus(state, state.value, "", _T0, claims)


class FakeLicensing:
    """مصدر حالة رخصة قابل للتبديل في الاختبار (``LicenseService.status``)."""

    def __init__(self, status: LicenseStatus) -> None:
        self.current = status

    def status(self) -> LicenseStatus:
        return self.current

    def state_for(self, tenant_id: UUID) -> LicenseState:
        claims = self.current.claims
        if claims is not None and claims.tenant_id != tenant_id:
            return LicenseState.INVALID
        return self.current.state
