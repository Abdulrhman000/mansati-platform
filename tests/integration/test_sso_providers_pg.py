"""T-019a1 على PostgreSQL حقيقي: إدارة مزودي OIDC لكل مستأجر، والصلاحيات، والتسرب (A6)،
والسر المشفر."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.commercial.api import LicenseState
from app.identity import routes, sso_providers
from app.main import create_app
from app.policy.api import (
    Grant,
    PermissionDenied,
    Resource,
    Role,
    Scope,
    ScopeKind,
    Subject,
    authorize,
)
from app.shared.crypto import CryptoError
from tests.fake_saml_idp import key_and_cert
from tests.integration.test_auth_pg import _org
from tests.licensing_helpers import StaticLicence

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
    app.state.licensing = StaticLicence()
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


# --- T-019b1: مزود SAML، وأحداث الإعداد (Q-49)، والإجراء المستقل (Q-42) ---

_KEY, CERT = key_and_cert()
_, CERT2 = key_and_cert("rotated")
SAML_BODY = {
    "protocol": "saml",
    "name": "ADFS",
    "idp_entity_id": "urn:example:idp",
    "sso_url": "https://adfs.example.test/adfs/ls/",
    "idp_certificates": [CERT],
    "sp_entity_id": "https://mansati.example.test/saml",
    "acs_url": "https://mansati.example.test/api/auth/saml/acs",
    "allowed_domains": ["example.test"],
}


def _create_saml(http, org, **overrides):
    _as(http, org.admin())
    response = http.post("/sso/providers", json=SAML_BODY | overrides)
    assert response.status_code == 201, response.text
    return response.json()


def _config_events(database, org, provider_id):
    with database.app_scope(org.id) as conn:
        return [
            (row[0], row[1])
            for row in conn.execute(
                "SELECT action, details FROM audit.events WHERE resource->>'id' = %s "
                "AND action LIKE 'sso.provider_%%' ORDER BY seq",
                (str(provider_id),),
            )
        ]


def test_saml_provider_stores_certificates_and_returns_fingerprints(database, orgs, http):
    a, _ = orgs
    created = _create_saml(http, a, idp_certificates=[CERT, CERT2, CERT])
    assert created["protocol"] == "saml"
    assert created["idp_entity_id"] == "urn:example:idp"
    assert len(created["idp_certificate_fingerprints"]) == 2  # التكرار يُحذف
    assert created["idp_certificate_fingerprints"][0] == sso_providers.fingerprint(CERT)
    assert "issuer" not in created and "BEGIN CERTIFICATE" not in http.get("/sso/providers").text
    with database.app_scope(a.id) as conn:
        found = sso_providers.find(conn, uuid.UUID(created["id"]))
    assert found.saml.idp_certificates == (CERT, CERT2) and found.oidc is None


@pytest.mark.parametrize(
    "overrides",
    [
        {"idp_certificates": ["not a certificate"]},
        {"idp_certificates": [CERT + CERT2]},
        {"idp_certificates": []},
        {"idp_certificates": [" "]},
        {"sso_url": "http://adfs.example.test/"},
        {"acs_url": None},
        {"client_secret": "oidc-only"},
        {"protocol": "ldap"},
    ],
)
def test_invalid_saml_config_is_rejected(orgs, http, overrides):
    a, _ = orgs
    _as(http, a.admin())
    body = {k: v for k, v in (SAML_BODY | overrides).items() if v is not None}
    assert http.post("/sso/providers", json=body).status_code == 422


def test_unknown_protocol_is_rejected_by_the_service(database, orgs):
    a, _ = orgs
    with database.app_scope(a.id) as conn, pytest.raises(ValueError, match="ldap"):
        sso_providers.create(conn, a.admin(), name="x", allowed_domains=["a.test"], protocol="ldap")


def test_protocol_fields_do_not_cross(database, orgs, http):
    a, _ = orgs
    saml, oidc_provider = _create_saml(http, a), _create(http, a)
    to_oidc = {"issuer": "https://x.test"}
    assert http.patch(f"/sso/providers/{saml['id']}", json=to_oidc).status_code == 422
    to_saml = {"sso_url": "https://x.test"}
    assert http.patch(f"/sso/providers/{oidc_provider['id']}", json=to_saml).status_code == 422
    rotated = http.patch(f"/sso/providers/{saml['id']}", json={"idp_certificates": [CERT2]})
    assert rotated.json()["idp_certificate_fingerprints"] == [sso_providers.fingerprint(CERT2)]
    with database.app_scope(a.id) as conn, pytest.raises(sso_providers.ProviderNotFound):
        sso_providers.client_secret(conn, a.id, uuid.UUID(saml["id"]))  # لا سر لمزود SAML


def test_config_events_are_written_once_with_field_names_only(database, orgs, http):
    a, _ = orgs
    provider_id = _create_saml(http, a)["id"]
    url = f"/sso/providers/{provider_id}"
    http.patch(url, json={"name": "ADFS 2", "idp_certificates": [CERT, CERT2]})
    http.patch(url, json={"name": "ADFS 2"})  # بلا تغيير فعلي ← لا حدث
    http.patch(url, json={"enabled": False, "email_attribute": "mail"})
    http.patch(url, json={"enabled": False})  # معطل أصلاً ← لا حدث
    http.patch(url, json={"enabled": True})
    events = _config_events(database, a, provider_id)
    created_fields = sorted(
        ["name", "allowed_domains", "enabled", "idp_entity_id", "sso_url", "idp_certificates",
         "sp_entity_id", "acs_url"]
    )  # fmt: skip
    assert events == [
        ("sso.provider_created", {"fields": created_fields}),
        ("sso.provider_updated", {"fields": ["idp_certificates", "name"]}),
        ("sso.provider_disabled", {"fields": ["email_attribute", "enabled"]}),
        ("sso.provider_updated", {"fields": ["enabled"]}),
    ]
    assert "BEGIN CERTIFICATE" not in str(events)
    oidc_id = _create(http, a)["id"]
    http.patch(f"/sso/providers/{oidc_id}", json={"client_secret": "rotated-secret"})
    oidc_events = _config_events(database, a, oidc_id)
    assert [e[0] for e in oidc_events] == ["sso.provider_created", "sso.provider_updated"]
    assert "client_secret" in oidc_events[0][1]["fields"]
    assert oidc_events[1][1] == {"fields": ["client_secret"]}
    assert SECRET not in str(oidc_events) and "rotated-secret" not in str(oidc_events)


def test_denied_and_invalid_changes_write_no_event(database, orgs, http):
    a, _ = orgs
    created = _create_saml(http, a)
    _as(http, Subject(a.admin_id, a.id, frozenset({Grant(Role.REVIEWER)})))
    assert http.patch(f"/sso/providers/{created['id']}", json={"name": "x"}).status_code == 403
    _as(http, a.admin())
    bad = {"idp_certificates": ["bad"]}
    assert http.patch(f"/sso/providers/{created['id']}", json=bad).status_code == 422
    assert [e[0] for e in _config_events(database, a, created["id"])] == ["sso.provider_created"]


@pytest.mark.parametrize("role", list(Role))
def test_provider_admin_uses_its_own_action(role):
    """Q-42: إجراء مستقل لـ system_admin وحده، لا settings.manage."""
    assert sso_providers.ACTION == "sso.provider.manage"
    tenant = uuid.uuid4()
    subject = Subject(uuid.uuid4(), tenant, frozenset({Grant(role)}), LicenseState.ACTIVE)
    for action in (sso_providers.ACTION, sso_providers.READ_ACTION):
        decision = authorize(subject, action, Resource("sso_provider", tenant))
        assert decision.allowed is (role is Role.SYSTEM_ADMIN)


def test_certificate_list_cannot_be_empty():
    with pytest.raises(ValueError, match="شهادة"):
        sso_providers.normalize_certificates([])
