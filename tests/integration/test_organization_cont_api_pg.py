"""T-101-cont على PostgreSQL حقيقي (C2، C21، C1؛ DS-02.R001، DS-02.R008): إخفاء الأسماء (Q-235)،
والوحدة غير النشطة (Q-237)، والتحقق من الردود بالعقود، وواجهات الكتابة بمصفوفتها ونطاق الإدارة
(Q-248)، والوسم البنيوي (Q-249)، وفحص منحة نطاق الإدارة (Q-250). العقود المقترحة خلف
``proposed``."""

from __future__ import annotations

import itertools
import uuid

import pytest

from app.organization import service
from app.policy.api import Grant, Role, Scope, ScopeKind, Subject
from app.shared.contracts import validate
from tests import org_samples as o
from tests.integration.test_organization_api_pg import CRITERION, _as, http, orgs, post  # noqa: F401
from tests.integration.test_organization_pg import audits
from tests.integration.test_organization_raci_api_pg import seeded
from tests.integration.test_organization_raci_pg import events, reviews
from tests.proposed_contracts import proposed  # noqa: F401

XLSX = o.org_xlsx(o.full_rows())
MASKED = ("***", None)


def as_role(http, org, role, scope=None, structure=False):  # noqa: F811
    scope = scope or Scope(ScopeKind.TENANT)
    grants = frozenset() if role is None else frozenset({Grant(role, scope, structure)})
    _as(http, Subject(uuid.uuid4(), org.id, grants))


def seeded_root(http):  # noqa: F811
    return next(u["id"] for u in http.get("/org/graph").json()["units"] if u["code"] == "S1.D1")


def dissolve(http, *codes):  # noqa: F811
    rows = [[*r, "الحالة" if i == 0 else ("غير نشطة" if r[0] in codes else "")]
            for i, r in enumerate(o.full_rows()["الوحدات"])]  # fmt: skip
    return post(http, o.org_xlsx({"الوحدات": rows}))


# --- Q-235 والتحقق من الردود ---


def test_names_are_masked_without_personal_read_and_docs_match_contracts(http, orgs):  # noqa: F811
    a, _ = orgs
    units, positions, _ = seeded(http, a)
    graph = http.get("/org/graph").json()  # مدير النظام يملك org.personal.read
    assert graph["masked"] is False
    assert {p["name_ar"] for p in graph["people"]} == {f"موظف {u}" for u in units}
    for role in (Role.REVIEWER, Role.CRITERION_OWNER, Role.EVIDENCE_CONTRIBUTOR):
        as_role(http, a, role)
        masked = http.get("/org/graph").json()
        assert masked["masked"] is True
        assert {(p["name_ar"], p["name_en"]) for p in masked["people"]} <= {
            ("***", None),
            ("***", "***"),
        }
        assert [p["code"] for p in masked["people"]] == [p["code"] for p in graph["people"]]
    as_role(http, a, Role.REVIEWER, Scope(ScopeKind.DEPARTMENT, units["S1.D1"]))
    sub = http.get("/org/graph", params={"root": units["S1.D1"]}).json()
    assert sub["masked"] is True and {p["name_ar"] for p in sub["people"]} == {"***"}
    for doc in graph["people"] + masked["people"]:
        validate("person-profile", doc)
    for doc in graph["positions"]:
        validate("organization-position", doc)
    chain = http.get(f"/org/positions/{positions['P-S1.D1.C1']}/chain").json()
    for doc in chain:
        validate("organization-position", doc)
    assert all(d["tenant_id"] == str(a.id) for d in chain)


def test_unmasked_read_is_audited_only_with_the_action(http, orgs, database, proposed):  # noqa: F811
    a, _ = orgs
    seeded(http, a)
    http.get("/org/graph", params={"root": str(seeded_root(http))})
    *_, (outcome, actor, resource, details) = audits(database, a, "org.personal_read")
    assert outcome == "success" and details == {"count": 2, "subtree": True}
    assert "موظف" not in str(details) and actor["type"] == "user"
    seen = len(audits(database, a, "org.personal_read"))
    as_role(http, a, Role.REVIEWER)
    http.get("/org/graph")  # محجوب: لا تدقيق كشف
    assert len(audits(database, a, "org.personal_read")) == seen


def test_unmasked_read_is_audited_by_audit_event_1_17(http, orgs, database):  # noqa: F811
    a, _ = orgs
    seeded(http, a)
    before = len(audits(database, a, "org.personal_read"))
    assert http.get("/org/graph").json()["masked"] is False
    after = audits(database, a, "org.personal_read")
    assert len(after) == before + 1 and after[-1][2]["type"] == "org_graph"


# --- Q-237 ---


def test_inactive_units_leave_active_reads_and_mark_raci(http, orgs, database):  # noqa: F811
    a, _ = orgs
    units, _, sop_id = seeded(http, a)
    result = dissolve(http, "S1.D2", "S1.D2.C1")
    assert result.status_code == 200 and result.json()["raci_marked"] == 1
    graph = http.get("/org/graph").json()
    assert [u["code"] for u in graph["units"]] == ["S1", "S1.D1", "S1.D1.C1"]
    assert {p["code"] for p in graph["positions"]} == {"P-S1", "P-S1.D1", "P-S1.D1.C1"}
    assert {p["code"] for p in graph["people"]} == {"E-S1", "E-S1.D1", "E-S1.D1.C1"}
    assert graph["links"] == []  # S1.D2 يعتمد على S1.D1: طرفه غير نشط
    full = http.get("/org/graph", params={"include_inactive": "true"}).json()
    assert len(full["units"]) == 5 and len(full["links"]) == 1
    assert {u["status"] for u in full["units"]} == {"active", "inactive"}  # organization-unit 1.3.0
    assert (2, "C", "P-S1.D2", True, "unit_inactive") in reviews(database, a)
    assert http.get(f"/org/units/{units['S1.D2']}").status_code == 200  # بالمعرّف: لا يختفي
    step = http.get(f"/org/sops/{sop_id}").json()["steps"][1]
    assert {r["role"]: r["review_reason"] for r in step["raci"]}["C"] == "unit_inactive"


def test_inactive_sops_and_unit_status(http, orgs, proposed):  # noqa: F811
    a, _ = orgs
    units, _, _ = seeded(http, a)
    rows = [[*r, "الحالة" if i == 0 else ""] for i, r in enumerate(o.full_rows()["الوحدات"])]
    rows[3][-1] = "غير نشطة"  # S1.D1.C1، قسم الإجراء SOP-1
    assert post(http, o.org_xlsx({"الوحدات": rows})).status_code == 200
    assert http.get("/org/sops").json() == []
    assert [s["code"] for s in http.get("/org/sops", params={"include_inactive": True}).json()] == [
        "SOP-1"]  # fmt: skip
    unit = http.get(f"/org/units/{units['S1.D1.C1']}").json()
    validate("organization-unit", unit)
    assert unit["status"] == "inactive"
    assert {u["status"] for u in http.get("/org/graph").json()["units"]} == {"active"}


# --- Q-248 و Q-249 ---


def test_mandate_write_validates_audits_and_publishes(http, orgs, database, proposed):  # noqa: F811
    a, _ = orgs
    units, _, _ = seeded(http, a)
    before = len(events(database, a))
    created = http.post("/org/mandates", json={"code": "M3", "unit_code": "S1.D1",
                                               "text_ar": "متابعة الأداء"})  # fmt: skip
    assert created.status_code == 200, created.json()
    body = created.json()
    assert (body["unit_id"], body["counts"]["mandates"]) == (
        units["S1.D1"],
        {"created": 1, "updated": 0},
    )
    [(_, payload)] = events(database, a)[before:]
    assert payload["file_id"] is None and payload["counts"]["mandates"]["created"] == 1
    [(outcome, actor, resource, details)] = audits(database, a, "org.mandate_saved")
    assert (resource["id"], details["code"], actor["ip"]) == ("M3", "M3", "testclient")
    same = http.post("/org/mandates", json={"code": "M3", "unit_code": "S1.D1",
                                            "text_ar": "متابعة الأداء"}).json()  # fmt: skip
    assert same["counts"]["mandates"] == {"created": 0, "updated": 0}
    assert len(events(database, a)) == before + 1  # لا تغيير: لا حدث
    bad = http.post("/org/mandates", json={"code": "M 4", "unit_code": "X", "text_ar": "ن"})
    assert bad.status_code == 422
    detail = bad.json()["detail"]
    assert detail["code"] == "invalid_request"
    assert detail["errors"][0]["message"].startswith("الاختصاصات، العنصر 1: الرمز «M 4»")
    missing = http.post("/org/mandates", json={"code": "M4", "unit_code": "X", "text_ar": "ن"})
    assert missing.json()["detail"]["errors"][0]["code"] == "unknown_unit"
    moved = http.post("/org/mandates", json={"code": "M1", "unit_code": "S1",
                                             "text_ar": "إعداد خطة الإدارة ومتابعتها"})  # fmt: skip
    assert moved.json()["raci_marked"] == 6  # الاختصاص المرتبط بالخطوتين انتقلت وحدته
    assert {r[4] for r in reviews(database, a) if r[3]} == {"mandate_changed"}


def test_sop_write_rejects_incomplete_raci_and_steps(http, orgs, database, proposed):  # noqa: F811
    a, _ = orgs
    _, positions, sop_id = seeded(http, a)
    step = {"step_no": 1, "title_ar": "استلام", "mandate_code": "M1", "task_class": "مجدولة"}
    sop = {"code": "SOP-2", "title_ar": "إجراء ثانٍ", "unit_code": "S1.D1", "steps": [step]}
    incomplete = http.post("/org/sops", json=sop)
    assert incomplete.status_code == 422
    assert {e["code"] for e in incomplete.json()["detail"]["errors"]} == {"raci_no_r", "raci_no_a"}
    same = [{"role": "R", "position_code": "P-S1.D1"}, {"role": "A", "position_code": "P-S1.D1"}]
    both = http.post("/org/sops", json={**sop, "steps": [{**step, "raci": same}]})
    assert [e["code"] for e in both.json()["detail"]["errors"]] == ["raci_r_is_a"]
    raci = [{"role": "منفذ", "position_code": "P-S1.D1"}, {"role": "A", "position_code": "P-S1"}]
    created = http.post("/org/sops", json={**sop, "steps": [{**step, "raci": raci}]})
    assert created.status_code == 200, created.json()
    doc = created.json()["sop"]
    validate("organization-sop", doc)
    assert [(r["role"], r["position_code"]) for r in doc["steps"][0]["raci"]] == [
        ("R", "P-S1.D1"), ("A", "P-S1")]  # fmt: skip
    for item in http.get("/org/sops").json():
        validate("organization-sop", item)
    validate("organization-sop", http.get(f"/org/sops/{sop_id}").json())
    renamed = http.post("/org/sops", json={"code": "SOP-1", "title_ar": "عنوان جديد",
                                           "unit_code": "S1.D1.C1",
                                           "owner_position_code": "P-S1.D1.C1"})  # fmt: skip
    assert renamed.json()["raci_marked"] == 0  # إعادة التسمية لا توسم (Q-249)
    old = http.get(f"/org/sops/{sop_id}").json()["steps"][0]
    keep = {k: old[k] for k in ("step_no", "title_ar", "mandate_code", "task_class")}
    shrunk = http.post("/org/sops", json={"code": "SOP-1", "title_ar": "عنوان جديد",
                                          "unit_code": "S1.D1.C1", "steps": [keep]})  # fmt: skip
    body = shrunk.json()
    assert body["counts"]["steps"]["removed"] == 1 and body["raci_marked"] == 3
    assert [s["step_no"] for s in body["sop"]["steps"]] == [1]
    assert {r["review_reason"] for r in body["sop"]["steps"][0]["raci"]} == {"step_removed"}
    assert {details["code"] for *_, details in audits(database, a, "org.sop_saved")} == {
        "SOP-1", "SOP-2"}  # fmt: skip
    assert events(database, a)[-1][1]["counts"]["steps"] == {"created": 0, "updated": 0,
                                                             "removed": 1}  # fmt: skip
    cleared = http.post(
        f"/org/sops/{sop_id}/raci",
        json={
            "steps": [
                {
                    "step_no": 1,
                    "raci": [
                        {"role": "R", "position_code": "P-S1.D1.C1"},
                        {"role": "A", "position_code": "P-S1.D1"},
                    ],
                }
            ]
        },
    )
    assert cleared.status_code == 200, cleared.json()
    rows = cleared.json()["sop"]["steps"][0]["raci"]
    assert [(r["role"], r["needs_review"]) for r in rows] == [("R", False), ("A", False)]
    assert positions["P-S1.D1"] == rows[1]["position_id"]
    [(_, _, resource, details)] = audits(database, a, "org.raci_saved")
    assert (resource["id"], details["code"]) == (sop_id, "SOP-1")


def test_task_class_change_through_the_api_marks_the_step(http, orgs, database):  # noqa: F811
    """Q-255 (T-101-cont2): تغيير ``task_class`` بنيوي، وإعادة العنوان وحده لا توسم."""
    a, _ = orgs
    _, _, sop_id = seeded(http, a)
    sop = http.get(f"/org/sops/{sop_id}").json()
    steps = [{k: st[k] for k in ("step_no", "title_ar", "mandate_code", "task_class")}
             for st in sop["steps"]]  # fmt: skip
    head = {"code": "SOP-1", "title_ar": sop["title_ar"], "unit_code": "S1.D1.C1"}
    retitled = [{**steps[0], "title_ar": "عنوان آخر"}, steps[1]]
    assert http.post("/org/sops", json={**head, "steps": retitled}).json()["raci_marked"] == 0
    flipped = {"scheduled": "approval_gated", "approval_gated": "scheduled"}
    changed = [retitled[0], {**steps[1], "task_class": flipped[steps[1]["task_class"]]}]
    body = http.post("/org/sops", json={**head, "steps": changed}).json()
    assert body["raci_marked"] == len(sop["steps"][1]["raci"])
    assert {r["review_reason"] for r in body["sop"]["steps"][1]["raci"]} == {"step_changed"}
    assert {r["needs_review"] for r in body["sop"]["steps"][0]["raci"]} == {False}
    assert {r[4] for r in reviews(database, a) if r[3]} == {"step_changed"}


def test_raci_write_errors_and_unknown_sop(http, orgs):  # noqa: F811
    a, _ = orgs
    _, _, sop_id = seeded(http, a)
    only_r = {"steps": [{"step_no": 2, "raci": [{"role": "R", "position_code": "P-S1"}]}]}
    response = http.post(f"/org/sops/{sop_id}/raci", json=only_r)
    assert response.status_code == 422
    assert response.json()["detail"]["errors"][0]["code"] == "raci_no_a"
    ghost = {
        "steps": [
            {
                "step_no": 9,
                "raci": [
                    {"role": "R", "position_code": "P-S1"},
                    {"role": "A", "position_code": "P-S1.D1"},
                ],
            }
        ]
    }
    codes = [e["code"] for e in http.post(f"/org/sops/{sop_id}/raci", json=ghost).json()[
        "detail"]["errors"]]  # fmt: skip
    assert codes[0] == "unknown_step"
    missing = http.post(f"/org/sops/{uuid.uuid4()}/raci", json=only_r)
    assert missing.status_code == 404
    assert http.post(f"/org/sops/{sop_id}/raci", json={"steps": []}).status_code == 422


ROLES = [None, *Role]
SCOPES = ["tenant", "criterion", "department", "other_department", "structure", "other_structure"]


@pytest.mark.parametrize(("role", "scope"), list(itertools.product(ROLES, SCOPES)))
def test_write_permission_matrix_with_department_scope(http, orgs, role, scope):  # noqa: F811
    a, _ = orgs
    units, _, sop_id = seeded(http, a)
    kinds = {"tenant": Scope(ScopeKind.TENANT), "criterion": CRITERION,
             "department": Scope(ScopeKind.DEPARTMENT, units["S1.D1"]),
             "other_department": Scope(ScopeKind.DEPARTMENT, units["S1.D2"])}  # fmt: skip
    kinds |= {"structure": kinds["department"], "other_structure": kinds["other_department"]}
    as_role(http, a, role, kinds[scope], structure="structure" in scope)
    # Q-298 (T-101-cont3): مدير النظام، ومنحة إدارة بصلاحية الهيكل الصريحة؛ لا منحة إدارة وحدها.
    # (system_admin بنطاق الإدارة لا يُخزن، ودوره يملك الإجراء بذاته.)
    allowed = (role is not None and scope == "structure") or (
        role is Role.SYSTEM_ADMIN and scope in ("tenant", "department")
    )
    raci = [{"role": "R", "position_code": "P-S1.D1.C1"}, {"role": "A", "position_code": "P-S1.D1"}]
    calls = {
        "mandate": ("/org/mandates", {"code": "M1", "unit_code": "S1.D1",
                                      "text_ar": "إعداد خطة الإدارة ومتابعتها"}),
        "sop": ("/org/sops", {"code": "SOP-1", "title_ar": "إجراء الرد على الطلبات",
                              "unit_code": "S1.D1.C1", "owner_position_code": "P-S1.D1.C1"}),
        "raci": (f"/org/sops/{sop_id}/raci", {"steps": [{"step_no": 1, "raci": raci}]}),
    }  # fmt: skip
    for name, (path, body) in calls.items():
        response = http.post(path, json=body)
        assert response.status_code == (200 if allowed else 403), (name, response.json())
    moved = http.post("/org/mandates", json={"code": "M2", "unit_code": "S1.D1", "text_ar": "ن"})
    # M2 للإدارة S1.D2: نقله يحتاج المنحة على الوحدتين
    assert moved.status_code == (200 if role is Role.SYSTEM_ADMIN and scope == "tenant" else 403)


def test_other_tenant_cannot_write_into_a_tenant(http, orgs):  # noqa: F811
    a, b = orgs
    _, _, sop_id = seeded(http, a)
    _as(http, b.admin())
    raci = [{"role": "R", "position_code": "P-S1"}, {"role": "A", "position_code": "P-S1.D1"}]
    assert http.post(f"/org/sops/{sop_id}/raci", json={"steps": [{"step_no": 1, "raci": raci}]}
                     ).status_code == 404  # fmt: skip
    response = http.post("/org/mandates", json={"code": "M1", "unit_code": "S1.D1", "text_ar": "ن"})
    assert response.json()["detail"]["errors"][0]["code"] == "unknown_unit"


# --- Q-250 ---


def test_department_grant_needs_a_unit_of_the_same_tenant(http, orgs):  # noqa: F811
    a, b = orgs
    units, _, _ = seeded(http, b)
    mine, _, _ = seeded(http, a)

    def grant(unit):
        body = {"role": "reviewer", "scope_kind": "department", "scope_id": unit}
        return http.post(f"/users/{a.admin_id}/roles", json=body)

    for unit in (str(uuid.uuid4()), units["S1.D1"]):  # غير موجودة، ووحدة مستأجر آخر
        response = grant(unit)
        assert response.status_code == 422
        assert response.json()["detail"] == "نطاق الإدارة لوحدة غير موجودة في هذا المستأجر"
    assert grant(mine["S1.D1"]).json() == {"changed": True}


# --- Q-257 (T-101-cont2) ---


def test_department_grant_on_an_inactive_unit_is_rejected(http, orgs):  # noqa: F811
    a, _ = orgs
    units, _, _ = seeded(http, a)

    def grant(unit):
        body = {"role": "reviewer", "scope_kind": "department", "scope_id": unit}
        return http.post(f"/users/{a.admin_id}/roles", json=body)

    assert grant(units["S1.D2"]).json() == {"changed": True}  # نشطة: تُمنح
    assert dissolve(http, "S1.D2", "S1.D2.C1").status_code == 200
    rejected = grant(units["S1.D2.C1"])
    assert rejected.status_code == 422
    assert rejected.json()["detail"] == "نطاق الإدارة لوحدة غير نشطة"
    assert grant(units["S1.D1"]).json() == {"changed": True}
    revoke = {"role": "reviewer", "scope_kind": "department", "scope_id": units["S1.D2"]}
    response = http.post(f"/users/{a.admin_id}/roles/revoke", json=revoke)
    assert response.json() == {"changed": True}  # المنحة القائمة على وحدة منحلة تُسحب


# --- Q-256 (T-101-cont2) ---


def test_rejected_writes_are_audited_without_the_request(http, orgs, database, proposed):  # noqa: F811
    a, _ = orgs
    _, _, sop_id = seeded(http, a)
    bad = {"code": "M 4", "unit_code": "X", "text_ar": "سرّ في نص الطلب"}
    assert http.post("/org/mandates", json=bad).status_code == 422
    as_role(http, a, Role.CRITERION_OWNER)  # بدوره لا يعدل الهيكل (Q-254)
    sop = {"code": "SOP-9", "title_ar": "إجراء", "unit_code": "S1.D1"}
    assert http.post("/org/sops", json=sop).status_code == 403
    _as(http, a.admin())
    raci = {"steps": [{"step_no": 1, "raci": [{"role": "R", "position_code": "P-S1"}]}]}
    ghost = str(uuid.uuid4())
    assert http.post(f"/org/sops/{ghost}/raci", json=raci).status_code == 404
    rows = audits(database, a, "org.write_rejected")
    assert [(o_, r["id"], d) for o_, _, r, d in rows] == [
        ("failure", None, {"operation": "mandate", "code": "invalid_request", "errors": 1}),
        ("failure", None, {"operation": "sop", "code": "forbidden", "errors": 0}),
        ("failure", ghost, {"operation": "raci", "code": "not_found", "errors": 0}),
    ]
    assert "M 4" not in str(rows) and "سرّ" not in str(rows) and "SOP-9" not in str(rows)
    assert rows[1][1]["type"] == "user" and rows[0][1]["ip"] == "testclient"
    assert audits(database, a, "org.mandate_saved") == []  # المرفوض لم يُكتب منه شيء


def test_rejected_writes_are_not_audited_outside_the_contract(http, orgs, database, monkeypatch):  # noqa: F811
    """خارج العقد لا كتابة؛ الإجراء يُنزع من العقد مؤقتاً فيبقى الاختبار صحيحاً بعد ضمه."""
    a, _ = orgs
    seeded(http, a)
    wired = service.audit_wired
    monkeypatch.setattr(service, "audit_wired", lambda action: action != service.WRITE_REJECTED
                        and wired(action))  # fmt: skip
    assert http.post("/org/mandates", json={"code": "M 4", "unit_code": "X",
                                            "text_ar": "ن"}).status_code == 422  # fmt: skip
    assert audits(database, a, "org.write_rejected") == []
