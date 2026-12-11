"""T-104 على PostgreSQL حقيقي: إطار جديد بلا كود (شكل منظومة أبوظبي الاصطناعي)، والنشر البشري
والقفل في القاعدة، والنسخ والفروق، وأخطاء الاستيراد، والعزل بين المستأجرين، والاستخراج
``llm_assisted`` ومراجعته، والتدقيق (C3؛ DS-03.R027، DS-06.R002، DS-06.R003، DS-06.R004،
DS-06.R005)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

import psycopg
import pytest

from app.framework.extract import TASK_TYPE, GatewayExtractor, Proposal, gateway_ready
from app.framework.record import FrameworkNotFound
from app.framework.service import (
    ExtractionPending,
    ExtractionUnavailable,
    FrameworkConflict,
    FrameworkInvalid,
    FrameworkService,
    FrameworkSettings,
    audit_wired,
)
from app.integration.api import FileImport, FileRejected, FileStore, ImportLimits
from app.policy.api import Grant, PermissionDenied, Role, Subject
from app.shared.contracts import load_schema, validate
from tests import file_samples as s
from tests import framework_samples as f
from tests.integration.test_auth_pg import _org
from tests.integration.test_organization_pg import Gate

T0 = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
SETTINGS = FrameworkSettings.from_defaults()
PROPOSED_ACTIONS = ("framework.created", "framework.version_created", "framework.draft_updated",
                    "framework.imported", "framework.import_rejected", "framework.extracted",
                    "framework.node_reviewed")  # fmt: skip
CONTRACT_FIELDS = set(load_schema("framework-criterion")["properties"])


class FakeExtractor:
    def __init__(self, nodes=None, status="generated", text=None):
        self.calls = []
        self.status = status
        self.text = text if text is not None else json.dumps({"nodes": nodes or [
            {"code": "1", "title_ar": "المحور المستخرج", "kind": "dimension", "weight": 100},
            {"code": "1.1", "title_ar": "معيار مستخرج", "kind": "criterion", "parent_code": "1",
             "weight": "60"},
            {"code": "1.2", "title_ar": "معيار ثانٍ", "kind": "criterion", "parent_code": "1"},
        ]}, ensure_ascii=False)  # fmt: skip

    def propose(self, text, framework_type, classification, tenant_id):
        self.calls.append((text, framework_type, classification, tenant_id))
        if self.status != "generated":
            return Proposal("drafting_pending", None, message="الصياغة معلقة", retry_after=T0)
        return Proposal("generated", self.text, uuid.uuid4())


def service(tmp_path, extractor=None) -> FrameworkService:
    files = FileImport(ImportLimits.from_defaults(), FileStore(tmp_path / "files"), Gate(),
                       clock=lambda: T0)  # fmt: skip
    return FrameworkService(files, SETTINGS, extractor, clock=lambda: T0)


@pytest.fixture
def orgs(database):
    return _org(database, "fw-a"), _org(database, "fw-b")


@pytest.fixture
def proposed_audit():
    """يضم إجراءات التدقيق المقترحة (audit-event 1.17.0) إلى العقد المحمّل طوال الاختبار."""
    enum = load_schema("audit-event")["properties"]["action"]["enum"]
    added = [a for a in PROPOSED_ACTIONS if a not in enum]
    enum.extend(added)
    yield
    for action in added:
        enum.remove(action)


def run(database, fn, *args, **kwargs):
    with database.app_conn() as conn:
        return fn(conn, *args, **kwargs)


def audits(database, org, action):
    with database.app_scope(org.id) as conn:
        return conn.execute("SELECT outcome, details FROM audit.events WHERE action = %s"
                            " ORDER BY seq", (action,)).fetchall()  # fmt: skip


def docx(paragraphs):
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    body = "".join(f"<w:p><w:r><w:t>{p}</w:t></w:r></w:p>" for p in paragraphs)
    return s.docx({"word/document.xml": f"<w:document xmlns:w='{w}'><w:body>{body}</w:body>"
                                        "</w:document>"})  # fmt: skip


def contract_view(doc):
    view = {k: v for k, v in doc.items() if k in CONTRACT_FIELDS}
    return {k: v for k, v in view.items() if v is not None or k in ("parent_id", "clause_ref")}


def test_new_framework_without_code_abu_dhabi_shape(database, tmp_path, orgs):
    """قبول C3: إطار جديد كامل بلا كود: ملف القالب ← مسودة ← نشر بشري ← قراءة كما أُدخل."""
    a, _ = orgs
    svc = service(tmp_path)
    imported = run(database, svc.import_xlsx, a.admin(), f.xlsx(), "منظومة.xlsx", "10.0.0.1")
    assert imported["version"]["status"] == "draft" and imported["nodes"] == 40
    assert imported["ignored_sheets"] == ["تعليمات"]
    fid = uuid.UUID(imported["framework_id"])
    draft = run(database, svc.version, a.admin(), fid, 1)
    assert draft["publish_issues"] == [] and draft["review_pending"] == 0
    published = run(database, svc.publish, a.admin(), fid, 1, "10.0.0.1")
    assert published["status"] == "published" and len(published["content_sha256"]) == 64
    doc = run(database, svc.version, a.admin(), fid, 1)
    nodes = {n["code"]: n for n in doc["nodes"]}
    assert [n["code"] for n in doc["nodes"] if n["kind"] == "criterion"] == [
        f"1.{i}" for i in range(1, 12)]  # fmt: skip
    assert nodes["2.1"]["kind"] == "accelerator" and nodes["3.1"]["kind"] == "outcome"
    assert nodes["1.6"]["title_ar"] == "المحرك 6" and nodes["1.6"]["weight"] == "15"
    assert nodes["1.1.1"]["parent_id"] == nodes["1.1"]["id"]
    assert nodes["3.1"]["evidence_requirements"][0]["type"] == "kpi_series"
    assert [a["code"] for a in doc["rubric"]["attributes"]] == list("ABCDEFGHI")
    assert {"by": "D", "capped": "I"} in doc["rubric"]["caps"]
    for node in doc["nodes"]:
        if node["kind"] in ("criterion", "subcriterion"):
            validate("framework-criterion", contract_view(node))
    ((outcome, details),) = audits(database, a, "framework.published")
    assert outcome == "success" and details["content_sha256"] == published["content_sha256"]
    assert details["version_no"] == 1 and details["nodes"] == 40


def test_published_version_is_immutable_service_and_database(database, tmp_path, orgs):
    a, _ = orgs
    svc = service(tmp_path)
    fid = uuid.UUID(run(database, svc.import_xlsx, a.admin(), f.xlsx(f.minimal_rows("IM")),
                        "i.xlsx")["framework_id"])  # fmt: skip
    run(database, svc.publish, a.admin(), fid, 1)
    node_id = uuid.UUID(run(database, svc.version, a.admin(), fid, 1)["nodes"][1]["id"])
    for call in (
        lambda: run(database, svc.update_node, a.admin(), node_id, {"title_ar": "تغيير"}),
        lambda: run(database, svc.delete_node, a.admin(), node_id),
        lambda: run(database, svc.review_node, a.admin(), node_id),
        lambda: run(database, svc.publish, a.admin(), fid, 1),
        lambda: run(database, svc.add_node, a.admin(), fid, {"code": "9", "title_ar": "ج",
                                                             "kind": "معيار", "weight": "0"}),
        lambda: run(database, svc.set_rubric, a.admin(), fid, {}),
    ):  # fmt: skip
        with pytest.raises(FrameworkConflict) as info:
            call()
        assert info.value.code in ("published_immutable", "no_draft")
    statements = [
        ("UPDATE framework.nodes SET title_ar = 'x' WHERE version_id IN"
         " (SELECT id FROM framework.versions WHERE framework_id = %s)"),
        ("DELETE FROM framework.nodes WHERE version_id IN"
         " (SELECT id FROM framework.versions WHERE framework_id = %s)"),
        "UPDATE framework.versions SET name_ar = 'x' WHERE framework_id = %s",
        ("INSERT INTO framework.nodes (tenant_id, id, version_id, code, kind, title_ar, weight,"
         " ordinal, review_status, created_at, updated_at) SELECT tenant_id, gen_random_uuid(), id,"
         " '7', 'criterion', 'x', 0, 0, 'not_required', now(), now() FROM framework.versions"
         " WHERE framework_id = %s"),
    ]  # fmt: skip
    for sql in statements:
        with pytest.raises(psycopg.errors.RestrictViolation), database.app_scope(a.id) as conn:
            conn.execute(sql, (fid,))
    with pytest.raises(psycopg.errors.InsufficientPrivilege), database.app_scope(a.id) as conn:
        conn.execute("DELETE FROM framework.versions WHERE framework_id = %s", (fid,))
    assert run(database, svc.version, a.admin(), fid, 1)["nodes"][1]["title_ar"] == "المعيار أ"


def test_changes_create_a_new_version_and_diff(database, tmp_path, orgs, proposed_audit):
    a, _ = orgs
    svc = service(tmp_path)
    created = run(database, svc.create, a.admin(), "NV", "internal_award", "جائزة داخلية")
    fid = uuid.UUID(created["framework"]["id"])
    for body in ({"code": "1", "title_ar": "المحور", "kind": "محور", "weight": 100},
                 {"code": "1.1", "title_ar": "أ", "kind": "معيار", "parent_code": "1",
                  "weight": "50", "results_periods": ["2024", "2025"]},
                 {"code": "1.2", "title_ar": "ب", "kind": "criterion", "parent_code": "1",
                  "weight": "40"}):  # fmt: skip
        run(database, svc.add_node, a.admin(), fid, body)
    with pytest.raises(FrameworkInvalid) as info:
        run(database, svc.publish, a.admin(), fid, 1)
    assert [e["message"] for e in info.value.errors] == [
        "البنود: مجموع أوزان أبناء البند 1 90 لا 100"]  # fmt: skip
    doc = run(database, svc.version, a.admin(), fid, 1)
    one_two = next(n for n in doc["nodes"] if n["code"] == "1.2")
    run(database, svc.update_node, a.admin(), uuid.UUID(one_two["id"]), {"weight": "50"})
    run(database, svc.publish, a.admin(), fid, 1)
    with pytest.raises(FrameworkConflict):
        run(database, svc.add_node, a.admin(), fid, {"code": "2", "title_ar": "ج",
                                                     "kind": "محور", "weight": 0})  # fmt: skip
    v2 = run(database, svc.new_version, a.admin(), fid)
    assert (v2["version_no"], v2["status"], v2["origin"]) == (2, "draft", "copy")
    with pytest.raises(FrameworkConflict) as info:
        run(database, svc.new_version, a.admin(), fid)
    assert info.value.code == "draft_exists"
    v2_doc = run(database, svc.version, a.admin(), fid, 2)
    by = {n["code"]: n for n in v2_doc["nodes"]}
    run(database, svc.update_node, a.admin(), uuid.UUID(by["1.1"]["id"]),
        {"weight": "70", "title_ar": "أ معدّل"})  # fmt: skip
    run(database, svc.update_node, a.admin(), uuid.UUID(by["1.2"]["id"]), {"weight": "30"})
    run(database, svc.add_node, a.admin(), fid, {"code": "1.2.1", "title_ar": "فرعي",
                                                 "kind": "معيار فرعي", "parent_code": "1.2",
                                                 "weight": 100})  # fmt: skip
    rubric = {"levels": [{"code": "L1", "label_ar": "ناشئ", "score": "1"}]}
    assert run(database, svc.set_rubric, a.admin(), fid, rubric)["levels"][0]["label_ar"] == "ناشئ"
    d = run(database, svc.diff, a.admin(), fid, 1, 2)
    assert [n["code"] for n in d["added"]] == ["1.2.1"] and d["removed"] == []
    assert d["weight_changes"] == [{"code": "1.1", "from": "50", "to": "70"},
                                   {"code": "1.2", "from": "50", "to": "30"}]  # fmt: skip
    assert d["changed"][0]["fields"] == ["title_ar", "weight"] and d["rubric_changed"] is True
    run(database, svc.publish, a.admin(), fid, 2)
    first = run(database, svc.get, a.admin(), fid)["versions"]
    assert [(v["version_no"], v["status"]) for v in first] == [(1, "published"), (2, "published")]
    assert first[0]["content_sha256"] != first[1]["content_sha256"]
    assert len(audits(database, a, "framework.draft_updated")) == 8
    assert len(audits(database, a, "framework.version_created")) == 1
    assert [d for _, d in audits(database, a, "framework.created")] == [
        {"code": "NV", "framework_type": "internal_award"}]  # fmt: skip


def test_draft_edits_are_checked(database, tmp_path, orgs):
    a, _ = orgs
    svc = service(tmp_path)
    fid = uuid.UUID(run(database, svc.create, a.admin(), "ED", "custom", "مخصص")["framework"]["id"])
    for body, message in (
        ({"code": "1", "title_ar": "أ", "kind": "فصل", "weight": "100"}, "الطلب: النوع «فصل»"),
        ({"code": "1-x", "title_ar": "أ", "kind": "معيار", "weight": "100"}, "الطلب: الرمز «1-x»"),
        ({"code": "1", "title_ar": "أ", "kind": "معيار", "parent_code": "Z", "weight": "1"},
         "البنود: رمز الأصل Z غير موجود"),
    ):  # fmt: skip
        with pytest.raises(FrameworkInvalid) as info:
            run(database, svc.add_node, a.admin(), fid, body)
        assert info.value.errors[0]["message"].startswith(message), info.value.errors
    run(database, svc.add_node, a.admin(), fid, {"code": "1", "title_ar": "أ", "kind": "محور",
                                                 "weight": 100})  # fmt: skip
    child = run(database, svc.add_node, a.admin(), fid, {"code": "1.1", "title_ar": "ب",
                "kind": "معيار", "parent_code": "1", "weight": 100})  # fmt: skip
    parent = run(database, svc.version, a.admin(), fid, 1)["nodes"][0]
    with pytest.raises(FrameworkConflict) as info:
        run(database, svc.delete_node, a.admin(), uuid.UUID(parent["id"]))
    assert info.value.code == "has_children"
    with pytest.raises(FrameworkInvalid):  # دورة: الأصل تحت ابنه
        run(database, svc.update_node, a.admin(), uuid.UUID(parent["id"]), {"parent_code": "1.1"})
    with pytest.raises(FrameworkConflict) as info:
        run(database, svc.review_node, a.admin(), uuid.UUID(child["id"]))
    assert info.value.code == "not_pending"
    with pytest.raises(FrameworkInvalid) as info:
        run(database, svc.set_rubric, a.admin(), fid, {"bands": [{"code": "x"}]})
    assert info.value.errors[0]["code"] == "invalid_rubric"
    with pytest.raises(FrameworkInvalid) as info:
        run(database, svc.set_rubric, a.admin(), fid, {"caps": [{"by": "A", "capped": "B"}]})
    assert info.value.errors[0]["code"] == "unknown_attribute"
    assert run(database, svc.set_rubric, a.admin(), fid, {}) is None
    run(database, svc.delete_node, a.admin(), uuid.UUID(child["id"]))
    assert [n["code"] for n in run(database, svc.version, a.admin(), fid, 1)["nodes"]] == ["1"]
    with pytest.raises(FrameworkConflict) as info:
        run(database, svc.create, a.admin(), "ED", "custom", "مكرر")
    assert info.value.code == "code_taken"
    with pytest.raises(FrameworkInvalid) as info:
        run(database, svc.create, a.admin(), "bad code", "رتبة", "")
    assert {e["code"] for e in info.value.errors} == {"invalid_fcode", "invalid_type",
                                                      "invalid_name"}  # fmt: skip
    with pytest.raises(FrameworkInvalid) as info:
        run(database, svc.publish, a.admin(), uuid.UUID(run(database, svc.create, a.admin(), "EM",
            "custom", "فارغ")["framework"]["id"]), 1)  # fmt: skip
    assert info.value.errors[0]["code"] == "empty"


def test_star_rating_requires_a_star_scale(database, tmp_path, orgs):
    a, _ = orgs
    svc = service(tmp_path)
    rows = f.minimal_rows("ST", "تصنيف نجوم")
    with pytest.raises(FrameworkInvalid) as info:
        run(database, svc.import_xlsx, a.admin(), f.xlsx(rows), "s.xlsx")
    assert info.value.errors[0]["code"] == "star_scale_required"
    rows["النجوم"] = f.STAR_ROWS
    fid = uuid.UUID(run(database, svc.import_xlsx, a.admin(), f.xlsx(rows), "s.xlsx")
                    ["framework_id"])  # fmt: skip
    run(database, svc.publish, a.admin(), fid, 1)
    node = run(database, svc.version, a.admin(), fid, 1)["nodes"][1]
    assert node["star_scale"]["max_stars"] == 5
    validate("framework-criterion", contract_view(node))


def test_import_errors_are_arabic_and_all_or_nothing(database, tmp_path, orgs, proposed_audit):
    a, _ = orgs
    svc = service(tmp_path)
    rows = f.abu_dhabi_rows("BAD")
    rows["البنود"][1][5] = "60"
    rows["البنود"][2][3] = "فصل"
    with pytest.raises(FrameworkInvalid) as info:
        run(database, svc.import_xlsx, a.admin(), f.xlsx(rows), "bad.xlsx")
    assert info.value.errors[0]["message"].startswith("البنود، السطر 3: النوع «فصل»")
    rows["البنود"][2][3] = "محور"
    with pytest.raises(FrameworkInvalid) as info:
        run(database, svc.import_xlsx, a.admin(), f.xlsx(rows), "bad.xlsx")
    assert info.value.errors == [
        {
            "sheet": "البنود",
            "line": 2,
            "code": "weights_sum",
            "message": "البنود، السطر 2: مجموع أوزان المستوى الأعلى 90 لا 100",
        }
    ]
    with pytest.raises(FileRejected) as rejected:
        run(database, svc.import_xlsx, a.admin(), f.xlsx(), "منظومة.csv")
    assert rejected.value.code == "extension_mismatch"
    run(database, svc.import_xlsx, a.admin(), f.xlsx(f.minimal_rows("TY")), "t.xlsx")
    with pytest.raises(FrameworkInvalid) as info:
        run(database, svc.import_xlsx, a.admin(), f.xlsx(f.minimal_rows("TY", "جائزة")), "t.xlsx")
    assert info.value.errors[0]["code"] == "type_mismatch"
    small = FrameworkSettings(8, 1, 100, 10)
    many = f.abu_dhabi_rows("MANY")
    for row in many["البنود"][1:4]:
        row[3] = "؟"
    svc_small = FrameworkService(svc.files, small, clock=lambda: T0)
    with pytest.raises(FrameworkInvalid) as info:
        run(database, svc_small.import_xlsx, a.admin(), f.xlsx(many), "m.xlsx")
    assert (info.value.total, len(info.value.errors)) == (3, 1)
    with database.app_scope(a.id) as conn:
        codes = [r[0] for r in conn.execute("SELECT code FROM framework.frameworks").fetchall()]
    assert codes == ["TY"]
    rejected_rows = audits(database, a, "framework.import_rejected")
    assert [d["code"] for _, d in rejected_rows] == ["invalid_rows", "invalid_rows",
                                                     "extension_mismatch", "invalid_rows",
                                                     "invalid_rows"]  # fmt: skip
    assert all(o == "failure" and "sha256" in d for o, d in rejected_rows)


def test_reimport_replaces_the_draft_and_opens_versions(database, tmp_path, orgs):
    a, _ = orgs
    svc = service(tmp_path)
    first = run(database, svc.import_xlsx, a.admin(), f.xlsx(f.minimal_rows("RI", "جائزة")),
                "r.xlsx")  # fmt: skip
    again = run(database, svc.import_xlsx, a.admin(), f.xlsx(f.abu_dhabi_rows("RI")), "r.xlsx")
    assert first["version"]["id"] == again["version"]["id"] and again["nodes"] == 40
    fid = uuid.UUID(first["framework_id"])
    run(database, svc.publish, a.admin(), fid, 1)
    third = run(
        database, svc.import_xlsx, a.admin(), f.xlsx(f.minimal_rows("RI", "جائزة")), "r.xlsx"
    )
    assert third["version"]["version_no"] == 2
    assert len(run(database, svc.diff, a.admin(), fid, 1, 2)["removed"]) == 37


def test_cross_tenant_isolation(database, tmp_path, orgs):
    a, b = orgs
    svc = service(tmp_path)
    fid = uuid.UUID(run(database, svc.import_xlsx, a.admin(), f.xlsx(), "x.xlsx")["framework_id"])
    node = run(database, svc.version, a.admin(), fid, 1)["nodes"][0]
    assert run(database, svc.frameworks, b.admin()) == []
    for call in (
        lambda: run(database, svc.get, b.admin(), fid),
        lambda: run(database, svc.version, b.admin(), fid, 1),
        lambda: run(database, svc.criterion, b.admin(), fid, 1, "1.1"),
        lambda: run(database, svc.diff, b.admin(), fid, 1, 1),
        lambda: run(database, svc.publish, b.admin(), fid, 1),
        lambda: run(database, svc.update_node, b.admin(), uuid.UUID(node["id"]), {"weight": 1}),
        lambda: run(database, svc.delete_node, b.admin(), uuid.UUID(node["id"])),
        lambda: run(database, svc.new_version, b.admin(), fid),
    ):  # fmt: skip
        with pytest.raises(FrameworkNotFound):
            call()
    with database.app_scope(b.id) as conn:
        for table in ("frameworks", "versions", "nodes"):
            assert conn.execute(f"SELECT count(*) FROM framework.{table}").fetchone()[0] == 0  # noqa: S608
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("INSERT INTO framework.frameworks (tenant_id, id, code, framework_type,"
                         " created_by, created_at) VALUES (%s, gen_random_uuid(), 'X', 'custom',"
                         " gen_random_uuid(), now())", (a.id,))  # fmt: skip
    # الرمز نفسه في مستأجر آخر إطار مستقل
    other = run(database, svc.import_xlsx, b.admin(), f.xlsx(), "x.xlsx")
    assert other["framework_id"] != str(fid)


def test_criterion_scope_reads_its_criterion_only(database, tmp_path, orgs):
    a, _ = orgs
    svc = service(tmp_path)
    fid = uuid.UUID(run(database, svc.import_xlsx, a.admin(), f.xlsx(), "x.xlsx")["framework_id"])
    from app.policy.api import Scope, ScopeKind

    owner = Subject(uuid.uuid4(), a.id, frozenset({Grant(Role.CRITERION_OWNER,
                    Scope(ScopeKind.CRITERION, "1.2"))}), a.admin().license_state)  # fmt: skip
    found = run(database, svc.criterion, owner, fid, 1, "1.2.1")
    assert found["criterion"] == "1.2" and [n["code"] for n in found["nodes"]] == ["1.2.1"]
    assert [n["code"] for n in run(database, svc.criterion, owner, fid, 1, "1.2")["nodes"]] == [
        "1.2", "1.2.1", "1.2.2"]  # fmt: skip
    for code in ("1.3", "1", "2.1", "nope"):
        with pytest.raises(PermissionDenied):
            run(database, svc.criterion, owner, fid, 1, code)
    with pytest.raises(PermissionDenied):
        run(database, svc.version, owner, fid, 1)
    with pytest.raises(FrameworkNotFound):
        run(database, svc.criterion, a.admin(), fid, 1, "nope")


def test_document_import_is_llm_assisted_and_needs_review(database, tmp_path, orgs,
                                                         proposed_audit):  # fmt: skip
    a, _ = orgs
    fake = FakeExtractor()
    svc = service(tmp_path, fake)
    fid = uuid.UUID(
        run(database, svc.create, a.admin(), "DOC", "award", "جائزة")["framework"]["id"]
    )
    out = run(database, svc.extract_document, a.admin(), fid,
              docx(["المحور المستخرج", "معيار مستخرج"]), "دليل.docx", "confidential")  # fmt: skip
    assert out["llm_assisted"] is True and out["review_pending"] == 3
    assert fake.calls[0][0] == "المحور المستخرج\nمعيار مستخرج"
    assert fake.calls[0][1:3] == ("award", "confidential")
    doc = run(database, svc.version, a.admin(), fid, 1)
    assert doc["version"]["llm_assisted"] is True and doc["version"]["origin"] == "document"
    assert all(n["llm_assisted"] and n["review_status"] == "pending" for n in doc["nodes"])
    assert {e["code"] for e in doc["publish_issues"]} == {"weights_sum", "review_pending"}
    with pytest.raises(FrameworkInvalid):
        run(database, svc.publish, a.admin(), fid, 1)
    with database.app_scope(a.id) as conn, pytest.raises(psycopg.errors.RestrictViolation):
        conn.execute("UPDATE framework.versions SET status = 'published', published_by = %s,"
                     " published_at = now(), content_sha256 = repeat('a', 64)"
                     " WHERE framework_id = %s", (a.admin_id, fid))  # fmt: skip
    by = {n["code"]: n for n in doc["nodes"]}
    run(database, svc.update_node, a.admin(), uuid.UUID(by["1.2"]["id"]), {"weight": "40"})
    edited = run(database, svc.version, a.admin(), fid, 1)
    assert next(n for n in edited["nodes"] if n["code"] == "1.2")["review_status"] == "pending"
    for node in doc["nodes"][:2]:
        reviewed = run(database, svc.review_node, a.admin(), uuid.UUID(node["id"]))
        assert reviewed["review_status"] == "accepted" and reviewed["llm_assisted"] is True
    with pytest.raises(FrameworkInvalid) as info:
        run(database, svc.publish, a.admin(), fid, 1)
    assert [e["code"] for e in info.value.errors] == ["review_pending"]
    run(database, svc.review_node, a.admin(), uuid.UUID(by["1.2"]["id"]))
    assert run(database, svc.publish, a.admin(), fid, 1)["status"] == "published"
    ((_, details),) = audits(database, a, "framework.extracted")
    assert details["nodes"] == 3 and details["invocation_id"]
    assert len(audits(database, a, "framework.node_reviewed")) == 3
    # مسودة فيها بنود لا يمحوها الاستخراج
    run(database, svc.new_version, a.admin(), fid)
    with pytest.raises(FrameworkConflict) as info:
        run(database, svc.extract_document, a.admin(), fid, docx(["نص"]), "d.docx")
    assert info.value.code == "draft_not_empty"


def test_document_import_refusals(database, tmp_path, orgs):
    a, _ = orgs
    fid_of = lambda svc, code: uuid.UUID(run(database, svc.create, a.admin(), code, "methodology",  # noqa: E731
                                             "منهجية")["framework"]["id"])  # fmt: skip
    plain = service(tmp_path)
    fid = fid_of(plain, "D0")
    with pytest.raises(ExtractionUnavailable):
        run(database, plain.extract_document, a.admin(), fid, docx(["x"]), "d.docx")
    svc = service(tmp_path, FakeExtractor(status="pending"))
    with pytest.raises(ExtractionPending) as pending:
        run(database, svc.extract_document, a.admin(), fid, docx(["x"]), "d.docx")
    assert pending.value.retry_after == T0
    with pytest.raises(FileRejected) as rejected:
        run(database, svc.extract_document, a.admin(), fid, f.xlsx(), "x.xlsx")
    assert rejected.value.code == "unsupported_type"
    with pytest.raises(FrameworkInvalid) as info:
        run(database, svc.extract_document, a.admin(), fid, docx(["x"]), "d.docx", "secretish")
    assert info.value.errors[0]["code"] == "invalid_classification"
    tiny = FrameworkService(svc.files, FrameworkSettings(8, 10, 5, 10), svc.extractor)
    with pytest.raises(FrameworkInvalid) as info:
        run(database, tiny.extract_document, a.admin(), fid, docx(["نص طويل جداً"]), "d.docx")
    assert info.value.errors[0]["code"] == "document_too_long"
    for text, code in (("ليس JSON", "unreadable_proposal"),
                       ('{"nodes": []}', "unreadable_proposal"),
                       ('{"nodes": [{"code": "1", "kind": "x", "title_ar": "أ"}, 5]}',
                        "invalid_kind"),
                       ('{"nodes": [{"code": "1.1", "kind": "معيار", "title_ar": "أ",'
                        ' "parent_code": "9"}]}', "unknown_parent")):  # fmt: skip
        bad = service(tmp_path, FakeExtractor(text=text))
        with pytest.raises(FrameworkInvalid) as info:
            run(database, bad.extract_document, a.admin(), fid, docx(["x"]), "d.docx")
        assert info.value.errors[0]["code"] == code
        assert info.value.errors[0]["sheet"] == "مقترح النموذج"
    item = FakeExtractor(text='{"nodes": [{"code": "1", "kind": "x", "title_ar": "أ"}, 5]}')
    with pytest.raises(FrameworkInvalid) as info:
        run(database, service(tmp_path, item).extract_document, a.admin(), fid, docx(["x"]),
            "d.docx")  # fmt: skip
    assert [e["code"] for e in info.value.errors] == ["invalid_kind", "invalid_item"]
    with database.app_scope(a.id) as conn:  # لم يُكتب شيء
        assert conn.execute("SELECT count(*) FROM framework.nodes").fetchone()[0] == 0
    reader = Subject(uuid.uuid4(), a.id, frozenset({Grant(Role.REVIEWER)}),
                     a.admin().license_state)  # fmt: skip
    with pytest.raises(PermissionDenied):
        run(database, svc.extract_document, reader, fid, docx(["x"]), "d.docx")


def test_gateway_extractor_calls_the_model_gateway():
    calls = []

    class Gateway:
        def generate(self, task_type, messages, max_tokens, data_classification, register, *, ctx):
            calls.append((task_type, messages, max_tokens, data_classification, register, ctx))
            from app.model_gateway.api import GenerationResult

            return GenerationResult("generated", '{"nodes": []}', (), invocation_id=uuid.uuid4())

    tenant = uuid.uuid4()
    proposal = GatewayExtractor(Gateway(), 123).propose("نص", "award", "internal", tenant)
    assert proposal.status == "generated" and proposal.text == '{"nodes": []}'
    task, messages, tokens, classification, register, ctx = calls[0]
    assert (task, tokens, classification, register) == (TASK_TYPE, 123, "internal", None)
    assert messages[0]["role"] == "system" and "حرفياً" in messages[0]["content"]
    assert messages[1]["content"].endswith("نص") and ctx.tenant_id == tenant
    assert gateway_ready() is (TASK_TYPE in load_schema("model-invocation")["properties"]
                               ["task_type"]["enum"])  # fmt: skip


def test_unwired_audit_actions_are_not_written(database, tmp_path, orgs):
    a, _ = orgs
    svc = service(tmp_path)
    run(database, svc.import_xlsx, a.admin(), f.xlsx(f.minimal_rows("UW")), "u.xlsx")
    for action in PROPOSED_ACTIONS:
        assert len(audits(database, a, action)) == (1 if audit_wired(action) and action in (
            "framework.created", "framework.imported") else 0)  # fmt: skip


def test_settings_must_be_positive():
    with pytest.raises(ValueError, match="موجبة"):
        FrameworkSettings(0, 1, 1, 1)
