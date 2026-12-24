# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-211 على PostgreSQL حقيقي: بطاقات العائد من الدفتر كما هي، وكل رقم بقيوده، وصندوق اعتماد القيود
والمراجع يطابق ما يقبله مسار البت (C30؛ DS-08.R001، DS-08.R007، Q-331، Q-337)."""

from __future__ import annotations

import pytest

from app.cockpit.api import CockpitService, Ports
from app.policy.api import Grant, Role, Subject
from tests.integration.test_measurement_pg import (  # noqa: F401
    CONTRIBUTOR,
    NOW,
    REVIEWER,
    _as,
    http,
    ok,
    org_http,
    orgs,
    person,
    roi_contracts,
    two_roles,
    world,
    zb_contracts,
    zb_http,
)


@pytest.fixture
def board(world):
    state = world.http.app.state
    state.cockpit = CockpitService(Ports(ledger=state.measurement), clock=lambda: NOW)
    return world


def cards(board, who=None, period="2026"):
    _as(board.http, who or person(board.org, REVIEWER))
    return ok(board.http.get("/cockpit/cards", params={"period": period}))["returns"]


def by_key(returns):
    return {f["key"]: f for f in returns["figures"]}


def waiting(board, who):
    _as(board.http, who)
    groups = ok(board.http.get("/cockpit/inbox"))["groups"]
    return {g["kind"]: g for g in groups if g["kind"].startswith("roi_")}


def test_before_anything_counts_there_is_no_zero(board):
    figures = by_key(cards(board))
    assert set(figures) == {"direct_saving", "cost_avoidance", "cascade", "roi_multiple",
                            "achievement"}  # fmt: skip
    assert all(f["value"] is None and f["reason_ar"] for f in figures.values())


def test_every_amount_is_the_ledger_s_own_and_names_its_entries(board):
    entry = ok(board.record(board.ready()))
    shown = cards(board)
    assert by_key(shown)["direct_saving"]["value"] is None
    assert shown["not_counted"]["pending"] == [entry["id"]]
    ok(board.decide(entry))
    board.median(tolerance="0.2")
    guess = ok(board.decide(ok(board.record(
        {"reference_key": "study", "output_evidence_id": board.evidence()},
        "cost-avoidance"))))  # fmt: skip
    figures, [total] = by_key(cards(board)), board.summary()["currencies"]
    saving = figures["direct_saving.XTS"]
    assert (saving["value"], saving["basis"]) == (total["direct_saving"]["amount"], "measured")
    assert saving["entry_ids"] == [entry["id"]] and "قبل خصم" in saving["basis_ar"]
    assert figures["hours.XTS"]["value"] == total["direct_saving"]["hours_saved"]
    avoided = figures["cost_avoidance.XTS"]
    assert (avoided["value"], avoided["basis"]) == (total["cost_avoidance"]["amount"], "estimated")
    assert avoided["entry_ids"] == [guess["id"]] and "تقدير" in avoided["basis_ar"]
    for bound in ("low", "high"):
        assert figures[f"cost_avoidance.{bound}.XTS"]["value"] == total["cost_avoidance"][bound]
    assert figures["cascade.XTS"]["value"] is None and figures["cascade.XTS"]["reason_ar"]
    net = figures["net.XTS"]
    assert net["value"] is None and net["entry_ids"] == [entry["id"]] and net["reason_ar"]
    assert figures["roi_multiple"]["value"] is None
    for f in figures.values():
        assert f["value"] is None or f["entry_ids"] or f["record"]


def test_hours_without_a_cost_stay_hours(board):
    board.link()
    ok(board.decide(ok(board.record(board.body(**board.measured_period())))))
    figures = by_key(cards(board))
    assert (figures["hours_only"]["value"], figures["hours_only"]["unit_ar"]) == ("5.0000", "ساعة")
    assert not any(k.endswith(".XTS") for k in figures)


def test_a_reader_of_one_department_is_told_the_total_is_partial(board):
    entry = ok(board.decide(ok(board.record(board.ready()))))
    assert cards(board)["partial"] is False
    shown = cards(board, person(board.org, REVIEWER, "department", board.units))
    assert shown["partial"] is True and shown["hidden_ar"]
    ids = [i for f in shown["figures"] for i in f["entry_ids"]]
    assert set(ids) <= {entry["id"]}


@pytest.mark.parametrize("role", [None, *Role])
def test_only_a_ledger_reader_gets_the_section(board, role):
    shown = cards(board, person(board.org, role))
    allowed = role in (Role.CRITERION_OWNER, CONTRIBUTOR, REVIEWER)
    assert shown["available"] is allowed
    assert allowed or set(shown) == {"available", "reason_ar"}


@pytest.mark.parametrize("role", [None, *Role])
def test_the_inbox_shows_a_decision_exactly_to_who_may_take_it(board, role):
    entry = ok(board.record(board.ready()))
    reference = board.median(approve=False)
    who = person(board.org, role)
    found = waiting(board, who)
    listed = role is REVIEWER
    assert [i["id"] for i in found["roi_entry"]["items"]] == ([entry["id"]] if listed else [])
    assert [i["id"] for i in found["roi_reference"]["items"]] == (
        [reference["id"]] if listed else [])  # fmt: skip
    assert (board.decide(entry, who=who).status_code == 200) is listed
    _as(board.http, who)
    path = f"/measurement/references/{reference['id']}/approve"
    assert (board.http.post(path, json={}).status_code == 200) is listed
    after = waiting(board, person(board.org, REVIEWER))
    assert bool(after["roi_entry"]["items"]) is not listed


def test_an_author_is_told_that_another_person_decides(board):
    who = two_roles(board.org)
    entry = ok(board.record(board.ready(), who=who))
    found = waiting(board, who)["roi_entry"]
    assert (found["items"], found["own"], found["total"]) == ([], 1, 0)
    assert board.decide(entry, who=who).status_code == 403


def test_another_tenant_gets_nothing(board, orgs):
    ok(board.decide(ok(board.record(board.ready()))))
    board.median(approve=False)
    grants = frozenset({Grant(REVIEWER)})
    stranger = Subject(orgs[1].admin().user_id, orgs[1].id, grants)
    assert all(f["value"] is None for f in cards(board, stranger)["figures"])
    assert waiting(board, stranger)["roi_reference"]["total"] == 0
