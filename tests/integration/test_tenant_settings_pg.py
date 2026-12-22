"""T-014-cont على PostgreSQL حقيقي: ``/admin/tenant/settings`` (Q-75، Q-83): التحقق، والتدقيق،
ومصفوفة الصلاحيات، والعزل بين المستأجرين، والمنطقة الزمنية للجداول، واعتماد المحولات السيادية؛ وسوق
المستأجر لبوابة النص (Q-242، T-109-cont2)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.audit.api import Actor
from app.audit.jobs import create_schedule
from app.commercial.api import LicenseState
from app.identity import routes, tenant_settings
from app.identity.api import SovereignApprovals, TenantMarkets, profile
from app.main import create_app
from app.policy.api import Grant, PermissionDenied, Role, Subject
from tests.integration.test_auth_pg import _org
from tests.integration.test_jobs_pg import registry_with
from tests.licensing_helpers import StaticLicence
from tests.unit.test_model_gateway import Harness, routing

URL = "/admin/tenant/settings"
DEFAULTS = {"timezone": None, "sovereign_adapters": [], "market": "ae",
            "entity_jurisdiction": None, "digits": "western"}  # fmt: skip


@pytest.fixture(scope="module")
def orgs(database):
    return _org(database, "ts-a"), _org(database, "ts-b")


@pytest.fixture
def http(database):
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = StaticLicence()
    return TestClient(app, base_url="https://testserver")


def _as(http, subject):
    http.app.dependency_overrides[routes.current_subject] = lambda: subject


def _events(database, org):
    with database.app_scope(org.id) as conn:
        return conn.execute(
            "SELECT actor, resource, details FROM audit.events"
            " WHERE action = 'tenant.settings_updated' ORDER BY seq"
        ).fetchall()


def test_defaults_then_patch_writes_one_event_per_actual_change(database, http):
    org = _org(database, "ts-audit")
    _as(http, org.admin())
    assert http.get(URL).json() == DEFAULTS
    body = {"timezone": "Asia/Riyadh", "sovereign_adapters": ["sov-ksa", "sov-ksa", "a_local"]}
    response = http.patch(URL, json=body)
    assert response.status_code == 200, response.text
    assert response.json() == {
        "timezone": "Asia/Riyadh",
        "sovereign_adapters": ["a_local", "sov-ksa"],
        "market": "ae",
        "entity_jurisdiction": None,
        "digits": "western",
    }
    assert http.patch(URL, json={"timezone": "Asia/Riyadh"}).status_code == 200  # لا تغيير
    assert http.patch(URL, json={"sovereign_adapters": ["sov-ksa", "a_local"]}).status_code == 200
    assert http.patch(URL, json={"timezone": None}).json()["timezone"] is None
    events = _events(database, org)
    assert [e[2] for e in events] == [{"fields": ["timezone", "sovereign_adapters"]},
                                      {"fields": ["timezone"]}]  # fmt: skip
    assert events[0][0]["type"] == "user" and events[0][0]["id"] == str(org.admin_id)
    assert events[0][1] == {"type": "tenant_settings", "id": str(org.id)}


@pytest.mark.parametrize(
    "body",
    [
        {"timezone": "Mars/Olympus"},
        {"timezone": ""},
        {"sovereign_adapters": ["Bad Name"]},
        {"sovereign_adapters": [f"s{i}" for i in range(21)]},
        {"sovereign_adapters": None},
        {"region": "x"},
        {"market": None},  # السوق لا يُمحى (Q-242)
        {"market": "eg"},
        {"market": "AE"},
        {"market": ""},
        {"digits": None},
        {"digits": "roman"},
    ],
)
def test_invalid_values_are_unprocessable_and_write_nothing(database, http, body):
    org = _org(database, "ts-bad")
    _as(http, org.admin())
    assert http.patch(URL, json=body).status_code == 422
    assert _events(database, org) == []
    assert http.get(URL).json() == DEFAULTS


def test_a_zone_the_database_does_not_know_is_refused_when_saved(database, http, monkeypatch):
    """Q-293 البند 1: tzdata التطبيق قد يسبق نسخة PostgreSQL؛ الرفض عند الحفظ برسالة واضحة."""
    known = tenant_settings._zones()
    monkeypatch.setattr(tenant_settings, "_zones", lambda: known | {"Mars/Olympus"})
    org = _org(database, "ts-pgzone")
    _as(http, org.admin())
    response = http.patch(URL, json={"timezone": "Mars/Olympus", "market": "sa"})
    assert response.status_code == 422 and "لا تعرفها قاعدة البيانات" in response.text
    assert _events(database, org) == [] and http.get(URL).json()["market"] == "ae"
    with database.app_scope(org.id) as conn:  # الرفض لا يُفسد معاملة المستدعي
        actor = Actor(type="user", id=str(org.admin_id))
        with pytest.raises(tenant_settings.SettingsInvalid):
            tenant_settings.update_settings(conn, org.admin(), {"timezone": "Mars/Olympus"}, actor)
        assert tenant_settings.read(conn, org.id).timezone is None
    assert http.patch(URL, json={"timezone": "Asia/Dubai"}).status_code == 200


def test_tenant_timezone_feeds_new_schedules(database, http):
    org = _org(database, "ts-zone")
    _as(http, org.admin())
    http.patch(URL, json={"timezone": "Africa/Cairo"})
    with database.app_conn() as conn:
        sid = create_schedule(conn, registry_with(), org.id, name="daily", job_type="test.echo",
                              payload={"value": 1}, now=datetime(2027, 1, 1, tzinfo=UTC),
                              cron="0 6 * * *")  # fmt: skip
    with database.app_scope(org.id) as conn:
        zone = conn.execute("SELECT timezone FROM audit.job_schedules WHERE id = %s", (sid,))
        assert zone.fetchone()[0] == "Africa/Cairo"


ROLES = [None, Role.CRITERION_OWNER, Role.EVIDENCE_CONTRIBUTOR, Role.REVIEWER, Role.SYSTEM_ADMIN]


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("method", ["get", "patch"])
def test_permission_matrix(http, orgs, role, method):
    a, _ = orgs
    grants = frozenset() if role is None else frozenset({Grant(role)})
    _as(http, Subject(a.admin_id if role else uuid.uuid4(), a.id, grants))
    kwargs = {"json": {"timezone": "UTC"}} if method == "patch" else {}
    response = getattr(http, method)(URL, **kwargs)
    assert response.status_code == (200 if role is Role.SYSTEM_ADMIN else 403), response.text


@pytest.mark.parametrize("state", [LicenseState.EXPIRED, LicenseState.CLOCK_ROLLBACK])
def test_expired_licence_reads_but_does_not_change_settings(http, orgs, state):
    a, _ = orgs
    http.app.state.licensing.state = state
    _as(http, a.admin())
    assert http.get(URL).status_code == 200
    response = http.patch(URL, json={"timezone": "Asia/Dubai"})
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == f"license_{state.value}"


def test_each_tenant_sees_and_changes_only_its_own_settings(database, http, orgs):
    a, b = orgs
    _as(http, a.admin())
    http.patch(URL, json={"timezone": "Asia/Riyadh", "sovereign_adapters": ["sov-a"]})
    _as(http, b.admin())
    assert http.get(URL).json()["sovereign_adapters"] == []
    http.patch(URL, json={"sovereign_adapters": ["sov-b"]})
    _as(http, a.admin())
    assert http.get(URL).json() == {"timezone": "Asia/Riyadh", "sovereign_adapters": ["sov-a"],
                                    "market": "ae", "entity_jurisdiction": None,
                                    "digits": "western"}  # fmt: skip
    with database.app_scope(b.id) as conn:  # RLS: صف مستأجر آخر غير مرئي ولا يُعدَّل
        assert tenant_settings.read(conn, a.id) == tenant_settings.TenantSettings(None, ())
        assert TenantMarkets(database.app).market(a.id) == "ae"
        updated = conn.execute("UPDATE identity.tenants SET timezone = 'UTC' WHERE id = %s",
                               (a.id,)).rowcount  # fmt: skip
    assert updated == 0
    approvals = SovereignApprovals(database.app)
    assert approvals.approved(a.id) == {"sov-a"} and approvals.approved(b.id) == {"sov-b"}


def test_the_digits_of_exported_files_are_a_tenant_setting(database, http):
    org = _org(database, "ts-digits")
    _as(http, org.admin())
    response = http.patch(URL, json={"digits": "arabic_indic"})
    assert response.status_code == 200 and response.json()["digits"] == "arabic_indic"
    assert [e[2] for e in _events(database, org)] == [{"fields": ["digits"]}]
    with database.app_scope(org.id) as conn:
        assert profile(conn, org.id).digits == "arabic_indic"
        with pytest.raises(LookupError):
            profile(conn, uuid.uuid4())


def test_service_refuses_without_permission(database, orgs):
    a, _ = orgs
    reviewer = Subject(a.admin_id, a.id, frozenset({Grant(Role.REVIEWER)}), LicenseState.ACTIVE)
    with database.app_scope(a.id) as conn, pytest.raises(PermissionDenied):
        tenant_settings.update_settings(conn, reviewer, {"timezone": "UTC"},
                                        Actor(type="user", id=str(a.admin_id)))  # fmt: skip


def test_gateway_reads_sovereign_approval_from_the_tenant_setting(database, http):
    """Q-83: الاعتماد من إعدادات المستأجر لا من ملف التوجيه، ويسري فوراً ويُسحب فوراً."""
    org = _org(database, "ts-gw")
    chain = [{"adapter": "sov", "model": "s1"}, {"adapter": "local", "model": "m1"}]
    h = Harness(routing(fallback_chain=chain), approvals=SovereignApprovals(database.app))
    assert h.generate("confidential", tenant_id=org.id).adapter == "local"
    _as(http, org.admin())
    http.patch(URL, json={"sovereign_adapters": ["sov"]})
    assert h.generate("confidential", tenant_id=org.id).adapter == "sov"
    http.patch(URL, json={"sovereign_adapters": []})
    result = h.generate("confidential", tenant_id=org.id)
    assert result.attempts[0].outcome == "sovereign_not_approved" and result.adapter == "local"


def test_market_change_is_audited_with_both_values_and_read_by_the_gate(database, http):
    """Q-242: السوق من إعداد المستأجر؛ تغييره بـ settings.manage وحده، ويُدقَّق بقيمتيه."""
    org = _org(database, "ts-market")
    markets = TenantMarkets(database.app)
    assert markets.market(org.id) == "ae"
    _as(http, org.admin())
    assert http.patch(URL, json={"market": "ae"}).status_code == 200  # لا تغيير ولا حدث
    response = http.patch(URL, json={"market": "sa"})
    assert response.status_code == 200 and response.json()["market"] == "sa"
    assert markets.market(org.id) == "sa"
    assert [e[2] for e in _events(database, org)] == [
        {"fields": ["market"], "market": {"from": "ae", "to": "sa"}}
    ]


@pytest.mark.parametrize("role", ROLES)
def test_only_settings_manage_changes_the_market(database, http, orgs, role):
    a, _ = orgs
    grants = frozenset() if role is None else frozenset({Grant(role)})
    _as(http, Subject(a.admin_id if role else uuid.uuid4(), a.id, grants))
    before = TenantMarkets(database.app).market(a.id)
    target = "sa" if before == "ae" else "ae"
    response = http.patch(URL, json={"market": target})
    assert response.status_code == (200 if role is Role.SYSTEM_ADMIN else 403), response.text
    after = TenantMarkets(database.app).market(a.id)
    assert after == (target if role is Role.SYSTEM_ADMIN else before)


def test_tenant_from_before_0035_has_no_market_until_its_admin_sets_one(database, http):
    """مستأجر قائم قبل الهجرة 0035: لا سوق مفترض (Q-242)."""
    org = _org(database, "ts-legacy")
    with database.app_scope(org.id) as conn:
        conn.execute("UPDATE identity.tenants SET market = NULL WHERE id = %s", (org.id,))
    markets = TenantMarkets(database.app)
    assert markets.market(org.id) is None
    _as(http, org.admin())
    assert http.get(URL).json()["market"] is None
    assert http.patch(URL, json={"market": "ae"}).status_code == 200
    assert markets.market(org.id) == "ae"
    assert [e[2] for e in _events(database, org)] == [
        {"fields": ["market"], "market": {"from": None, "to": "ae"}}
    ]
