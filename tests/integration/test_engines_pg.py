"""T-015 على PostgreSQL حقيقي: سجل القرار تحت RLS، مشفر، إلحاقي، قابل لإعادة الإنتاج، و A2 (C17)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import psycopg
import pytest

from app.commercial.api import LicenseState
from app.engines.api import (
    DecisionRecordNotFound,
    EngineError,
    EngineHub,
    EngineSettings,
    WeightedSum,
)
from app.engines.hub import decision_audit_wired
from app.policy.api import PermissionDenied, Subject
from app.shared.contracts import validate
from app.shared.crypto import CryptoError
from tests.unit.test_engines import SNAPSHOT

T0 = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)
A2_RERUNS = 50  # mvp-acceptance A2: 50 إعادة تشغيل على لقطة بيانات ثابتة


def ensure_tenant(database, tenant_id) -> None:
    with database.owner_conn() as conn:
        conn.execute(
            "INSERT INTO identity.tenants (id, slug, name) VALUES (%s, %s, 'محركات')"
            " ON CONFLICT (id) DO NOTHING",
            (tenant_id, f"eng-{tenant_id.hex[:12]}"),
        )


@pytest.fixture
def tenants(database):
    a, b = uuid.uuid4(), uuid.uuid4()
    ensure_tenant(database, a)
    ensure_tenant(database, b)
    return a, b


@pytest.fixture
def hub() -> EngineHub:
    engines = EngineHub(EngineSettings.from_defaults(), clock=lambda: T0)
    engines.register(WeightedSum())
    return engines


def system(tenant_id, state=LicenseState.ACTIVE) -> Subject:
    return Subject.for_system(tenant_id, state)


def run(database, hub, tenant_id, inputs=SNAPSHOT, **kwargs):
    with database.app_conn() as conn:
        return hub.run(conn, system(tenant_id), "trial.weighted_sum", inputs,
                       triggered_by=kwargs.pop("triggered_by", "pipeline"), **kwargs)  # fmt: skip


def test_record_round_trips_through_the_database(database, hub, tenants):
    a, _ = tenants
    record = run(database, hub, a)
    with database.app_conn() as conn:
        loaded = hub.get(conn, system(a), record.id)
    assert loaded == record
    validate("decision-record", loaded.to_contract())
    assert loaded.explain()["inputs"] == SNAPSHOT


def test_a2_fifty_reruns_on_a_fixed_snapshot_give_one_output_hash(database, hub, tenants):
    a, _ = tenants
    records = [run(database, hub, a) for _ in range(A2_RERUNS)]
    assert len({r.output_hash for r in records}) == 1
    assert len({r.input_hash for r in records}) == 1
    with database.app_conn() as conn:
        replays = [hub.replay(conn, system(a), r.id) for r in records]
    assert all(r.reproduced for r in replays)
    with database.app_scope(a) as conn:
        rows = conn.execute("SELECT DISTINCT output_hash FROM engines.decision_records").fetchall()
    assert rows == [(records[0].output_hash,)]


def test_tenants_do_not_see_each_others_records(database, hub, tenants):
    a, b = tenants
    record = run(database, hub, a)
    with database.app_conn() as conn, pytest.raises(DecisionRecordNotFound):
        hub.get(conn, system(b), record.id)
    with database.app_scope(b) as conn:
        assert conn.execute("SELECT count(*) FROM engines.decision_records").fetchone()[0] == 0
    with database.app_scope(b) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(
            "INSERT INTO engines.decision_records (tenant_id, id, engine_id, engine_version,"
            " determinism, input_hash, output_hash, inputs_ref, inputs_enc, output_enc,"
            " computed_at, triggered_by) VALUES (%s, %s, 'trial.x', '1.0.0', 'exact', %s, %s,"
            " 'r', %s, %s, now(), 'user')",
            (a, uuid.uuid4(), "a" * 64, "b" * 64, b"\x01" * 29, b"\x01" * 29),
        )


def test_hub_refuses_a_transaction_scoped_to_another_tenant(database, hub, tenants):
    a, b = tenants
    with database.app_scope(b) as conn, pytest.raises(EngineError, match="مستأجر المعاملة"):
        hub.run(conn, system(a), "trial.weighted_sum", SNAPSHOT, triggered_by="user")


def test_record_commits_and_rolls_back_with_the_callers_transaction(database, hub, tenants):
    a, _ = tenants
    with database.app_conn() as conn:
        with pytest.raises(RuntimeError), conn.transaction():
            kept = hub.run(conn, system(a), "trial.weighted_sum", SNAPSHOT, triggered_by="user")
            raise RuntimeError("فشل السياق المالك بعد القرار")
        with pytest.raises(DecisionRecordNotFound):
            hub.get(conn, system(a), kept.id)


def test_inputs_and_output_are_encrypted_and_bound_to_their_row(database, hub, tenants):
    a, _ = tenants
    first, second = run(database, hub, a), run(database, hub, a)
    with database.owner_conn() as conn:
        blob = conn.execute(
            "SELECT inputs_enc, output_enc FROM engines.decision_records WHERE id = %s",
            (first.id,),
        ).fetchone()
        assert b"leadership" not in bytes(blob[0]) and b"leadership" not in bytes(blob[1])
        conn.execute(
            "UPDATE engines.decision_records SET output_enc = %s WHERE id = %s",
            (blob[1], second.id),
        )
    with database.app_conn() as conn, pytest.raises(CryptoError):
        hub.get(conn, system(a), second.id)


def test_records_are_append_only_for_the_app_role(database, hub, tenants):
    a, _ = tenants
    record = run(database, hub, a)
    for statement in (
        "UPDATE engines.decision_records SET triggered_by = 'user' WHERE id = %s",
        "DELETE FROM engines.decision_records WHERE id = %s",
    ):
        with database.app_scope(a) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(statement, (record.id,))


def test_supersedes_points_to_a_record_of_the_same_tenant(database, hub, tenants):
    a, b = tenants
    first = run(database, hub, a)
    second = run(database, hub, a, supersedes=first.id, triggered_by="user")
    with database.app_conn() as conn:
        assert hub.get(conn, system(a), second.id).supersedes == first.id
    with pytest.raises(DecisionRecordNotFound):
        run(database, hub, b, supersedes=first.id)


@pytest.mark.parametrize(
    "state", [LicenseState.EXPIRED, LicenseState.CLOCK_ROLLBACK, LicenseState.INVALID, None]
)
def test_licence_denial_writes_nothing(database, hub, tenants, state):
    a, _ = tenants
    with database.app_conn() as conn, pytest.raises(PermissionDenied):
        hub.run(conn, system(a, state), "trial.weighted_sum", SNAPSHOT, triggered_by="user")
    with database.app_scope(a) as conn:
        assert conn.execute("SELECT count(*) FROM engines.decision_records").fetchone()[0] == 0


def test_expired_licence_still_reads_and_replays(database, hub, tenants):
    a, _ = tenants
    record = run(database, hub, a)
    with database.app_conn() as conn:
        assert hub.replay(conn, system(a, LicenseState.EXPIRED), record.id).reproduced


def test_audit_event_only_once_the_contract_has_its_action(database, hub, tenants):
    a, _ = tenants
    record = run(database, hub, a)
    with database.app_scope(a) as conn:
        count = conn.execute(
            "SELECT count(*) FROM audit.events WHERE resource->>'id' = %s", (str(record.id),)
        ).fetchone()[0]
    assert count == (1 if decision_audit_wired() else 0)
