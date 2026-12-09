"""T-009e على PostgreSQL حقيقي: البوابة كاملة بسجلها، وعزل المستأجرين، والسقوف من الاستهلاك المخزن،
والتدرج يحفظ سجل الاستدعاءات الفاشلة (C9، DS-10.R027، DS-11.R003)."""

from __future__ import annotations

import uuid
from datetime import timedelta

import pytest

from app.audit.api import Actor, check_chain
from app.model_gateway.api import CallContext, GuardrailRefused, RoutingBlocked, TokenCapReached
from app.model_gateway.caps import ConfigCapSource
from app.model_gateway.guardrails import GuardrailSettings
from app.model_gateway.invocations import PgInvocationLog
from app.model_gateway.transport import AdapterError
from tests.integration.test_model_invocations_pg import ensure_tenant
from tests.unit.test_model_gateway import MSGS, TENANT, Harness, Scripted, routing
from tests.unit.test_model_gateway_adapters import ok_body
from tests.unit.test_model_gateway_masking import MASKED, PII, run, sent
from tests.unit.test_model_gateway_pii import SA_IBAN


@pytest.fixture
def harness(database):
    def build(**kwargs) -> Harness:
        h = Harness(**kwargs)
        h.log = PgInvocationLog(database.app)
        h.gateway._log = h.log
        return h

    ensure_tenant(database, TENANT)
    return build


def rows(database, tenant):
    with database.app_scope(tenant) as conn:
        return conn.execute(
            "SELECT adapter_name, status, error_code, data_classification"
            " FROM model_gateway.invocations ORDER BY started_at, status"
        ).fetchall()


def test_confidential_routing_is_persisted_and_audited(database, harness):
    tenant = uuid.uuid4()
    ensure_tenant(database, tenant)
    h = harness()
    result = h.generate("confidential", tenant_id=tenant)
    assert result.adapter == "local"
    assert rows(database, tenant) == [
        ("pub", "blocked_by_classification", "blocked_by_classification", "confidential"),
        ("local", "success", None, "confidential"),
    ]
    with database.app_scope(tenant) as conn:
        actions = [
            r[0]
            for r in conn.execute(
                "SELECT action FROM audit.events WHERE resource->>'type' = 'model_invocation'"
                " ORDER BY seq"
            )
        ]
    assert actions == ["model.blocked_by_classification", "model.invoked"]
    assert check_chain(database.app_conn(), tenant).intact


def test_tenants_see_only_their_invocations(database, harness):
    a, b = uuid.uuid4(), uuid.uuid4()
    ensure_tenant(database, a)
    ensure_tenant(database, b)
    h = harness()
    h.generate(tenant_id=a)
    h.generate(tenant_id=a)
    h.generate(tenant_id=b)
    assert len(rows(database, a)) == 2
    assert len(rows(database, b)) == 1
    with database.app_conn() as conn:  # بلا مستأجر في المعاملة: لا صفوف
        assert conn.execute("SELECT count(*) FROM model_gateway.invocations").fetchone()[0] == 0


def test_caps_use_persisted_usage_per_tenant(database, harness):
    a, b = uuid.uuid4(), uuid.uuid4()
    ensure_tenant(database, a)
    ensure_tenant(database, b)
    h = harness(caps=ConfigCapSource(timedelta(hours=24), 105, 10_000, 10_000))
    h.generate(tenant_id=a)  # 10 توكن مستهلكة، و 100 مطلوبة بعدها > 105
    with pytest.raises(TokenCapReached):
        h.generate(tenant_id=a)
    assert h.generate(tenant_id=b).status == "generated"  # سقف مستأجر آخر مستقل
    assert ("pub", "blocked_by_cap", "tenant", "internal") in rows(database, a)


def test_degraded_mode_keeps_failed_invocations(database, harness):
    tenant = uuid.uuid4()
    ensure_tenant(database, tenant)
    h = harness(pub=Scripted(AdapterError("unavailable")), local=Scripted(AdapterError("http_500")))
    result = h.gateway.generate(
        "draft_subcriterion", MSGS, 50, "internal", "customer", ctx=CallContext(tenant)
    )
    assert result.status == "drafting_pending"
    assert sorted(r[:3] for r in rows(database, tenant)) == [
        ("local", "error", "http_500"),
        ("pub", "error", "unavailable"),
    ]


def audit_actions(database, tenant):
    with database.app_scope(tenant) as conn:
        return [
            r[0]
            for r in conn.execute(
                "SELECT action FROM audit.events WHERE resource->>'type' = 'model_invocation'"
                " ORDER BY seq"
            )
        ]


def test_g2_block_writes_one_row_and_one_audit_event(database, harness):
    tenant = uuid.uuid4()
    ensure_tenant(database, tenant)
    h = harness(config=routing(fallback_chain=[{"adapter": "mock", "model": "echo"}]))
    with pytest.raises(RoutingBlocked):
        h.generate(tenant_id=tenant)
    assert rows(database, tenant) == [("mock", "blocked_by_g2", "blocked_by_g2", "internal")]
    assert audit_actions(database, tenant) == ["model.blocked_by_g2"]
    with database.app_scope(tenant) as conn:
        outcome = conn.execute(
            "SELECT outcome FROM audit.events WHERE action = 'model.blocked_by_g2'"
        ).fetchall()
    assert outcome == [("denied",)]
    assert check_chain(database.app_conn(), tenant).intact


def test_masking_mapping_and_pii_never_reach_the_database(database, harness):
    tenant = uuid.uuid4()
    ensure_tenant(database, tenant)
    h = harness(pub=Scripted(ok_body(f"تسرب {SA_IBAN}")))
    with pytest.raises(GuardrailRefused):
        run(h, tenant_id=tenant)
    h = harness()
    assert run(h, tenant_id=tenant).adapter == "pub"
    assert sent(h, "pub") == MASKED
    with database.app_scope(tenant) as conn:
        dump = conn.execute(
            "SELECT (SELECT json_agg(i)::text FROM model_gateway.invocations i),"
            " (SELECT json_agg(e)::text FROM audit.events e)"
        ).fetchone()
    blob = "\n".join(dump)
    for value in [*PII, "[ID_1]", "[IBAN_1]"]:
        assert value not in blob
    assert sorted(r[1:3] for r in rows(database, tenant)) == [
        ("error", "output_pii_leak"),
        ("success", None),
    ]
    assert audit_actions(database, tenant) == ["model.guardrail_refused", "model.invoked"]


def guardrail_events(database, tenant):
    with database.app_scope(tenant) as conn:
        return conn.execute(
            "SELECT actor, resource, outcome, details FROM audit.events"
            " WHERE action = 'model.guardrail_refused' ORDER BY seq"
        ).fetchall()


def test_input_refusal_writes_one_guardrail_event_without_content(database, harness):
    """Q-93: قبل أي استدعاء، حدث واحد بالرمز لمستأجر السياق وفاعله، بلا صف استدعاء."""
    tenant = uuid.uuid4()
    ensure_tenant(database, tenant)
    h = harness()
    h.gateway._guardrails = GuardrailSettings(5, 10, 100)
    with pytest.raises(GuardrailRefused):
        run(h, tenant_id=tenant, actor=Actor(type="user", id="u-7"))
    assert rows(database, tenant) == []
    ((actor, resource, outcome, details),) = guardrail_events(database, tenant)
    assert actor == {"type": "user", "id": "u-7"}
    assert (resource, outcome) == ({"type": "model_gateway", "id": None}, "denied")
    assert details == {"code": "input_too_large", "stage": "input"}
    assert check_chain(database.app_conn(), tenant).intact


def test_output_refusal_writes_one_guardrail_event(database, harness):
    tenant = uuid.uuid4()
    ensure_tenant(database, tenant)
    h = harness(pub=Scripted(ok_body(f"تسرب {SA_IBAN}")))
    with pytest.raises(GuardrailRefused):
        run(h, tenant_id=tenant)
    ((_, resource, outcome, details),) = guardrail_events(database, tenant)
    assert (resource["type"], outcome) == ("model_invocation", "denied")
    assert (details["status"], details["error_code"]) == ("error", "output_pii_leak")
    assert audit_actions(database, tenant) == ["model.guardrail_refused"]
    assert SA_IBAN not in str(details)
