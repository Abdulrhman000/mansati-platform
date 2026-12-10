"""أدوات اختبار كتالوج الباقات (T-014): نسخة من الكتالوج في مجلد مؤقت وتوقيعها بمفتاح اختبار."""

from __future__ import annotations

import shutil
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.commercial.api import encode_public_key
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
