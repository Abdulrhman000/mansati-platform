"""T-101d: إعدادات الهيكل، وتدقيق الرفض خلف العقد (``audit_wired``) بكاتب بديل، وحارس السلسلة."""

from __future__ import annotations

import uuid
from contextlib import nullcontext

import pytest

from app.commercial.api import LicenseState
from app.integration.api import FileRejected, ImportLimits
from app.organization import service as svc_module
from app.organization.record import OrgNotFound, Row
from app.organization.service import (
    REJECTED_ACTION,
    OrgImportInvalid,
    OrgService,
    OrgSettings,
    _chain,
    audit_wired,
)
from app.policy.api import Grant, Role, Subject
from tests import org_samples as o

TENANT = uuid.uuid4()
ADMIN = Subject(uuid.uuid4(), TENANT, frozenset({Grant(Role.SYSTEM_ADMIN)}), LicenseState.ACTIVE)


class FakeConn:
    def transaction(self):
        return nullcontext()

    def execute(self, *args, **kwargs):
        return self

    def fetchall(self):
        return []


class FakeFiles:
    limits = ImportLimits.from_defaults()


def test_settings_from_defaults_and_validation():
    assert OrgSettings.from_defaults() == OrgSettings(10.0, 200)
    with pytest.raises(ValueError, match="organization.import"):
        OrgSettings(0, 1)
    with pytest.raises(ValueError, match="organization.import"):
        OrgSettings(1, 0)


def test_rejected_action_is_wired_by_audit_event_1_16():
    assert audit_wired("org.imported") and audit_wired(REJECTED_ACTION)


@pytest.fixture
def written(monkeypatch):
    events = []
    monkeypatch.setattr(svc_module, "audit_wired", lambda action: True)
    monkeypatch.setattr(svc_module, "append", lambda conn, **kw: events.append(kw))
    return events


def test_unsafe_file_rejection_is_audited_once_wired(written):
    service = OrgService(FakeFiles(), OrgSettings.from_defaults())  # type: ignore[arg-type]
    with pytest.raises(FileRejected):
        service.import_file(FakeConn(), ADMIN, b"\x00\x01", "x.xlsx", ip="10.0.0.2")  # type: ignore[arg-type]
    [event] = written
    assert (event["action"], event["outcome"], event["resource_id"]) == (
        REJECTED_ACTION, "failure", None)  # fmt: skip
    assert event["details"]["code"] == "unsupported_type" and event["details"]["errors"] == 0
    assert event["actor"].ip == "10.0.0.2"


def test_invalid_rows_rejection_is_audited_once_wired(written, monkeypatch):
    service = OrgService(FakeFiles(), OrgSettings.from_defaults())  # type: ignore[arg-type]
    bad = o.units_csv([["A", "أ", "", "مديرية", ""]])
    with pytest.raises(OrgImportInvalid):
        service.import_file(FakeConn(), ADMIN, bad, "u.csv")  # type: ignore[arg-type]
    [event] = written
    assert event["details"]["code"] == "invalid_rows" and event["details"]["errors"] == 1


def test_imported_event_skipped_when_not_wired(monkeypatch):
    calls = []
    monkeypatch.setattr(svc_module, "audit_wired", lambda action: False)
    monkeypatch.setattr(svc_module, "append", lambda conn, **kw: calls.append(kw))
    service = OrgService(FakeFiles(), OrgSettings.from_defaults())  # type: ignore[arg-type]
    service._audit(FakeConn(), ADMIN, None, "org.imported", None, {}, None)  # type: ignore[arg-type]
    assert calls == []


def test_chain_guard_stops_on_an_unexpected_cycle():
    a, b = uuid.uuid4(), uuid.uuid4()
    rows = {a: Row(a, "A", {"parent_id": b}, None), b: Row(b, "B", {"parent_id": a}, None)}  # type: ignore[arg-type]
    assert len(_chain(rows, a, "parent_id")) == 3
    with pytest.raises(OrgNotFound):
        _chain(rows, uuid.uuid4(), "parent_id")


def test_graph_changed_payload_is_ids_and_counts_only():
    from pydantic import ValidationError

    from app.audit.events import EVENTS
    from app.organization.events import GRAPH_CHANGED, GraphChanged

    assert EVENTS.get(GRAPH_CHANGED).payload_model is GraphChanged
    body = {"file_id": str(uuid.uuid4()), "counts": {"units": {"created": 1, "updated": 0}},
            "units": [str(uuid.uuid4())], "positions": [], "raci_marked": 0}  # fmt: skip
    assert GraphChanged.model_validate(body).raci_marked == 0
    for bad in ({"name_ar": "س"}, {"raci_marked": -1}, {"file_id": "x"}):
        with pytest.raises(ValidationError):
            GraphChanged.model_validate({**body, **bad})
