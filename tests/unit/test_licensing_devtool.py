"""T-007d: أداة رخصة التطوير لا تنتج ما يقبله الإنتاج، و assess بلا قاعدة (C11، DS-12.R001)."""

from __future__ import annotations

import base64
import json
from datetime import timedelta
from pathlib import Path
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.commercial.licensing import devtool
from app.commercial.licensing.claims import parse_claims, read_license
from app.commercial.licensing.service import Snapshot, assess
from app.commercial.licensing.signing import (
    LicenseInvalid,
    TrustedKeys,
    sign,
)
from app.commercial.licensing.state import (
    LicenseState,
    LicensingSettings,
    Operation,
)
from tests.licensing_helpers import T0, dev_trust, payload, write_production_key

KEY = Ed25519PrivateKey.generate()
TENANT, INSTALL = uuid4(), uuid4()
DAY = timedelta(days=1)


def _claims(**kw):
    return parse_claims(payload(TENANT, INSTALL, **kw))


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


SETTINGS = LicensingSettings(
    grace_period_days=14,
    clock_rollback_tolerance=timedelta(seconds=300),
    cache_ttl=timedelta(seconds=5),
)


# --- assess (بلا قاعدة) ---


def test_assess_reports_invalid_without_raising():
    snap = Snapshot(INSTALL, None, None, None)
    status = assess(None, snap, T0, dev_trust(KEY), SETTINGS)
    assert status.state is LicenseState.INVALID and status.reason == "missing"
    assert not status.permits(Operation.READ)
    good = sign(KEY, payload(TENANT, INSTALL))
    assert assess(good, snap, T0, dev_trust(KEY), SETTINGS).state is LicenseState.ACTIVE


# --- أداة رخصة التطوير ---


def _dev_args(tmp_path: Path, **kw):
    args = [
        "--tenant-id", str(TENANT), "--installation-id", str(INSTALL),
        "--valid-days", "30", "--out", str(tmp_path / "dev.jwt"),
    ]  # fmt: skip
    for name, value in kw.items():
        args += [f"--{name.replace('_', '-')}", str(value)]
    return args


def test_devtool_issues_a_license_accepted_in_development(tmp_path, capsys):
    assert (
        devtool.main(_dev_args(tmp_path, grace_days=2), {"MANSATI_ENVIRONMENT": "development"}) == 0
    )
    out = capsys.readouterr().out
    public = out.split("MANSATI_LICENSE_DEV_PUBLIC_KEY=")[1].strip()
    assert "PRIVATE" not in out
    trust = TrustedKeys.load("development", tmp_path / "none.pem", dev_public_key=public)
    claims = read_license((tmp_path / "dev.jwt").read_text(), trust, INSTALL)
    assert claims.environment == "development" and claims.grace_period_days == 2
    assert list(tmp_path.iterdir()) == [tmp_path / "dev.jwt"]  # لا مفتاح خاص على القرص


@pytest.mark.parametrize("environment", ["production", "", "staging"])
def test_devtool_refuses_outside_development(tmp_path, environment, capsys):
    assert devtool.main(_dev_args(tmp_path), {"MANSATI_ENVIRONMENT": environment}) == 1
    assert not (tmp_path / "dev.jwt").exists()
    assert "لم تُصدر" in capsys.readouterr().err


def test_devtool_output_is_never_accepted_in_production(tmp_path):
    """ولو وُضع مفتاح التطوير مكان المفتاح الإنتاجي: الوسم development يُرفض."""
    body = devtool.build_payload(
        {k: v for k, v in payload(TENANT, INSTALL)["entitlement"].items() if k in devtool_fields()},
        tenant_id=TENANT, installation_id=INSTALL, valid_days=30, now=T0,
    )  # fmt: skip
    token, public = devtool.issue(body, "test")
    from app.commercial.licensing.signing import decode_public_key

    path = write_production_key_from_public(decode_public_key(public), tmp_path / "prod.pem")
    trust = TrustedKeys.load("production", production_key_path=path)
    with pytest.raises(LicenseInvalid) as exc:
        read_license(token, trust, INSTALL)
    assert exc.value.code == "development_license"
    real_prod = TrustedKeys.load(
        "production", write_production_key(Ed25519PrivateKey.generate(), tmp_path / "p2.pem")
    )
    with pytest.raises(LicenseInvalid) as exc:
        read_license(token, real_prod, INSTALL)
    assert exc.value.code == "unknown_key"


def test_devtool_rejects_bad_entitlement(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"tier": "pilot"}), encoding="utf-8")
    env = {"MANSATI_ENVIRONMENT": "test"}
    assert devtool.main(_dev_args(tmp_path, entitlement=bad), env) == 1


def devtool_fields():
    return set(json.loads(devtool.DEV_ENTITLEMENT_PATH.read_text(encoding="utf-8")))


def write_production_key_from_public(public, path):
    from cryptography.hazmat.primitives import serialization

    path.write_bytes(
        public.public_bytes(
            serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo
        )
    )
    return path
