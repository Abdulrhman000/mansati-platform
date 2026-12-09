"""T-006a: كلمات المرور بـ Argon2id بمعاملات من config/defaults.toml."""

import dataclasses

import pytest
from fastapi.testclient import TestClient

from app.identity.passwords import (
    PasswordPolicyError,
    default_params,
    hash_password,
    needs_rehash,
    verify_password,
)
from app.main import create_app
from app.shared.config import load_defaults


def test_parameters_come_from_config_with_owasp_values_and_sources():
    settings = load_defaults()
    params = default_params()
    assert (params.memory_cost, params.time_cost, params.parallelism) == (19456, 2, 1)
    for key in ("memory_cost", "time_cost", "parallelism"):
        assert "OWASP" in settings[f"identity.argon2.{key}"].source


def test_hash_is_argon2id_with_configured_parameters():
    encoded = hash_password("correct horse battery")
    assert encoded.startswith("$argon2id$v=19$m=19456,t=2,p=1$")
    assert verify_password(encoded, "correct horse battery")
    assert not verify_password(encoded, "correct horse batterY")
    assert hash_password("correct horse battery") != encoded  # ملح عشوائي


def test_unicode_is_normalized_before_hashing():
    encoded = hash_password("ｃｏｒｒｅｃｔ-كلمة")  # fullwidth
    assert verify_password(encoded, "correct-كلمة")


@pytest.mark.parametrize("password", ["short", "x" * 129])
def test_length_policy(password):
    with pytest.raises(PasswordPolicyError):
        hash_password(password)


def test_garbage_hash_never_verifies():
    assert not verify_password("not-a-hash", "whatever-password")


def test_weaker_hashes_need_rehash():
    weak = dataclasses.replace(default_params(), memory_cost=8192, time_cost=1)
    assert needs_rehash(hash_password("correct horse battery", weak))
    assert not needs_rehash(hash_password("correct horse battery"))


def test_user_endpoints_fail_closed_without_a_session():
    """لا جلسات قبل T-006b: كل طلب يُرفض 401، ولا يلمس القاعدة."""
    client = TestClient(create_app())
    assert client.get("/users").status_code == 401
    assert client.post("/users", json={}).status_code == 401
