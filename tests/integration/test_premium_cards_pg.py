# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-207-cont على PostgreSQL حقيقي: بطاقة التبرير المعتمدة داخل التقرير بمرجعها وبصمتها، وغير
المعتمدة أو التي سقط أساسها تغيب بسببها (C27 ← C26؛ DS-05.R004، DS-05.R008، A1)."""

from __future__ import annotations

import hashlib

import pytest

from app.engines.api import canonical_json
from app.policy.api import Role
from app.register.tenant import MatrixConflict
from app.reports.premium import document, justify
from tests.integration.test_measurement_pg import (  # noqa: F401
    http,
    org_http,
    orgs,
    world,
    zb_http,
)
from tests.integration.test_organization_api_pg import _as
from tests.integration.test_premium_reports_pg import (  # noqa: F401
    PORTFOLIO,
    STAFF,
    ask,
    desk,
    lines,
    proof,
    rank,
    report,
)
from tests.integration.test_zb_baseline_pg import audits, person
from tests.integration.test_zb_triage_pg import ok, refused
from tests.proposed_contracts import (  # noqa: F401
    cost_contracts,
    roi_contracts,
    zb_contracts,
)

APPROVED = "سبب البطاقة"


def only(shown):
    [card] = [c for c in shown["cards"] if c["embedded"]]
    return card


def reasons(shown):
    return {c["code"] for c in shown["cards"] if not c["embedded"]}


@pytest.fixture
def ranked(desk):
    """خطوة معتمدة المسار بدليل أرقامها، ومحفظة مرتبة."""
    desk.item = desk.evidence()
    desk.link(evidence=desk.item)
    rank(desk)
    desk.http.app.state.cards = desk.http.app.state.reports._cards
    return desk


def test_an_approved_step_brings_its_card_by_reference_and_hash(ranked):
    card = only(proof(ranked, PORTFOLIO))
    assert card["kind"] == "zb-decision" and card["card"]["status"] == "approved"
    # البصمة تعاد من البطاقة كما تعيدها واجهتها للقارئ نفسه
    _as(ranked.http, person(ranked.org, Role.CRITERION_OWNER))
    read = ok(ranked.http.get(f"/justification-cards/zb-decision/{card['id']}", params=STAFF))
    assert hashlib.sha256(canonical_json(read)).hexdigest() == card["sha256"]
    file = report(ranked, PORTFOLIO)
    text = lines(file.content)
    joined = "\n".join(text)
    assert document.CARDS in text and card["sha256"] in text and card["id"] in joined
    assert card["card"]["sources"]["decision_record_id"] in text
    [why] = [x for x in text if x.startswith("السبب المسجل")]
    assert "90" in why and "[EV-" in why and "[[EV" not in joined
    assert file.content == report(ranked, PORTFOLIO).content
    event = audits(ranked.db, ranked.org, "export.generated")[-1]
    assert event["details"]["cards"] == [
        {"kind": "zb-decision", "id": card["id"], "sha256": card["sha256"]}]  # fmt: skip


def test_the_card_follows_the_reader_of_the_report(ranked):
    staff = only(proof(ranked, PORTFOLIO))
    top = only(proof(ranked, PORTFOLIO, audience_level="top_leadership"))
    assert staff["card"]["register"] == "executive_staff"
    assert top["card"]["register"] == "top_leadership" and top["sha256"] != staff["sha256"]


def test_a_card_whose_evidence_lapsed_is_left_out_with_its_reason(ranked):
    ranked.reject_evidence(ranked.item)
    shown = proof(ranked, PORTFOLIO)
    assert reasons(shown) == {"evidence_lapsed"} and all(c["card"] is None for c in shown["cards"])
    text = lines(report(ranked, PORTFOLIO).content)
    assert document.NO_CARDS in text and justify.BARRED["evidence_lapsed"] in text
    assert not any(x.startswith("السبب المسجل") for x in text)


def test_an_undecided_step_is_left_out(ranked):
    with ranked.db.owner_conn() as conn:
        conn.execute("ALTER TABLE zero_bureaucracy.triage_decisions DISABLE TRIGGER USER")
        conn.execute("UPDATE zero_bureaucracy.triage_decisions SET status = 'pending',"
                     " decided_by = NULL, decided_at = NULL, accountable_position_id = NULL,"
                     " accountable_link_id = NULL, note_ar = NULL")  # fmt: skip
        conn.execute("ALTER TABLE zero_bureaucracy.triage_decisions ENABLE TRIGGER USER")
    shown = proof(ranked, PORTFOLIO)
    assert reasons(shown) == {"pending"} and not any(c["embedded"] for c in shown["cards"])
    assert justify.BARRED["pending"] in lines(report(ranked, PORTFOLIO).content)


def test_a_newer_baseline_leaves_the_card_out(ranked):
    ranked.procedure("PR-9")
    shown = proof(ranked, PORTFOLIO)
    assert "superseded" in reasons(shown) and not any(c["embedded"] for c in shown["cards"])


def test_a_blocked_card_and_the_limit_are_named_not_dropped(ranked, monkeypatch):
    monkeypatch.setattr(justify, "MAX_CARDS", 0)
    assert "over_limit" in reasons(proof(ranked, PORTFOLIO))
    monkeypatch.undo()
    source = ranked.http.app.state.reports._cards

    def blocked(*_, **__):
        raise MatrixConflict("card_blocked", APPROVED)

    monkeypatch.setattr(source, "card", blocked)
    shown = proof(ranked, PORTFOLIO)
    assert {c["reason_ar"] for c in shown["cards"] if c["code"] == "card_blocked"} == {APPROVED}


def test_a_number_changed_inside_a_card_blocks_the_file(ranked, monkeypatch):
    build = document.build

    def forged(header, story, register, annex):
        for link in story.cards:
            if link.card:
                changed = link.card["why_ar"]
                object.__setattr__(link, "card", {**link.card, "why_ar": changed + " توفر 40 ألفاً"})
        return build(header, story, register, annex)

    monkeypatch.setattr(document, "build", forged)
    assert refused(ask(ranked, PORTFOLIO)) == "file_check_failed"
