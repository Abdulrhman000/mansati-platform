"""T-021: AEAD ومزودو المفتاح الرئيسي (DS-11.R010، DS-11.R011)."""

from __future__ import annotations

import base64

import pytest

from app.shared import crypto
from app.shared.crypto import (
    CryptoError,
    KeyConfigError,
    LocalFileProvider,
    WrappedKey,
    add_local_key,
    seal,
    unseal,
)

KEY = bytes(range(32))


def test_seal_round_trip_with_fresh_nonce():
    first, second = seal(KEY, b"secret", b"ctx"), seal(KEY, b"secret", b"ctx")
    assert first != second  # nonce عشوائي لكل تشفير
    assert unseal(KEY, first, b"ctx") == b"secret"


@pytest.mark.parametrize("where", [0, 12, -1])
def test_tampering_any_byte_is_detected(where):
    blob = bytearray(seal(KEY, b"secret", b"ctx"))
    blob[where] ^= 0x01
    with pytest.raises(CryptoError):
        unseal(KEY, bytes(blob), b"ctx")


def test_wrong_associated_data_or_key_fails():
    blob = seal(KEY, b"secret", b"tenant-a")
    with pytest.raises(CryptoError):
        unseal(KEY, blob, b"tenant-b")
    with pytest.raises(CryptoError):
        unseal(bytes(32), blob, b"tenant-a")
    with pytest.raises(CryptoError):
        unseal(KEY, blob[:5], b"tenant-a")


def _provider(tmp_path, versions=1):
    path = tmp_path / "master.keys"
    for _ in range(versions):
        add_local_key(path)
    return path, LocalFileProvider(path, "development")


def test_local_provider_wraps_under_the_highest_version(tmp_path):
    path, provider = _provider(tmp_path, versions=2)
    assert provider.current_key_id() == "local-file:v2"
    wrapped = provider.wrap(KEY, b"dek|t1")
    assert wrapped.master_key_id == "local-file:v2"
    assert provider.unwrap(wrapped, b"dek|t1") == KEY
    with pytest.raises(CryptoError):
        provider.unwrap(wrapped, b"dek|t2")


def test_rotation_keeps_old_versions_readable(tmp_path):
    path, old = _provider(tmp_path)
    wrapped_v1 = old.wrap(KEY, b"ctx")
    assert add_local_key(path) == 2
    new = LocalFileProvider(path, "test")
    assert new.unwrap(wrapped_v1, b"ctx") == KEY
    rewrapped = new.wrap(new.unwrap(wrapped_v1, b"ctx"), b"ctx")
    assert rewrapped.master_key_id == "local-file:v2"
    # الاسم المزوَّر للنسخة لا يفك: معرّف النسخة جزء من البيانات المرتبطة
    with pytest.raises(CryptoError):
        new.unwrap(WrappedKey("local-file:v1", rewrapped.ciphertext), b"ctx")


@pytest.mark.parametrize("key_id", ["local-file:v9", "local-file:vx", "kms:abc"])
def test_unknown_master_version_fails(tmp_path, key_id):
    _, provider = _provider(tmp_path)
    with pytest.raises(CryptoError, match="غير متاحة"):
        provider.unwrap(WrappedKey(key_id, b"x" * 40), b"ctx")


def test_production_refuses_the_local_file_provider(tmp_path):
    path, _ = _provider(tmp_path)
    with pytest.raises(KeyConfigError, match="الإنتاج"):
        LocalFileProvider(path, "production")
    env = {"MANSATI_ENVIRONMENT": "production", "MANSATI_LOCAL_MASTER_FILE": str(path)}
    with pytest.raises(KeyConfigError, match="الإنتاج"):
        crypto.provider_from_env(env)


@pytest.mark.parametrize(
    ("content", "message"),
    [
        ("", "فارغ"),
        ("# تعليق فقط\n", "فارغ"),
        ("1\n", "سطر غير صالح"),
        ("1 not-base64!\n", "سطر غير صالح"),
        (f"1 {base64.b64encode(b'short').decode()}\n", "مفتاح غير صالح"),
        (f"0 {base64.b64encode(KEY).decode()}\n", "مفتاح غير صالح"),
        (f"1 {base64.b64encode(KEY).decode()}\n1 {base64.b64encode(KEY).decode()}\n", "مكررة"),
    ],
)
def test_local_key_file_is_validated(tmp_path, content, message):
    path = tmp_path / "bad.keys"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(KeyConfigError, match=message):
        LocalFileProvider(path, "development")


@pytest.mark.parametrize("name", ["kms", "vault", "hsm"])
def test_external_providers_are_stubs_without_outbound_calls(tmp_path, name):
    config = tmp_path / "key_provider.toml"
    config.write_text(f'value = "{name}"\n', encoding="utf-8")
    provider = crypto.provider_from_env({"MANSATI_ENVIRONMENT": "production"}, config)
    assert isinstance(provider, crypto.EXTERNAL_PROVIDERS[name])
    for call in (
        provider.current_key_id,
        lambda: provider.wrap(KEY, b"ctx"),
        lambda: provider.unwrap(WrappedKey("x", b""), b"ctx"),
    ):
        with pytest.raises(NotImplementedError, match="واجهة فقط"):
            call()


def test_provider_configuration_fails_closed(tmp_path):
    config = tmp_path / "key_provider.toml"
    config.write_text('value = "plaintext"\n', encoding="utf-8")
    with pytest.raises(KeyConfigError, match="غير معروف"):
        crypto.configured_provider(config)
    with pytest.raises(KeyConfigError, match="MANSATI_ENVIRONMENT"):
        crypto.provider_from_env({})
    with pytest.raises(KeyConfigError, match="MANSATI_LOCAL_MASTER_FILE"):
        crypto.provider_from_env({"MANSATI_ENVIRONMENT": "development"})


def test_repository_config_selects_the_local_provider_for_development(tmp_path, monkeypatch):
    assert crypto.configured_provider() == "local_file"
    path, _ = _provider(tmp_path)
    monkeypatch.setenv("MANSATI_ENVIRONMENT", "development")
    monkeypatch.setenv("MANSATI_LOCAL_MASTER_FILE", str(path))
    crypto.key_provider.cache_clear()
    try:
        assert crypto.key_provider().current_key_id() == "local-file:v1"
    finally:
        crypto.key_provider.cache_clear()


def test_cli_adds_a_local_key_version(tmp_path, capsys):
    path = tmp_path / "dev.keys"
    assert crypto.main(["new-local-key", str(path)]) == 0
    assert crypto.main(["new-local-key", str(path)]) == 0
    assert "2" in capsys.readouterr().out
    assert sorted(crypto.read_local_keys(path)) == [1, 2]
    assert crypto.main([]) == 2
