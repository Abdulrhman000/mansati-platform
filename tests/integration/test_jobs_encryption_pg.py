"""T-024 على PostgreSQL حقيقي: حمولة المهمة والجدول مشفرة بمفتاح المستأجر، وهجرة الحمولات الصريحة
القائمة (DS-10.R031، Q-69، Q-32)."""

from __future__ import annotations

import json
import secrets
import uuid
from datetime import timedelta

import psycopg
import pytest
from psycopg import sql
from psycopg.types.json import Jsonb
from pydantic import BaseModel, ConfigDict

from app.audit.jobs import Registry, enqueue, fire_due
from app.shared import keyring, migrate
from app.shared.crypto import CryptoError
from app.shared.db import DbSettings
from tests.integration.conftest import _admin_settings
from tests.integration.test_jobs_pg import (
    LICENCE,
    SETTINGS,
    T0,
    TENANT_A,
    TENANT_B,
    Clock,
    ensure_tenants,
    jobs,
    registry_with,
    runner,
    schedule,
)

SENSITIVE = "رقم-الهوية-1234567890"
JOBS = keyring.JOB_PAYLOAD_COLUMN
SCHEDULES = keyring.SCHEDULE_PAYLOAD_COLUMN


@pytest.fixture(autouse=True)
def clean(database):
    ensure_tenants(database, TENANT_A, TENANT_B)
    with database.owner_conn() as conn:
        conn.execute("DELETE FROM audit.jobs; DELETE FROM audit.job_schedules;")


class Note(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str


def test_job_payload_is_ciphertext_in_the_database_and_round_trips(database):
    seen: list[str] = []
    registry = Registry()
    registry.register("test.note", Note, lambda ctx, payload: seen.append(payload.note))
    with database.app_conn() as conn:
        job = enqueue(conn, registry, SETTINGS, TENANT_A, "test.note", {"note": SENSITIVE}, now=T0)
    with database.owner_conn() as conn:
        columns = {
            row[0]
            for row in conn.execute(
                "SELECT column_name FROM information_schema.columns"
                " WHERE table_schema = 'audit' AND table_name IN ('jobs', 'job_schedules')"
            )
        }
        (blob,) = conn.execute("SELECT payload_enc FROM audit.jobs").fetchone()
    assert "payload" not in columns and "payload_enc" in columns
    assert SENSITIVE.encode() not in bytes(blob) and b"note" not in bytes(blob)
    with database.app_scope(TENANT_A) as conn:
        assert keyring.decrypt_json(conn, TENANT_A, JOBS, job.job_id, blob) == {"note": SENSITIVE}
    with database.app_conn() as conn:
        assert runner(registry, Clock()).run_once(conn).outcome == "succeeded"
    assert seen == [SENSITIVE]


def test_payload_does_not_decrypt_under_another_tenant_row_or_column(database):
    registry = registry_with()
    with database.app_conn() as conn:
        job = enqueue(conn, registry, SETTINGS, TENANT_A, "test.echo", {"value": 5}, now=T0)
    (blob,) = jobs(database, "payload_enc")[0]
    with database.app_scope(TENANT_A) as conn:
        assert keyring.decrypt_json(conn, TENANT_A, JOBS, job.job_id, blob) == {"value": 5}
        with pytest.raises(CryptoError):  # صف آخر
            keyring.decrypt_json(conn, TENANT_A, JOBS, uuid.uuid4(), blob)
        with pytest.raises(CryptoError):  # عمود آخر
            keyring.decrypt_json(conn, TENANT_A, SCHEDULES, job.job_id, blob)
    with database.app_scope(TENANT_B) as conn, pytest.raises(CryptoError):  # مستأجر آخر
        keyring.decrypt_json(conn, TENANT_B, JOBS, job.job_id, blob)


def test_ciphertext_moved_to_another_job_is_not_executed(database):
    registry = registry_with()
    with database.app_conn() as conn:
        a = enqueue(conn, registry, SETTINGS, TENANT_A, "test.echo", {"value": 1}, now=T0)
        b = enqueue(conn, registry, SETTINGS, TENANT_A, "test.echo", {"value": 2}, now=T0,
                    run_at=T0 + timedelta(hours=1))  # fmt: skip
    with database.owner_conn() as conn:
        conn.execute(
            "UPDATE audit.jobs SET payload_enc = (SELECT payload_enc FROM audit.jobs WHERE id = %s)"
            " WHERE id = %s",
            (b.job_id, a.job_id),
        )
    with database.app_conn() as conn:
        assert runner(registry, Clock()).run_once(conn).outcome == "retry"
    assert jobs(database, "id", "last_error")[0] == (a.job_id, "CryptoError")


def test_schedule_payload_is_encrypted_and_fired_jobs_reencrypt(database):
    registry = registry_with()
    sid = schedule(database, registry, interval_seconds=60)
    with database.owner_conn() as conn:
        (blob,) = conn.execute("SELECT payload_enc FROM audit.job_schedules").fetchone()
    with database.app_scope(TENANT_A) as conn:
        assert keyring.decrypt_json(conn, TENANT_A, SCHEDULES, sid, blob) == {"value": 1}
        with pytest.raises(CryptoError):
            keyring.decrypt_json(conn, TENANT_A, JOBS, sid, blob)
    with database.app_conn() as conn:
        assert (
            fire_due(conn, registry, SETTINGS, now=T0 + timedelta(minutes=1), licensing=LICENCE)
            == 1
        )
    ((job_id, job_blob),) = jobs(database, "id", "payload_enc")
    assert bytes(job_blob) != bytes(blob)
    with database.app_scope(TENANT_A) as conn:
        assert keyring.decrypt_json(conn, TENANT_A, JOBS, job_id, job_blob) == {"value": 1}


def test_undecryptable_schedule_payload_advances_without_enqueue(database):
    registry = registry_with()
    schedule(database, registry, interval_seconds=60)
    with database.owner_conn() as conn:
        conn.execute("UPDATE audit.job_schedules SET payload_enc = %s", (b"\x01" * 40,))
    with database.app_conn() as conn:
        assert (
            fire_due(conn, registry, SETTINGS, now=T0 + timedelta(minutes=5), licensing=LICENCE)
            == 0
        )
    assert jobs(database, "id") == []


def test_json_field_must_be_an_object(database):
    row = uuid.uuid4()
    with database.app_scope(TENANT_A) as conn:
        blob = keyring.encrypt_field(conn, TENANT_A, JOBS, row, json.dumps([1, 2]))
        with pytest.raises(CryptoError):
            keyring.decrypt_json(conn, TENANT_A, JOBS, row, blob)


# --- هجرة الحمولات الصريحة القائمة (0013 + خطوة البيانات + 0014) ---


@pytest.fixture
def jobs_legacy_db():
    """قاعدة مؤقتة بالهجرات حتى 0012: الحالة بعد T-008 وقبل T-024."""
    admin = _admin_settings()
    name = f"mansati_t_jobs_{secrets.token_hex(4)}"
    with admin.connect() as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    owner = DbSettings(
        admin.host, admin.port, name, admin.user, admin.password, admin.connect_timeout
    )
    try:
        with owner.connect() as conn:
            migrate.apply(conn, migrate.discover()[:12])
        yield owner
    finally:
        with admin.connect() as conn:
            conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
            )


def _legacy_rows(conn):
    tenant_id, job_id, schedule_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    conn.execute(
        "INSERT INTO identity.tenants (id, slug, name) VALUES (%s, %s, 'قديم')",
        (tenant_id, f"legacy-{tenant_id.hex[:8]}"),
    )
    conn.execute(
        "INSERT INTO audit.jobs (tenant_id, id, job_type, payload, max_attempts, run_at,"
        " created_at) VALUES (%s, %s, 'test.echo', %s, 3, now(), now())",
        (tenant_id, job_id, Jsonb({"value": 7, "note": SENSITIVE})),
    )
    conn.execute(
        "INSERT INTO audit.job_schedules (tenant_id, id, name, job_type, payload, cron,"
        " anchor_at, catchup, next_run_at, created_at, updated_at) VALUES"
        " (%s, %s, 'daily', 'test.echo', %s, '0 6 * * *', now(), 'latest', now(), now(), now())",
        (tenant_id, schedule_id, Jsonb({"value": 8})),
    )
    return tenant_id, job_id, schedule_id


def test_migration_encrypts_existing_plaintext_payloads_and_drops_the_columns(jobs_legacy_db):
    with jobs_legacy_db.connect() as conn:
        tenant_id, job_id, schedule_id = _legacy_rows(conn)
        applied = migrate.apply(conn, migrate.discover())
        assert applied[:2] == [
            "0013_job_payload_encryption.sql",
            "0014_drop_plaintext_job_payload.sql",
        ]
        (job_blob,) = conn.execute("SELECT payload_enc FROM audit.jobs").fetchone()
        (schedule_blob,) = conn.execute("SELECT payload_enc FROM audit.job_schedules").fetchone()
        assert SENSITIVE.encode() not in bytes(job_blob)
        assert keyring.decrypt_json(conn, tenant_id, JOBS, job_id, job_blob) == {
            "value": 7,
            "note": SENSITIVE,
        }
        assert keyring.decrypt_json(conn, tenant_id, SCHEDULES, schedule_id, schedule_blob) == {
            "value": 8
        }
        created = conn.execute(
            "SELECT count(*) FROM audit.events WHERE tenant_id = %s"
            " AND action = 'key.data_key_created'",
            (tenant_id,),
        ).fetchone()[0]
        assert created == 1
        (timezone,) = conn.execute("SELECT timezone FROM audit.job_schedules").fetchone()
        assert timezone == "UTC"  # الجداول القائمة كانت بتوقيت UTC (T-008، الهجرة 0015)
        for table in ("audit.jobs", "audit.job_schedules"):
            with pytest.raises(psycopg.errors.UndefinedColumn), conn.transaction():
                conn.execute(f"SELECT payload FROM {table}")  # noqa: S608


def test_drop_refuses_if_a_plaintext_payload_remains(jobs_legacy_db):
    with jobs_legacy_db.connect() as conn:
        _legacy_rows(conn)
        with pytest.raises(psycopg.errors.RaiseException):
            migrate.apply(conn, migrate.discover(), data_steps={})
        versions = [r[0] for r in conn.execute("SELECT version FROM public.schema_migrations")]
    assert versions[-1] == "0012"
