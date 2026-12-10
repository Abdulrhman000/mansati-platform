"""T-007a: توقيع الرخصة Ed25519 والتحقق منها دون اتصال، والمطالبات بعقد
capability-entitlement (C11، DS-12.R001، DS-12.R002)."""

from __future__ import annotations

import base64
import json
from datetime import timedelta
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.commercial.licensing.claims import parse_claims, read_license
from app.commercial.licensing.signing import (
    LicenseConfigError,
    LicenseInvalid,
    TrustedKeys,
    encode_public_key,
    key_id,
    sign,
    verify,
)
from tests.licensing_helpers import dev_trust, payload, write_production_key

KEY = Ed25519PrivateKey.generate()
TENANT, INSTALL = uuid4(), uuid4()
DAY = timedelta(days=1)


def _claims(**kw):
    return parse_claims(payload(TENANT, INSTALL, **kw))


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


# --- التوقيع والمفاتيح ---


def test_valid_token_round_trips():
    trust = dev_trust(KEY)
    token = sign(KEY, payload(TENANT, INSTALL))
    kid, body = verify(token, trust)
    assert kid == key_id(KEY.public_key())
    assert read_license(token, trust, INSTALL).tenant_id == TENANT


def test_tampered_payload_is_rejected():
    token = sign(KEY, payload(TENANT, INSTALL))
    header, body, sig = token.split(".")
    data = json.loads(base64.urlsafe_b64decode(body + "=="))
    data["entitlement"]["quotas"]["max_users"] = 5000
    forged = f"{header}.{_b64(json.dumps(data, sort_keys=True).encode())}.{sig}"
    with pytest.raises(LicenseInvalid) as exc:
        verify(forged, dev_trust(KEY))
    assert exc.value.code == "bad_signature"


def test_wrong_key_is_rejected():
    other = Ed25519PrivateKey.generate()
    with pytest.raises(LicenseInvalid) as exc:
        verify(sign(other, payload(TENANT, INSTALL)), dev_trust(KEY))
    assert exc.value.code == "unknown_key"


def test_signature_from_other_key_under_trusted_kid_is_rejected():
    other = Ed25519PrivateKey.generate()
    header, body, _ = sign(KEY, payload(TENANT, INSTALL)).split(".")
    sig = _b64(other.sign(f"{header}.{body}".encode()))
    with pytest.raises(LicenseInvalid) as exc:
        verify(f"{header}.{body}.{sig}", dev_trust(KEY))
    assert exc.value.code == "bad_signature"


@pytest.mark.parametrize(
    "header",
    [
        {"alg": "none", "kid": "x", "typ": "mansati-license+jwt"},
        {"alg": "EdDSA", "kid": "x", "typ": "JWT"},
        {"alg": "EdDSA", "kid": "x", "typ": "mansati-license+jwt", "jku": "https://x"},
    ],
)
def test_unexpected_headers_are_rejected(header):
    body = _b64(json.dumps(payload(TENANT, INSTALL)).encode())
    token = f"{_b64(json.dumps(header).encode())}.{body}.{_b64(b'x' * 64)}"
    with pytest.raises(LicenseInvalid) as exc:
        verify(token, dev_trust(KEY))
    assert exc.value.code == "malformed"


@pytest.mark.parametrize(
    "token",
    ["a.b", "a.b.c.d", "x" * 20000, "!!.aa.bb", "YQ=.YQ.YQ", "W10.W10.YQ", "_w.YQ.YQ", "a.b.c"],
)
def test_malformed_tokens_are_rejected(token):
    with pytest.raises(LicenseInvalid) as exc:
        verify(token, dev_trust(KEY))
    assert exc.value.code == "malformed"


def test_missing_token_is_rejected():
    with pytest.raises(LicenseInvalid) as exc:
        verify("  ", dev_trust(KEY))
    assert exc.value.code == "missing"


def test_production_trusts_only_the_shipped_key(tmp_path):
    prod = Ed25519PrivateKey.generate()
    path = write_production_key(prod, tmp_path / "prod.pem")
    trust = TrustedKeys.load("production", production_key_path=path)
    assert set(trust.keys) == {trust.production_kid}
    body = payload(TENANT, INSTALL, environment="production")
    assert read_license(sign(prod, body), trust, INSTALL).environment == "production"


def test_production_without_shipped_key_does_not_start(tmp_path):
    with pytest.raises(LicenseConfigError):
        TrustedKeys.load("production", production_key_path=tmp_path / "missing.pem")


def test_dev_key_is_refused_in_production(tmp_path):
    path = write_production_key(KEY, tmp_path / "prod.pem")
    with pytest.raises(LicenseConfigError):
        TrustedKeys.load(
            "production",
            production_key_path=path,
            dev_public_key=encode_public_key(KEY.public_key()),
        )


@pytest.mark.parametrize("environment", ["", "staging"])
def test_unknown_environment_is_refused(environment):
    with pytest.raises(LicenseConfigError):
        TrustedKeys.from_env({"MANSATI_ENVIRONMENT": environment})


def test_bad_dev_key_and_non_ed25519_production_key_are_refused(tmp_path):
    with pytest.raises(LicenseConfigError):
        TrustedKeys.load("test", tmp_path / "none.pem", dev_public_key="change-me")
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ec import SECP256R1, generate_private_key

    ec = generate_private_key(SECP256R1()).public_key()
    pem = tmp_path / "ec.pem"
    pem.write_bytes(
        ec.public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    )
    with pytest.raises(LicenseConfigError):
        TrustedKeys.load("test", pem)


def test_development_license_signed_by_production_key_is_refused_in_production(tmp_path):
    """حاجز مستقل: وسم development يُرفض في الإنتاج ولو وُضع مفتاحه مفتاحاً إنتاجياً."""
    path = write_production_key(KEY, tmp_path / "prod.pem")
    trust = TrustedKeys.load("production", production_key_path=path)
    with pytest.raises(LicenseInvalid) as exc:
        read_license(sign(KEY, payload(TENANT, INSTALL)), trust, INSTALL)
    assert exc.value.code == "development_license"


def test_wrong_installation_is_rejected():
    with pytest.raises(LicenseInvalid) as exc:
        read_license(sign(KEY, payload(TENANT, INSTALL)), dev_trust(KEY), uuid4())
    assert exc.value.code == "wrong_installation"


# --- المطالبات والعقد ---


@pytest.mark.parametrize(
    "mutate",
    [
        lambda p: p.pop("installation_id"),
        lambda p: p.pop("entitlement"),
        lambda p: p.update(unknown_field=1),
        lambda p: p["entitlement"].update(unknown_field=1),
        lambda p: p["entitlement"].update(tier="platinum"),
        lambda p: p["entitlement"].pop("tenant_id"),
        lambda p: p.update(environment="staging"),
        lambda p: p["entitlement"].update(skill_learning_mode="federated_opt_in"),
        lambda p: p.update(issued_at="yesterday"),
        lambda p: p.update(valid_from="2027-01-01T00:00:00"),
        lambda p: p.update(installation_id="not-a-uuid"),
        lambda p: p["entitlement"].update(grace_period_days=91),
        lambda p: p["entitlement"].update(valid_until=p["valid_from"]),
        lambda p: p.update(issued_at="2030-01-01T00:00:00Z"),
        lambda p: p.update(entitlement=[]),
    ],
)
def test_invalid_claims_are_rejected(mutate):
    body = payload(TENANT, INSTALL)
    mutate(body)
    with pytest.raises(LicenseInvalid) as exc:
        parse_claims(body)
    assert exc.value.code == "invalid_claims"


def test_flat_payload_of_the_previous_shape_is_rejected():
    """license-claims 1.0.0 (Q-135): لا رخص إنتاجية صادرة، فلا توافق مع الشكل المسطح."""
    nested = payload(TENANT, INSTALL)
    flat = {k: v for k, v in nested.items() if k != "entitlement"} | nested["entitlement"]
    with pytest.raises(LicenseInvalid) as exc:
        parse_claims(flat)
    assert exc.value.code == "invalid_claims"
    with pytest.raises(LicenseInvalid) as exc:
        read_license(sign(KEY, flat), dev_trust(KEY), INSTALL)
    assert exc.value.code == "invalid_claims"


def test_payload_is_validated_by_the_license_claims_contract():
    from app.shared.contracts import ContractError, validate

    good = payload(TENANT, INSTALL)
    validate("license-claims", good)
    good["entitlement"]["quotas"]["max_users"] = "many"
    with pytest.raises(ContractError):
        validate("license-claims", good)
    with pytest.raises(LicenseInvalid):
        parse_claims(good)


def test_entitlement_matches_the_contract_without_envelope_fields():
    claims = _claims(grace_period_days=3)
    assert claims.grace_period_days == 3
    assert "installation_id" not in claims.entitlement
    assert claims.entitlement["quotas"]["max_active_agents"] == 15
