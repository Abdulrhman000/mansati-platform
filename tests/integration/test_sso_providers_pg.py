"""T-019a1 على PostgreSQL حقيقي: إدارة مزودي OIDC لكل مستأجر، والصلاحيات، والتسرب (A6)،
والسر المشفر."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.identity import routes, sso_providers
from app.main import create_app
from app.policy.api import Grant, PermissionDenied, Role, Scope, ScopeKind, Subject
from app.shared.crypto import CryptoError
from tests.integration.test_auth_pg import _org

SECRET = "s3cret-client-value"  # noqa: S105 - سر اختبار
BODY = {
    "name": "Entra",
    "issuer": "https://idp.example.test/tenant/",
    "client_id": "mansati-app",
    "client_secret": SECRET,
    "redirect_uri": "https://mansati.example.test/sso/callback",
    "allowed_domains": ["Example.test", " @corp.test ", "example.test"],
}


@pytest.fixture(scope="module")
def orgs(database):
    return _org(database, "sso-a"), _org(database, "sso-b")


@pytest.fixture
def http(database):
    app = create_app()
    app.state.db_settings = database.app
    return TestClient(app, base_url="https://testserver")


def _as(http, subject: Subject) -> None:
    http.app.dependency_overrides[routes.current_subject] = lambda: subject


def _create(http, org, **overrides):
    _as(http, org.admin())
    response = http.post("/sso/providers", json=BODY | overrides)
    assert response.status_code == 201, response.text
    return response.json()


def test_create_normalizes_and_never_returns_the_secret(database, orgs, http):
    a, _ = orgs
    created = _create(http, a)
    assert created["issuer"] == "https://idp.example.test/tenant"
    assert created["allowed_domains"] == ["corp.test", "example.test"]
    assert created["enabled"] is True
    assert "client_secret" not in created and SECRET not in http.get("/sso/providers").text
    provider_id = uuid.UUID(created["id"])
    with database.app_scope(a.id) as conn:
        blob = conn.execute(
            "SELECT client_secret_enc FROM identity.sso_providers WHERE id = %s", (provider_id,)
        ).fetchone()[0]
        assert SECRET.encode() not in bytes(blob)
        assert sso_providers.client_secret(conn, a.id, provider_id) == SECRET
        with pytest.raises(sso_providers.ProviderNotFound):
            sso_providers.client_secret(conn, a.id, uuid.uuid4())


def test_secret_is_bound_to_its_provider_row(database, orgs, http):
    a, _ = orgs
    first, second = _create(http, a), _create(http, a, name="Okta")
    with database.owner_conn() as conn:  # نسخ النص المشفر إلى مزود آخر لا يُفك
        conn.execute(
            "UPDATE identity.sso_providers SET client_secret_enc = "
            "(SELECT client_secret_enc FROM identity.sso_providers WHERE id = %s) WHERE id = %s",
            (first["id"], second["id"]),
        )
    with database.app_scope(a.id) as conn, pytest.raises(CryptoError):
        sso_providers.client_secret(conn, a.id, uuid.UUID(second["id"]))


def test_update_rotates_the_secret_and_disables(database, orgs, http):
    a, _ = orgs
    created = _create(http, a)
    patch = {"client_secret": "rotated-secret", "enabled": False, "allowed_domains": ["new.test"]}
    updated = http.patch(f"/sso/providers/{created['id']}", json=patch)
    assert updated.status_code == 200, updated.text
    assert updated.json()["enabled"] is False
    assert updated.json()["allowed_domains"] == ["new.test"]
    assert http.patch(f"/sso/providers/{created['id']}", json={}).json() == updated.json()
    renamed = http.patch(f"/sso/providers/{created['id']}", json={"issuer": "https://other.test/"})
    assert renamed.json()["issuer"] == "https://other.test"
    with database.app_scope(a.id) as conn:
        assert sso_providers.client_secret(conn, a.id, uuid.UUID(created["id"])) == "rotated-secret"


@pytest.mark.parametrize(
    "overrides",
    [
        {"issuer": "http://idp.example.test"},
        {"redirect_uri": "http://mansati.example.test/cb"},
        {"allowed_domains": []},
        {"allowed_domains": ["  "]},
        {"client_secret": ""},
    ],
)
def test_invalid_config_is_rejected(orgs, http, overrides):
    a, _ = orgs
    _as(http, a.admin())
    assert http.post("/sso/providers", json=BODY | overrides).status_code == 422


def test_unknown_column_cannot_be_updated(database, orgs, http):
    a, _ = orgs
    created = _create(http, a)
    with database.app_scope(a.id) as conn, pytest.raises(ValueError, match="tenant_id"):
        sso_providers.update(conn, a.admin(), uuid.UUID(created["id"]), {"tenant_id": 1}, None)


@pytest.mark.parametrize(
    ("grants", "expected"),
    [
        ([Grant(Role.SYSTEM_ADMIN)], (200, 201, 200)),
        ([Grant(Role.CRITERION_OWNER)], (403, 403, 403)),
        ([Grant(Role.EVIDENCE_CONTRIBUTOR, Scope(ScopeKind.CRITERION, "1"))], (403, 403, 403)),
        ([Grant(Role.REVIEWER)], (403, 403, 403)),
        ([], (403, 403, 403)),
    ],
)
def test_permission_matrix(orgs, http, grants, expected):
    a, _ = orgs
    existing = _create(http, a)
    _as(http, Subject(a.admin_id, a.id, frozenset(grants)))
    got = (
        http.get("/sso/providers").status_code,
        http.post("/sso/providers", json=BODY).status_code,
        http.patch(f"/sso/providers/{existing['id']}", json={"enabled": False}).status_code,
    )
    assert got == expected


def test_providers_do_not_leak_across_tenants(database, orgs, http):
    a, b = orgs
    created = _create(http, a, name="tenant-a-only")
    _as(http, b.admin())
    assert all(p["id"] != created["id"] for p in http.get("/sso/providers").json())
    assert http.patch(f"/sso/providers/{created['id']}", json={"enabled": False}).status_code == 404
    with database.app_scope(b.id) as conn:
        assert sso_providers.find(conn, uuid.UUID(created["id"])) is None
    # مورد بمستأجر آخر يُرفض في authorize() قبل القاعدة
    foreign = Subject(b.admin_id, a.id, frozenset())
    with database.app_scope(b.id) as conn, pytest.raises(PermissionDenied):
        sso_providers.list_providers(conn, foreign)
