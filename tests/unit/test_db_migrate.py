"""T-005: إعداد الاتصال واكتشاف الهجرات (بلا قاعدة بيانات)."""

import re

import pytest

from app.shared import db, migrate
from app.shared.db import DbConfigError, DbSettings

BASE_ENV = {
    "MANSATI_DB_HOST": "postgres",
    "MANSATI_DB_PORT": "5432",
    "MANSATI_DB_NAME": "mansati",
    "MANSATI_DB_CONNECT_TIMEOUT_SECONDS": "5",
    "MANSATI_DB_APP_USER": "runtime",
    "MANSATI_DB_APP_PASSWORD": "change-me-app",
    "MANSATI_DB_OWNER_USER": "owner",
    "MANSATI_DB_OWNER_PASSWORD": "change-me-owner",
}


def test_settings_pick_role_credentials_from_env():
    app = DbSettings.from_env("app", BASE_ENV)
    owner = DbSettings.from_env("owner", BASE_ENV)
    assert (app.user, app.password, app.port, app.connect_timeout) == (
        "runtime",
        "change-me-app",
        5432,
        5,
    )
    assert (owner.user, owner.password) == ("owner", "change-me-owner")
    assert "change-me" not in repr(app)


@pytest.mark.parametrize(
    ("name", "value", "message"),
    [
        ("MANSATI_DB_HOST", "", "MANSATI_DB_HOST"),
        ("MANSATI_DB_APP_PASSWORD", "", "MANSATI_DB_APP_PASSWORD"),
        ("MANSATI_DB_PORT", "abc", "عدداً صحيحاً"),
        ("MANSATI_DB_CONNECT_TIMEOUT_SECONDS", "0", "موجباً"),
    ],
)
def test_settings_reject_missing_or_invalid_values(name, value, message):
    with pytest.raises(DbConfigError, match=message):
        DbSettings.from_env("app", {**BASE_ENV, name: value})


def test_settings_read_process_env_by_default(monkeypatch):
    for key, value in BASE_ENV.items():
        monkeypatch.setenv(key, value)
    assert DbSettings.from_env("app").host == "postgres"


def test_connect_passes_settings_to_psycopg(monkeypatch):
    calls = []
    monkeypatch.setattr(db.psycopg, "connect", lambda **kw: calls.append(kw) or "conn")
    assert DbSettings.from_env("app", BASE_ENV).connect() == "conn"
    assert calls[0]["autocommit"] is True
    assert calls[0]["application_name"] == "mansati"
    assert calls[0]["connect_timeout"] == 5


def test_repository_migrations_are_numbered_from_0001():
    migrations = migrate.discover()
    assert [m.version for m in migrations][:1] == ["0001"]
    assert all(re.fullmatch(r"[0-9a-f]{64}", m.checksum) for m in migrations)


def test_audit_migration_blocks_mutation_and_grants_only_select_insert():
    text = migrate.discover()[0].sql
    assert "BEFORE UPDATE OR DELETE ON audit.events" in text
    assert "BEFORE TRUNCATE ON audit.events" in text
    assert "BEFORE INSERT ON audit.events" in text
    grants = re.findall(r"GRANT (.+?) ON TABLE audit\.events TO (\w+);", text)
    assert grants == [("SELECT, INSERT", "mansati_app")]


@pytest.mark.parametrize(
    ("names", "message"),
    [
        (["0001_a.sql", "0003_b.sql"], "غير متتالٍ"),
        (["0002_a.sql"], "غير متتالٍ"),
        (["1_a.sql"], "اسم هجرة غير صالح"),
        (["0001_Bad-Name.sql"], "اسم هجرة غير صالح"),
    ],
)
def test_discover_rejects_bad_names_and_gaps(tmp_path, names, message):
    for name in names:
        (tmp_path / name).write_text("SELECT 1;", encoding="utf-8")
    with pytest.raises(migrate.MigrationError, match=message):
        migrate.discover(tmp_path)


def test_login_role_must_differ_from_owner_and_group():
    for user in ("owner", migrate.APP_GROUP_ROLE):
        with pytest.raises(migrate.MigrationError):
            migrate.ensure_login_role(None, user, "x", "owner")  # type: ignore[arg-type]


def test_main_applies_migrations_then_creates_the_login_role(monkeypatch, capsys):
    for key, value in BASE_ENV.items():
        monkeypatch.setenv(key, value)
    calls = []

    class FakeConn:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(DbSettings, "connect", lambda self: calls.append(self.user) or FakeConn())
    monkeypatch.setattr(migrate, "apply", lambda conn, ms: calls.append(len(ms)) or ["0001_x.sql"])
    monkeypatch.setattr(
        migrate, "ensure_login_role", lambda conn, user, pw, owner: calls.append((user, owner))
    )
    assert migrate.main() == 0
    assert calls == ["owner", len(migrate.discover()), ("runtime", "owner")]
    assert "0001_x.sql" in capsys.readouterr().out
