"""T-018a على PostgreSQL: المسارات خلف ``authorize()`` ترفض بـ 403 "غير مصرح" حين يتعذر OPA
(فشل مغلق)، وتقبل عبر OPA حقيقي إن ضُبط ``MANSATI_TEST_OPA_URL``."""

from __future__ import annotations

import os

import pytest
from fastapi.testclient import TestClient

from app.identity import routes
from app.main import create_app
from app.policy import authorize as az
from app.policy.opa import OpaEngine, OpaSettings
from tests.conftest import opa_test_settings
from tests.integration.test_auth_pg import _org
from tests.licensing_helpers import StaticLicence


@pytest.fixture(scope="module")
def org(database):
    return _org(database, "pol-a")


@pytest.fixture
def http(database, org):
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = StaticLicence()
    app.dependency_overrides[routes.current_subject] = org.admin
    saved = az._engine
    yield TestClient(app, base_url="https://testserver")
    az.configure_engine(saved)


@pytest.mark.parametrize(
    ("failure", "code"), [("down", "policy_unavailable"), ("silent", "policy_timeout")]
)
def test_routes_fail_closed_when_opa_cannot_decide(http, silent_opa_url, caplog, failure, code):
    url = "http://127.0.0.1:1" if failure == "down" else silent_opa_url
    az.configure_engine(OpaEngine(OpaSettings(url, 0.2, 10.0 if failure == "down" else 0.2, 65536)))
    for path in ("/users", "/admin/capabilities"):
        response = http.get(path)
        assert response.status_code == 403, (path, response.text)
        assert response.json()["detail"] == "غير مصرح"
    assert f"failed closed: {code}" in caplog.text


@pytest.mark.skipif(not os.environ.get("MANSATI_TEST_OPA_URL"), reason="بلا OPA للاختبار")
def test_routes_decide_through_real_opa(http, org):
    url = os.environ["MANSATI_TEST_OPA_URL"]
    az.configure_engine(OpaEngine(opa_test_settings(url)))  # مهلة الاختبار في وضع opa (Q-193)
    listed = http.get("/users")
    assert listed.status_code == 200, listed.text
    assert org.admin_email in {u["email"] for u in listed.json()}
