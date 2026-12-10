# ruff: noqa: F811 - تجهيزات pytest مستوردة من test_licensing_pg
"""T-007d على PostgreSQL حقيقي: لا إقلاع بلا رخصة، والتجديد الحي من الواجهة وصلاحياتها،
وأداة التشغيل (C11، DS-12.R001، DS-12.R002)."""

from __future__ import annotations

import argparse
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.commercial.api import LicenseInvalid
from app.commercial.licensing import __main__ as cli
from app.identity import routes
from app.main import create_app
from app.policy.api import Subject
from tests.integration.test_licensing_pg import (  # noqa: F401 - تجهيزات pytest
    ADMIN_ACTOR,
    _events,
    _service,
    _token,
    clock,
    installation,
    orgs,
)

# --- الإقلاع والواجهة ---


def _app(service):
    app = create_app()
    app.state.licensing = service
    return app


def test_api_does_not_boot_without_a_valid_license(database, installation, clock):
    with pytest.raises(LicenseInvalid), TestClient(_app(_service(database, clock))):
        pass  # pragma: no cover


def test_api_boots_with_a_valid_license(database, orgs, installation, clock):
    a, _ = orgs
    service = _service(database, clock)
    service.install(_token(a, installation), ADMIN_ACTOR, a.id)
    app = _app(service)
    app.state.db_settings = database.app
    with TestClient(app, base_url="https://testserver") as http:
        http.app.dependency_overrides[routes.current_subject] = a.admin
        body = http.get("/admin/license").json()
    assert body["state"] == "active" and body["installation_id"] == str(installation)
    assert body["entitlement"]["tier"] == "pilot" and body["warning"] is False


@pytest.fixture
def http(database, clock):
    app = create_app()
    app.state.licensing = _service(database, clock)
    return TestClient(app, base_url="https://testserver")


def test_admin_renews_live_through_the_api(http, orgs, installation, database):
    a, _ = orgs
    http.app.dependency_overrides[routes.current_subject] = a.admin
    response = http.put("/admin/license", json={"token": _token(a, installation)})
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "active"
    assert _events(database, a)[-1][1] == "success"
    bad = http.put("/admin/license", json={"token": "a.b.c"})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "malformed"


@pytest.mark.parametrize("method", ["get", "put"])
def test_only_system_admin_manages_the_license(http, orgs, installation, method):
    a, _ = orgs
    member = Subject(uuid.uuid4(), a.id, frozenset())
    http.app.dependency_overrides[routes.current_subject] = lambda: member
    kwargs = {"json": {"token": _token(a, installation)}} if method == "put" else {}
    assert getattr(http, method)("/admin/license", **kwargs).status_code == 403


def test_api_without_license_service_is_unavailable(orgs):
    a, _ = orgs
    http = TestClient(create_app(), base_url="https://testserver")
    http.app.dependency_overrides[routes.current_subject] = a.admin
    assert http.get("/admin/license").status_code == 503


# --- أداة التشغيل ---


def test_cli_info_and_install(database, orgs, installation, clock, tmp_path, capsys):
    a, _ = orgs
    service = _service(database, clock)
    assert cli.run(service, argparse.Namespace(command="info")) == 0
    assert str(installation) in capsys.readouterr().out
    path = tmp_path / "license.jwt"
    path.write_text(_token(a, installation) + "\n", encoding="utf-8")
    args = argparse.Namespace(command="install", path=path, tenant_id=a.id)
    assert cli.run(service, args) == 0
    assert "active" in capsys.readouterr().out
    missing = argparse.Namespace(command="install", path=tmp_path / "none", tenant_id=a.id)
    assert cli.run(service, missing) == 1


def test_cli_main_reports_bad_configuration(monkeypatch, capsys):
    monkeypatch.setenv("MANSATI_ENVIRONMENT", "staging")
    assert cli.main(["info"]) == 1
    assert "إعداد الرخصة" in capsys.readouterr().err


def test_cli_parses_commands():
    tenant = uuid.uuid4()
    args = cli.parse_args(["install", "x.jwt", "--tenant-id", str(tenant)])
    assert args.path == Path("x.jwt") and args.tenant_id == tenant
