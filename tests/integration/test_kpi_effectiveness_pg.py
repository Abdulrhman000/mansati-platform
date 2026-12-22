# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-108-cont2 على PostgreSQL حقيقي (C5؛ DS-03.R026، DS-06.R007، DS-02.R001): البند المرشح من
الهيكل والإطار يُنتج ``medium`` بمؤشر معتمد و ``high`` بلا أرقام، وتأكيده ورفضه، ومراجعة فاعلية
المؤشر تحت إطار أبوظبي وأيزو، والترتيب بالأوزان، والقراءة بنطاق الوحدة، ومصفوفة الصلاحيات والعزل."""

from __future__ import annotations

import itertools
import uuid
from dataclasses import replace
from decimal import Decimal
from types import SimpleNamespace

import psycopg
import pytest

from app.drafting.context import _gaps
from app.evidence.api import EvidenceInvalid
from app.framework.api import published
from app.framework.model import WeightSource
from app.gap_engine.api import GapConflict, GapNotFound, GapService, GapSettings, gap_hub
from app.policy.api import PermissionDenied, Role, Subject
from app.shared.contracts import validate
from tests import framework_samples as f
from tests import org_samples as o
from tests.evidence_helpers import ACTIVE, KEY, OTHER_KEY, T0, ledger, person, publish_framework
from tests.integration.test_auth_pg import _org
from tests.integration.test_conflicts_pg import clash, merge, only, resolve, unit
from tests.integration.test_evidence_cont_pg import publish_next, relay, seed  # noqa: F401
from tests.integration.test_evidence_pg import approved, run
from tests.integration.test_gap_engine_pg import (
    DEPT,
    ROLES,
    _as,
    audits,
    detect,
    http,  # noqa: F401 - مثبّت
    kpi,
    of,
    owner,
    world,  # noqa: F401 - مثبّت
)
from tests.integration.test_organization_pg import do_import
from tests.integration.test_organization_pg import service as org_service
from tests.proposed_contracts import kpi_effectiveness, without_kpi_effectiveness  # noqa: F401

pytestmark = pytest.mark.usefixtures("kpi_effectiveness")
UP = {"2023": "80", "2024": "85", "2025": "91"}
METHOD = {"formula_ar": "الراضون ÷ المستجيبون", "source_ar": "نظام الاستبيان"}
RESULT_KEY = "ADAEP-2026-V2:3.1"


def build(database, tmp_path, monkeypatch, code, name="kpi-a", titles=None):
    """جهة بهيكلها وإطار بالرمز ``code``؛ عنوان 3.1 يشترك مع الاختصاص M2 «خدمة المتعاملين»."""
    rows = f.abu_dhabi_rows(code)
    titles = {"3.1": "رضا المتعاملين عن الخدمات"} if titles is None else titles
    head, *nodes = rows["البنود"]  # الدليلان لا ينشران أوزاناً، فالسجل يرفضها في إطاريهما (T-119)
    rows["البنود"] = [head] + [[r[0], titles.get(r[0], r[1]), *r[2:5], "", *r[6:]] for r in nodes]
    head, *evidence = rows["متطلبات الأدلة"]
    rows["متطلبات الأدلة"] = [head] + [[*r[:2], "", *r[3:]] for r in evidence]
    book = f.xlsx(rows)
    monkeypatch.setattr(f, "xlsx", lambda: book)
    org, other = _org(database, name), _org(database, f"{name}-other")
    fw = publish_framework(database, org, tmp_path)
    do_import(database, org_service(tmp_path), org.admin(), o.org_xlsx(o.full_rows()), "org.xlsx")
    svc = ledger(tmp_path)
    gaps = GapService(svc, GapSettings.from_defaults(), clock=lambda: T0)
    return {"org": org, "other": other, "svc": svc, "gaps": gaps, **fw}


@pytest.fixture
def adaep(database, tmp_path, monkeypatch):
    return build(database, tmp_path, monkeypatch, "ADAEP-2026-V2")


def latest(database, w, who):
    return run(database, w["gaps"].latest, who, w["framework_id"])


def assess(database, w, series, aspect, outcome="confirmed", who=None, **kw):
    return run(database, w["gaps"].assess, who or owner(w), w["framework_id"],
               uuid.UUID(series["evidence_id"]), aspect=aspect, outcome=outcome, **kw)  # fmt: skip


def findings(view, scope):
    [review] = view["kpi_reviews"]
    return {x["item"]: x for x in review["findings"] if x["scope"] == scope}


def unit_ids(database, w):
    with database.app_scope(w["org"].id) as conn:
        return dict(conn.execute("SELECT code, id::text FROM organization.units").fetchall())


# --- أ. البند المرشح ---


def practice(view, subject="mandate:M2"):
    return next(g for g in of(view, "undocumented_practice") if g["subject"] == subject)


def test_a_practice_is_high_without_numbers_then_medium_with_an_approved_kpi(database, adaep):
    """القبول: التشغيل الكامل من الجداول الفعلية، والاقتراح موسوم ولا يغلق الفجوة."""
    before = detect(database, adaep)
    gap = practice(before)
    assert (gap["severity"], gap["node_code"]) == ("high", "3.1")
    assert gap["suggestion"]["matched_terms"] and gap["suggestion"]["matched_links"] == []
    validate("gap", gap)
    [suggested] = [s for s in before["practice_suggestions"] if s["practice"] == "mandate:M2"]
    assert suggested["gap_id"] == gap["id"] and suggested["status"] == "suggested"
    assert "لم يؤكده إنسان" in suggested["label_ar"] and before["practice_links"] == []
    # الاقتراح لا يُنسب إلى بند في التغطية
    leaves = [n for c in before["coverage"]["criteria"] for n in [c, *c.get("subcriteria", [])]]
    assert gap["id"] not in str([n for n in leaves if n["code"] == "3.1"])
    # الإجراء SOP-1 لا كلمة له في الإطار: فجوة على الإطار كله كما كانت
    assert practice(before, "sop:SOP-1")["node_code"] is None

    kpi(database, adaep, UP, methodology=METHOD, target="90")
    after = practice(detect(database, adaep))
    assert (after["severity"], after["id"]) == ("medium", gap["id"])
    again = detect(database, adaep)
    assert practice(again) == {**after, "decision_record_id": practice(again)["decision_record_id"]}


def test_a_draft_of_the_suggested_node_does_not_inherit_the_gap(database, adaep):
    detect(database, adaep)
    ports = SimpleNamespace(gaps=adaep["gaps"])
    node = adaep["nodes"]["3.1"]

    def seen():
        with database.app_conn() as conn:
            return [g["type"] for g in _gaps(conn, owner(adaep), ports, node)]

    assert "missing_evidence" in seen() and "undocumented_practice" not in seen()


def test_confirming_uses_the_existing_link_and_closes_the_gap(database, adaep):
    detect(database, adaep)
    fid, gaps = adaep["framework_id"], adaep["gaps"]
    run(database, gaps.link, owner(adaep, RESULT_KEY), fid, "mandate:M2", "3.1")
    assert (
        latest(database, adaep, owner(adaep))["practice_suggestions"] == []
    )  # حُسم قبل إعادة التشغيل
    view = detect(database, adaep)
    assert [g["subject"] for g in of(view, "undocumented_practice")] == ["sop:SOP-1"]


def test_rejecting_is_audited_stops_the_suggestion_and_linking_reverses_it(database, adaep):
    detect(database, adaep)
    fid, gaps, who = adaep["framework_id"], adaep["gaps"], owner(adaep, RESULT_KEY)
    first = run(database, gaps.reject, who, fid, "mandate:M2", "3.1")
    second = run(database, gaps.reject, who, fid, "mandate:M2", "3.1")
    assert (first["created"], second["created"]) == (True, False)
    assert latest(database, adaep, owner(adaep))["practice_suggestions"] == []
    view = detect(database, adaep)
    assert practice(view)["node_code"] is None  # الفجوة باقية على الإطار
    [(_, resource, details)] = audits(database, adaep["org"], "gap.practice_rejected")
    assert resource == "mandate:M2" and details["node_code"] == "3.1"
    run(database, gaps.link, who, fid, "mandate:M2", "3.1")
    with pytest.raises(GapConflict) as linked:
        run(database, gaps.reject, who, fid, "mandate:M2", "3.1")
    assert linked.value.code == "practice_linked"
    run(database, gaps.unlink, who, fid, "mandate:M2", "3.1")
    assert practice(detect(database, adaep))["node_code"] == "3.1"  # التأكيد ألغى الرفض السابق
    with pytest.raises(GapNotFound):
        run(database, gaps.reject, owner(adaep), fid, "sop:NONE", "3.1")


# --- ب. مراجعة الفاعلية ---


def test_a_reached_target_without_benchmarking_names_it_under_adaep(database, adaep):
    series = kpi(database, adaep, UP, methodology=METHOD, target="90")
    view = detect(database, adaep)
    [review] = view["kpi_reviews"]
    assert review["target_reached"] is True and "بلغ مستهدفه" in review["message_ar"]
    assert of(view, "existence_without_effectiveness") == []  # Q-297 البند 3
    card = findings(view, "framework")
    bench = card["benchmarking"]
    assert (bench["status"], bench["reason"], bench["attribute"]) == (
        "missing", "not_recorded", "I")  # fmt: skip
    assert bench["references"][0]["pages"] == "25" and bench["label_ar"] and bench["reason_ar"]
    assert card["target_reached"]["reason"] == "capped"  # الملاءمة لم يؤكدها إنسان
    assert findings(view, "general")["definition"]["evidence_item_ids"] == [series["evidence_id"]]


def test_the_same_kpi_under_iso_9001_has_no_benchmarking_finding(database, tmp_path, monkeypatch):
    w = build(database, tmp_path, monkeypatch, "ISO-9001-2026")
    kpi(database, w, UP, methodology=METHOD, target="90")
    view = detect(database, w)
    assert findings(view, "framework") == {} and "benchmark" not in str(view["kpi_reviews"])
    assert findings(view, "general")["comparison"]["reason"] == "past_periods"


def test_human_records_enter_the_next_review_with_their_evidence(database, adaep):
    series = kpi(database, adaep, UP, methodology=METHOD, target="90")
    plan, peer = approved(database, adaep, code="3.1"), approved(database, adaep, code="3.1")
    who = owner(adaep, RESULT_KEY)
    assess(database, adaep, series, "relevance", who=who)
    assess(database, adaep, series, "target_justification", who=who, note_ar=" متوسط ثلاث سنوات ")
    assess(database, adaep, series, "attribution", who=who, evidence_item_ids=[plan])
    assess(database, adaep, series, "benchmark", who=who, evidence_item_ids=[peer])
    card = findings(detect(database, adaep), "framework")
    assert {i for i, x in card.items() if x["status"] == "met"} == {
        "metric_suitability", "target_ambition", "target_reached", "attribution_to_plans",
        "sustained_performance", "benchmarking"}  # fmt: skip
    assert str(peer) in card["benchmarking"]["evidence_item_ids"]
    # الأخير هو الساري، والسجل إلحاقي
    assess(database, adaep, series, "benchmark", "rejected", who=who,
           note_ar="أقل من الجهة المماثلة", evidence_item_ids=[peer])  # fmt: skip
    view = detect(database, adaep)
    assert findings(view, "framework")["benchmarking"]["reason"] == "not_favourable"
    notes = {a["aspect"]: a for a in view["kpi_reviews"][0]["assessments"]}
    assert notes["target_justification"]["note_ar"] == "متوسط ثلاث سنوات"
    recorded = audits(database, adaep["org"], "gap.kpi_assessed")
    assert len(recorded) == 5 and "متوسط" not in str(recorded)


def test_the_review_record_is_reproduced(database, adaep):
    kpi(database, adaep, UP, methodology=METHOD, target="90")
    detect(database, adaep)
    with database.app_scope(adaep["org"].id) as conn:
        [(record,)] = conn.execute("SELECT kpi_review_record_id FROM gap_engine.runs").fetchall()
        system = Subject.for_system(adaep["org"].id, ACTIVE)
        assert gap_hub().replay(conn, system, record).reproduced


def test_what_a_human_records_is_checked(database, adaep):
    series = kpi(database, adaep, UP, target="90")
    file, draft = approved(database, adaep, code="3.1"), uuid.uuid4()
    own = uuid.UUID(series["evidence_id"])
    for code, aspect, outcome, kw in (
        ("note_required", "target_justification", "confirmed", {"note_ar": "  "}),
        ("note_required", "relevance", "rejected", {}),
        ("support_required", "attribution", "confirmed", {}),
        ("support_required", "benchmark", "rejected", {"note_ar": "أقل"}),
        ("support_not_usable", "attribution", "confirmed", {"evidence_item_ids": [draft]}),
        ("support_not_usable", "attribution", "confirmed", {"evidence_item_ids": [own]}),
    ):
        with pytest.raises(GapConflict) as caught:
            assess(database, adaep, series, aspect, outcome, **kw)
        assert caught.value.code == code
    with pytest.raises(GapNotFound):  # دليل ملف لا مؤشر
        assess(database, adaep, {"evidence_id": str(file)}, "relevance")
    with pytest.raises(PermissionDenied):  # لا يعرف من لا يملك النطاق أن المؤشر غير موجود
        assess(
            database, adaep, {"evidence_id": str(draft)}, "relevance", who=owner(adaep, RESULT_KEY)
        )
    assert audits(database, adaep["org"], "gap.kpi_assessed") == []


def test_a_kpi_whose_value_is_frozen_is_not_reviewed_nor_assessed(database, world, tmp_path, relay):
    """الموقوف (نص بند تغيّر، ومثله تعارض T-116-cont): ``current`` بلا ``counted``."""
    seed(database, world)
    frozen = kpi(database, world, UP, code="1.1.2", methodology=METHOD, target="90")
    assert len(detect(database, world)["kpi_reviews"]) == 1
    publish_next(database, world, tmp_path)
    relay()
    view = detect(database, world)
    assert frozen["evidence_id"] in {i["evidence_id"] for i in view["suspension"]["items"]}
    assert view["kpi_reviews"] == []
    with pytest.raises(GapConflict) as caught:
        assess(database, world, frozen, "relevance")
    assert caught.value.code == "kpi_not_counted"


def test_a_disputed_number_is_not_reviewed_until_a_human_decides(database, world):
    """تعارض فعلي بين إدارتين (T-116-cont): الموقوف خارج المراجعة، ثم المعتمد وحده فيها بتعريفه."""
    a, b = clash(database, world)
    disputed = detect(database, world)
    assert disputed["kpi_reviews"] == []
    assert {i["reason"] for i in disputed["suspension"]["items"]} == {"disputed"}
    with pytest.raises(GapConflict) as caught:
        assess(database, world, {"evidence_id": str(a[1])}, "relevance")
    assert caught.value.code == "kpi_not_counted"
    resolve(database, world, only(database, world),
            merge(only(database, world), a[0], unit=unit(database, world)))  # fmt: skip
    view = detect(database, world)
    [review] = view["kpi_reviews"]
    assert review["evidence_item_id"] == str(a[1])
    assert str(b[1]) not in str(view["kpi_reviews"])  # غير المعتمد (not_adopted) خارجها
    general = findings(view, "general")
    for item in ("definition", "source", "owner", "frequency"):  # من قرار التعارض
        assert general[item]["status"] == "met", item
    # Q-309 البند 4: تعريفه الموحد في القرار، فلا يُقال إنه بلا منهجية
    assert "kpi_without_methodology" in {g["type"] for g in disputed["gaps"]}
    named = {s["ref"] for g in of(view, "kpi_without_methodology") for s in g["sources"]}
    assert not named & {str(a[0]), str(a[1])}


def test_frequency_is_stored_only_with_its_contract(database, adaep):
    who = person(adaep["org"], Role.EVIDENCE_CONTRIBUTOR)
    series = kpi(database, adaep, UP, methodology=METHOD, target="90")
    assert findings(detect(database, adaep), "general")["frequency"]["status"] == "missing"
    save, sid = adaep["svc"].set_methodology, uuid.UUID(series["id"])
    with pytest.raises(EvidenceInvalid) as bad:
        run(database, save, who, sid, {"methodology": {**METHOD, "frequency": "daily"}})
    assert bad.value.code == "invalid_frequency"
    saved = run(database, save, who, sid, {"methodology": {**METHOD, "frequency": "annual"}})
    assert saved["changed"] == ["frequency"]
    doc = run(database, adaep["svc"].series, who, sid)["series"]
    validate("kpi-series", doc)
    assert doc["methodology"]["frequency"] == "annual"
    assert findings(detect(database, adaep), "general")["frequency"]["status"] == "met"


def test_frequency_before_the_contract_is_refused_and_not_judged(
    database, adaep, without_kpi_effectiveness
):
    kpi(database, adaep, UP, methodology=METHOD, target="90")
    view = detect(database, adaep)
    assert findings(view, "general")["frequency"]["reason"] == "not_held"
    with pytest.raises(EvidenceInvalid) as early:
        kpi(database, adaep, UP, methodology={**METHOD, "frequency": "annual"})
    assert early.value.code == "invalid_methodology"


def test_before_the_contract_decisions_are_refused_and_reading_works(
    database, adaep, without_kpi_effectiveness
):
    series = kpi(database, adaep, UP, methodology=METHOD, target="90")
    view = detect(database, adaep)
    gap = practice(view)
    assert "suggestion" not in gap and view["practice_suggestions"][0]["gap_id"] == gap["id"]
    validate("gap", gap)
    assert view["kpi_reviews"]
    for call in (
        lambda: run(database, adaep["gaps"].reject, owner(adaep), adaep["framework_id"],
                    "mandate:M2", "3.1"),
        lambda: assess(database, adaep, series, "relevance"),
    ):  # fmt: skip
        with pytest.raises(GapConflict) as caught:
            call()
        assert caught.value.code == "contract_pending"


# --- ج. الترتيب ---


def test_the_order_uses_published_weights_only(database, world, monkeypatch):
    view = detect(database, world)
    assert view["gap_order"]["basis"] == "code" and "غير منشورة" in view["gap_order"]["message_ar"]
    source = WeightSource(reference_id="synthetic", edition="1", page=1)
    with database.app_scope(world["org"].id) as conn:
        nodes = published(conn, world["framework_id"])
    sourced = [replace(n, weight_source=source) for n in nodes]
    monkeypatch.setattr(world["gaps"], "_nodes", lambda conn, framework_id: sourced)
    weighted = detect(database, world)
    assert weighted["gap_order"]["basis"] == "published_weights"
    assert "ليس درجة" in weighted["gap_order"]["message_ar"]
    weight = {n.code: n.weight for n in nodes}
    parents = {n.code: n.parent_code for n in nodes}

    def share(code):
        out = Decimal(1)
        while code:
            out, code = out * weight[code] / 100, parents[code]
        return out

    missing = [g["node_code"] for g in weighted["gaps"]
               if g["type"] == "missing_evidence" and g["severity"] == "high"]  # fmt: skip
    assert missing and [share(c) for c in missing] == sorted(map(share, missing), reverse=True)
    assert sorted(g["id"] for g in weighted["gaps"]) == sorted(g["id"] for g in view["gaps"])


# --- د. القراءة بنطاق الوحدة ---


def test_a_department_reads_its_units_gaps_and_no_other(database, adaep):
    kpi(database, adaep, UP, methodology=METHOD, target="90")
    whole = detect(database, adaep)
    home = unit_ids(database, adaep)

    def reads(code):
        return latest(database, adaep, person(adaep["org"], Role.REVIEWER, f"unit:{home[code]}"))

    second = reads("S1.D2")  # M2 في S1.D2
    assert [g["subject"] for g in second["gaps"]] == ["mandate:M2"]
    assert [s["practice"] for s in second["practice_suggestions"]] == ["mandate:M2"]
    # المؤشر بلا وحدة ليس لإدارته: الشدة تبقى ومعرّفه لا يُعرض
    [gap] = second["gaps"]
    assert gap["severity"] == "medium" and gap["sources"] != practice(whole)["sources"]
    assert not {"evidence_item", "kpi_series"} & {s["kind"] for s in gap["sources"]}
    assert gap["evidence_item_ids"] == [] and second["kpi_reviews"] == []
    assert second["partial"] and second["coverage"]["coverage"] is None
    assert second["coverage"]["criteria"] == []
    assert "نطاقه إدارة" in second["coverage_summary"]["message_ar"]
    assert [g["subject"] for g in reads("S1.D1")["gaps"]] == ["sop:SOP-1"]  # تحتها S1.D1.C1
    assert {g["subject"] for g in reads("S1")["gaps"]} == {"sop:SOP-1", "mandate:M2"}


def test_a_kpi_of_the_unit_is_seen_by_it(database, adaep):
    home = unit_ids(database, adaep)
    kpi(database, adaep, UP, methodology=METHOD, target="90", unit_id=home["S1.D2"])
    whole = detect(database, adaep)
    mine = latest(database, adaep, person(adaep["org"], Role.REVIEWER, f"unit:{home['S1.D2']}"))
    assert mine["kpi_reviews"] == whole["kpi_reviews"]
    assert practice(mine) == practice(whole)
    other = latest(database, adaep, person(adaep["org"], Role.REVIEWER, f"unit:{home['S1.D1']}"))
    assert other["kpi_reviews"] == []


# --- الصلاحيات والعزل ---

SCOPES = {"tenant": "tenant", "criterion": KEY, "other_criterion": OTHER_KEY,
          "department": f"unit:{DEPT}"}  # fmt: skip


@pytest.mark.parametrize(("role", "scope"), list(itertools.product(ROLES, SCOPES)))
def test_permission_matrix_of_the_new_operations(database, world, http, role, scope):
    series = kpi(database, world, UP, code="1.1.1")
    _as(http, person(world["org"], role, SCOPES[scope]))
    base = f"/frameworks/{world['framework_id']}"
    allowed = role is Role.CRITERION_OWNER and scope in ("tenant", "criterion")
    rejected = http.put(f"{base}/practice-rejections",
                        params={"practice": "sop:SOP-1", "node_code": "1.1.1"})  # fmt: skip
    recorded = http.post(f"{base}/kpi-assessments", json={
        "evidence_item_id": series["evidence_id"], "aspect": "relevance",
        "outcome": "confirmed"})  # fmt: skip
    assert rejected.status_code == (200 if allowed else 403), rejected.json()
    assert recorded.status_code == (201 if allowed else 403), recorded.json()


def test_the_request_body_is_strict(database, world, http):
    _as(http, owner(world))
    base = f"/frameworks/{world['framework_id']}/kpi-assessments"
    body = {"evidence_item_id": str(uuid.uuid4()), "aspect": "relevance", "outcome": "confirmed"}
    for bad in ({"aspect": "score"}, {"outcome": "met"}, {"score": 5}):
        assert http.post(base, json={**body, **bad}).status_code == 422
    assert http.post(base, json=body).status_code == 404


def test_another_tenant_sees_nothing_and_the_tables_are_isolated(database, adaep):
    series = kpi(database, adaep, UP, target="90")
    assess(database, adaep, series, "relevance")
    run(database, adaep["gaps"].reject, owner(adaep), adaep["framework_id"], "mandate:M2", "3.1")
    stranger = person(adaep["other"], Role.CRITERION_OWNER)
    with pytest.raises(GapNotFound):
        assess(database, adaep, series, "relevance", who=stranger)
    with database.app_scope(adaep["other"].id) as conn:
        for table in ("practice_rejections", "kpi_assessments"):
            assert conn.execute(f"SELECT count(*) FROM gap_engine.{table}").fetchone()[0] == 0  # noqa: S608
    for statement in ("UPDATE gap_engine.kpi_assessments SET note_ar = 'س'",
                      "DELETE FROM gap_engine.kpi_assessments"):  # fmt: skip
        with (
            pytest.raises(psycopg.errors.InsufficientPrivilege),
            database.app_scope(adaep["org"].id) as conn,
        ):
            conn.execute(statement)
