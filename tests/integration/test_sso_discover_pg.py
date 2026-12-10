"""T-026a على PostgreSQL حقيقي: ``GET /auth/sso/discover`` (Q-108؛ DS-11.R004): عامة، والمعرّف والاسم
المعروض فقط، ورد واحد لمستأجر مجهول، وحد المعدل، والدخول الموحد كاملاً بلا رابط المدير."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.identity import oidc, routes, sso_providers
from app.identity.ratelimit import RateLimiter
from app.main import create_app
from app.policy.api import Grant, Role, Subject
from tests.fake_idp import FakeIdP
from tests.integration.test_auth_pg import _member, _org
from tests.integration.test_sso_pg import _provider
from tests.licensing_helpers import StaticLicence

URL = "/auth/sso/discover"


@pytest.fixture(autouse=True)
def _fresh_cache():
    oidc.clear_cache()
    yield
    oidc.clear_cache()


@pytest.fixture(scope="module")
def orgs(database):
    return _org(database, "disc-a"), _org(database, "disc-b")


@pytest.fixture
def idp():
    return FakeIdP()


@pytest.fixture
def http(database, idp):
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = StaticLicence()
    app.state.sso_transport = idp
    return TestClient(app, base_url="https://testserver")


def test_lists_only_enabled_providers_by_id_and_display_name(database, orgs, http, idp):
    a, b = orgs
    shown = _provider(database, a, idp, name="مزود الجهة")
    hidden = _provider(database, a, idp, name="معطّل")
    _provider(database, b, idp, name="مزود جهة أخرى")
    with database.app_scope(a.id) as conn:
        sso_providers.update(conn, a.admin(), hidden, {"enabled": False}, datetime.now(UTC))
    response = http.get(URL, params={"tenant": a.slug})
    assert response.status_code == 200, response.text
    assert response.headers["cache-control"] == "no-store"
    providers = response.json()["providers"]
    assert {"id": str(shown), "name": "مزود الجهة"} in providers
    assert str(hidden) not in {p["id"] for p in providers}
    assert all(set(p) == {"id", "name"} for p in providers)  # لا أسرار ولا نطاقات ولا مُصدِر
    assert "مزود جهة أخرى" not in {p["name"] for p in providers}
    assert idp.issuer not in response.text and "client" not in response.text


def test_unknown_tenant_and_tenant_without_sso_answer_alike(database, http):
    bare = _org(database, "disc-bare")
    unknown = http.get(URL, params={"tenant": f"nope-{uuid.uuid4().hex[:8]}"})
    empty = http.get(URL, params={"tenant": bare.slug})
    assert (unknown.status_code, unknown.json()) == (empty.status_code, empty.json())
    assert unknown.json() == {"providers": []}
    assert unknown.headers["cache-control"] == empty.headers["cache-control"]
    assert (
        http.get(URL).status_code == 422 and http.get(URL, params={"tenant": ""}).status_code == 422
    )


ROLES = [None, Role.CRITERION_OWNER, Role.EVIDENCE_CONTRIBUTOR, Role.REVIEWER, Role.SYSTEM_ADMIN]


@pytest.mark.parametrize("role", ROLES)
def test_permission_matrix_public_and_identical_for_every_role(database, orgs, http, idp, role):
    """عامة: لا جلسة مطلوبة، ولا يغيّر الدور أو مستأجر الجلسة الرد."""
    a, b = orgs
    _provider(database, a, idp, name=f"matrix-{role}")
    anonymous = http.get(URL, params={"tenant": a.slug}).json()
    if role is not None:
        subject = Subject(b.admin_id, b.id, frozenset({Grant(role)}), None)
        http.app.dependency_overrides[routes.current_subject] = lambda: subject
    assert http.get(URL, params={"tenant": a.slug}).json() == anonymous


def test_rate_limited_per_client_before_any_lookup(database, orgs, http):
    a, _ = orgs
    moment = [datetime(2027, 1, 1, tzinfo=UTC)]
    http.app.state.sso_discover_limiter = RateLimiter(2, timedelta(seconds=60), lambda: moment[0])
    assert [http.get(URL, params={"tenant": a.slug}).status_code for _ in range(2)] == [200, 200]
    limited = http.get(URL, params={"tenant": f"other-{uuid.uuid4().hex[:6]}"})
    assert limited.status_code == 429 and limited.headers["retry-after"] == "60"
    moment[0] += timedelta(seconds=60)
    assert http.get(URL, params={"tenant": a.slug}).status_code == 200


def test_sso_sign_in_end_to_end_without_an_admin_link(database, orgs, http, idp):
    """الجهة وحدها تكفي: اكتشاف ← بدء ← مزود الهوية ← العودة ← جلسة نشطة."""
    a, _ = orgs
    provider_id = _provider(database, a, idp, name="الدخول المؤسسي")
    user_id, email = _member(database, a)
    found = http.get(URL, params={"tenant": a.slug}).json()["providers"]
    chosen = next(p["id"] for p in found if p["name"] == "الدخول المؤسسي")
    assert chosen == str(provider_id)
    started = http.get(f"/auth/sso/{chosen}/start", params={"tenant": a.slug})
    assert started.status_code == 200, started.text
    code, state = idp.authorize(started.json()["authorization_url"], sub="disc-1", email=email)
    session = http.post(f"/auth/sso/{chosen}/callback", json={"state": state, "code": code})
    assert session.status_code == 200 and session.json()["state"] == "active", session.text
    assert http.get("/auth/session").json()["user_id"] == str(user_id)
