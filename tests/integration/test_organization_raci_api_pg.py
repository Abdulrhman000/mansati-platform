"""T-102e على PostgreSQL حقيقي: واجهات الاختصاصات و SOP و RACI، ومصفوفة الصلاحيات (دور × عملية ×
نطاق) بنطاق الإدارة الجديد (Q-180)، والعزل بين المستأجرين، وحفظ منحة الإدارة (الهجرة 0029)
(C2، C21؛ DS-02.R001)."""

from __future__ import annotations

import itertools
import uuid

import psycopg
import pytest

from app.identity import users
from app.policy.api import Grant, Role, Scope, ScopeKind, Subject
from app.shared.contracts import validate
from tests import org_samples as o
from tests.integration.test_organization_api_pg import CRITERION, _as, http, orgs, post  # noqa: F401

XLSX = o.org_xlsx(o.full_rows())
ROLES = [None, *Role]
SCOPES = ["tenant", "criterion", "department", "other_department"]
OPERATIONS = ["graph_root", "unit_chain", "position_chain", "unit", "sops_unit", "sop",
              "graph_all", "sops_all", "import"]  # fmt: skip


def seeded(http, org):  # noqa: F811
    _as(http, org.admin())
    assert post(http, XLSX).status_code == 200
    graph = http.get("/org/graph").json()
    units = {u["code"]: u["id"] for u in graph["units"]}
    positions = {p["code"]: p["id"] for p in graph["positions"]}
    [sop] = http.get("/org/sops").json()
    return units, positions, sop["id"]


def scoped(org, role, scope, units):
    kinds = {"tenant": Scope(ScopeKind.TENANT), "criterion": CRITERION,
             "department": Scope(ScopeKind.DEPARTMENT, units["S1.D1"]),
             "other_department": Scope(ScopeKind.DEPARTMENT, units["S1.D2"])}  # fmt: skip
    grants = frozenset() if role is None else frozenset({Grant(role, kinds[scope])})
    return Subject(uuid.uuid4(), org.id, grants)


def call(http, operation, units, positions, sop_id):  # noqa: F811
    section, position = units["S1.D1.C1"], positions["P-S1.D1.C1"]
    paths = {"graph_root": ("/org/graph", {"root": section}),
             "unit_chain": (f"/org/units/{section}/chain", None),
             "position_chain": (f"/org/positions/{position}/chain", None),
             "unit": (f"/org/units/{units['S1.D1']}", None),
             "sops_unit": ("/org/sops", {"unit": units["S1.D1"]}),
             "sop": (f"/org/sops/{sop_id}", None), "graph_all": ("/org/graph", None),
             "sops_all": ("/org/sops", None)}  # fmt: skip
    if operation == "import":
        return post(http, XLSX)
    path, params = paths[operation]
    return http.get(path, params=params)


@pytest.mark.parametrize(("role", "scope"), list(itertools.product(ROLES, SCOPES)))
def test_permission_matrix_with_department_scope(http, orgs, role, scope):  # noqa: F811
    a, _ = orgs
    units, positions, sop_id = seeded(http, a)
    _as(http, scoped(a, role, scope, units))
    for operation in OPERATIONS:
        if role is None or scope in ("criterion", "other_department"):
            allowed = False
        elif operation == "import":
            allowed = role is Role.SYSTEM_ADMIN and scope == "tenant"
        else:  # الإدارة S1.D1 تغطي القسم تحتها ولا تغطي الرسم كله
            allowed = scope == "tenant" or operation not in ("graph_all", "sops_all")
        response = call(http, operation, units, positions, sop_id)
        assert response.status_code == (200 if allowed else 403), (operation, response.json())


def test_department_grant_on_a_missing_node_is_403_not_404(http, orgs):  # noqa: F811
    a, _ = orgs
    units, _, _ = seeded(http, a)
    _as(http, scoped(a, Role.REVIEWER, "department", units))
    for path in (f"/org/units/{uuid.uuid4()}", f"/org/sops/{uuid.uuid4()}"):
        assert http.get(path).status_code == 403  # لا يكشف وجود عقدة خارج نطاقه
    _as(http, a.admin())
    assert http.get(f"/org/sops/{uuid.uuid4()}").json()["detail"] == "لا عقدة بهذا المعرّف"


def test_unit_mandates_and_sop_matrix(http, orgs):  # noqa: F811
    a, _ = orgs
    units, positions, sop_id = seeded(http, a)
    unit = http.get(f"/org/units/{units['S1.D1']}").json()
    validate("organization-unit", unit)
    assert unit["mandates"] == [{"code": "M1", "text_ar": "إعداد خطة الإدارة ومتابعتها"}]
    assert unit["sop_refs"] == []
    assert http.get(f"/org/units/{units['S1.D1.C1']}").json()["sop_refs"] == ["SOP-1"]
    assert [s["code"] for s in http.get("/org/sops", params={"unit": units["S1.D2"]}).json()] == []
    sop = http.get(f"/org/sops/{sop_id}").json()
    assert (sop["code"], sop["owner_position_id"]) == ("SOP-1", positions["P-S1.D1.C1"])
    assert [(s["step_no"], s["task_class"], s["mandate_code"]) for s in sop["steps"]] == [
        (1, "scheduled", "M1"), (2, "approval_gated", "M1")]  # fmt: skip
    assert [(r["role"], r["position_code"]) for r in sop["steps"][0]["raci"]] == [
        ("R", "P-S1.D1.C1"), ("A", "P-S1.D1"), ("I", "P-S1")]  # fmt: skip
    rows = [list(r) for r in o.org_rows(1, 2, 1)["الوظائف"]]
    rows[3][3] = "P-S1.D2"
    assert post(http, o.org_xlsx({"الوظائف": rows})).json()["raci_marked"] == 2
    assert http.get("/org/sops").json()[0]["needs_review"] == 2
    flags = [(s["step_no"], r["role"], r["review_reason"])
             for s in http.get(f"/org/sops/{sop_id}").json()["steps"] for r in s["raci"]
             if r["needs_review"]]  # fmt: skip
    assert flags == [(1, "R", "position_changed"), (2, "R", "position_changed")]


def test_incomplete_raci_is_422_with_arabic_lines(http, orgs):  # noqa: F811
    a, _ = orgs
    _as(http, a.admin())
    sheets = o.full_rows()
    sheets["مصفوفة RACI"] = sheets["مصفوفة RACI"][:3]  # الخطوة 2 بلا مصفوفة
    response = post(http, o.org_xlsx(sheets))
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert [e["code"] for e in detail["errors"]] == ["raci_no_a", "raci_no_r"]
    expected = "خطوات الإجراءات، السطر 3: الخطوة 2 من الإجراء «SOP-1» بلا منفذ (R)"
    assert detail["errors"][1]["message"].startswith(expected)
    assert http.get("/org/graph").json()["units"] == []


def test_other_tenant_sees_no_sop_and_cannot_read_by_id(http, orgs):  # noqa: F811
    a, b = orgs
    units, _, sop_id = seeded(http, a)
    _as(http, b.admin())
    assert http.get("/org/sops").json() == []
    for path in (f"/org/sops/{sop_id}", f"/org/units/{units['S1.D1']}"):
        response = http.get(path)
        assert response.status_code == 404 and response.json()["detail"] == "لا عقدة بهذا المعرّف"
    foreign = Scope(ScopeKind.DEPARTMENT, units["S1.D1"])  # منحة b على وحدة من a لا تغطي شيئاً
    _as(http, Subject(uuid.uuid4(), b.id, frozenset({Grant(Role.REVIEWER, foreign)})))
    assert http.get(f"/org/units/{units['S1.D1']}").status_code == 403


def test_department_grant_is_stored_and_checked_by_the_database(database, http, orgs):  # noqa: F811
    a, _ = orgs
    unit = seeded(http, a)[0]["S1.D1"]  # وحدة موجودة (Q-250)
    with database.app_scope(a.id) as conn:
        users.assign_role(conn, a.admin(), a.admin_id,
                          Grant(Role.REVIEWER, Scope(ScopeKind.DEPARTMENT, unit)))  # fmt: skip
        assert Grant(Role.REVIEWER, Scope(ScopeKind.DEPARTMENT, unit)) in users.load_grants(
            conn, a.admin_id)  # fmt: skip
    with database.app_scope(a.id) as conn, pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(
            "INSERT INTO identity.role_assignments (tenant_id, user_id, role, scope_kind,"
            " scope_id, granted_by) VALUES (%s, %s, 'reviewer', 'department', 'S1.D1', %s)",
            (a.id, a.admin_id, a.admin_id))  # fmt: skip
