"""T-021 على PostgreSQL حقيقي: التشفير بالمغلف، والتدوير، وهجرة الأسرار الصريحة (DS-11.R011)."""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime

import psycopg
import pytest
from psycopg import sql

from app.identity import auth, mfa, users
from app.shared import crypto, keyring, migrate
from app.shared.crypto import CryptoError, LocalFileProvider
from app.shared.db import DbSettings
from tests.integration.conftest import _admin_settings
from tests.integration.test_auth_pg import SETTINGS, _member, _org

COLUMN = keyring.TOTP_COLUMN


@pytest.fixture(scope="module")
def orgs(database):
    return _org(database, "keys-a"), _org(database, "keys-b")


def _encrypt(database, tenant_id, row_id, text="JBSWY3DPEHPK3PXP"):
    with database.app_scope(tenant_id) as conn:
        return keyring.encrypt_field(conn, tenant_id, COLUMN, row_id, text)


def test_round_trip_and_one_data_key_per_tenant(database, orgs):
    a, _ = orgs
    row = uuid.uuid4()
    blob = _encrypt(database, a.id, row, "سر")
    assert blob[:1] == keyring.FORMAT_V1 and b"\xd8\xb3" not in blob
    with database.app_scope(a.id) as conn:
        assert keyring.decrypt_field(conn, a.id, COLUMN, row, blob) == "سر"
        assert keyring.decrypt_field(conn, a.id, COLUMN, row, _encrypt(database, a.id, row)) == (
            "JBSWY3DPEHPK3PXP"
        )
        count = conn.execute("SELECT count(*) FROM identity.tenant_data_keys").fetchone()[0]
    assert count == 1  # RLS: يرى مفتاح مستأجره وحده، ومفتاح واحد مهما تعددت الحقول


def test_tampered_or_relocated_ciphertext_does_not_decrypt(database, orgs):
    a, b = orgs
    row = uuid.uuid4()
    blob = _encrypt(database, a.id, row)
    _encrypt(database, b.id, row)  # مفتاح بيانات للمستأجر ب
    tampered = blob[:-1] + bytes([blob[-1] ^ 1])
    with database.app_scope(a.id) as conn:
        for bad_blob, column, row_id in (
            (tampered, COLUMN, row),
            (blob, COLUMN, uuid.uuid4()),  # صف آخر
            (blob, "identity.users.other", row),  # عمود آخر
            (b"\x02" + blob[1:], COLUMN, row),  # صيغة غير معروفة
        ):
            with pytest.raises(CryptoError):
                keyring.decrypt_field(conn, a.id, column, row_id, bad_blob)
    with database.app_scope(b.id) as conn, pytest.raises(CryptoError):
        keyring.decrypt_field(conn, b.id, COLUMN, row, blob)  # مستأجر آخر


def test_totp_secret_is_stored_encrypted_and_still_verifies(database, orgs):
    a, _ = orgs
    user_id, _ = _member(database, a)
    with database.app_scope(a.id) as conn:
        columns = {
            r[0]
            for r in conn.execute(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_schema = 'identity' AND table_name = 'users'"
            )
        }
        blob = conn.execute(
            "SELECT mfa_secret_enc FROM identity.users WHERE id = %s", (user_id,)
        ).fetchone()[0]
        secret = keyring.decrypt_field(conn, a.id, COLUMN, user_id, blob)
    assert "mfa_secret" not in columns and "mfa_secret_enc" in columns
    assert secret.encode() not in bytes(blob)
    assert (
        mfa.match_totp(
            secret,
            mfa.current_code(secret, SETTINGS, datetime.now(UTC)),
            SETTINGS,
            datetime.now(UTC),
            None,
        )
        is not None
    )


def test_app_role_cannot_rewrap_data_keys(database, orgs):
    a, _ = orgs
    _encrypt(database, a.id, uuid.uuid4())
    with database.app_scope(a.id) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("UPDATE identity.tenant_data_keys SET master_key_id = 'x'")


def test_rotation_rewraps_under_the_new_master_version(database, orgs, local_key_file):
    a, b = orgs
    row = uuid.uuid4()
    blob = _encrypt(database, a.id, row)
    _encrypt(database, b.id, row)
    version = crypto.add_local_key(local_key_file)
    crypto.key_provider.cache_clear()
    provider = crypto.key_provider()
    with database.app_scope(a.id) as conn:  # قبل التدوير: النسخة القديمة ما زالت مقروءة
        assert keyring.decrypt_field(conn, a.id, COLUMN, row, blob) == "JBSWY3DPEHPK3PXP"
    with database.owner_conn() as conn:
        assert keyring.rotate(conn, provider) >= 2
        assert keyring.rotate(conn, provider) == 0  # لا شيء تحت نسخة قديمة
        ids = {r[0] for r in conn.execute("SELECT master_key_id FROM identity.tenant_data_keys")}
    assert ids == {f"local-file:v{version}"}
    # بعد التدوير يكفي المفتاح الجديد وحده: النص المشفر للحقول لم يتغير
    only_new = local_key_file.parent / "only-new.keys"
    only_new.write_text(local_key_file.read_text().splitlines()[-1] + "\n", encoding="ascii")
    with database.app_scope(a.id) as conn:
        value = keyring.decrypt_field(
            conn, a.id, COLUMN, row, blob, LocalFileProvider(only_new, "test")
        )
    assert value == "JBSWY3DPEHPK3PXP"


def test_rotate_command_uses_the_owner_role(database, monkeypatch, capsys):
    owner = database.owner
    for name, value in {
        "MANSATI_DB_HOST": owner.host,
        "MANSATI_DB_PORT": str(owner.port),
        "MANSATI_DB_NAME": owner.dbname,
        "MANSATI_DB_OWNER_USER": owner.user,
        "MANSATI_DB_OWNER_PASSWORD": owner.password,
        "MANSATI_DB_CONNECT_TIMEOUT_SECONDS": str(owner.connect_timeout),
    }.items():
        monkeypatch.setenv(name, value)
    assert keyring.main(["rotate"]) == 0
    assert "مفاتيح البيانات المعاد تغليفها" in capsys.readouterr().out
    assert keyring.main([]) == 2


# --- هجرة الأسرار الصريحة القائمة (0005 + خطوة البيانات + 0006) ---


@pytest.fixture
def legacy_db():
    """قاعدة مؤقتة بالهجرات حتى 0004 فقط: الحالة قبل T-021."""
    admin = _admin_settings()
    name = f"mansati_t_legacy_{secrets.token_hex(4)}"
    with admin.connect() as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    owner = DbSettings(
        admin.host, admin.port, name, admin.user, admin.password, admin.connect_timeout
    )
    try:
        with owner.connect() as conn:
            migrate.apply(conn, migrate.discover()[:4])
        yield owner
    finally:
        with admin.connect() as conn:
            conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
            )


def _legacy_user(conn, secret):
    tenant_id, user_id = uuid.uuid4(), uuid.uuid4()
    conn.execute(
        "INSERT INTO identity.tenants (id, slug, name) VALUES (%s, %s, 'قديم')",
        (tenant_id, f"legacy-{tenant_id.hex[:8]}"),
    )
    conn.execute(
        "INSERT INTO identity.users (tenant_id, id, email, display_name, password_hash, "
        "mfa_secret, mfa_enabled) VALUES (%s, %s, %s, 'قديم', '$argon2id$x', %s, true)",
        (tenant_id, user_id, f"u-{user_id.hex[:8]}@legacy.test", secret),
    )
    return tenant_id, user_id


def test_migration_encrypts_existing_plaintext_secrets_and_drops_the_column(legacy_db):
    with legacy_db.connect() as conn:
        rows = [_legacy_user(conn, mfa.new_secret()) for _ in range(2)]
        plain = dict(conn.execute("SELECT id, mfa_secret FROM identity.users").fetchall())
        applied = migrate.apply(conn, migrate.discover())
        assert applied[:3] == [
            "0005_field_encryption.sql", "0006_drop_plaintext_totp.sql",
            "0007_invitation_reissue.sql",
        ]  # fmt: skip
        for tenant_id, user_id in rows:
            blob = conn.execute(
                "SELECT mfa_secret_enc FROM identity.users WHERE id = %s", (user_id,)
            ).fetchone()[0]
            assert keyring.decrypt_field(conn, tenant_id, COLUMN, user_id, blob) == plain[user_id]
            created = conn.execute(  # مفتاح المستأجر أُنشئ في خطوة البيانات، بحدث واحد (Q-30)
                "SELECT count(*) FROM audit.events WHERE tenant_id = %s "
                "AND action = 'key.data_key_created'",
                (tenant_id,),
            ).fetchone()[0]
            assert created == 1
        with pytest.raises(psycopg.errors.UndefinedColumn):
            conn.execute("SELECT mfa_secret FROM identity.users")


def test_migration_without_a_key_provider_rolls_back_entirely(legacy_db, monkeypatch):
    monkeypatch.delenv("MANSATI_LOCAL_MASTER_FILE")
    crypto.key_provider.cache_clear()
    try:
        with legacy_db.connect() as conn:
            _legacy_user(conn, mfa.new_secret())
            with pytest.raises(crypto.KeyConfigError):
                migrate.apply(conn, migrate.discover())
            plain = conn.execute("SELECT count(*) FROM identity.users WHERE mfa_secret IS NOT NULL")
            assert plain.fetchone()[0] == 1
            versions = [r[0] for r in conn.execute("SELECT version FROM public.schema_migrations")]
        assert versions == ["0001", "0002", "0003", "0004"]
    finally:
        crypto.key_provider.cache_clear()


def test_drop_refuses_if_a_plaintext_secret_remains(legacy_db):
    with legacy_db.connect() as conn:
        _legacy_user(conn, mfa.new_secret())
        with pytest.raises(psycopg.errors.RaiseException):
            migrate.apply(conn, migrate.discover(), data_steps={})


def test_reenrollment_writes_only_ciphertext(database, orgs):
    a, _ = orgs
    user_id, _ = _member(database, a)
    with database.app_scope(a.id) as conn:
        token = users.reset_mfa(conn, a.admin(), user_id).token
    with database.app_conn() as conn:
        secret = auth.begin_invitation(conn, token, now=datetime.now(UTC), purpose="mfa_reset")
    with database.app_scope(a.id) as conn:
        blob = conn.execute(
            "SELECT mfa_secret_enc FROM identity.users WHERE id = %s", (user_id,)
        ).fetchone()[0]
        assert keyring.decrypt_field(conn, a.id, COLUMN, user_id, blob) == secret.secret
    assert secret.secret.encode() not in bytes(blob)
