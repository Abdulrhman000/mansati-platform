# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-113 على PostgreSQL حقيقي (C8؛ A1، DS-10.R019، DS-10.R021، DS-12.R006): الملفات الثلاثة من
سجلاتها الفعلية، والرفض ببنوده، ومصفوفة الصلاحيات (دور × عملية × نطاق)، والعزل، والرخصة، والتدقيق
بلا محتوى، والحجب قبل العقد. كل ملف يُفتح ويُقرأ XML نفسه."""

from __future__ import annotations

import hashlib
import io
import itertools
import json
import uuid
import zipfile
from dataclasses import replace

import pytest
from fastapi.testclient import TestClient
from lxml import etree

from app.commercial.api import LicenseState
from app.drafting.api import MarketNotSet
from app.evidence.api import LedgerLookup
from app.framework.api import published
from app.identity import routes
from app.identity.api import TenantMarkets
from app.main import create_app
from app.policy.api import PermissionDenied, Role
from app.reports.export import service as module
from app.reports.export import texts
from app.reports.export.check import read_xlsx
from app.reports.export.docx import W
from app.reports.export.service import ExportRefused, ExportService, Ports
from tests.drafting_helpers import drafting
from tests.evidence_helpers import T0, audits, person
from tests.integration.test_conflicts_pg import clash, series
from tests.integration.test_drafting_pg import (  # noqa: F401
    SCOPES,
    decide,
    draft_id,
    drafted,
    owner,
    reviewer,
    world,
)
from tests.integration.test_evidence_cont_pg import publish_next
from tests.integration.test_evidence_pg import approved, run
from tests.integration.test_framework_pg import service as framework_service
from tests.integration.test_gap_engine_pg import detect, kpi
from tests.integration.test_organization_api_pg import Licensing
from tests.integration.test_sourced_weights_pg import iso
from tests.proposed_contracts import export_contracts, without_export_contracts  # noqa: F401

SPDX = "application/vnd.openxmlformats-officedocument"


@pytest.fixture(autouse=True)
def _wired(request):
    if "without_export_contracts" not in request.fixturenames:
        request.getfixturevalue("export_contracts")


def exporter(database, world):
    lookup = LedgerLookup(database.app_conn)
    ports = Ports(drafting(database, world)[0], world["svc"], world["gaps"], lookup,
                  TenantMarkets(database.app))  # fmt: skip
    return ExportService(ports, clock=lambda: T0)


def export(database, world, kind="drafts", who=None, framework=None, **body):
    fmt = "xlsx" if kind == "gaps" else "docx"
    fid = framework or world["framework_id"]
    return run(database, getattr(exporter(database, world), kind), who or owner(world), fid,
               {"format": fmt, **body}, "10.0.0.9")  # fmt: skip


def refusal(database, world, kind="drafts", **kw):
    with pytest.raises(ExportRefused) as err:
        export(database, world, kind, **kw)
    return err.value


def approved_draft(database, world, code="1.1.1"):
    service, view, _ = drafted(database, world, code=code)
    assert view["draft"]["status"] == "awaiting_review", view["draft"]["gate_findings"]
    decide(database, service, reviewer(world), view)
    return view


def lines(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        root = etree.fromstring(archive.read("word/document.xml"))
    return ["".join(t.text or "" for t in p.iter(f"{{{W}}}t")) for p in root.iter(f"{{{W}}}p")]


# --- المسودات (أ) ---


def test_approved_drafts_are_exported_with_their_evidence_annex(database, world):
    item = kpi(database, world, {"2024": "82", "2025": "85"}, code="1.1.1")["evidence_id"]
    approved_draft(database, world)
    file = export(database, world)
    assert file.data == export(database, world).data  # المدخلات نفسها تعطي البايتات نفسها
    assert file.sha256 == hashlib.sha256(file.data).hexdigest()
    text = lines(file.data)
    [cited] = [t for t in text if "85" in t and "[EV-" in t]
    assert any(t.startswith(texts.CLAIM_EVIDENCE) for t in text)
    label = cited.split("[")[1].split("]")[0]
    row = text.index(label)
    assert text[row + 1] == str(item)  # الملحق: المرجع ثم معرّف الدليل
    assert text[row + 4].startswith("المصدر: EV-")
    listed = run(database, world["svc"].list_items, owner(world), {})["items"]
    [sha] = [i["evidence"]["file"]["sha256"] for i in listed if i["evidence"]["file"]]
    assert sha in text  # بصمة ملف مصدر المؤشر
    assert texts.NO_DRAFT in text and texts.CLASSIFICATION in text


def test_the_export_event_has_counts_and_the_hash_but_no_content(database, world):
    approved(database, world)
    approved_draft(database, world)
    file = export(database, world)
    [event] = audits(database, world["org"], "export.generated")
    assert event[0] == "success" and event[2] == str(world["framework_id"])
    assert event[1] == {
        "kind": "drafts", "format": "docx", "version_no": 1, "partial": False,
        "sha256": file.sha256, "size_bytes": len(file.data), "classification": "confidential",
        "counts": {"drafts": 1, "evidence": 1},
    }  # fmt: skip


def test_an_unapproved_draft_refuses_the_whole_file(database, world):
    approved(database, world)
    approved(database, world, code="1.2.1")
    approved_draft(database, world)
    _, pending, _ = drafted(database, world, code="1.2.1")
    error = refusal(database, world)
    assert error.code == "drafts_not_exportable"
    assert error.items == [{"draft_id": pending["draft"]["id"], "node_code": "1.2.1",
                            "code": "not_approved",
                            "message_ar": "المسودة لم يعتمدها إنسان"}]  # fmt: skip
    assert audits(database, world["org"], "export.generated") == []


def test_no_drafts_is_a_refusal_not_an_empty_file(database, world):
    assert refusal(database, world).code == "no_drafts"


def test_an_invalidated_draft_is_refused_even_if_approved(database, world):
    approved(database, world)
    approved_draft(database, world)
    with database.app_scope(world["org"].id) as conn:
        from app.audit.api import Actor
        from app.drafting.service import invalidate

        invalidate(conn, world["org"].id, Actor(type="user", id=str(uuid.uuid4())), "ae", "sa")
    assert [i["code"] for i in refusal(database, world).items] == ["invalidated"]


def test_changed_evidence_refuses_the_draft(database, world):
    from tests.integration.test_drafting_pg import replace_evidence

    item = approved(database, world)
    approved_draft(database, world)
    replace_evidence(database, world, item)
    assert {i["code"] for i in refusal(database, world).items} == {"evidence_changed"}


def test_an_unresolved_conflict_refuses_the_draft(database, world):
    series(database, world, {"2025": "85"})
    approved_draft(database, world)
    series(database, world, {"2025": "80"}, code="1.2.1")
    assert "unresolved_conflict" in {i["code"] for i in refusal(database, world).items}


def test_a_new_framework_version_refuses_the_old_draft(database, world, tmp_path):
    approved(database, world)
    view = approved_draft(database, world)
    publish_next(database, world, tmp_path)
    error = refusal(database, world, draft_ids=[draft_id(view)])
    assert "framework_changed" in {i["code"] for i in error.items}
    assert refusal(database, world).code == "no_drafts"  # لا مسودة على النسخة الجديدة


def test_a_draft_of_another_framework_and_a_repeated_node_are_refused(database, world, tmp_path):
    approved(database, world)
    first, second = approved_draft(database, world), approved_draft(database, world)
    ids = [draft_id(first), draft_id(second)]
    assert {i["code"] for i in refusal(database, world, draft_ids=ids).items} == {"duplicate_node"}
    other = iso(database, framework_service(tmp_path), world["org"])
    error = refusal(database, world, draft_ids=ids[:1], framework=other)
    assert [i["code"] for i in error.items] == ["other_framework"]


def test_a_number_that_lost_its_support_is_refused_by_the_gates(database, world, monkeypatch):
    kpi(database, world, {"2025": "85"}, code="1.1.1")
    approved_draft(database, world)
    from app.drafting import service as drafts

    real = drafts.assess

    for status, code in (("provenance_failed", "number_without_evidence"),
                         ("gate_failed", "gates_failed")):  # fmt: skip
        with monkeypatch.context() as m:
            m.setattr(drafts, "assess",
                      lambda *a, s=status, **kw: replace(real(*a, **kw), status=s))  # fmt: skip
            assert [i["code"] for i in refusal(database, world).items] == [code]


def test_the_produced_file_is_checked_before_delivery(database, world, monkeypatch):
    approved(database, world)
    approved_draft(database, world)
    real = module.content.drafts

    def broken(header, nodes, sections, annex):
        sections = [{**s, "text_ar": s["text_ar"] + "\nزاد العدد إلى 77."} for s in sections]
        return real(header, nodes, sections, annex)

    monkeypatch.setattr(module.content, "drafts", broken)
    error = refusal(database, world)
    assert error.code == "file_check_failed"
    assert error.items == [{"code": "number_without_evidence", "text": "زاد العدد إلى 77.",
                            "message_ar": "رقم في الملف بلا دليل معتمد يسنده"}]  # fmt: skip
    assert audits(database, world["org"], "export.generated") == []


# --- الفجوات (ب) ---


def test_the_gap_workbook_matches_the_run(database, world):
    item = approved(database, world)
    kpi(database, world, {"2025": "85"})
    view = detect(database, world)
    file = export(database, world, "gaps")
    assert file.data == export(database, world, "gaps").data
    sheets = read_xlsx(file.data)
    assert len(sheets[texts.SHEET_GAPS]) == len(view["gaps"]) + 1
    totals = {r[0].text: r[1] for r in sheets[texts.SHEET_SUMMARY] if len(r) > 1}
    assert totals["عدد الفجوات"].formula and totals["عدد الفجوات"].raw == str(len(view["gaps"]))
    assert totals["بنود مغطاة"].raw == str(view["coverage_summary"]["covered_criteria"])
    evidence = {r[0].text: [c.text for c in r] for r in sheets[texts.SHEET_EVIDENCE][1:]}
    assert str(item) in evidence and any(len(c) == 64 for c in evidence[str(item)])
    assert len(evidence) == 3  # الملفان والمؤشر
    [event] = audits(database, world["org"], "export.generated")[:1]
    assert event[1]["counts"] == {"gaps": len(view["gaps"]), "evidence": 3}


def test_a_missing_or_outdated_run_is_refused(database, world, tmp_path):
    with pytest.raises(module.ExportNotFound):
        export(database, world, "gaps")
    detect(database, world)
    publish_next(database, world, tmp_path)
    assert refusal(database, world, "gaps").code == "gap_run_outdated"


def test_a_conflict_after_the_run_refuses_the_workbook(database, world):
    series(database, world, {"2025": "85"})
    detect(database, world)
    series(database, world, {"2025": "80"}, code="1.2.1")
    assert refusal(database, world, "gaps").code == "gap_run_outdated"


def test_disputed_evidence_is_not_listed(database, world):
    (_, first, _), (_, second, _) = clash(database, world)
    detect(database, world)
    rows = read_xlsx(export(database, world, "gaps").data)[texts.SHEET_EVIDENCE]
    assert not {str(first), str(second)} & {r[0].text for r in rows}


def test_a_criterion_scope_sees_its_criterion_only(database, world):
    approved(database, world)
    other = approved(database, world, code="1.2.1")
    detect(database, world)
    file = export(database, world, "gaps", owner(world, SCOPES["criterion"]))
    sheets = read_xlsx(file.data)
    shown = {r[0].text for r in sheets[texts.SHEET_COVERAGE][1:]}
    assert shown and all(c.startswith("1.1") for c in shown)
    assert str(other) not in {r[0].text for r in sheets[texts.SHEET_EVIDENCE]}
    assert audits(database, world["org"], "export.generated")[0][1]["partial"] is True


# --- تقرير التدقيق (ج) ---


@pytest.fixture
def standard(database, world, tmp_path):
    """معيار أيزو منشور ودليل معتمد على بنده، في عالم المستأجر نفسه."""
    fid = iso(database, framework_service(tmp_path), world["org"])
    with database.app_scope(world["org"].id) as conn:
        nodes = {n.code: n for n in published(conn, fid)}
    inside = {**world, "framework_id": fid, "nodes": nodes}
    return {**inside, "item": approved(database, inside, code="4.1")}


def finding(item, **kw):
    return {"clause_code": "4.1", "category": "B", "statement_ar": "لم توثق الجهة سياقها",
            "evidence_item_ids": [item], "cause_ar": "لا مسؤول عن الوثيقة",
            "correction_ar": "وُثق السياق", "corrective_action_ar": "تعيين مسؤول للوثيقة",
            "due_on": T0.date(), "closed_on": None, **kw}  # fmt: skip


def report(database, standard, *findings, **kw):
    return export(database, standard, "audit_report", report_date=T0.date(),
                  findings=list(findings), **kw)  # fmt: skip


def test_the_audit_report_states_findings_without_a_score(database, standard):
    file = report(database, standard, finding(standard["item"]))
    text = lines(file.data)
    assert "B: ملاحظة فرعية" in text and "[EV-1]" in text and str(standard["item"]) in text
    assert texts.REPORT_NOTE in text and not any("%" in t for t in text)
    assert any(t.startswith("iso-9001") for t in text)  # المرجع بمعرّفه، لا نصه ولا ملفه
    [event] = audits(database, standard["org"], "export.generated")
    assert event[1]["counts"] == {"findings": 1, "evidence": 1, "findings_a": 0, "findings_b": 1,
                                  "findings_c": 0}  # fmt: skip


@pytest.mark.parametrize(("change", "code"), [
    ({"statement_ar": "بلغت النسبة 40% من السجلات"}, "percentage_in_report"),
    ({"cause_ar": "أربعون في المئة من السجلات"}, "percentage_in_report"),
    ({"statement_ar": "غابت 7 سجلات"}, "PC-001"),
])  # fmt: skip
def test_numbers_and_percentages_in_findings_are_refused(database, standard, change, code):
    with pytest.raises(ExportRefused) as err:
        report(database, standard, finding(standard["item"], **change))
    assert err.value.code == "findings_not_exportable"
    assert code in {i["code"] for i in err.value.items}


def test_a_cited_number_from_a_file_is_accepted(database, standard):
    item = standard["item"]
    file = report(database, standard, finding(item, statement_ar=f"غابت 7 سجلات [[EV:{item}]]"))
    assert "غابت 7 سجلات [EV-1]" in lines(file.data)


def test_findings_need_usable_evidence_of_the_same_standard(database, world, standard):
    outside = approved(database, world)
    cases = {outside: "other_framework", uuid.uuid4(): "evidence_not_found"}
    for item, code in cases.items():
        with pytest.raises(ExportRefused) as err:
            report(database, standard, finding(item))
        assert (err.value.code, err.value.items[0]["code"]) == ("evidence_not_usable", code)


def test_invalid_findings_and_a_scored_framework(database, world, standard):
    item = standard["item"]
    for change, code in (({"clause_code": "99"}, "unknown_clause"),
                         ({"closed_on": T0.date().replace(year=2027)}, "closed_after_report"),
                         ({"cause_ar": "  "}, "empty_text")):  # fmt: skip
        with pytest.raises(module.ExportInvalid) as err:
            report(database, standard, finding(item, **change))
        assert err.value.code == code
    with pytest.raises(ExportRefused) as refused:
        report(database, world)
    assert refused.value.code == "not_iso_standard"


def test_a_tenant_without_a_market_cannot_export_findings(database, standard, monkeypatch):
    def unset(*args):
        raise MarketNotSet("سوق المستأجر غير مضبوط")

    monkeypatch.setattr(module, "run_gates", unset)
    with pytest.raises(ExportRefused) as err:
        report(database, standard, finding(standard["item"]))
    assert err.value.code == "market_not_set"


# --- الواجهة: المصفوفة والعزل والرخصة والحجب ---

KINDS = ("drafts", "gaps", "audit-report")


@pytest.fixture
def http(database, world):
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = Licensing()
    app.state.exports = exporter(database, world)
    return TestClient(app, base_url="https://testserver")


def _as(http, subject):
    http.app.dependency_overrides[routes.current_subject] = lambda: subject


def post(http, fid, kind, **body):
    if kind == "audit-report":
        body = {"report_date": "2026-12-12", "findings": [], **body}
    return http.post(f"/frameworks/{fid}/exports/{kind}", json=json.loads(json.dumps(body)))


@pytest.mark.parametrize(("role", "scope"), list(itertools.product([None, *Role], SCOPES)))
def test_permission_matrix(database, world, tmp_path, http, role, scope):
    approved(database, world)
    approved_draft(database, world)
    detect(database, world)
    other = iso(database, framework_service(tmp_path), world["org"])
    _as(http, person(world["org"], role, SCOPES[scope]))
    may = role in (Role.CRITERION_OWNER, Role.REVIEWER)
    for kind in KINDS:
        response = post(http, other if kind == "audit-report" else world["framework_id"], kind)
        if may and (scope == "tenant" or scope == "criterion" and kind != "audit-report"):
            assert response.status_code == 200, (kind, response.text)
        elif may and scope == "other_criterion" and kind == "drafts":
            assert response.json()["detail"]["code"] == "no_drafts"  # نطاقه بلا مسودات
        elif may and scope == "other_criterion" and kind == "gaps":
            assert response.status_code == 200 and b"1.1.1" not in response.content
        else:
            assert response.status_code == 403, (kind, response.text)


def test_the_response_carries_the_file_its_hash_and_its_class(database, world, http):
    approved(database, world)
    approved_draft(database, world)
    _as(http, owner(world))
    response = post(http, world["framework_id"], "drafts")
    assert response.headers["content-type"].startswith(SPDX)
    assert response.headers["x-content-sha256"] == hashlib.sha256(response.content).hexdigest()
    assert response.headers["x-data-classification"] == "confidential"
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["content-disposition"].endswith('-v1.docx"')


def test_a_draft_outside_the_scope_is_refused(database, world):
    approved(database, world)
    view = approved_draft(database, world)
    with pytest.raises(PermissionDenied):
        export(database, world, who=owner(world, SCOPES["other_criterion"]),
               draft_ids=[draft_id(view)])  # fmt: skip


def test_another_tenant_finds_nothing(database, world, http):
    approved(database, world)
    view = approved_draft(database, world)
    _as(http, person(world["other"], Role.REVIEWER))
    for kind in KINDS:
        assert post(http, world["framework_id"], kind).status_code == 404
    _as(http, person(world["other"], None))
    assert post(http, world["framework_id"], "drafts").status_code == 403  # المنع قبل الوجود
    _as(http, owner(world))
    missing = post(http, world["framework_id"], "drafts", draft_ids=[str(uuid.uuid4())])
    assert missing.status_code == 404 and view


@pytest.mark.parametrize(("state", "status"), [
    (LicenseState.EXPIRED, 200), (LicenseState.INVALID, 403)])  # fmt: skip
def test_export_stays_after_expiry_but_not_with_an_invalid_licence(
    database, world, http, state, status
):
    approved(database, world)
    approved_draft(database, world)
    http.app.state.licensing.state = state
    _as(http, owner(world))
    assert post(http, world["framework_id"], "drafts").status_code == status


def test_pdf_and_other_formats_are_refused_in_arabic(database, world, http):
    _as(http, owner(world))
    for kind, only in (("drafts", "DOCX"), ("gaps", "XLSX"), ("audit-report", "DOCX")):
        detail = post(http, world["framework_id"], kind, format="pdf").json()["detail"]
        assert detail["code"] == "pdf_unavailable" and only in detail["message"]
        assert "غير متاح" in detail["message"]
    wrong = post(http, world["framework_id"], "drafts", format="xlsx")
    assert wrong.status_code == 422 and wrong.json()["detail"]["code"] == "format_not_supported"
    refused = post(http, world["framework_id"], "drafts")
    assert refused.status_code == 409 and refused.json()["detail"]["items"] == []


def test_nothing_is_exported_before_the_contract(database, world, http, without_export_contracts):
    _as(http, owner(world))
    for kind in KINDS:
        response = post(http, world["framework_id"], kind)
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "contract_pending"
    _as(http, person(world["org"], None))
    assert post(http, world["framework_id"], "drafts").status_code == 403  # الصلاحية قبل العقد
    http.app.state.exports = None
    assert post(http, world["framework_id"], "drafts").status_code == 503


def test_the_tenant_digits_setting_shapes_the_file(database, world):
    kpi(database, world, {"2025": "85"}, code="1.1.1")
    approved_draft(database, world)
    with database.owner_conn() as conn:
        conn.execute("SELECT set_config('app.tenant_id', %s, true)", (str(world["org"].id),))
        conn.execute("UPDATE identity.tenants SET digits = 'arabic_indic' WHERE id = %s",
                     (world["org"].id,))  # fmt: skip
    assert any("٨٥" in t and "[EV-" in t for t in lines(export(database, world).data))


def test_the_approval_date_is_the_day_of_the_tenant(database, world):
    """Q-334 البند 1: قارئ الملف يرى يوم جهته، لا يوم UTC."""
    approved(database, world)
    approved_draft(database, world)
    with database.owner_conn() as conn:
        conn.execute("SELECT set_config('app.tenant_id', %s, true)", (str(world["org"].id),))
        conn.execute("ALTER TABLE drafting.drafts DISABLE TRIGGER USER")
        conn.execute("UPDATE drafting.drafts SET reviewed_at = '2026-12-20T21:30:00Z'")
        conn.execute("ALTER TABLE drafting.drafts ENABLE TRIGGER USER")
    assert "اعتمده إنسان في 2026-12-20" in lines(export(database, world).data)
    with database.owner_conn() as conn:
        conn.execute("UPDATE identity.tenants SET timezone = 'Asia/Riyadh' WHERE id = %s",
                     (world["org"].id,))  # fmt: skip
    assert "اعتمده إنسان في 2026-12-21" in lines(export(database, world).data)
