"""T-101e: خدمة الهيكل تُنشأ عند الإقلاع حين يُضبط مخزن الملفات، وإلا 503 دون منع الإقلاع."""

from __future__ import annotations

from app.main import _org_service, create_app
from app.organization.api import OrgService


def test_org_service_needs_the_files_dir(monkeypatch, tmp_path):
    app = create_app()
    app.state.capabilities = object()
    monkeypatch.delenv("MANSATI_FILES_DIR", raising=False)
    assert _org_service(app) is None
    monkeypatch.setenv("MANSATI_FILES_DIR", str(tmp_path))
    service = _org_service(app)
    assert isinstance(service, OrgService) and service.files.store.root == tmp_path


def test_org_routes_are_mounted():
    paths = set(create_app().openapi()["paths"])
    assert {"/org/import", "/org/graph", "/org/units/{unit_id}/chain",
            "/org/positions/{position_id}/chain", "/org/units/{unit_id}", "/org/sops",
            "/org/sops/{sop_id}"} <= paths  # fmt: skip
