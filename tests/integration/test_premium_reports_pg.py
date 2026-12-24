# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-207 على PostgreSQL حقيقي (C27، DS-05.R008؛ A1): كل رقم في التقرير بحاشية تصل إلى سجل قراره
وأدلته، وما لا دليل له يغيب ويُسمى بسببه، والأنواع لا تُجمع، والصافي من الدفتر وحده، والصلاحيات
(دور × نطاق)، والعزل، والتدقيق بلا مبالغ. كل ملف يُفتح ويُقرأ."""

from __future__ import annotations

import hashlib
import io
import itertools
import re
import uuid
import zipfile
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from app.advisor.api import AdvisorService, AdvisorSettings
from app.advisor.api import Ports as AdvisorPorts
from app.agents.api import AgentRegistry, LoaderSettings, SkillCatalog
from app.evidence.api import LedgerLookup
from app.gap_engine.api import GapService, GapSettings
from app.identity.api import TenantMarkets
from app.measurement.net import STATED_AR
from app.register.cards import CardService
from app.reports.export.service import ExportService, Ports
from app.reports.premium import document
from app.reports.premium.service import ReportService
from app.reports.premium.sources import Sources
from app.reports.premium.templates import templates
from tests import zb_samples as z
from tests import zb_triage_samples as t
from tests.evidence_helpers import person as licensed
from tests.integration.test_export_pg import lines
from tests.integration.test_measurement_pg import (  # noqa: F401
    CONTRIBUTOR,
    FEB,
    MAR,
    NOW,
    OWNER,
    REVIEWER,
    cascade_of,
    http,
    org_http,
    orgs,
    world,
    zb_http,
)
from tests.integration.test_net_saving_pg import LOCAL, compute, linked
from tests.integration.test_no_model_pg import MARCH, stated
from tests.integration.test_organization_api_pg import _as
from tests.integration.test_organization_pg import Gate
from tests.integration.test_zb_baseline_pg import ROLES, SCOPES, audits, frozen, person
from tests.integration.test_zb_triage_pg import ok, refused
from tests.proposed_contracts import (  # noqa: F401
    cost_contracts,
    no_model_contracts,
    roi_contracts,
    zb_contracts,
)

STAFF = {"audience_level": "executive_staff"}
TOP = {"audience_level": "top_leadership"}
Q1 = {"period": "2026-Q1"}
CERTIFICATE, QUARTER, PORTFOLIO = "return-certificate", "quarterly-saving-summary", "zb-portfolio"


@pytest.fixture
def desk(world, cost_contracts):
    state = world.http.app.state
    world.gaps = GapService(world.svc, GapSettings.from_defaults(), clock=lambda: NOW)
    registry = AgentRegistry(SkillCatalog.load(), Gate(), LoaderSettings.from_defaults())
    ports = AdvisorPorts(world.svc, world.gaps, None, registry, Gate())
    advisor = AdvisorService(ports, AdvisorSettings.from_defaults(), clock=lambda: NOW)
    state.reports = reporter(world.db, world.svc, advisor, world.gaps, ledger=state.measurement,
                             triage=state.zb_triage)  # fmt: skip
    return world


def reporter(database, svc, advisor, gaps, *, ledger=None, triage=None, drafting=None, now=NOW):
    """خدمة التقارير كما يجمعها ``app.main``، بساعة ثابتة."""
    lookup = LedgerLookup(database.app_conn)
    exports = ExportService(Ports(drafting, svc, gaps, lookup, TenantMarkets(database.app)),
                            clock=lambda: now)  # fmt: skip
    return ReportService(exports, svc, lookup, Sources(ledger, triage, gaps, advisor),
                         CardService(lookup, TenantMarkets(database.app), advisor),
                         clock=lambda: now)  # fmt: skip


def ask(world, template, who=None, tail="", **body):
    _as(world.http, who or licensed(world.org, OWNER))
    return world.http.post(f"/reports/{template}{tail}", json={**STAFF, **body})


def proof(world, template, **body):
    return ok(ask(world, template, tail="/proof", **body))


def report(world, template, **body):
    response = ask(world, template, **body)
    assert response.status_code == 200, response.json()
    assert response.headers["X-Content-SHA256"] == hashlib.sha256(response.content).hexdigest()
    return response


def avoided(world):
    """تجنب تكلفة معتمد، يومه يوم اعتماد مخرجه."""
    world.median(tolerance="0.2")
    body = {"reference_key": "study", "output_evidence_id": world.evidence()}
    return ok(world.decide(ok(world.record(body, "cost-avoidance"))))


def by_key(shown):
    return {f["key"]: f for f in shown["figures"]}


def codes(shown):
    return [m["code"] for m in shown["missing"]]


def drawer_holds(shown, text):
    """A1: حواشي الملف هي أرقام الدرج نفسها، ولكل رقم سجل قرار ودليل ومحرك."""
    noted = {n for x in text for n in re.findall(r"\[(F-[0-9]+)\]", x)}
    assert noted == {f["ref"] for f in shown["figures"]}
    for figure in shown["figures"]:
        assert figure["evidence_item_ids"] and figure["decision_records"] and figure["engines"]
        assert {r["id"] for r in figure["decision_records"]} <= set(" ".join(text).split())
    return len(shown["figures"])


def rank(world):
    _as(world.http, person(world.org, OWNER))
    return ok(world.http.post("/zb/portfolio"))


def tampered(data, old, new):
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as src, zipfile.ZipFile(out, "w") as dst:
        for name in src.namelist():
            part = src.read(name)
            if name == "word/document.xml":
                assert old.encode() in part
                part = part.replace(old.encode(), new.encode(), 1)
            dst.writestr(name, part)
    return out.getvalue()


# --- A1 على كل القوالب ---


def test_every_computed_number_of_the_ledger_templates_has_its_evidence(desk):
    entry = desk.counted_saving()
    linked(desk)
    desk.reference(**LOCAL)
    ok(compute(desk, entry))
    rank(desk)
    month = {"period": "2026-02", "situation": "achievement", **TOP}
    for template, body in ((CERTIFICATE, {"entry_id": entry["id"]}), (QUARTER, Q1),
                           (PORTFOLIO, {}), ("monthly-leadership", month)):  # fmt: skip
        shown = proof(desk, template, **body)
        assert drawer_holds(shown, lines(report(desk, template, **body).content)) >= 4, template


# --- الشهادة ودرج الإثبات ---


def test_every_figure_of_a_certificate_leads_to_its_decision_record(desk):
    entry = desk.counted_saving()
    shown = proof(desk, CERTIFICATE, entry_id=entry["id"])
    figures = by_key(shown)
    assert set(figures) == {"direct", "hours"}
    assert (figures["direct"]["value"], figures["hours"]["value"]) == ("100.50", "5")
    assert "قبل خصم" in figures["direct"]["claim_ar"]
    assert figures["direct"]["decision_records"] == [
        {"id": entry["decision_record_id"], "path": "output.amount"}]  # fmt: skip
    assert figures["direct"]["engines"][0].startswith("roi.direct_saving ")
    assert sorted(figures["direct"]["evidence_item_ids"]) == sorted(entry["evidence_item_ids"])
    assert shown["llm_assisted"] is False and codes(shown) == ["no_linked_calls"]
    file = report(desk, CERTIFICATE, entry_id=entry["id"])
    text = lines(file.content)
    assert "100.50 XTS [F-2]" in text and entry["decision_record_id"] in text
    assert any("ليست رأي مدقق ولا تعد بنتيجة" in x for x in text)
    assert not any("صافٍ" in x for x in text)
    order = [text.index(h) for h in (document.SUMMARY, document.KEY_FIGURES, "السياق",
                                     "الفجوة: ما ينقص", "الدليل", "التوصية", "الأثر",
                                     document.DRAWER)]  # fmt: skip
    assert order[0] < order[1] < order[2] < order[-1]
    assert file.content == report(desk, CERTIFICATE, entry_id=entry["id"]).content


def test_the_event_names_the_template_and_the_file_without_amounts(desk):
    entry = desk.counted_saving()
    file = report(desk, CERTIFICATE, entry_id=entry["id"])
    [event] = audits(desk.db, desk.org, "export.generated")
    assert event["resource"] == {"type": "report", "id": entry["id"]}
    assert event["details"] == {
        "kind": CERTIFICATE, "format": "docx", "template_version": 2,
        "template_sha256": templates()[CERTIFICATE].sha256, "register": "executive_staff",
        "register_matrix_source": "platform", "register_matrix_version": 3,
        "sha256": file.headers["X-Content-SHA256"], "size_bytes": len(file.content),
        "classification": "confidential",
        "counts": {"figures": 2, "evidence": 6, "missing": 1, "drafts": 0}, "cards": [],
    }  # fmt: skip
    proof(desk, CERTIFICATE, entry_id=entry["id"])
    assert len(audits(desk.db, desk.org, "export.generated")) == 1  # الدرج قراءة


def test_net_shows_beside_gross_only_once_the_ledger_has_it(desk):
    entry = desk.counted_saving()
    linked(desk)
    desk.reference(**LOCAL)
    assert codes(proof(desk, CERTIFICATE, entry_id=entry["id"])) == ["not_computed"]
    ok(compute(desk, entry))
    figures = by_key(proof(desk, CERTIFICATE, entry_id=entry["id"]))
    values = [figures[k]["value"] for k in ("direct", "model_cost", "net")]
    assert values == ["100.50", "15.00", "85.50"]
    assert figures["net"]["engines"][0].startswith("roi.net_saving ")
    assert "بعد خصم" in figures["net"]["claim_ar"]
    text = lines(report(desk, CERTIFICATE, entry_id=entry["id"], **TOP).content)
    assert text.index("85.50 XTS [F-4]") > text.index("100.50 XTS [F-2]")


def test_a_net_by_statement_says_so_and_shows_no_model_cost(desk, no_model_contracts):
    entry = desk.counted_saving()
    stated(desk)
    ok(compute(desk, entry))
    figures = by_key(proof(desk, CERTIFICATE, entry_id=entry["id"]))
    assert "model_cost" not in figures and figures["net"]["value"] == "100.50"
    assert STATED_AR in figures["net"]["claim_ar"]
    assert figures["net"]["engines"][0].startswith("roi.net_without_model ")
    report(desk, CERTIFICATE, entry_id=entry["id"])
    linked(desk, started_at=MARCH)
    shown = proof(desk, CERTIFICATE, entry_id=entry["id"])
    assert "net" not in by_key(shown) and codes(shown) == ["statement_void"]


def test_only_a_counted_entry_gets_a_certificate(desk):
    entry = ok(desk.record(desk.ready()))
    assert refused(ask(desk, CERTIFICATE, entry_id=entry["id"])) == "entry_not_counted"
    ok(desk.decide(entry))
    report(desk, CERTIFICATE, entry_id=entry["id"])
    desk.reject_evidence(entry["evidence_item_ids"][0])
    for tail in ("", "/proof"):
        assert refused(ask(desk, CERTIFICATE, tail=tail, entry_id=entry["id"])) == (
            "entry_not_counted")  # fmt: skip
    assert len(audits(desk.db, desk.org, "export.generated")) == 1
    assert ask(desk, CERTIFICATE, entry_id=str(uuid.uuid4())).status_code == 404


def test_an_avoidance_is_an_estimate_with_its_range(desk):
    entry = avoided(desk)
    figures = by_key(proof(desk, CERTIFICATE, entry_id=entry["id"]))
    assert {k: f["value"] for k, f in figures.items()} == {
        "avoidance": entry["amount"], "avoidance_low": entry["low"],
        "avoidance_high": entry["high"]}  # fmt: skip
    assert {f["basis_ar"] for f in figures.values()} == {"تقدير بوسيط إقليمي موثّق"}
    report(desk, CERTIFICATE, entry_id=entry["id"])


@pytest.mark.parametrize(
    ("old", "new", "code"),
    [("100.50", "900.50", "figure_mismatch"), ("[F-2]", "[F-1]", "figure_mismatch"),
     ("لا تعد بنتيجة", "توفر 40 ألفاً", "number_without_evidence")],
)  # fmt: skip
def test_a_number_that_does_not_match_its_note_blocks_the_file(desk, monkeypatch, old, new, code):
    entry = desk.counted_saving()
    build = document.build

    def forged(*args):
        data, known = build(*args)
        return tampered(data, old, new), known

    monkeypatch.setattr(document, "build", forged)
    response = ask(desk, CERTIFICATE, entry_id=entry["id"])
    assert refused(response) == "file_check_failed"
    assert code in {i["code"] for i in response.json()["detail"]["items"]}
    assert audits(desk.db, desk.org, "export.generated") == []


def test_a_figure_its_record_does_not_hold_blocks_the_file(desk, monkeypatch):
    entry = desk.counted_saving()
    gathered = ReportService._story

    def inflated(self, *args):
        story = gathered(self, *args)
        figure = story.figures[1]
        object.__setattr__(figure, "value", figure.value + Decimal(1))
        return story

    monkeypatch.setattr(ReportService, "_story", inflated)
    response = ask(desk, CERTIFICATE, entry_id=entry["id"])
    assert refused(response) == "file_check_failed"
    assert [i["code"] for i in response.json()["detail"]["items"]] == ["figure_not_in_record"]


# --- الملخص الربعي ---


def test_the_quarter_keeps_the_kinds_apart_and_equals_the_ledger(desk):
    body = desk.ready()
    waiting = ok(desk.record(body))
    first, second = (ok(desk.record({**body, "period": p})) for p in (FEB, MAR))
    ok(desk.decide(first)), ok(desk.decide(second))
    cascade = ok(desk.record(cascade_of(desk, first, desk.procedure("PR-20"),
                                        desk.procedure("PR-21")), "cascade"))  # fmt: skip
    ok(desk.decide(cascade))
    avoided(desk)  # يومه يوم اعتماد مخرجه، خارج الربع
    shown = proof(desk, QUARTER, **Q1)
    figures = by_key(shown)
    [total] = desk.summary(**{"from": "2026-01-01", "to": "2026-03-31"})["currencies"]
    assert figures["direct"]["value"] == total["direct_saving"]["amount"] == "201.00"
    assert figures["cascade"]["value"] == total["cascade"]["amount"] == "75.38"
    assert "ثقة منخفضة" in figures["cascade"]["basis_ar"]
    assert {r["id"] for r in figures["direct"]["decision_records"]} == {
        first["decision_record_id"], second["decision_record_id"]}  # fmt: skip
    assert waiting["status"] == "pending" and not {"net", "avoidance"} & set(figures)
    assert {"pending", "no_linked_calls", "gaps_not_computed"} == set(codes(shown))
    text = lines(report(desk, QUARTER, **Q1).content)
    assert "75.38 XTS [F-3]" in text and not any("276.38" in x for x in text)  # لا مجموع للنوعين


def test_a_quarter_ends_by_the_day_of_the_tenant(desk):
    with desk.db.owner_conn() as conn:
        conn.execute("UPDATE identity.tenants SET timezone = 'Asia/Riyadh' WHERE id = %s",
                     (desk.org.id,))  # fmt: skip
    service = desk.http.app.state.reports
    service._clock = lambda: datetime(2026, 3, 31, 19, 0, tzinfo=UTC)  # 31 مارس في الجهة
    assert refused(ask(desk, QUARTER, **Q1)) == "period_open"
    service._clock = lambda: datetime(2026, 3, 31, 21, 30, tzinfo=UTC)  # 1 أبريل في الجهة
    text = lines(report(desk, QUARTER, **Q1).content)
    assert document.NO_FIGURES in text and not any(re.search(r"\[F-", x) for x in text)
    for period in ("2026", "2026-Q5", "2026-03"):
        assert refused(ask(desk, QUARTER, period=period), 422) == "invalid_period"


def test_the_month_takes_only_what_falls_wholly_in_it(desk):
    body = desk.ready()
    first, second = (ok(desk.record({**body, "period": p})) for p in (FEB, MAR))
    ok(desk.decide(first)), ok(desk.decide(second))
    month = {"period": "2026-02", "situation": "achievement"}
    shown = proof(desk, "monthly-leadership", **{**TOP, **month})
    figures = by_key(shown)
    assert figures["direct"]["value"] == "100.50" and figures["hours"]["value"] == "5"
    assert [r["id"] for r in figures["direct"]["decision_records"]] == [first["decision_record_id"]]
    assert "no_linked_calls" in codes(shown)
    text = lines(report(desk, "monthly-leadership", **{**TOP, **month}).content)
    assert "100.50 XTS [F-2]" in text


# --- المحفظة ---


def test_the_portfolio_shows_paths_and_only_evidenced_figures(desk):
    desk.approved_output("PR-10")
    rank(desk)
    before = proof(desk, PORTFOLIO)
    assert before["figures"] == []
    assert {"score_without_evidence", "without_evidence", "no_counted_saving"} <= set(codes(before))
    item = desk.evidence()
    desk.link(evidence=item)
    shown = proof(desk, PORTFOLIO)
    figures = by_key(shown)
    assert (figures["processing_minutes"]["value"], figures["repetitions"]["value"]) == ("90", "2")
    assert figures["repetitions"]["evidence_item_ids"] == [item]
    text = lines(report(desk, PORTFOLIO).content)
    assert "90 دقيقة [F-1]" in text and "PR-10" in text
    desk.reject_evidence(item)
    assert proof(desk, PORTFOLIO)["figures"] == []


def test_the_portfolio_shows_waiting_time_by_its_own_evidence(desk):
    doc = desk.approved_output("PR-10", waiting_minutes=z.measured(35))
    rank(desk)
    item = desk.evidence()
    desk.link(doc, links=[{"step_no": 1, "metric": "waiting_minutes", "evidence_item_id": item}])
    [figure] = proof(desk, PORTFOLIO)["figures"]
    assert (figure["key"], figure["value"], figure["unit_ar"]) == ("waiting_minutes", "35", "دقيقة")
    assert figure["evidence_item_ids"] == [item]
    assert "35 دقيقة [F-1]" in lines(report(desk, PORTFOLIO).content)


def test_an_estimate_or_an_unranked_procedure_is_named_as_missing(desk):
    desk.approved_output("PR-11", waiting_minutes=z.stated(5))
    frozen(desk.http, desk.org, z.form("PR-12", steps=[t.counted(1)]))
    rank(desk)
    shown = proof(desk, PORTFOLIO)
    named = {(m["code"], m["about_ar"].split(" ")[0]) for m in shown["missing"]}
    assert ("unranked", "PR-12") in named and ("no_approved_path", "PR-12") in named
    assert shown["recommendations_ar"]


def test_a_portfolio_never_ranked_is_not_found(desk):
    assert ask(desk, PORTFOLIO).status_code == 404


# --- المتلقي والصيغة والصلاحيات والعزل ---


def test_the_reader_is_named_and_the_format_exists(desk):
    entry = desk.counted_saving()["id"]
    who = licensed(desk.org, OWNER)
    _as(desk.http, who)
    bare = desk.http.post(f"/reports/{CERTIFICATE}", json={"entry_id": entry})
    assert refused(bare, 422) == "audience_missing"
    unknown = ask(desk, CERTIFICATE, entry_id=entry, audience_level="ceo")
    assert refused(unknown, 422) == "audience_unknown"
    both = ask(desk, CERTIFICATE, entry_id=entry, reader_code="P1")
    assert refused(both, 422) == "audience_conflict"
    assert refused(ask(desk, CERTIFICATE, entry_id=entry, format="pdf"), 422) == "pdf_unavailable"
    assert ask(desk, CERTIFICATE, entry_id=entry, extra=1).status_code == 422
    assert ask(desk, "unknown", entry_id=entry).status_code in (404, 405)


@pytest.mark.parametrize(("role", "scope"), list(itertools.product(ROLES, SCOPES)))
def test_permission_matrix(desk, role, scope):
    entry = desk.counted_saving()["id"]
    who = person(desk.org, role, scope, desk.units)
    allowed = role in (OWNER, REVIEWER) and scope == "tenant"
    _as(desk.http, who)
    listed = desk.http.get("/reports/templates")
    assert listed.status_code == (200 if allowed else 403)
    for tail in ("", "/proof"):
        response = ask(desk, CERTIFICATE, who, tail, entry_id=entry)
        assert response.status_code == (200 if allowed else 403), response.content[:200]
        response = ask(desk, QUARTER, who, tail, **Q1)
        assert response.status_code == (200 if allowed else 403), response.content[:200]
        assert ask(desk, PORTFOLIO, who, tail).status_code == (404 if allowed else 403)
    assert len(audits(desk.db, desk.org, "export.generated")) == (2 if allowed else 0)


def test_another_tenant_gets_nothing(desk, orgs):
    entry = desk.counted_saving()["id"]
    other = licensed(orgs[1], OWNER)
    assert ask(desk, CERTIFICATE, other, entry_id=entry).status_code == 404
    shown = ok(ask(desk, QUARTER, other, "/proof", **Q1))
    assert shown["figures"] == [] and codes(shown) == ["no_framework"]


def test_templates_are_listed_with_their_fingerprints(desk):
    _as(desk.http, licensed(desk.org, REVIEWER))
    items = ok(desk.http.get("/reports/templates"))["items"]
    assert [i["id"] for i in items] == list(templates())
    assert [i["document_type"] for i in items] == [t.document_type for t in templates().values()]
    assert all(len(i["sha256"]) == 64 and i["version"] >= 1 for i in items)
