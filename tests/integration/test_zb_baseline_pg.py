"""T-201 على PostgreSQL حقيقي: واجهة ``/zb`` بمصفوفة الصلاحيات (دور × عملية × نطاق)، والعزل بين
المستأجرين، وخط أساس مجمّد لا يتغير ولو من مالك القاعدة، وربط الإجراء بدليله، والتدقيق
(C25؛ DS-04.R002، DS-04.R003، DS-04.R004)."""

from __future__ import annotations

import itertools
import uuid
from urllib.parse import quote

import psycopg
import pytest

from app.commercial.api import LicenseState
from app.policy.api import Grant, Role, Scope, ScopeKind, Subject
from app.shared.contracts import validate
from app.shared.tenancy import tenant_scope
from app.zero_bureaucracy.api import BaselineService, ZbSettings, frozen_baseline
from tests import org_samples as o
from tests import zb_samples as z
from tests.integration.test_auth_pg import _org
from tests.integration.test_organization_api_pg import CRITERION, _as, post
from tests.integration.test_organization_api_pg import http as org_http  # noqa: F401
from tests.integration.test_organization_pg import T0, Gate, service
from tests.proposed_contracts import without_zb_contracts, zb_contracts  # noqa: F401

ORG = o.org_xlsx(o.full_rows())
ROLES = [None, *Role]
SCOPES = ["tenant", "criterion", "department", "other_department"]
WRITERS = {Role.SYSTEM_ADMIN, Role.CRITERION_OWNER, Role.EVIDENCE_CONTRIBUTOR}


@pytest.fixture
def orgs(database):
    return _org(database, "zb-a"), _org(database, "zb-b")


@pytest.fixture
def http(org_http, tmp_path):  # noqa: F811
    files = service(tmp_path).files
    settings = ZbSettings.from_defaults()
    org_http.app.state.zero_bureaucracy = BaselineService(files, settings, clock=lambda: T0)
    return org_http


@pytest.fixture
def wired(zb_contracts):  # noqa: F811
    return zb_contracts


def seeded(http, org):
    """يستورد الهيكل ويعيد رموز وحداته بمعرّفاتها."""
    _as(http, org.admin())
    assert post(http, ORG).status_code == 200
    return {u["code"]: u["id"] for u in http.get("/org/graph").json()["units"]}


def person(org, role, scope="tenant", units=None):
    kinds = {"tenant": Scope(ScopeKind.TENANT), "criterion": CRITERION}
    if units is not None:
        kinds["department"] = Scope(ScopeKind.DEPARTMENT, units["S1.D1"])
        kinds["other_department"] = Scope(ScopeKind.DEPARTMENT, units["S1.D2"])
    grants = frozenset() if role is None else frozenset({Grant(role, kinds[scope])})
    return Subject(uuid.uuid4(), org.id, grants)


def current(http, code):
    """بصمة آخر نسخة كما يقرؤها المحرر الآن، أو ``None`` لإجراء جديد."""
    items = http.get("/zb/procedures").json()["items"]
    found = next((i["id"] for i in items if i["code"] == code), None)
    return found and http.get(f"/zb/procedures/{found}").json()["content_sha256"]


def save(http, body, status=200):
    if status == 200:  # المحرر قرأ ما يستبدله (Q-328 البند 11)
        body = {"base_sha256": current(http, body["code"]), **body}
    response = http.post("/zb/procedures", json=body)
    assert response.status_code == status, response.json()
    return response.json()


def fresh_file(http):
    """ملف العينة ومعه بصمة كل إجراء محفوظ."""
    rows = z.rows()
    marks = [current(http, r[0]) or "" for r in rows["الإجراءات"][1:]]
    rows["الإجراءات"] = [
        [*r, m] for r, m in zip(rows["الإجراءات"], ["بصمة المسودة", *marks], strict=True)
    ]
    return z.xlsx(rows)


def upload(http, data=None, name="إجراءات.xlsx"):
    headers = {"X-File-Name": quote(name), "Content-Type": "application/octet-stream"}
    content = z.xlsx() if data is None else data
    return http.post("/zb/procedures/import", content=content, headers=headers)


def freeze(http, doc):
    body = {"version": doc["version"], "content_sha256": doc["content_sha256"]}
    return http.post(f"/zb/procedures/{doc['id']}/freeze", json=body)


def frozen(http, org, body):
    """إجراء حُفظ بمحرر وجمّده مراجع."""
    _as(http, person(org, Role.CRITERION_OWNER))
    doc = save(http, body)
    _as(http, person(org, Role.REVIEWER))
    response = freeze(http, doc)
    assert response.status_code == 200, response.json()
    return response.json()


def audits(database, org, action):
    with database.owner_conn() as conn, tenant_scope(conn, org.id):
        rows = conn.execute(
            "SELECT resource, outcome, details FROM audit.events"
            " WHERE tenant_id = %s AND action = %s ORDER BY seq",
            (org.id, action),
        ).fetchall()
    return [dict(zip(("resource", "outcome", "details"), r, strict=True)) for r in rows]


# --- الصلاحيات والعزل ---


@pytest.mark.parametrize(("role", "scope"), list(itertools.product(ROLES, SCOPES)))
def test_permission_matrix(http, orgs, wired, role, scope):
    a, _ = orgs
    units = seeded(http, a)
    draft = save(http, z.form())
    _as(http, person(a, role, scope, units))
    path = f"/zb/procedures/{draft['id']}"
    covers = role is not None and scope in ("tenant", "department")
    writes = covers and role in WRITERS
    assert http.get(path).status_code == (200 if covers else 403)
    assert http.get("/zb/procedures").status_code == (
        200 if covers or (role is not None and scope == "other_department") else 403)  # fmt: skip
    assert freeze(http, draft).status_code == (200 if covers and role is Role.REVIEWER else 403)
    assert http.post("/zb/procedures", json=z.form("PR-2")).status_code == (
        200 if writes else 403)  # fmt: skip
    data = fresh_file(http) if writes else None
    assert upload(http, data).status_code == (200 if writes else 403)


def test_a_department_sees_and_writes_its_units_only(http, orgs, wired):
    a, _ = orgs
    units = seeded(http, a)
    mine, other = save(http, z.form()), save(http, z.form("PR-9", z.OTHER_UNIT))
    _as(http, person(a, Role.CRITERION_OWNER, "department", units))
    listed = http.get("/zb/procedures").json()
    assert ([i["code"] for i in listed["items"]], listed["total"]) == (["PR-1"], 1)
    assert http.get(f"/zb/procedures/{other['id']}").status_code == 403
    assert http.get(f"/zb/procedures/{uuid.uuid4()}").status_code == 403  # لا يكشف الوجود
    save(http, z.form(unit=z.OTHER_UNIT), 403)  # نقل إجرائه إلى وحدة خارج نطاقه
    save(http, z.form("PR-9"), 403)  # وسحب إجراء غيره إليه
    save(http, z.form("PR-3", "X9"), 403)
    save(http, {"code": "PR-3", "steps": 5}, 403)  # التصريح يسبق رسائل الفحص
    moved = z.rows()
    moved["الإجراءات"][1][2] = z.OTHER_UNIT
    assert upload(http, z.xlsx(moved)).status_code == 403
    assert http.get(f"/zb/procedures/{mine['id']}").json()["version"] == 1


def test_another_tenant_sees_nothing(http, orgs, wired, database):
    a, b = orgs
    seeded(http, a)
    doc = frozen(http, a, z.form())
    _as(http, b.admin())
    assert http.get("/zb/procedures").json()["items"] == []
    for call in (lambda: http.get(f"/zb/procedures/{doc['id']}"),):
        assert (call().status_code, call().json()["detail"]) == (404, "لا إجراء بهذا المعرّف")
    _as(http, person(b, Role.REVIEWER))
    assert freeze(http, doc).status_code == 404
    with database.app_conn() as conn, tenant_scope(conn, b.id):
        assert frozen_baseline(conn, b.id, uuid.UUID(doc["id"])) is None
        for table in ("procedures", "procedure_versions", "procedure_steps", "procedure_figures"):
            [count] = conn.execute(f"SELECT count(*) FROM zero_bureaucracy.{table}").fetchone()  # noqa: S608
            assert count == 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO zero_bureaucracy.procedures"
                " (tenant_id, id, code, title_ar, unit_id, created_by, created_at)"
                " VALUES (%s, %s, 'X', 'ع', %s, %s, now())",
                (a.id, uuid.uuid4(), uuid.uuid4(), uuid.uuid4()))  # fmt: skip


# --- الحصر والتجميد والنسخ ---


def test_form_file_and_reading_give_the_same_tagged_document(http, orgs, wired):
    a, _ = orgs
    seeded(http, a)
    form = save(http, z.form())
    versions = form.pop("versions")
    validate("procedure", form)
    assert versions == [{"version": 1, "status": "draft", "frozen_at": None}]
    assert (form["annual_volume"]["value"], form["annual_volume"]["basis"]) == (365, "estimated")
    imported = upload(http, fresh_file(http)).json()
    assert [(p["code"], p["version"]) for p in imported["procedures"]] == [("PR-1", 1),
                                                                          ("SOP-1", 1)]  # fmt: skip
    assert imported["ignored_sheets"] == ["ملاحظات"]
    again = http.get(f"/zb/procedures/{form['id']}").json()
    assert again["content_sha256"] == form["content_sha256"]
    assert (again["steps"], again["totals"]) == (form["steps"], form["totals"])


def test_a_frozen_baseline_never_changes_and_a_new_measurement_is_a_new_version(
    http, orgs, wired, database
):
    a, _ = orgs
    seeded(http, a)
    first = frozen(http, a, z.form())
    assert (first["status"], first["version"]) == ("frozen", 1)
    assert freeze(http, first).json()["detail"]["code"] == "not_the_draft"
    _as(http, person(a, Role.CRITERION_OWNER))
    body = z.form(steps=[z.step(1, processing_minutes=z.measured(3))], annual_volume=None)
    second = save(http, body)
    assert (second["version"], second["status"]) == (2, "draft")
    assert second["annual_volume"]["basis"] == "missing"  # لا يُنقل رقم قديم ضمناً
    assert [v["status"] for v in second["versions"]] == ["frozen", "draft"]
    path = f"/zb/procedures/{first['id']}"
    kept = http.get(path, params={"version": 1}).json()
    assert {**kept, "versions": 0} == {**first, "versions": 0}
    assert http.get(path, params={"version": 7}).status_code == 404
    with database.app_conn() as conn, tenant_scope(conn, a.id):
        port = frozen_baseline(conn, a.id, uuid.UUID(first["id"]))  # المسودة لا تخرج من المنفذ
        assert port["version"] == 1 and port["content_sha256"] == first["content_sha256"]
        assert frozen_baseline(conn, a.id, uuid.UUID(first["id"]), 2) is None


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE zero_bureaucracy.procedure_versions SET status = 'draft', title_ar = NULL,"
        " unit_id = NULL, content_sha256 = NULL, frozen_by = NULL, frozen_at = NULL",
        "DELETE FROM zero_bureaucracy.procedure_versions",
        "UPDATE zero_bureaucracy.procedure_figures SET value = 1",
        "DELETE FROM zero_bureaucracy.procedure_figures",
        "DELETE FROM zero_bureaucracy.procedure_steps",
        "INSERT INTO zero_bureaucracy.procedure_steps (tenant_id, version_id, step_no)"
        " SELECT tenant_id, id, 99 FROM zero_bureaucracy.procedure_versions",
    ],
)
def test_the_database_refuses_changes_even_from_its_owner(http, orgs, wired, database, statement):
    a, _ = orgs
    seeded(http, a)
    frozen(http, a, z.form())
    with database.owner_conn() as conn, tenant_scope(conn, a.id):
        with pytest.raises(psycopg.errors.CheckViolation, match="frozen baseline"):
            conn.execute(statement)


def test_the_database_keeps_the_history_and_the_estimate_rules(http, orgs, wired, database):
    a, _ = orgs
    seeded(http, a)
    save(http, z.form())
    refused = [
        "UPDATE zero_bureaucracy.procedure_versions SET version = 9",
        "UPDATE zero_bureaucracy.procedure_versions SET editors = ARRAY[gen_random_uuid()]",
        "UPDATE zero_bureaucracy.procedure_figures SET confidence = 'high'"
        " WHERE basis = 'estimated'",
        "UPDATE zero_bureaucracy.procedure_figures SET basis = 'measured'"
        " WHERE basis = 'estimated'",
        "TRUNCATE zero_bureaucracy.procedure_figures",
        "UPDATE zero_bureaucracy.procedure_versions SET status = 'frozen', title_ar = 'ع',"
        " unit_id = (SELECT unit_id FROM zero_bureaucracy.procedures LIMIT 1), frozen_at = now(),"
        " content_sha256 = repeat('0', 64), frozen_by = editors[1]",
    ]
    with database.owner_conn() as conn:
        for statement in refused:
            with pytest.raises(psycopg.errors.CheckViolation), tenant_scope(conn, a.id):
                conn.execute(statement)
        conn.rollback()
    with database.app_conn() as conn:
        for statement in ("DELETE FROM zero_bureaucracy.procedure_versions",
                          "UPDATE zero_bureaucracy.procedure_figures SET value = 1"):  # fmt: skip
            with (pytest.raises(psycopg.errors.InsufficientPrivilege),
                  tenant_scope(conn, a.id)):  # fmt: skip
                conn.execute(statement)


def test_every_editor_is_barred_from_freezing(http, orgs, wired):
    a, _ = orgs
    seeded(http, a)
    both = frozenset({Grant(Role.CRITERION_OWNER, Scope(ScopeKind.TENANT)),
                      Grant(Role.REVIEWER, Scope(ScopeKind.TENANT))})  # fmt: skip
    first, second = (Subject(uuid.uuid4(), a.id, both) for _ in range(2))
    _as(http, first)
    save(http, z.form())
    _as(http, second)
    doc = save(http, z.form(title_ar="إصدار تصريح معدل"))
    for editor in (first, second):
        _as(http, editor)
        assert freeze(http, doc).status_code == 403
    _as(http, person(a, Role.REVIEWER))
    assert freeze(http, doc).status_code == 200


def test_the_reviewer_freezes_what_was_read(http, orgs, wired):
    a, _ = orgs
    seeded(http, a)
    read = save(http, z.form())
    save(http, z.form(annual_volume=z.measured(500)))
    empty = save(http, z.form("PR-0", steps=[]))
    _as(http, person(a, Role.REVIEWER))
    response = freeze(http, read)
    assert (response.status_code, response.json()["detail"]["code"]) == (409, "draft_changed")
    assert freeze(http, empty).json()["detail"]["code"] == "no_steps"
    assert http.post(f"/zb/procedures/{read['id']}/freeze", json={}).status_code == 409


def test_a_save_never_erases_what_its_editor_did_not_read(http, orgs, wired):
    a, _ = orgs
    seeded(http, a)
    read = save(http, z.form())
    second = save(http, z.form(annual_volume=z.measured(500)))
    for base in ({}, {"base_sha256": read["content_sha256"]}):
        assert save(http, z.form(**base), 409)["detail"]["code"] == "draft_changed"
    assert upload(http).json()["detail"]["code"] == "draft_changed"  # ملف بلا بصمة
    kept = http.get(f"/zb/procedures/{read['id']}").json()
    assert kept["content_sha256"] == second["content_sha256"]
    new = z.form("PR-2", base_sha256=read["content_sha256"])  # بصمة لإجراء لا وجود له
    assert save(http, new, 409)["detail"]["code"] == "draft_changed"
    save(http, z.form(base_sha256=second["content_sha256"]))


def test_the_performer_is_shown_and_defaults_to_unspecified(http, orgs, wired):
    a, _ = orgs
    seeded(http, a)
    steps = [z.step(1, performer="customer"), z.step(2)]
    doc = save(http, z.form(steps=steps))
    assert [(s["performer"], s["performer_ar"]) for s in doc["steps"]] == [
        ("customer", "المتعامل"), ("unspecified", "غير محدد")]  # fmt: skip


# --- الربط بالدليل ---


def test_a_procedure_with_a_sop_reads_its_names_from_it(http, orgs, wired):
    a, _ = orgs
    units = seeded(http, a)
    doc = save(http, {"code": "SOP-1", "steps": [{"step_no": 2, "step_type": "approval"}]})
    [sop] = http.get("/org/sops").json()
    assert (doc["sop_id"], doc["title_ar"], doc["unit_id"]) == (
        sop["id"], "إجراء الرد على الطلبات", units["S1.D1.C1"])  # fmt: skip
    assert [(s["step_no"], s["title_ar"], s["step_type"]) for s in doc["steps"]] == [
        (1, "استلام الطلب", None), (2, "اعتماد الرد", "approval")]  # fmt: skip
    held = {"code": "SOP-1", "title_ar": "عنوان آخر", "unit_code": z.OTHER_UNIT,
            "steps": [{"step_no": 9}, {"step_no": 1, "title_ar": "اسم آخر"}]}  # fmt: skip
    errors = save(http, held, 422)["detail"]["errors"]
    assert {(e["field"], e["code"]) for e in errors} == {
        ("title_ar", "held_by_sop"), ("unit_code", "held_by_sop"),
        ("steps[0].step_no", "unknown_step"), ("steps[1].title_ar", "held_by_sop")}  # fmt: skip
    same = {"code": "SOP-1", "title_ar": "إجراء الرد على الطلبات", "unit_code": z.UNIT}
    save(http, same)


def retitled(http, title):
    rows = [list(r) for r in o.duty_rows()["خطوات الإجراءات"]]
    rows[1][2] = title
    assert post(http, o.org_xlsx({**o.full_rows(), "خطوات الإجراءات": rows})).status_code == 200


def test_a_changed_sop_blocks_the_freeze_and_never_touches_the_frozen(http, orgs, wired):
    a, _ = orgs
    seeded(http, a)
    doc = save(http, {"code": "SOP-1"})
    retitled(http, "تسجيل الطلب")
    path = f"/zb/procedures/{doc['id']}"
    stale = http.get(path).json()
    assert stale["sop_changed"] and stale["steps"][0]["title_ar"] == "تسجيل الطلب"
    reviewer = person(a, Role.REVIEWER)
    _as(http, reviewer)
    assert freeze(http, stale).json()["detail"]["code"] == "sop_changed"
    _as(http, a.admin())
    current = save(http, {"code": "SOP-1"})
    _as(http, reviewer)
    kept = freeze(http, current).json()
    _as(http, a.admin())
    retitled(http, "استقبال الطلب")
    after = http.get(path).json()
    assert after == kept and after["steps"][0]["title_ar"] == "تسجيل الطلب"


def test_a_sop_registered_later_is_linked_on_the_next_save(http, orgs, wired):
    a, _ = orgs
    _as(http, a.admin())
    assert post(http, o.org_xlsx(o.org_rows(1, 2, 1))).status_code == 200
    doc = save(http, z.form("SOP-1"))
    assert doc["sop_id"] is None
    seeded(http, a)
    assert http.get(f"/zb/procedures/{doc['id']}").json()["sop_changed"] is True
    linked = save(http, {"code": "SOP-1"})
    assert linked["id"] == doc["id"] and linked["sop_id"] is not None
    assert (linked["sop_changed"], linked["title_ar"]) == (False, "إجراء الرد على الطلبات")
    listed = http.get("/zb/procedures").json()["items"][0]
    assert listed["title_ar"] == "إجراء الرد على الطلبات"


def test_standalone_rules_and_list_paging(http, orgs, wired):
    a, _ = orgs
    seeded(http, a)
    errors = save(http, {"code": "PR-1", "steps": [{"step_no": 4}]}, 422)["detail"]["errors"]
    assert {(e["field"], e["code"]) for e in errors} == {
        ("title_ar", "required"), ("unit_code", "required"),
        ("steps[0].title_ar", "required")}  # fmt: skip
    [error] = save(http, z.form(unit="X9"), 422)["detail"]["errors"]
    assert error["message"] == "الوحدة غير موجودة في الهيكل"
    units = [[*r, "الحالة" if i == 0 else ("غير نشطة" if r[0] == z.OTHER_UNIT else "")]
             for i, r in enumerate(o.full_rows()["الوحدات"])]  # fmt: skip
    assert post(http, o.org_xlsx({"الوحدات": units})).status_code == 200
    [error] = save(http, z.form(unit=z.OTHER_UNIT), 422)["detail"]["errors"]
    assert error["code"] == "inactive_unit"
    for code in ("PR-3", "PR-1", "PR-2"):
        save(http, z.form(code))
    page = http.get("/zb/procedures", params={"limit": 1, "offset": 1}).json()
    assert ([i["code"] for i in page["items"]], page["total"]) == (["PR-2"], 3)
    for params in ({"limit": 0}, {"limit": 10**6}, {"offset": -1}):
        assert http.get("/zb/procedures", params=params).status_code == 422


def test_peer_median_reads_frozen_measurements_of_the_unit(http, orgs, wired):
    a, _ = orgs
    seeded(http, a)
    steps = [z.step(n, step_type="approval", processing_minutes=z.measured(10 * n))
             for n in (1, 2, 3)]  # fmt: skip
    frozen(http, a, z.form("PR-1", steps=steps))
    _as(http, a.admin())
    ask = [z.step(8, step_type="approval", processing_minutes=z.median())]
    figure = save(http, z.form("PR-2", steps=ask))["steps"][0]["processing_minutes"]
    assert (figure["value"], figure["label_ar"]) == (20, "تقدير بالوكالة، ثقة منخفضة")
    assert figure["inputs"] == {"samples": 3, "step_type": "approval"}
    other = save(http, z.form("PR-3", z.OTHER_UNIT, steps=ask), 422)["detail"]["errors"]
    assert other[0]["field"] == "steps[0].processing_minutes"  # وحدة أخرى ليست أقراناً


# --- الملف ---


def test_a_bad_file_saves_nothing_and_names_its_lines(http, orgs, wired):
    a, _ = orgs
    seeded(http, a)
    rows = z.rows()
    rows["القياسات"][2][3] = "كثير"
    rows["القياسات"].append(["SOP-1", "9", "التكرار", "1", "مقيس", "عالية", "", "س"])
    rows["القياسات"][-1][5] = "ثقة عالية"
    detail = upload(http, z.xlsx(rows)).json()["detail"]
    assert [(e["sheet"], e["line"], e["code"]) for e in detail["errors"]] == [
        ("القياسات", 3, "invalid_number"), ("القياسات", 8, "unknown_step")]  # fmt: skip
    assert http.get("/zb/procedures").json()["total"] == 0
    rows = z.rows()
    rows["خطوات الإجراءات"].append(["PR-9", "1", "س", ""])
    [error] = upload(http, z.xlsx(rows)).json()["detail"]["errors"]
    assert error["message"].startswith("خطوات الإجراءات، السطر 4: ")
    assert upload(http, b"not a workbook").status_code == 422


def test_the_file_is_refused_outside_the_plan(http, orgs, wired, tmp_path):
    a, _ = orgs
    seeded(http, a)
    http.app.state.zero_bureaucracy.files = service(tmp_path, Gate(False)).files
    response = upload(http)
    assert response.status_code == 403
    assert response.json()["detail"]["message"] == "استيراد الملفات غير متاح في باقة المستأجر"
    assert http.get("/zb/procedures").json()["total"] == 0


# --- التدقيق والرخصة والعقد والخدمة ---


def test_every_change_and_refusal_is_audited_without_content(http, orgs, wired, database):
    a, _ = orgs
    seeded(http, a)
    doc = frozen(http, a, z.form())
    save(http, z.form(), 403)  # المراجع لا يحصر
    _as(http, a.admin())
    file_id = upload(http, fresh_file(http)).json()["file_id"]
    save(http, z.form(unit="X9"), 422)
    saved = audits(database, a, "zb.procedure_saved")
    assert [(e["details"]["code"], e["details"]["version"]) for e in saved] == [
        ("PR-1", 1), ("PR-1", 2), ("SOP-1", 1)]  # fmt: skip
    assert saved[0]["details"] == {
        "code": "PR-1", "version": 1, "linked_to_sop": False, "file_id": None, "steps": 2,
        "measured": 3, "estimated": 2, "missing": 2}  # fmt: skip
    assert saved[2]["details"]["file_id"] == file_id and saved[2]["details"]["linked_to_sop"]
    [event] = audits(database, a, "zb.baseline_frozen")
    assert event["details"]["content_sha256"] == doc["content_sha256"]
    assert event["resource"] == {"type": "zb_procedure", "id": doc["id"]}
    refused = audits(database, a, "zb.write_rejected")
    assert [e["details"] for e in refused] == [
        {"operation": "save", "code": "forbidden", "errors": 0},
        {"operation": "save", "code": "invalid_request", "errors": 1}]  # fmt: skip
    assert {e["outcome"] for e in refused} == {"failure"}
    text = str([*saved, event, *refused])
    assert "إصدار تصريح" not in text and "تقدير رئيس القسم" not in text


def test_an_expired_licence_reads_and_does_not_write(http, orgs, wired):
    a, _ = orgs
    seeded(http, a)
    doc = save(http, z.form())
    http.app.state.licensing.state = LicenseState.EXPIRED
    assert http.get(f"/zb/procedures/{doc['id']}").status_code == 200
    assert save(http, z.form(), 403)["detail"]["code"] == "license_expired"


def test_nothing_is_written_before_the_contracts(http, orgs, without_zb_contracts, database):  # noqa: F811
    a, _ = orgs
    seeded(http, a)
    missing = f"/zb/procedures/{uuid.uuid4()}"
    for response in (http.post("/zb/procedures", json=z.form()), upload(http),
                     http.get("/zb/procedures"), http.get(missing)):  # fmt: skip
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "contract_pending"
    _as(http, person(a, None))
    save(http, z.form(), 403)  # التصريح يسبق الحجب
    with database.app_scope(a.id) as conn:
        [count] = conn.execute("SELECT count(*) FROM zero_bureaucracy.procedures").fetchone()
    assert count == 0


def test_without_a_service_the_answer_is_503(http, orgs):
    http.app.state.zero_bureaucracy = None
    _as(http, orgs[0].admin())
    assert http.get("/zb/procedures").status_code == 503
