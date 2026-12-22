# ruff: noqa: F811 - تجهيزات pytest مستوردة من tests.evidence_helpers و test_evidence_pg
"""T-106 على PostgreSQL حقيقي: واجهة ``/evidence`` و ``/kpi-series`` بمصفوفة A6 كاملة (دور × عملية ×
نطاق: المستأجر، والمعيار نفسه، ومعيار آخر، والإدارة، ومستأجر آخر)، وصفر تسرب في القوائم، وترجمة
الأخطاء العربية، وغياب الخدمة (C4؛ ADR-003؛ DS-07.R011، DS-06.R007)."""

from __future__ import annotations

import itertools
import json
import uuid
from base64 import b64encode
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app.identity import routes
from app.main import create_app
from app.policy.api import Role
from tests import file_samples as s
from tests.evidence_helpers import (
    KEY,
    OTHER_KEY,
    ledger,
    person,
    proposed_evidence_audit,  # noqa: F401 - مثبّت
    publish_framework,
)
from tests.integration.test_auth_pg import _org
from tests.integration.test_organization_api_pg import Licensing
from tests.proposed_contracts import evidence_cont  # noqa: F401 - مثبّت

DEPT = "11111111-1111-1111-1111-111111111111"
SCOPES = {
    "tenant": "tenant",
    "criterion": KEY,
    "other_criterion": OTHER_KEY,
    "department": f"unit:{DEPT}",
}
ROLES = [None, *Role]
READS = ["get", "summary", "readiness", "series"]
SUBMITS = ["create", "submit", "kpi_create", "kpi_values", "kpi_import", "kpi_methodology"]
DECIDES = ["approve", "reject", "review"]
OWNS = ["replace", "link", "lock", "unlock"]
HOLDS = {
    Role.EVIDENCE_CONTRIBUTOR: set(READS) | set(SUBMITS),
    Role.REVIEWER: set(READS) | set(DECIDES),
    Role.CRITERION_OWNER: set(READS) | set(OWNS),
    Role.SYSTEM_ADMIN: set(),
}


@pytest.fixture
def setup(database, tmp_path, proposed_evidence_audit, evidence_cont):
    org, other = _org(database, "evapi-a"), _org(database, "evapi-b")
    fw = publish_framework(database, org, tmp_path)
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = Licensing()
    app.state.evidence = ledger(tmp_path)
    http = TestClient(app, base_url="https://testserver")
    return {"http": http, "org": org, "other": other, "database": database, **fw}


def _as(http, subject):
    http.app.dependency_overrides[routes.current_subject] = lambda: subject


def send(http, path, data, name, **fields):
    encoded = b64encode(json.dumps(fields, ensure_ascii=False).encode()).decode()
    return post_raw(http, path, data, name, encoded)


def post_raw(http, path, data, name, encoded, **params):
    headers = {
        "X-File-Name": quote(name),
        "X-Evidence-Fields": encoded,
        "Content-Type": "application/octet-stream",
    }
    return http.post(path, content=data, headers=headers, params=params)


def seed(setup):
    """دليل لكل حالة على المعيار ``KEY``، وسلسلة مؤشر مسودة، بفاعلين بنطاق المستأجر."""
    http, org = setup["http"], setup["org"]
    node = str(setup["nodes"]["1.1.1"].id)
    contributor = person(org, Role.EVIDENCE_CONTRIBUTOR)
    reviewer = person(org, Role.REVIEWER)

    def new(name="a.png", data=None):
        _as(http, contributor)
        r = send(http, "/evidence", data or s.png(), name, subcriterion_id=node, title_ar="دليل")
        assert r.status_code == 201, r.json()
        return r.json()["id"]

    def submitted():
        item = new()
        _as(http, contributor)
        assert http.post(f"/evidence/{item}/submit").status_code == 200
        return item

    ids = {"draft": new(), "approve": submitted(), "reject": submitted(), "approved": submitted()}
    _as(http, reviewer)
    assert http.post(f"/evidence/{ids['approved']}/approve").status_code == 200
    _as(http, contributor)
    series = http.post(
        "/kpi-series",
        json={
            "subcriterion_id": node,
            "name_ar": "مؤشر",
            "unit": "count",
            "direction": "higher_is_better",
        },
    )
    assert series.status_code == 201, series.json()
    ids["series"] = series.json()["id"]
    with setup["database"].app_scope(org.id) as conn:  # علم مراجعة مفتوح على المعتمد
        conn.execute(
            "INSERT INTO evidence.carries (tenant_id, evidence_id, from_version_no, to_version_no,"
            " outcome, from_node_id, event_id, carried_at)"
            " VALUES (%s, %s, 1, 2, 'removed', %s, %s, now())",
            (org.id, ids["approved"], node, uuid.uuid4()),
        )
    return ids


def call(setup, operation, ids):
    http = setup["http"]
    node = str(setup["nodes"]["1.1.1"].id)
    value = {
        "period": f"{2000 + len(operation)}",
        "value": "5",
        "source_evidence_item_id": ids["approved"],
    }
    match operation:
        case "get":
            return http.get(f"/evidence/{ids['approved']}")
        case "summary":
            return http.get("/evidence/summary", params={"criterion": KEY})
        case "readiness":
            return http.get("/evidence/readiness", params={"framework_id": setup["framework_id"]})
        case "series":
            return http.get(f"/kpi-series/{ids['series']}")
        case "create":
            return send(http, "/evidence", s.jpeg(), "b.jpg", subcriterion_id=node, title_ar="ب")
        case "submit":
            return http.post(f"/evidence/{ids['draft']}/submit")
        case "approve":
            return http.post(f"/evidence/{ids['approve']}/approve")
        case "reject":
            return http.post(f"/evidence/{ids['reject']}/reject", json={"reason_ar": "ناقص"})
        case "kpi_create":
            return http.post(
                "/kpi-series",
                json={
                    "subcriterion_id": node,
                    "name_ar": "م",
                    "unit": "days",
                    "direction": "lower_is_better",
                },
            )
        case "kpi_values":
            return http.post(f"/kpi-series/{ids['series']}/values", json={"values": [value]})
        case "kpi_import":
            csv = s.csv_file(
                [["period", "value", "source_evidence_item_id"], ["2030", "7", ids["approved"]]]
            )
            return send(http, f"/kpi-series/{ids['series']}/import", csv, "v.csv")
        case "kpi_methodology":
            method = {"methodology": {"formula_ar": "أ ÷ ب", "source_ar": "نظام"}}
            return http.put(f"/kpi-series/{ids['series']}/methodology", json=method)
        case "review":
            return http.post(f"/evidence/{ids['approved']}/review")
        case "link":
            target = {"subcriterion_id": str(setup["nodes"]["1.1.2"].id)}
            return http.post(f"/evidence/{ids['approved']}/link", json=target)
        case "replace":
            return send(
                http, f"/evidence/{ids['approved']}/replace", s.webp(), "c.webp", title_ar="بديل"
            )
    body = {"framework_id": str(setup["framework_id"]), "criterion": "1.1", "period": "2026"}
    if operation == "unlock":
        return http.post("/evidence/locks/release", json={**body, "reason_ar": "تصحيح"})
    return http.post("/evidence/locks", json=body)


def covers(scope, operation=""):
    """الجاهزية على مستوى الإطار: كل نطاق معيار يرى معاييره هو (والقائمة تُقصر عليها)."""
    return scope in ("tenant", "criterion") or (operation == "readiness" and scope != "department")


@pytest.mark.parametrize(("role", "scope"), list(itertools.product(ROLES, SCOPES)))
def test_permission_matrix(setup, role, scope):
    ids = seed(setup)
    http = setup["http"]
    _as(http, person(setup["org"], role, SCOPES[scope]))
    for operation in [*READS, *SUBMITS, *DECIDES, *OWNS]:
        response = call(setup, operation, ids)
        allowed = role is not None and operation in HOLDS[role] and covers(scope, operation)
        if allowed:
            assert response.status_code < 400, (operation, response.json())
        else:
            assert response.status_code == 403, (operation, response.status_code)
            assert response.json()["detail"] == "غير مصرح"
    listed = http.get("/evidence").json()
    reader = role is not None and role is not Role.SYSTEM_ADMIN and covers(scope)
    assert (listed["total"] > 0) is reader
    assert all(e["criterion_key"] == KEY for e in listed["items"])


def test_fields_travel_in_a_header_never_in_the_url(setup):
    http, node = setup["http"], str(setup["nodes"]["1.1.1"].id)
    _as(http, person(setup["org"], Role.EVIDENCE_CONTRIBUTOR))
    long = send(
        http,
        "/evidence",
        s.png(),
        "a.png",
        subcriterion_id=node,
        title_ar="ع" * 300,
        description_ar="و" * 2000,
    )
    assert long.status_code == 201, long.text
    ok = b64encode(b"{}").decode()
    in_url = post_raw(http, "/evidence", s.png(), "a.png", ok, title_ar="x")
    assert (in_url.status_code, in_url.json()["detail"]["code"]) == (422, "fields_in_query")
    for raw in (b"[]", b'{"title_ar": 1}', b"{", b"\xff"):
        bad = post_raw(http, "/evidence", s.png(), "a.png", b64encode(raw).decode())
        assert (bad.status_code, bad.json()["detail"]["code"]) == (422, "fields_malformed")
    assert post_raw(http, "/evidence", s.png(), "a.png", "!").status_code == 422


def test_contributor_sees_only_its_criterion(setup):
    seed(setup)
    http, org = setup["http"], setup["org"]
    _as(http, person(org, Role.EVIDENCE_CONTRIBUTOR))
    other = send(
        http,
        "/evidence",
        s.png(),
        "o.png",
        subcriterion_id=str(setup["nodes"]["1.2.1"].id),
        title_ar="معيار آخر",
    )
    assert other.status_code == 201
    _as(http, person(org, Role.EVIDENCE_CONTRIBUTOR, OTHER_KEY))
    mine = http.get("/evidence").json()
    assert mine["total"] == 1 and mine["items"][0]["evidence"]["id"] == other.json()["id"]
    assert http.get(f"/evidence/{other.json()['id']}").status_code == 200
    _as(http, person(org, Role.EVIDENCE_CONTRIBUTOR, KEY))
    assert http.get(f"/evidence/{other.json()['id']}").status_code == 403
    assert http.get("/evidence", params={"criterion": OTHER_KEY}).json()["total"] == 0


def test_another_tenant_sees_nothing_and_changes_nothing(setup):
    ids = seed(setup)
    http = setup["http"]
    _as(http, person(setup["other"], Role.REVIEWER))
    assert http.get("/evidence").json()["total"] == 0
    for item in ids.values():
        assert http.get(f"/evidence/{item}").status_code == 404
    assert http.post(f"/evidence/{ids['approve']}/approve").status_code == 404
    assert call(setup, "review", ids).status_code == 404
    assert http.get(f"/kpi-series/{ids['series']}").status_code == 404
    params = {"framework_id": setup["framework_id"]}
    assert http.get("/evidence/readiness", params=params).status_code == 404
    _as(http, person(setup["other"], Role.EVIDENCE_CONTRIBUTOR))
    node = str(setup["nodes"]["1.1.1"].id)
    assert (
        send(http, "/evidence", s.png(), "a.png", subcriterion_id=node, title_ar="x").status_code
        == 404
    )
    _as(http, person(setup["other"], Role.CRITERION_OWNER))
    for operation in ("link", "replace", "lock", "unlock"):
        assert call(setup, operation, ids).status_code == 404


def test_errors_are_arabic_and_stateful(setup):
    ids = seed(setup)
    http, org = setup["http"], setup["org"]
    _as(http, person(org, Role.EVIDENCE_CONTRIBUTOR))
    node = str(setup["nodes"]["1.1.1"].id)
    spoof = send(http, "/evidence", s.png(), "a.pdf", subcriterion_id=node, title_ar="x")
    assert spoof.status_code == 422 and spoof.json()["detail"]["code"] == "extension_mismatch"
    again = http.post(f"/evidence/{ids['approve']}/submit")
    assert again.status_code == 409 and again.json()["detail"]["code"] == "not_draft"
    bad = http.get("/evidence", params={"limit": 0})
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "invalid_page"
    assert http.get("/evidence", params={"status": "x"}).status_code == 422
    page = http.get("/evidence", params={"limit": 1, "offset": 1, "root": "1"}).json()
    assert page["limit"] == 1 and len(page["items"]) == 1 and page["total"] == 5  # + دليل المؤشر
    _as(http, person(org, Role.REVIEWER))
    reason = http.post(f"/evidence/{ids['reject']}/reject", json={})
    assert reason.status_code == 422 and reason.json()["detail"]["code"] == "invalid_reason_ar"
    _as(http, person(org, Role.CRITERION_OWNER))
    assert http.get(f"/evidence/{uuid.uuid4()}").status_code == 404
    assert http.get("/evidence/summary", params={"criterion": KEY}).json()["counted"] == 1


class Bootable(Licensing):
    def ensure_bootable(self):
        return None


def test_no_service_is_503_and_boot_wires_the_lookup(database, monkeypatch):
    """بلا مخزن ملفات لا خدمة أدلة فـ 503، ومنفذ ``EvidenceLookup`` يُهيأ عند الإقلاع (Q-233)."""
    monkeypatch.delenv("MANSATI_FILES_DIR", raising=False)
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = Bootable()
    org = _org(database, "evapi-c")
    with TestClient(app, base_url="https://testserver") as http:
        _as(http, person(org, Role.REVIEWER))
        assert getattr(http.app.state, "evidence", None) is None
        assert http.get("/evidence").status_code == 503
        assert http.app.state.evidence_lookup.facts(org.id, {uuid.uuid4()}) == {}
