# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-207-cont على PostgreSQL حقيقي (C27؛ A1، DS-07.R005): الجاهزية من سجل الفجوات وحده بوسمها،
وتقرير القيادة الشهري، وتقرير الإنذار المبكر، وملف الترشح من مسودات اعتمدها إنسان. ومعها الصلاحيات
(دور × نطاق) على كل مسار، والعزل، والتدقيق بلا محتوى."""

from __future__ import annotations

import itertools
import re
import uuid
from datetime import UTC, datetime

import pytest

from app.framework.api import published
from app.gap_engine.api import gap_hub
from app.policy.api import Role
from app.reports.export import texts
from app.reports.premium import document, justify, readings
from tests import framework_samples as f
from tests.drafting_helpers import drafting, work
from tests.evidence_helpers import T0
from tests.evidence_helpers import person as licensed
from tests.integration.test_advisor_pg import (  # noqa: F401
    FALLING,
    adv,
    deliver,
    http,
    series,
    spine,
    world,
)
from tests.integration.test_changed_evidence_pg import proven
from tests.integration.test_drafting_pg import decide, drafted, reviewer
from tests.integration.test_drafting_pg import world as draft_world  # noqa: F401
from tests.integration.test_evidence_cont_pg import NODES, REQS
from tests.integration.test_evidence_pg import approved, run
from tests.integration.test_export_pg import approved_draft, lines
from tests.integration.test_framework_pg import service as framework_service
from tests.integration.test_gap_engine_pg import detect, kpi
from tests.integration.test_organization_api_pg import _as
from tests.integration.test_premium_reports_pg import (
    QUARTER,
    STAFF,
    TOP,
    by_key,
    codes,
    drawer_holds,
    reporter,
)
from tests.integration.test_sourced_weights_pg import blank, iso
from tests.proposed_contracts import proposed_advisor  # noqa: F401

MONTH, WARNING, FILE = "monthly-leadership", "early-warning", "submission-file"
FEBRUARY = {"period": "2026-02", "situation": "achievement"}
SCOPES = ("tenant", "criterion", "department")
WRITERS = (Role.CRITERION_OWNER, Role.REVIEWER)


def ask(client, who, template, tail="", **body):
    _as(client, who)
    return client.post(f"/reports/{template}{tail}", json=body)


def ok(response):
    assert response.status_code == 200, response.content[:600]
    return response


def refused(response, status=409):
    assert response.status_code == status, response.content[:600]
    return response.json()["detail"]["code"]


@pytest.fixture
def desk(database, adv, http, proposed_advisor):
    """جهة بإطار منشور وصندوق مقترحات، وتقارير بلا دفتر."""
    http.app.state.reports = reporter(database, adv.svc, adv.service, adv.gaps,
                                      ledger=Empty(), now=T0)  # fmt: skip
    adv.http = http
    return adv


class Empty:
    """دفتر بلا قيد؛ وفر الشهر في ``test_premium_reports_pg``. المركز نفسه لقراءة السجلات."""

    def __init__(self):
        self.hub = gap_hub()

    def summary(self, *_):
        return {"currencies": [], "hours_only": None}

    def entries(self, *_, **__):
        return {"items": [], "total": 0}


def proof(desk, template, who=None, **body):
    return ok(ask(desk.http, who or desk.owner, template, "/proof", **body)).json()


def file(desk, template, who=None, **body):
    return lines(ok(ask(desk.http, who or desk.owner, template, **body)).content)


# --- الجاهزية (DS-07.R005) ---


def test_readiness_is_named_missing_until_a_current_run_exists(database, desk):
    shown = proof(desk, MONTH, **FEBRUARY)
    assert shown["figures"] == [] and codes(shown) == ["gaps_not_computed"]
    detect(database, desk.world)
    assert codes(proof(desk, MONTH, **FEBRUARY)) == ["readiness_without_evidence"]
    approved(database, desk.world)
    shown = proof(desk, MONTH, **FEBRUARY)  # دليل اعتُمد بعد الحساب
    assert shown["figures"] == [] and codes(shown) == ["gaps_outdated"]


def test_an_award_keeps_its_label_and_leads_to_the_recorded_run(database, desk):
    item = proven(database, desk.world)
    run_ = detect(database, desk.world)
    shown = proof(desk, MONTH, **FEBRUARY)
    figures = by_key(shown)
    summary = run_["coverage_summary"]
    assert figures["covered"]["value"] == str(summary["covered_criteria"]) == "1"
    assert figures["measured"]["value"] == str(summary["measured_criteria"])
    assert figures["covered"]["basis_ar"] == readings.COUNT_BASIS
    assert readings.COUNT_BASIS in summary["message_ar"]  # الوسم القائم نفسه
    ratio = float(run_["coverage"]["coverage"]) * 100
    assert float(figures["coverage"]["value"]) == pytest.approx(ratio, abs=0.05)
    assert figures["coverage"]["basis_ar"] == readings.RATIO_BASIS
    record = {"id": run_["coverage"]["decision_record_id"], "path": "output.coverage"}
    assert figures["coverage"]["decision_records"] == [record]
    assert figures["coverage"]["evidence_item_ids"] == [str(item)]
    text = file(desk, MONTH, **FEBRUARY)
    assert f"{figures['coverage']['value']} % [F-3]" in text and readings.RATIO_BASIS in text
    assert any(x.endswith("(إنجاز)") for x in text)


def standard(database, desk, tmp_path, kind):
    """إطار من نوع ``kind`` بلا أوزان، لبند واحد منه متطلب دليل."""
    rows = blank(f.minimal_rows(f"X-{kind}", kind), NODES)
    rows[REQS] = [f.EVIDENCE_HEADER, ["1.1", "وثيقة معتمدة", "", "وثيقة", "لا"]]
    svc = framework_service(tmp_path)
    fid = run(database, svc.import_xlsx, desk.org.admin(), f.xlsx(rows), "x.xlsx")["framework_id"]
    run(database, svc.publish, f.publisher(desk.org), uuid.UUID(fid), 1)
    return uuid.UUID(fid)


@pytest.mark.parametrize("kind", ["iso_standard", "award"])
def test_a_framework_without_published_weights_shows_a_count_and_no_ratio(
    database, desk, tmp_path, kind
):
    fid = standard(database, desk, tmp_path, kind)
    with database.app_scope(desk.org.id) as conn:
        clause = next(n for n in published(conn, fid) if n.requirements)
    proven(database, {**desk.world, "nodes": {clause.code: clause}}, clause.code)
    owner = licensed(desk.org, Role.CRITERION_OWNER)
    run_ = run(database, desk.gaps.run, owner, fid)
    detect(database, desk.world)
    empty = iso(database, framework_service(tmp_path), desk.org)  # نسخة المعيار بلا متطلبات أدلة
    run(database, desk.gaps.run, owner, empty)
    shown = proof(desk, MONTH, **FEBRUARY)
    assert "no_requirements" in codes(shown)
    assert {x["key"] for x in shown["figures"]} == {"covered", "measured"}
    assert all(f"X-{kind}" in x["claim_ar"] for x in shown["figures"])
    assert by_key(shown)["covered"]["value"] == str(run_["coverage_summary"]["covered_criteria"])
    # أيزو بلا أوزان بطبيعته، فليس نقصاً؛ والجائزة تُسمى نسبتها ناقصة
    assert ("no_published_weights" in codes(shown)) is (kind == "award")
    text = file(desk, MONTH, **FEBRUARY)
    assert not any(x.startswith("%") or " % " in x for x in text)


def test_the_quarter_carries_the_same_readiness(database, desk):
    proven(database, desk.world)
    detect(database, desk.world)
    shown = proof(desk, QUARTER, period="2026-Q1", **TOP)
    assert by_key(shown)["covered"]["value"] == "1" and shown["template"]["version"] == 2
    assert shown["summary_figures"] == ["F-1", "F-3"]
    assert "readiness" not in " ".join(codes(shown))
    file(desk, QUARTER, period="2026-Q1", **STAFF)


# --- تقرير القيادة الشهري ---


def test_the_month_lists_open_proposals_with_their_actions(database, desk):
    approved(database, desk.world)
    detect(database, desk.world)
    deliver(database, desk)
    boxed = run(database, desk.service.proposals, desk.owner, {}, 200)["items"]
    text = file(desk, MONTH, **FEBRUARY)
    for p in boxed:
        assert p["title_ar"] in text and p["action_ar"] in text
    assert any(p["node_code"] and p["node_code"] in " ".join(text) for p in boxed)
    for p in boxed:
        reason = "لا يلزم الآن في هذه الدورة"
        run(database, desk.service.decide, desk.owner, uuid.UUID(p["id"]), "rejected", reason)
    assert not {p["title_ar"] for p in boxed} & set(file(desk, MONTH, **FEBRUARY))


def test_the_month_needs_its_situation_and_keeps_its_reader(desk):
    assert refused(ask(desk.http, desk.owner, MONTH, period="2026-02"), 422) == "situation_missing"
    other = ask(desk.http, desk.owner, MONTH, **FEBRUARY, **STAFF)
    assert refused(other, 422) == "audience_conflict"
    for period in ("2026-13", "2026-Q1", "2026", "0000-01"):
        bad = ask(desk.http, desk.owner, MONTH, **{**FEBRUARY, "period": period})
        assert refused(bad, 422) == "invalid_period"


def test_a_month_ends_by_the_day_of_the_tenant(database, desk):
    with database.owner_conn() as conn:
        conn.execute("UPDATE identity.tenants SET timezone = 'Asia/Riyadh' WHERE id = %s",
                     (desk.org.id,))  # fmt: skip
    service = desk.http.app.state.reports
    service._clock = lambda: datetime(2026, 2, 28, 20, 0, tzinfo=UTC)
    assert refused(ask(desk.http, desk.owner, MONTH, **FEBRUARY)) == "period_open"
    service._clock = lambda: datetime(2026, 2, 28, 21, 30, tzinfo=UTC)
    assert document.NO_FIGURES in file(desk, MONTH, **FEBRUARY)


# --- الإنذار المبكر ---


@pytest.fixture
def warned(database, desk):
    made = series(database, desk, FALLING, code="1.1.1", target="80", unit="S1.D1")
    detect(database, desk.world)
    deliver(database, desk)
    return made


def test_a_warning_shows_its_recorded_values_and_target(database, desk, warned):
    shown = proof(desk, WARNING, **STAFF)
    figures = by_key(shown)
    assert {k: x["value"] for k, x in figures.items()} == {
        "first_value": "95", "last_value": "85", "target": "80"}  # fmt: skip
    assert {x["unit_ar"] for x in figures.values()} == {"%"}
    assert figures["last_value"]["decision_records"][0]["path"] == "output.warnings.0.last.value"
    assert figures["last_value"]["engines"][0].startswith("kpi.early_warning ")
    assert figures["last_value"]["evidence_item_ids"] == [warned["evidence_id"]]
    assert "2025" in figures["last_value"]["claim_ar"] and shown["situation"] == "early_warning"
    assert shown["summary_figures"] == ["F-2"] and codes(shown) == []
    text = file(desk, WARNING, **STAFF)
    assert drawer_holds(shown, text) == 3
    assert "85 % [F-2]" in text and any("مؤشر بلغ مستهدفه" in x for x in text)
    assert any("وليس فجوة" in x for x in text)


def test_a_warning_without_counted_evidence_loses_its_figures(database, desk, warned):
    with database.owner_conn() as conn:
        conn.execute("ALTER TABLE evidence.items DISABLE TRIGGER USER")
        conn.execute("UPDATE evidence.items SET status = 'rejected', rejection_reason_ar = 'سبب'"
                     " WHERE id = %s", (warned["evidence_id"],))  # fmt: skip
        conn.execute("ALTER TABLE evidence.items ENABLE TRIGGER USER")
    shown = proof(desk, WARNING, **STAFF)
    assert shown["figures"] == [] and codes(shown) == ["gaps_outdated"]
    detect(database, desk.world)
    deliver(database, desk)
    shown = proof(desk, WARNING, **STAFF)  # حُسبت من جديد فلم يعد ملحوظاً
    assert shown["figures"] == [] and codes(shown) == ["not_observed"]


def test_warnings_need_a_current_run_and_a_reader(database, desk):
    assert codes(proof(desk, WARNING, **STAFF)) == ["gaps_not_computed"]
    kpi(database, desk.world, {"2024": "80", "2025": "85"}, target="70")
    detect(database, desk.world)
    deliver(database, desk)
    shown = proof(desk, WARNING, **STAFF)
    assert shown["figures"] == [] and codes(shown) == []  # يتحسن: لا إنذار
    assert refused(ask(desk.http, desk.owner, WARNING), 422) == "audience_missing"


# --- بطاقات التبرير (DS-05.R004) ---


def accept(database, desk, proposal):
    why = "يعالج سبباً مسجلاً"
    return run(database, desk.service.decide, desk.owner, uuid.UUID(proposal["id"]), "accepted",
               why)  # fmt: skip


def test_an_accepted_proposal_brings_its_card_to_the_month_of_its_decision(database, desk):
    approved(database, desk.world)
    detect(database, desk.world)
    deliver(database, desk)
    first, *others = run(database, desk.service.proposals, desk.owner, {}, 200)["items"]
    accept(database, desk, first)
    service = desk.http.app.state.reports
    service._clock = lambda: datetime(2027, 1, 5, 9, 0, tzinfo=UTC)
    december = {**FEBRUARY, "period": "2026-12"}
    cards = proof(desk, MONTH, **december)["cards"]
    assert [c["id"] for c in cards if c["embedded"]] == [first["id"]]
    assert {c["id"] for c in cards if c["code"] == "open"} == {p["id"] for p in others}
    [card] = [c for c in cards if c["embedded"]]
    assert card["card"]["status"] == "accepted" and card["card"]["register"] == "top_leadership"
    text = file(desk, MONTH, **december)
    assert card["sha256"] in text and justify.BARRED["open"] in text
    assert not any(c["embedded"] for c in proof(desk, MONTH, **FEBRUARY)["cards"])


def test_a_warning_brings_its_card_once_a_human_accepts_it(database, desk, warned):
    [waiting] = proof(desk, WARNING, **STAFF)["cards"]
    assert (waiting["code"], waiting["card"]) == ("open", None)
    accept(database, desk, waiting)
    [card] = proof(desk, WARNING, **STAFF)["cards"]
    assert card["embedded"], (card["code"], card["reason_ar"])
    assert {n["value"] for n in card["card"]["numbers"]}
    text = file(desk, WARNING, **STAFF)
    assert card["sha256"] in text and any("[EV-" in x and "السبب المسجل" in x for x in text)


# --- ملف الترشح ---


@pytest.fixture
def filed(database, draft_world, http):
    """``http`` بتقارير على مسودات حقيقية."""
    service = drafting(database, draft_world)[0]
    http.app.state.reports = reporter(database, draft_world["svc"], None, draft_world["gaps"],
                                      ledger=Empty(), drafting=service, now=T0)  # fmt: skip
    draft_world["http"] = http
    return draft_world


def submit(filed, tail="", who=None, **body):
    who = who or licensed(filed["org"], Role.CRITERION_OWNER)
    fid = str(body.pop("framework_id", filed["framework_id"]))
    return ask(filed["http"], who, FILE, tail, framework_id=fid, **body)


def test_the_file_carries_approved_prose_marked_and_annexed(database, filed):
    item = kpi(database, filed, {"2024": "82", "2025": "85"}, code="1.1.1")["evidence_id"]
    view = approved_draft(database, filed)
    shown = ok(submit(filed, "/proof")).json()
    assert shown["llm_assisted"] is True and shown["figures"] == []
    assert [d["draft_id"] for d in shown["drafts"]] == [view["draft"]["id"]]
    assert set(codes(shown)) == {"no_draft"} and shown["register"] == "top_leadership"
    response = ok(submit(filed))
    text = lines(response.content)
    assert drawer_holds(shown, text) == 0  # أرقام النص المعتمد يليها مرجع دليلها
    assert texts.MODEL_NOTICE in text and document.PROSE in text
    assert any("85" in x and "[EV-" in x for x in text) and str(item) in text
    assert document.PROSE_FIGURES in text and document.NO_FIGURES not in text
    assert not any("درجة في جائزة" in x for x in text)
    with database.app_scope(filed["org"].id) as conn:
        rows = conn.execute("SELECT resource, details FROM audit.events WHERE"
                            " action = 'export.generated'").fetchall()  # fmt: skip
    [(resource, details)] = rows
    assert resource == {"type": "report", "id": str(filed["framework_id"])}
    assert details["kind"] == FILE and details["counts"]["drafts"] == 1
    assert "85" not in str({k: v for k, v in details.items() if "sha256" not in k and
                            k != "size_bytes"})  # fmt: skip


def test_only_prose_a_human_approved_for_this_file_is_accepted(database, filed):
    assert refused(submit(filed)) == "no_drafts"
    approved(database, filed)
    service, pending, _ = drafted(database, filed)
    for tail in ("", "/proof"):
        response = submit(filed, tail)
        assert refused(response) == "drafts_not_exportable"
        assert response.json()["detail"]["items"][0]["code"] == "not_approved"
    decide(database, service, reviewer(filed), pending)
    ok(submit(filed))
    ok(submit(filed, draft_ids=[pending["draft"]["id"]]))
    who = licensed(filed["org"], Role.CRITERION_OWNER)
    body = {"subcriterion_id": filed["nodes"]["1.1.1"].id, "situation": "achievement",
            "document_type": "leadership_report"}  # fmt: skip
    other = run(database, service.request, who, body)
    work(database, filed, service)
    other = run(database, service.get, who, uuid.UUID(other["draft"]["id"]))
    decide(database, service, reviewer(filed), other)
    response = submit(filed)
    assert refused(response) == "drafts_not_exportable"
    assert response.json()["detail"]["items"][0]["code"] == "other_document_type"


def test_a_number_the_annex_does_not_hold_blocks_the_file(database, filed, monkeypatch):
    kpi(database, filed, {"2024": "82", "2025": "85"}, code="1.1.1")
    approved_draft(database, filed)
    found = readings.submission

    def forged(*args):
        story = found(*args)
        [section] = story.prose.sections
        # الرقم وحده: معرّف الدليل العشوائي قد يحوي 85
        section["text_ar"], n = re.subn(r"(?<![0-9a-f-])85(?![0-9a-f-])", "95", section["text_ar"])
        assert n
        return story

    monkeypatch.setattr(readings, "submission", forged)
    assert refused(submit(filed)) == "file_check_failed"


def test_an_iso_standard_has_no_submission_file(database, filed, tmp_path):
    fid = iso(database, framework_service(tmp_path), filed["org"])
    assert refused(submit(filed, framework_id=fid)) == "not_an_award"
    assert submit(filed, framework_id=uuid.uuid4()).status_code == 404


# --- الصلاحيات والعزل ---


def scoped(desk, role, scope):
    where = {"tenant": "tenant", "criterion": desk.nodes["1.1.1"].criterion_key,
             "department": f"unit:{desk.units['S1.D1']}"}[scope]  # fmt: skip
    return licensed(desk.org, role, where)


@pytest.mark.parametrize(("role", "scope"), list(itertools.product((None, *Role), SCOPES)))
def test_permission_matrix(database, desk, role, scope):
    detect(database, desk.world)
    who = scoped(desk, role, scope)
    allowed = role in WRITERS and scope == "tenant"
    asked = [(MONTH, FEBRUARY, 200), (WARNING, STAFF, 200)]
    for (template, body, status), tail in itertools.product(asked, ("", "/proof")):
        response = ask(desk.http, who, template, tail, **body)
        assert response.status_code == (status if allowed else 403), response.content[:300]


@pytest.mark.parametrize(("role", "scope"), list(itertools.product((None, *Role), SCOPES)))
def test_permission_matrix_of_the_file(database, filed, role, scope):
    approved(database, filed)
    approved_draft(database, filed)
    where = {"tenant": "tenant", "criterion": filed["nodes"]["1.1.1"].criterion_key,
             "department": f"unit:{uuid.uuid4()}"}[scope]  # fmt: skip
    who = licensed(filed["org"], role, where)
    allowed = role in WRITERS and scope == "tenant"
    for tail in ("", "/proof"):
        response = submit(filed, tail, who)
        assert response.status_code == (200 if allowed else 403), response.content[:300]


def test_another_tenant_sees_nothing_of_the_first(database, desk, warned):
    other = licensed(desk.other, Role.CRITERION_OWNER)
    shown = proof(desk, WARNING, other, **STAFF)
    assert shown["figures"] == [] and shown["missing"] == []
    assert codes(proof(desk, MONTH, other, **FEBRUARY)) == ["no_framework"]
    fid = str(desk.framework_id)
    assert ask(desk.http, other, FILE, framework_id=fid).status_code == 404
