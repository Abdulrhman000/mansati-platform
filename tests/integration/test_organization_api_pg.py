"""T-101e على PostgreSQL حقيقي: واجهة ``/org`` بمصفوفة الصلاحيات كاملة (دور × عملية × نطاق)، والعزل
بين المستأجرين، وأخطاء الاستيراد العربية، والرخصة، وغياب الخدمة (C2؛ DS-02.R008)."""

from __future__ import annotations

import itertools
import uuid
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app.commercial.api import LicenseState
from app.identity import routes
from app.main import create_app
from app.policy.api import Grant, Role, Scope, ScopeKind, Subject
from tests import org_samples as o
from tests.integration.test_auth_pg import _org
from tests.integration.test_organization_pg import Gate, service

XLSX = o.org_xlsx(o.org_rows(1, 2, 1))
CRITERION = Scope(ScopeKind.CRITERION, "1.2")
ROLES = [None, *Role]
SCOPES = ["tenant", "criterion"]
OPERATIONS = ["import", "graph", "units", "unit_chain", "position_chain"]


class Licensing:
    def __init__(self) -> None:
        self.state = LicenseState.ACTIVE

    def state_for(self, tenant_id):
        return self.state


@pytest.fixture
def orgs(database):  # لكل اختبار مستأجران جديدان: لا يتوقف على الترتيب
    return _org(database, "orgapi-a"), _org(database, "orgapi-b")


@pytest.fixture
def http(database, tmp_path):
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = Licensing()
    app.state.org = service(tmp_path)
    return TestClient(app, base_url="https://testserver")


def _as(http, subject):
    http.app.dependency_overrides[routes.current_subject] = lambda: subject


def subject(org, role, scope="tenant"):
    grants = set()
    if role is not None:
        grants.add(Grant(role, CRITERION if scope == "criterion" else Scope(ScopeKind.TENANT)))
    return Subject(uuid.uuid4(), org.id, frozenset(grants))


def post(http, data=XLSX, name="هيكل.xlsx", **params):
    headers = {"X-File-Name": quote(name), "Content-Type": "application/octet-stream"}
    return http.post("/org/import", content=data, headers=headers, params=params)


def seeded(http, org):
    """يستورد هيكلاً صغيراً بمدير المستأجر ويعيد معرّف قسم ووظيفته."""
    _as(http, org.admin())
    assert post(http).status_code == 200
    graph = http.get("/org/graph").json()
    unit = next(u for u in graph["units"] if u["level"] == "section")
    position = next(p for p in graph["positions"] if p["unit_id"] == unit["id"])
    return unit["id"], position["id"]


def call(http, operation, ids):
    unit_id, position_id = ids
    if operation == "import":
        return post(http)
    if operation == "graph":
        return http.get("/org/graph", params={"root": unit_id})
    if operation == "units":
        return http.get("/org/units")
    if operation == "unit_chain":
        return http.get(f"/org/units/{unit_id}/chain")
    return http.get(f"/org/positions/{position_id}/chain")


@pytest.mark.parametrize(("role", "scope"), list(itertools.product(ROLES, SCOPES)))
def test_permission_matrix(http, orgs, role, scope):
    a, _ = orgs
    ids = seeded(http, a)
    _as(http, subject(a, role, scope))
    for operation in OPERATIONS:
        allowed = scope == "tenant" and role is not None and (
            operation != "import" or role is Role.SYSTEM_ADMIN)  # fmt: skip
        response = call(http, operation, ids)
        assert response.status_code == (200 if allowed else 403), (operation, response.json())
        if not allowed:
            assert response.json()["detail"] == "غير مصرح"


def test_other_tenant_nodes_are_not_found(http, orgs):
    a, b = orgs
    ids = seeded(http, a)
    _as(http, b.admin())
    assert http.get("/org/graph").json()["units"] == []
    for operation in ("graph", "unit_chain", "position_chain"):
        response = call(http, operation, ids)
        assert response.status_code == 404 and response.json()["detail"] == "لا عقدة بهذا المعرّف"


def test_chains_and_subtree(http, orgs):
    a, _ = orgs
    unit_id, position_id = seeded(http, a)
    assert [u["code"] for u in http.get(f"/org/units/{unit_id}/chain").json()] == [
        "S1.D1.C1", "S1.D1", "S1"]  # fmt: skip
    chain = http.get(f"/org/positions/{position_id}/chain").json()
    assert [p["code"] for p in chain] == ["P-S1.D1.C1", "P-S1.D1", "P-S1"]
    sub = http.get("/org/graph", params={"root": unit_id}).json()
    assert [u["code"] for u in sub["units"]] == ["S1.D1.C1"]


@pytest.mark.parametrize("role", ROLES)
def test_a_department_reads_the_names_of_its_own_units(http, orgs, role):
    """T-117: الوحدة وما تحتها، لا ما فوقها ولا ما بجانبها، ولا معرّف أصلها."""
    a, b = orgs
    seeded(http, a)
    codes = {u["code"]: u["id"] for u in http.get("/org/graph").json()["units"]}
    everything = http.get("/org/units").json()["units"]
    assert {u["id"] for u in everything} == set(codes.values())
    names = {u["id"]: u["name_ar"] for u in everything}

    def seen(org, *units):
        grants = {Grant(role, Scope(ScopeKind.DEPARTMENT, u)) for u in units} if role else ()
        _as(http, Subject(uuid.uuid4(), org.id, frozenset(grants)))
        return http.get("/org/units")

    for root in ("S1", "S1.D1", "S1.D1.C1"):
        response = seen(a, codes[root])
        if role is None:
            assert response.status_code == 403
            continue
        under = sorted(i for c, i in codes.items() if c == root or c.startswith(f"{root}."))
        units = response.json()["units"]
        assert sorted(u["id"] for u in units) == under
        assert all(u == {"id": u["id"], "name_ar": names[u["id"]]} for u in units)
    assert seen(a, str(uuid.uuid4())).status_code == 403  # وحدة ليست في الهيكل
    assert seen(b, codes["S1"]).status_code == 403  # هيكل مستأجر آخر


def test_import_response_and_arabic_errors(http, orgs):
    a, _ = orgs
    _as(http, a.admin())
    body = post(http).json()
    assert body["units"] == {"created": 5, "updated": 0} and body["ignored_sheets"] == []
    bad = o.units_csv([["S9", "قطاع", "", "قطاع", ""], ["X", "س", "", "إدارة", "S9"],
                       ["X", "مكرر", "", "إدارة", "S9"]])  # fmt: skip
    response = post(http, bad, "وحدات.csv")
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert (detail["code"], detail["total"]) == ("invalid_rows", 1)
    assert detail["errors"][0]["message"] == (
        "الوحدات، السطر 4: السجل مكرر في الملف (سبق في السطر 3)")  # fmt: skip
    positions = o.s.csv_file([o.POSITIONS_HEADER, ["P9", "رئيس", "S9", ""]])
    response = post(http, positions, "p.csv", entity="positions")
    assert response.json()["detail"]["errors"][0]["code"] == "unknown_unit"


def test_unsafe_file_and_bad_requests(http, orgs):
    a, _ = orgs
    _as(http, a.admin())
    response = post(http, XLSX, "هيكل.csv")
    assert response.status_code == 422
    assert response.json()["detail"] == {"code": "extension_mismatch",
        "message": "امتداد اسم الملف لا يطابق نوعه الفعلي من المحتوى"}  # fmt: skip
    assert post(http, entity="nodes").status_code == 422
    assert http.post("/org/import", content=XLSX).status_code == 422  # بلا اسم ملف
    assert http.get("/org/units/not-a-uuid/chain").status_code == 422


def test_capability_refused_and_expired_licence(http, orgs, tmp_path):
    a, _ = orgs
    _as(http, a.admin())
    http.app.state.org = service(tmp_path, Gate(False))
    response = post(http)
    assert response.status_code == 403 and response.json()["detail"]["upgrade_tier"] == "gov"
    http.app.state.licensing.state = LicenseState.EXPIRED
    response = post(http)
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == "license_expired"
    assert http.get("/org/graph").status_code == 200  # القراءة متاحة بعد الانتهاء


def test_service_missing_is_503(http, orgs):
    a, _ = orgs
    _as(http, a.admin())
    http.app.state.org = None
    response = http.get("/org/graph")
    assert response.status_code == 503 and response.json()["detail"] == "خدمة الهيكل غير مهيأة"
