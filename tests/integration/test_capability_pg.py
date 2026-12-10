"""T-014b على PostgreSQL حقيقي: لوحة مفاتيح القدرات تحت RLS، والتعديل ضمن حدود الباقة والرخصة،
وقرارات الخدمة من القاعدة (C15، G-04، DS-12.R014، DS-09.R011)."""

from __future__ import annotations

import uuid
from decimal import Decimal

import psycopg
import pytest

from app.commercial.api import LicenseState
from app.policy.capability.entitlement import ThresholdRule
from app.policy.capability.service import CapabilityRefused, CapabilityService
from app.shared.tenancy import tenant_scope
from tests.capability_helpers import FakeLicensing, licence_status, signed_catalog, tier_entitlement
from tests.integration.test_auth_pg import _org

RULE = ThresholdRule("satisfaction.index", "below", Decimal("70"))


@pytest.fixture(scope="module")
def catalog(tmp_path_factory):
    return signed_catalog(tmp_path_factory.mktemp("cap"))


@pytest.fixture(scope="module")
def orgs(database):
    return _org(database, "cap-a"), _org(database, "cap-b")


@pytest.fixture
def licensing(catalog, orgs):
    a, _ = orgs
    return FakeLicensing(licence_status(tier_entitlement(catalog, "gov"), a.id))


@pytest.fixture
def service(database, catalog, licensing):
    return CapabilityService(catalog, licensing, database.app)


def _update(database, service, org, name, **changes):
    with database.app_conn() as conn, tenant_scope(conn, org.id):
        return service.update(conn, org.id, org.admin_id, name, changes)


def test_switchboard_change_is_persisted_and_drives_decisions(database, service, orgs):
    a, _ = orgs
    assert service.capability_check(a.id, "analysis.deep_gap").allowed
    ent = _update(database, service, a, "analysis.deep_gap", activation="threshold",
                  threshold=RULE, monthly_token_cap=1000)  # fmt: skip
    cap = ent.capabilities["analysis.deep_gap"]
    assert (cap.activation, cap.threshold, cap.monthly_token_cap) == ("threshold", RULE, 1000)
    assert not service.capability_check(a.id, "analysis.deep_gap", "schedule").allowed
    low = (RULE.metric, Decimal("50"))
    assert service.capability_check(a.id, "analysis.deep_gap", "threshold", low).allowed
    assert service.threshold_activations(a.id, {RULE.metric: Decimal("50")}) == [
        "analysis.deep_gap"
    ]
    assert ("capability", "analysis.deep_gap", 1000) in service.token_budgets(
        a.id, "dept", "analysis.deep_gap"
    )
    ent = _update(database, service, a, "analysis.deep_gap", activation="on_demand")
    assert ent.capabilities["analysis.deep_gap"].threshold is None  # القاعدة تسقط مع النمط
    assert ent.capabilities["analysis.deep_gap"].monthly_token_cap == 1000  # السقف المخزن يبقى
    _update(database, service, a, "analysis.deep_gap", enabled=False)
    assert service.capability_check(a.id, "analysis.deep_gap").reason == "disabled"


@pytest.mark.parametrize(
    ("name", "changes", "code", "invalid"),
    [
        ("excellence.draft", {"activation": "threshold", "threshold": RULE},
         "activation_outside_tier", True),
        ("analysis.scenarios", {"monthly_token_cap": 10**15}, "cap_above_tier", True),
        ("analysis.scenarios", {"activation": "threshold"}, "threshold_rule", True),
        ("analysis.scenarios", {"threshold": RULE}, "threshold_rule", True),
        ("analysis.scenarios", {"color": "x"}, "unknown_field", True),
        ("analysis.never_named", {"enabled": False}, "not_entitled", False),
    ],
)  # fmt: skip
def test_changes_outside_bounds_are_refused(database, service, orgs, name, changes, code, invalid):
    a, _ = orgs
    with pytest.raises(CapabilityRefused) as exc:
        _update(database, service, a, name, **changes)
    assert (exc.value.code, exc.value.invalid) == (code, invalid)


def test_capability_outside_the_tier_offers_an_upgrade(database, catalog, licensing, service, orgs):
    a, _ = orgs
    caps = [{"name": "framework.custom", "activation": "on_demand"}]
    licensing.current = licence_status(tier_entitlement(catalog, "gov", capabilities=caps), a.id)
    with pytest.raises(CapabilityRefused) as exc:
        _update(database, service, a, "framework.custom", enabled=False)
    assert (exc.value.code, exc.value.upgrade_tier) == ("outside_tier", "sovereign")


@pytest.mark.parametrize("state", [LicenseState.EXPIRED, LicenseState.CLOCK_ROLLBACK])
def test_switchboard_is_read_only_when_the_licence_is(
    database, catalog, licensing, service, orgs, state
):
    a, _ = orgs
    licensing.current = licence_status(tier_entitlement(catalog, "gov"), a.id, state)
    with pytest.raises(CapabilityRefused) as exc:
        _update(database, service, a, "analysis.scenarios", enabled=False)
    assert exc.value.code == f"license_{state.value}"
    assert not service.capability_check(a.id, "excellence.draft").allowed


def test_other_tenant_is_not_licensed_and_cannot_see_settings(database, service, orgs):
    a, b = orgs
    _update(database, service, a, "analysis.benchmarking", enabled=False)
    with pytest.raises(CapabilityRefused) as exc:
        _update(database, service, b, "analysis.benchmarking", enabled=True)
    assert exc.value.code == "tenant_not_licensed"
    with database.app_scope(b.id) as conn:
        assert conn.execute("SELECT count(*) FROM policy.capability_settings").fetchone()[0] == 0
    with database.app_conn() as conn:  # بلا مستأجر: لا صفوف
        assert conn.execute("SELECT count(*) FROM policy.capability_settings").fetchone()[0] == 0


def test_rls_rejects_writing_another_tenants_row(database, orgs):
    a, b = orgs
    with pytest.raises(psycopg.errors.InsufficientPrivilege), database.app_scope(b.id) as conn:
        conn.execute(
            "INSERT INTO policy.capability_settings (tenant_id, name, enabled, activation,"
            " updated_by, updated_at) VALUES (%s, 'excellence.draft', true, 'always', %s, now())",
            (a.id, uuid.uuid4()),
        )


def test_database_rejects_threshold_without_rule(database, orgs):
    a, _ = orgs
    with pytest.raises(psycopg.errors.CheckViolation), database.app_scope(a.id) as conn:
        conn.execute(
            "INSERT INTO policy.capability_settings (tenant_id, name, enabled, activation,"
            " updated_by, updated_at) VALUES (%s, 'analysis.x', true, 'threshold', %s, now())",
            (a.id, uuid.uuid4()),
        )


def test_quota_check_needs_no_database(catalog, licensing, orgs):
    a, _ = orgs
    service = CapabilityService(catalog, licensing, None)  # type: ignore[arg-type]
    limit = catalog.tiers["gov"].max_active_agents
    assert service.quota_check(a.id, "active_agents", 1, used=limit - 1).allowed
    denied = service.quota_check(a.id, "active_agents", 1, used=limit)
    assert (denied.reason, denied.upgrade_tier) == ("quota_exceeded", "sovereign")
