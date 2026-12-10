"""T-014e على PostgreSQL حقيقي: سقوف بوابة النماذج من الاستحقاق والباقة ولوحة المفاتيح بدلالة رفض C9
(``TokenCapReached`` وسجل ``blocked_by_cap``؛ Q-85، DS-09.R011، DS-07.R001، DS-10.R027)."""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.model_gateway.api import CallContext, EntitlementCapSource, TokenCapReached
from app.model_gateway.invocations import PgInvocationLog
from app.policy.api import CapabilityService
from app.shared.tenancy import tenant_scope
from tests.capability_helpers import FakeLicensing, licence_status, signed_catalog, tier_entitlement
from tests.integration.test_auth_pg import _org
from tests.integration.test_capability_pg import _user
from tests.integration.test_model_gateway_pg import rows
from tests.unit.test_model_gateway import MSGS, Harness

WINDOW = timedelta(hours=720)


@pytest.fixture(scope="module")
def catalog(tmp_path_factory):
    return signed_catalog(tmp_path_factory.mktemp("capgw"))


def _gateway(database, catalog, org, **over):
    ent = tier_entitlement(catalog, "core", **over)
    service = CapabilityService(catalog, FakeLicensing(licence_status(ent, org.id)), database.app)
    h = Harness(caps=EntitlementCapSource(service, WINDOW))
    h.log = PgInvocationLog(database.app)
    h.gateway._log = h.log
    return h, service


def _generate(h, org, capability=None, department_id=None):
    ctx = CallContext(org.id, capability=capability, department_id=department_id)
    return h.gateway.generate("draft_subcriterion", MSGS, 100, "internal", "executive_staff",
                              ctx=ctx)  # fmt: skip


def test_tenant_cap_comes_from_the_licence(database, catalog):
    org = _org(database, "capgw-t")
    quotas = {"max_users": 10, "max_active_agents": 1, "max_monthly_tokens": 105}
    h, _ = _gateway(database, catalog, org, quotas=quotas)
    assert _generate(h, org).status == "generated"
    with pytest.raises(TokenCapReached) as exc:
        _generate(h, org)
    assert (exc.value.cap.scope, exc.value.cap.limit) == ("tenant", 105)
    assert any(r[1:3] == ("blocked_by_cap", "tenant") for r in rows(database, org.id))


def test_unentitled_capability_has_a_zero_cap(database, catalog):
    org = _org(database, "capgw-u")
    h, _ = _gateway(database, catalog, org)
    with pytest.raises(TokenCapReached) as exc:
        _generate(h, org, capability="analysis.never_named")
    assert (exc.value.cap.scope, exc.value.cap.limit) == ("capability", 0)
    assert _generate(h, org, capability="excellence.draft").status == "generated"


def test_switchboard_cap_and_tier_department_budget_apply(database, catalog):
    org = _org(database, "capgw-s")
    h, service = _gateway(database, catalog, org)
    with database.app_conn() as conn, tenant_scope(conn, org.id):
        service.update(conn, org.id, _user(org), "excellence.draft", {"monthly_token_cap": 50})
    with pytest.raises(TokenCapReached) as exc:
        _generate(h, org, capability="excellence.draft")
    assert (exc.value.cap.scope, exc.value.cap.limit) == ("capability", 50)
    limits = EntitlementCapSource(service, WINDOW).limits(org.id, "dept-7", None, h.clock())
    department = catalog.tiers["core"].token_budget.department_monthly_tokens
    assert [(c.scope, c.scope_id, c.limit) for c in limits][-1] == (
        "department",
        "dept-7",
        department,
    )
