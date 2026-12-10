"""T-014-cont على PostgreSQL حقيقي: المصفوفة السلبية لحالة الرخصة عبر ``authorize()`` (C11، Q-57،
Q-59): كل مسار يغيّر حالة × كل حالة رخصة، ومعها القراءة والتجديد.

في ``expired`` و ``clock_rollback`` لا يمر إلا القراءة والتدقيق والتصدير وتجديد الرخصة، وفي
``invalid`` التجديد وحده. الرفض 403 برمز ``license_<الحالة>`` ولا يكتب شيئاً (لا حدث تدقيق).
"""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from app.commercial.api import LicenseState
from app.identity import routes, sso_providers, users
from app.main import create_app
from app.policy.api import CapabilityService
from app.policy.capability.catalog import load_catalog
from tests.capability_helpers import FakeLicensing, licence_status, tier_entitlement
from tests.integration.test_auth_pg import _org
from tests.integration.test_sso_providers_pg import BODY
from tests.licensing_helpers import StaticLicence

OPEN = (LicenseState.ACTIVE, LicenseState.GRACE)
RESTRICTED = (LicenseState.EXPIRED, LicenseState.CLOCK_ROLLBACK, LicenseState.INVALID)

# كل مسار يغيّر حالة خلف authorize(): (الطريقة، المسار، الجسم). {user} و {provider} تُملآن.
WRITES = [
    ("post", "/users", {"email": "gate@example.test", "display_name": "بوابة"}),
    ("patch", "/users/{user}", {"display_name": "اسم جديد"}),
    ("post", "/users/{user}/roles", {"role": "reviewer"}),
    ("post", "/users/{user}/roles/revoke", {"role": "reviewer"}),
    ("post", "/users/{user}/mfa/reset", None),
    ("post", "/users/{user}/invitation", None),
    ("post", "/sso/providers", BODY | {"name": "بوابة"}),
    ("patch", "/sso/providers/{provider}", {"enabled": False}),
    ("patch", "/admin/capabilities/analysis.scenarios", {"enabled": False}),
    ("patch", "/admin/tenant/settings", {"timezone": "Asia/Riyadh"}),
]
READS = [
    "/users",
    "/users/{user}",
    "/sso/providers",
    "/admin/capabilities",
    "/admin/tenant/settings",
]


@pytest.fixture(scope="module")
def org(database):
    org = _org(database, "gate")
    with database.app_scope(org.id) as conn:
        member, _ = users.create_user(conn, org.admin(), email=f"m@{org.slug}.test",
                                      display_name="عضو")  # fmt: skip
        provider = sso_providers.create(conn, org.admin(), **(BODY | {"enabled": True}))
    return org, member.id, provider.id


@pytest.fixture
def http(database, org):
    tenant = org[0]
    catalog = load_catalog(os.environ)
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = StaticLicence()
    capability_licence = FakeLicensing(licence_status(tier_entitlement(catalog, "gov"), tenant.id))
    app.state.capabilities = CapabilityService(catalog, capability_licence, database.app)
    app.dependency_overrides[routes.current_subject] = tenant.admin
    return TestClient(app, base_url="https://testserver")


def _path(template, org):
    return template.format(user=org[1], provider=org[2])


def _events(database, tenant):
    with database.app_scope(tenant.id) as conn:
        return conn.execute("SELECT count(*) FROM audit.events").fetchone()[0]


def _send(http, method, path, body):
    kwargs = {} if body is None else {"json": body}
    return getattr(http, method)(path, **kwargs)


@pytest.mark.parametrize("state", RESTRICTED)
@pytest.mark.parametrize(("method", "template", "body"), WRITES)
def test_every_write_is_refused_and_writes_nothing_in_restricted_states(
    database, http, org, state, method, template, body
):
    http.app.state.licensing.state = state
    before = _events(database, org[0])
    response = _send(http, method, _path(template, org), body)
    assert response.status_code == 403, response.text
    assert response.json()["detail"]["code"] == f"license_{state.value}"
    assert response.json()["detail"]["message"]
    assert _events(database, org[0]) == before


@pytest.mark.parametrize("state", OPEN)
@pytest.mark.parametrize(("method", "template", "body"), WRITES)
def test_every_write_passes_the_licence_gate_in_open_states(
    http, org, state, method, template, body
):
    http.app.state.licensing.state = state
    response = _send(http, method, _path(template, org), body)
    detail = response.json().get("detail") if response.status_code == 403 else None
    assert not (isinstance(detail, dict) and detail["code"].startswith("license_")), detail


@pytest.mark.parametrize("state", [*OPEN, LicenseState.EXPIRED, LicenseState.CLOCK_ROLLBACK])
@pytest.mark.parametrize("template", READS)
def test_reads_continue_while_expired(http, org, state, template):
    http.app.state.licensing.state = state
    assert http.get(_path(template, org)).status_code == 200


@pytest.mark.parametrize("template", READS)
def test_invalid_licence_refuses_reads_too(http, org, template):
    http.app.state.licensing.state = LicenseState.INVALID
    response = http.get(_path(template, org))
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "license_invalid"


def test_no_licence_service_means_unknown_state_and_refusal(http, org):
    http.app.state.licensing = None
    for method, template, body in WRITES[:2]:
        response = _send(http, method, _path(template, org), body)
        assert response.json()["detail"]["code"] == "license_unknown"
    assert http.get("/users").json()["detail"]["code"] == "license_unknown"


def test_password_change_stays_outside_the_licence_like_login(http, org):
    """تغيير المستخدم كلمة مروره لنفسه لا يمر بـ authorize (أمن الحساب، كالدخول والجلسات)."""
    http.app.state.licensing.state = LicenseState.EXPIRED
    response = http.post(f"/users/{org[0].admin_id}/password",
                         json={"current_password": "x", "new_password": "y" * 12})  # fmt: skip
    assert response.status_code != 403


def test_other_tenant_cannot_act_on_this_tenant_in_any_state(http, org, database):
    stranger = _org(database, "gate-x")
    http.app.dependency_overrides[routes.current_subject] = stranger.admin
    for state in LicenseState:
        http.app.state.licensing.state = state
        response = http.patch(f"/users/{org[1]}", json={"display_name": "x"})
        assert response.status_code in (403, 404)
        assert http.get(f"/users/{org[1]}").status_code in (403, 404)
