"""T-014d على PostgreSQL حقيقي: ``/admin/capabilities`` خلف ``authorize()``، ومصفوفة الصلاحيات،
والعبور بين المستأجرين، والتعديل ضمن حدود الباقة، والإقلاع بالكتالوج الموقع (C15، DS-12.R014)."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.commercial.api import LicenseState
from app.identity import routes
from app.main import create_app
from app.policy.api import CapabilityService, CatalogInvalid, Grant, Role, Subject
from app.policy.capability.catalog import SIGNATURE_FILE_ENV, load_catalog
from tests.capability_helpers import FakeLicensing, licence_status, tier_entitlement
from tests.integration.test_auth_pg import _org
from tests.licensing_helpers import StaticLicence

URL = "/admin/capabilities"


class BootableLicensing(FakeLicensing):
    def ensure_bootable(self):
        return self.current


@pytest.fixture(scope="module")
def orgs(database):
    return _org(database, "capi-a"), _org(database, "capi-b")


@pytest.fixture(scope="module")
def catalog():
    return load_catalog(__import__("os").environ)


@pytest.fixture
def licensing(catalog, orgs):
    return BootableLicensing(licence_status(tier_entitlement(catalog, "gov"), orgs[0].id))


@pytest.fixture
def http(database, catalog, licensing):
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = licensing
    app.state.capabilities = CapabilityService(catalog, licensing, database.app)
    return TestClient(app, base_url="https://testserver")


def _as(http, subject):
    http.app.dependency_overrides[routes.current_subject] = lambda: subject


def test_api_boots_with_the_signed_catalog_and_serves_it(database, licensing, orgs, catalog):
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = licensing
    with TestClient(app, base_url="https://testserver") as http:
        _as(http, orgs[0].admin())
        body = http.get(URL).json()
    assert isinstance(app.state.capabilities, CapabilityService)
    assert body["tier"] == "gov" and body["tier_catalog_version"] == catalog.version
    assert body["quotas"]["active_agents"] == catalog.tiers["gov"].max_active_agents
    assert "analysis.deep_gap" in {c["name"] for c in body["capabilities"]}


def test_api_does_not_boot_with_a_tampered_catalog(licensing, tmp_path, monkeypatch):
    bad = tmp_path / "bad.sig"
    bad.write_text("a.b.c", encoding="utf-8")
    monkeypatch.setenv(SIGNATURE_FILE_ENV, str(bad))
    app = create_app()
    app.state.licensing = licensing
    with pytest.raises(CatalogInvalid), TestClient(app):
        pass  # pragma: no cover


def test_admin_patches_within_bounds(http, orgs):
    a, _ = orgs
    _as(http, a.admin())
    response = http.patch(f"{URL}/analysis.deep_gap", json={
        "activation": "threshold", "monthly_token_cap": 500,
        "threshold": {"metric": "satisfaction.index", "direction": "below", "value": "70.5"},
    })  # fmt: skip
    assert response.status_code == 200, response.text
    cap = next(c for c in response.json()["capabilities"] if c["name"] == "analysis.deep_gap")
    assert cap["activation"] == "threshold" and cap["monthly_token_cap"] == 500
    assert cap["threshold"] == {"metric": "satisfaction.index", "direction": "below",
                                "value": "70.5"}  # fmt: skip
    again = http.get(URL).json()["capabilities"]
    assert next(c for c in again if c["name"] == "analysis.deep_gap")["activation"] == "threshold"
    off = http.patch(f"{URL}/analysis.deep_gap", json={"activation": "on_demand"})
    assert next(c for c in off.json()["capabilities"] if c["name"] == "analysis.deep_gap")[
        "threshold"] is None  # fmt: skip


@pytest.mark.parametrize(
    ("name", "body", "status", "code"),
    [
        ("excellence.draft", {"activation": "scheduled"}, 422, "activation_outside_tier"),
        ("analysis.scenarios", {"monthly_token_cap": 10**14}, 422, "cap_above_tier"),
        ("analysis.scenarios", {"activation": "threshold"}, 422, "threshold_rule"),
        ("analysis.never_named", {"enabled": False}, 403, "not_entitled"),
    ],
)
def test_patch_outside_bounds_is_refused(http, orgs, name, body, status, code):
    _as(http, orgs[0].admin())
    response = http.patch(f"{URL}/{name}", json=body)
    assert response.status_code == status
    assert response.json()["detail"]["code"] == code and response.json()["detail"]["message"]


def test_patch_outside_the_tier_offers_the_upgrade(http, orgs, catalog, licensing):
    caps = [{"name": "framework.custom", "activation": "on_demand"}]
    licensing.current = licence_status(tier_entitlement(catalog, "gov", capabilities=caps),
                                       orgs[0].id)  # fmt: skip
    _as(http, orgs[0].admin())
    detail = http.patch(f"{URL}/framework.custom", json={"enabled": False}).json()["detail"]
    assert detail["code"] == "outside_tier" and detail["upgrade_tier"] == "sovereign"
    assert http.get(URL).json()["outside_tier"] == ["framework.custom"]


@pytest.mark.parametrize(
    "body",
    [{"enabled": None}, {"activation": None}, {"color": 1}, {"activation": "sometimes"},
     {"monthly_token_cap": -1}],
)  # fmt: skip
def test_malformed_patch_is_unprocessable(http, orgs, body):
    _as(http, orgs[0].admin())
    assert http.patch(f"{URL}/analysis.scenarios", json=body).status_code == 422
    assert http.patch(f"{URL}/Bad Name", json={"enabled": True}).status_code == 422


@pytest.mark.parametrize("state", [LicenseState.EXPIRED, LicenseState.CLOCK_ROLLBACK])
def test_expired_licence_keeps_read_and_refuses_patch(http, orgs, catalog, licensing, state):
    licensing.current = licence_status(tier_entitlement(catalog, "gov"), orgs[0].id, state)
    _as(http, orgs[0].admin())
    assert http.get(URL).json()["license_state"] == state.value
    response = http.patch(f"{URL}/analysis.scenarios", json={"enabled": False})
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == f"license_{state.value}"


ROLES = [None, Role.CRITERION_OWNER, Role.EVIDENCE_CONTRIBUTOR, Role.REVIEWER, Role.SYSTEM_ADMIN]


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("method", ["get", "patch"])
def test_permission_matrix(http, orgs, role, method):
    a, _ = orgs
    grants = frozenset() if role is None else frozenset({Grant(role)})
    _as(http, Subject(a.admin_id if role else uuid.uuid4(), a.id, grants))
    kwargs = {"json": {"enabled": True}} if method == "patch" else {}
    path = f"{URL}/analysis.benchmarking" if method == "patch" else URL
    response = getattr(http, method)(path, **kwargs)
    assert response.status_code == (200 if role is Role.SYSTEM_ADMIN else 403), response.text


def test_other_tenant_admin_sees_nothing_and_changes_nothing(database, http, orgs):
    a, b = orgs
    _as(http, a.admin())
    assert http.patch(f"{URL}/analysis.scenarios", json={"enabled": False}).status_code == 200
    _as(http, b.admin())  # مستأجر غير مستأجر الرخصة: لا رخصة له (invalid) فلا قراءة ولا تعديل
    for response in (
        http.get(URL),
        http.patch(f"{URL}/analysis.scenarios", json={"enabled": True}),
    ):
        assert response.status_code == 403
        assert response.json()["detail"]["code"] == "license_invalid"
    with database.app_scope(b.id) as conn:  # والخدمة نفسها ترفض بلا مسار (فشل مغلق مستقل)
        ent = http.app.state.capabilities.entitlements(conn, b.id)
    assert ent.problem == "tenant_not_licensed" and ent.capabilities == {}
    _as(http, a.admin())
    caps = {c["name"]: c for c in http.get(URL).json()["capabilities"]}
    assert caps["analysis.scenarios"]["enabled"] is False


def test_capabilities_without_service_are_unavailable(database, orgs):
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = StaticLicence()
    http = TestClient(app, base_url="https://testserver")
    _as(http, orgs[0].admin())
    assert http.get(URL).status_code == 503


def test_patch_writes_capability_updated_once_and_nothing_when_unchanged(database, http, orgs):
    a, _ = orgs

    def count():
        with database.app_scope(a.id) as conn:
            return conn.execute(
                "SELECT count(*) FROM audit.events WHERE tenant_id = %s"
                " AND action = 'capability.updated' AND resource->>'id' = 'analysis.deep_gap'",
                (a.id,),
            ).fetchone()[0]

    _as(http, a.admin())
    before = count()
    for _ in range(2):
        response = http.patch(f"{URL}/analysis.deep_gap", json={"monthly_token_cap": 777})
        assert response.status_code == 200
    assert count() == before + 1
