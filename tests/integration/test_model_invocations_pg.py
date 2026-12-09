"""T-009d على PostgreSQL حقيقي: سجل ``model_invocation`` تحت RLS، إلحاقي، مع حدث تدقيقه، وحساب
المستهلك للسقوف (C9، DS-10.R027، DS-11.R003)."""

from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal

import psycopg
import pytest

from app.audit.api import Actor, check_chain
from app.model_gateway.invocations import PgInvocationLog
from app.model_gateway.routing import AdapterClass
from app.shared.contracts import ContractError
from tests.unit.test_model_gateway_invocations import T0, invocation

ACTOR = Actor(type="system", id="model_gateway")
HR, IT = uuid.uuid4(), uuid.uuid4()


def ensure_tenant(database, tenant_id) -> None:
    with database.owner_conn() as conn:
        conn.execute(
            "INSERT INTO identity.tenants (id, slug, name) VALUES (%s, %s, 'نماذج')"
            " ON CONFLICT (id) DO NOTHING",
            (tenant_id, f"mg-{tenant_id.hex[:12]}"),
        )


@pytest.fixture
def tenants(database):
    a, b = uuid.uuid4(), uuid.uuid4()
    ensure_tenant(database, a)
    ensure_tenant(database, b)
    return a, b


def test_record_persists_row_and_audit_event_under_rls(database, tenants):
    a, b = tenants
    log = PgInvocationLog(database.app)
    record = invocation(tenant_id=a, department_id=HR, capability="drafting")
    log.record(record, ACTOR)
    with database.app_scope(a) as conn:
        row = conn.execute(
            "SELECT adapter_name, adapter_class, status, cost, prompt_sha256"
            " FROM model_gateway.invocations WHERE id = %s",
            (record.id,),
        ).fetchone()
        event = conn.execute(
            "SELECT action, outcome, resource->>'id', details FROM audit.events"
            " WHERE tenant_id = %s AND resource->>'type' = 'model_invocation'",
            (a,),
        ).fetchone()
    assert row == ("local", "local", "success", Decimal("0.010000"), "a" * 64)
    assert event[:3] == ("model.invoked", "success", str(record.id))
    assert event[3]["input_tokens"] == 5
    assert check_chain(database.app_conn(), a).intact
    with database.app_scope(b) as conn:
        assert conn.execute("SELECT count(*) FROM model_gateway.invocations").fetchone()[0] == 0


@pytest.mark.parametrize(
    ("status", "action", "outcome"),
    [
        ("timeout", "model.invoked", "failure"),
        ("blocked_by_classification", "model.blocked_by_classification", "denied"),
        ("blocked_by_cap", "model.token_cap_reached", "denied"),
        ("blocked_by_g2", "model.blocked_by_g2", "denied"),
    ],
)
def test_status_maps_to_audit_action(database, tenants, status, action, outcome):
    a, _ = tenants
    record = invocation(tenant_id=a, status=status, input_tokens=None, output_tokens=None)
    PgInvocationLog(database.app).record(record, ACTOR)
    with database.app_scope(a) as conn:
        row = conn.execute(
            "SELECT action, outcome FROM audit.events WHERE resource->>'id' = %s", (str(record.id),)
        ).fetchone()
    assert row == (action, outcome)


def test_contract_violation_writes_nothing(database, tenants):
    a, _ = tenants
    bad = invocation(
        tenant_id=a, adapter_class=AdapterClass.HOSTED_PUBLIC, data_classification="secret"
    )
    with pytest.raises(ContractError):
        PgInvocationLog(database.app).record(bad, ACTOR)
    with database.app_scope(a) as conn:
        assert conn.execute("SELECT count(*) FROM model_gateway.invocations").fetchone()[0] == 0


def test_database_refuses_confidential_call_on_hosted_or_mock(database, tenants):
    a, _ = tenants
    for adapter_class in ("hosted_public", "mock"):
        with database.app_scope(a) as conn, pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(
                "INSERT INTO model_gateway.invocations (tenant_id, id, task_type, adapter_name,"
                " adapter_class, model, data_classification, reasoning_effort, max_tokens, status,"
                " started_at) VALUES (%s, %s, 'draft_subcriterion', 'pub', %s, 'm',"
                " 'confidential', 'low', 10, 'success', %s)",
                (a, uuid.uuid4(), adapter_class, T0),
            )


def test_app_role_cannot_update_or_delete_or_cross_tenants(database, tenants):
    a, b = tenants
    record = invocation(tenant_id=a)
    PgInvocationLog(database.app).record(record, ACTOR)
    for statement in (
        "UPDATE model_gateway.invocations SET status = 'error'",
        "DELETE FROM model_gateway.invocations",
    ):
        with database.app_scope(a) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(statement)
    with database.app_scope(b) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(
            "INSERT INTO model_gateway.invocations (tenant_id, id, task_type, adapter_name,"
            " adapter_class, model, data_classification, reasoning_effort, max_tokens, status,"
            " started_at) VALUES (%s, %s, 'draft_subcriterion', 'local', 'local', 'm',"
            " 'public', 'low', 10, 'success', %s)",
            (a, uuid.uuid4(), T0),
        )


def test_used_sums_tokens_per_scope_and_window(database, tenants):
    a, b = tenants
    log = PgInvocationLog(database.app)
    log.record(invocation(tenant_id=a, department_id=HR, capability="x"), ACTOR)  # 12
    log.record(
        invocation(
            tenant_id=a,
            department_id=IT,
            capability="x",
            output_tokens=None,
            max_tokens=40,
        ),
        ACTOR,
    )  # 5 + 40 (بلا usage ← max_tokens)
    log.record(
        invocation(tenant_id=a, department_id=HR, status="error", input_tokens=None,
                   output_tokens=None),
        ACTOR,
    )  # 0  # fmt: skip
    log.record(invocation(tenant_id=a, started_at=T0 - timedelta(days=2)), ACTOR)  # خارج النافذة
    log.record(invocation(tenant_id=b), ACTOR)
    since = T0 - timedelta(days=1)
    assert log.used(a, "tenant", str(a), since) == 57
    assert log.used(a, "department", str(HR), since) == 12
    assert log.used(a, "department", str(IT), since) == 45
    assert log.used(a, "capability", "x", since) == 57
    assert log.used(a, "capability", "none", since) == 0
    assert log.used(b, "tenant", str(b), since) == 12


def test_row_matches_contract_1_1_fields(database, tenants):
    a, _ = tenants
    record = invocation(tenant_id=a, department_id=HR, capability="drafting")
    PgInvocationLog(database.app).record(record, ACTOR)
    with database.app_scope(a) as conn:
        row = conn.execute(
            "SELECT adapter_class, adapter_name, reasoning_effort, max_tokens, currency,"
            " department_id, capability FROM model_gateway.invocations WHERE id = %s",
            (record.id,),
        ).fetchone()
    doc = record.to_contract()
    assert row == tuple(
        doc[k]
        for k in (
            "adapter",
            "adapter_name",
            "reasoning_effort",
            "max_tokens",
            "currency",
            "department_id",
            "capability",
        )
    )


def test_database_requires_uuid_department_for_new_rows(database, tenants):
    a, _ = tenants
    with database.app_scope(a) as conn, pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(
            "INSERT INTO model_gateway.invocations (tenant_id, id, task_type, adapter_name,"
            " adapter_class, model, data_classification, reasoning_effort, max_tokens, status,"
            " started_at, department_id) VALUES (%s, %s, 'draft_subcriterion', 'local', 'local',"
            " 'm', 'public', 'low', 10, 'blocked_by_g2', %s, 'hr')",
            (a, uuid.uuid4(), T0),
        )
