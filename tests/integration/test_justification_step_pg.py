# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-206 على PostgreSQL حقيقي: بطاقة تبرير مسار خطوة: سببان من سجل القرار، وأرقام بأدلتها المعتمدة
وحدها، وما ينقص ظاهر، بسجل المتلقي (C26؛ DS-05.R004، G-08)."""

from __future__ import annotations

import itertools
import json
import uuid

import pytest

from app.evidence.api import LedgerLookup
from app.identity.api import TenantMarkets
from app.policy.api import Role
from app.register.cards import CardService
from app.register.texts import load_texts
from app.shared.contracts import validate
from app.shared.tenancy import tenant_scope
from tests import zb_samples as z
from tests import zb_triage_samples as t
from tests.integration.test_measurement_pg import (  # noqa: F401
    FIGURES,
    World,
    http,
    org_http,
    orgs,
    world,
    zb_http,
)
from tests.integration.test_organization_api_pg import _as
from tests.integration.test_zb_baseline_pg import ROLES, SCOPES, frozen, person
from tests.integration.test_zb_triage_pg import ok
from tests.proposed_contracts import (  # noqa: F401
    premium_contracts,
    roi_contracts,
    zb_contracts,
)

READERS = {Role.SYSTEM_ADMIN, Role.CRITERION_OWNER, Role.EVIDENCE_CONTRIBUTOR, Role.REVIEWER}
STAFF = {"audience_level": "executive_staff"}


@pytest.fixture
def cards(world, database):
    world.http.app.state.cards = CardService(
        LedgerLookup(database.app_conn), TenantMarkets(database.app), None
    )
    return world


def decision_of(world, doc=None, step=1):
    _as(world.http, person(world.org, Role.REVIEWER))
    run = ok(world.http.get(f"/zb/procedures/{(doc or world.doc)['id']}/triage"))
    return next(s["decision"]["id"] for s in run["steps"] if s["step_no"] == step)


def get(world, decision, who=None, **params):
    _as(world.http, who or person(world.org, Role.CRITERION_OWNER))
    return world.http.get(f"/justification-cards/zb-decision/{decision}", params=params)


def lacking(card):
    return {(m["code"], m["about"]) for m in card["missing"]}


def test_a_card_shows_only_figures_with_approved_evidence_and_names_the_rest(
    cards, premium_contracts
):
    decision = decision_of(cards)
    bare = ok(get(cards, decision, **STAFF))
    assert bare["numbers"] == [] and bare["sources"]["evidence_item_ids"] == []
    assert lacking(bare) == {("without_evidence", n) for n in (*FIGURES, "waiting_minutes")} | {
        ("saving_not_measured", None)}  # fmt: skip
    assert not any(ch.isdigit() for ch in bare["why_ar"])
    assert "90" not in json.dumps(bare["missing"], ensure_ascii=False)

    item = cards.evidence()
    cards.link(evidence=item)
    card = ok(get(cards, decision, **STAFF))
    assert {(n["key"], n["value"]) for n in card["numbers"]} == {
        ("processing_minutes", "90"), ("repetitions", "2")}  # fmt: skip
    assert all(n["evidence_item_ids"] == [item] and not n["checked"] for n in card["numbers"])
    assert card["why_ar"].count(f"[[EV:{item}]]") == 2
    assert lacking(card) == {("without_evidence", "waiting_minutes"), ("saving_not_measured", None)}
    record = ok(cards.http.get(f"/zb/procedures/{cards.doc['id']}/triage"))["decision_record_id"]
    assert card["sources"] == {"decision_record_id": record, "evidence_item_ids": [item]}
    assert [r["code"] for r in card["reasons"]] == ["WP-14"]
    assert card["status"] == "approved" and card["llm_assisted"] is False
    assert card["requires_human_approval"] is True
    for shown in (bare, card):
        validate("justification-card", shown)  # العقد المقترح (Q-338 البند 3)


def test_a_figure_leaves_the_card_when_its_evidence_stops_counting(cards):
    item, decision = cards.evidence(), decision_of(cards)
    cards.link(evidence=item)
    cards.reject_evidence(item)
    card = ok(get(cards, decision, **STAFF))
    assert card["numbers"] == [] and card["sources"]["evidence_item_ids"] == []
    assert {("not_provable", n) for n in FIGURES} <= lacking(card)
    assert all(m["message_ar"] for m in card["missing"])


def test_an_estimate_and_a_gap_are_named_and_never_shown(cards):
    doc = cards.approved_output("PR-10", waiting_minutes=z.stated(35))
    card = ok(get(cards, decision_of(cards, doc), **STAFF))
    assert ("estimated", "waiting_minutes") in lacking(card) and "35" not in card["why_ar"]


def test_waiting_time_enters_the_card_once_its_evidence_is_linked(cards):
    doc = cards.approved_output("PR-10", waiting_minutes=z.measured(35))
    decision, item = decision_of(cards, doc), cards.evidence()
    assert ("without_evidence", "waiting_minutes") in lacking(ok(get(cards, decision, **STAFF)))
    cards.link(doc, links=[{"step_no": 1, "metric": "waiting_minutes", "evidence_item_id": item}])
    card = ok(get(cards, decision, **STAFF))
    assert [(n["key"], n["value"], n["evidence_item_ids"]) for n in card["numbers"]] == [
        ("waiting_minutes", "35", [item])]  # fmt: skip


def test_every_path_has_its_two_lines_in_the_three_registers(cards):
    doc = frozen(cards.http, cards.org, t.eight_paths("PR-88"))
    _as(cards.http, person(cards.org, Role.EVIDENCE_CONTRIBUTOR))
    run = ok(cards.http.post(f"/zb/procedures/{doc['id']}/triage", json=t.assessment()))
    for step in run["steps"]:
        texts = load_texts()["paths"][step["path"]]
        for level in ("top_leadership", "department_head", "executive_staff"):
            card = ok(get(cards, step["decision"]["id"], audience_level=level))
            assert (card["register"], card["situation"]) == (level, "request")
            assert card["serves_you_ar"] == texts["serves"][level]
            assert card["reasons"] and card["proposal_ar"] == f"{texts['label_ar']}."
            assert "reason_not_described" not in {m["code"] for m in card["missing"]}


def test_the_recipient_is_stated_never_inferred_and_never_a_customer(cards):
    decision = decision_of(cards)
    for params, code in (
        ({}, "audience_missing"),
        ({"audience_level": "customer"}, "audience_conflict"),
        ({"audience_level": "minister"}, None),
        ({"reader_code": "NOPE"}, None),
        ({"reader_code": "E-S1.D1", **STAFF}, "audience_conflict"),
    ):
        detail = ok(get(cards, decision, **params), 422)["detail"]
        assert code in (None, detail["code"]), (params, detail)
    card = ok(get(cards, decision, reader_code="E-S1.D1"))
    assert card["register"] == "department_head"


def test_a_newer_baseline_marks_the_card(cards):
    decision = decision_of(cards)
    frozen(cards.http, cards.org, z.form("PR-9", steps=[t.counted(1), t.counted(2)]))
    assert ("superseded", None) in lacking(ok(get(cards, decision, **STAFF)))


@pytest.mark.parametrize(("role", "scope"), list(itertools.product(ROLES, SCOPES)))
def test_permission_matrix(cards, role, scope):
    decision = decision_of(cards)
    allowed = role in READERS and scope in ("tenant", "department")
    who = person(cards.org, role, scope, cards.units)
    assert get(cards, decision, who, **STAFF).status_code == (200 if allowed else 403)


def test_another_tenant_and_an_unknown_decision_see_nothing(cards, orgs):
    decision = decision_of(cards)
    stranger = person(orgs[1], Role.CRITERION_OWNER)
    assert get(cards, decision, stranger, **STAFF).status_code == 404
    assert get(cards, uuid.uuid4(), **STAFF).status_code == 404
    scoped = person(cards.org, Role.CRITERION_OWNER, "department", cards.units)
    assert get(cards, uuid.uuid4(), scoped, **STAFF).status_code == 403


def test_reading_a_card_writes_nothing(cards, database):
    decision = decision_of(cards)

    def events():
        with database.owner_conn() as conn, tenant_scope(conn, cards.org.id):
            return conn.execute("SELECT count(*) FROM audit.events").fetchone()

    before = events()
    ok(get(cards, decision, **STAFF))
    assert events() == before


def test_a_blocked_text_is_refused_not_rewritten(cards, monkeypatch):
    decision = decision_of(cards)
    serves = load_texts()["paths"]["simplify"]["serves"]
    monkeypatch.setitem(serves, "executive_staff", "يسعدني مساعدتك في هذه الخطوة")
    assert ok(get(cards, decision, **STAFF), 409)["detail"]["code"] == "card_blocked"


def test_without_a_service_the_answer_is_503(cards):
    cards.http.app.state.cards = None
    assert get(cards, uuid.uuid4(), **STAFF).status_code == 503
