"""T-106-cont3 بلا قاعدة: الدليل الموقوف في ``gap.detect`` 1.2.0، ونظير المتطلب الذي أُعيدت صياغته
(C4، C5؛ DS-06.R007؛ Q-298 البند 2)."""

from __future__ import annotations

import uuid
from types import SimpleNamespace as NS

import pytest

from app.engines.api import InvalidEngineInput
from app.evidence.carry import match_requirement
from app.gap_engine.engine import GapDetect
from app.gap_engine.suspension import (
    ACTION,
    CAUSE,
    DECIDE,
    LOST,
    LOWERED,
    RERUN,
    UNCHANGED,
    UNKNOWN,
    explain,
)
from app.policy.api import roles_with
from tests.engine_helpers import a2, compute
from tests.gap_samples import EV, REQ, UNIT, World
from tests.unit.test_gap_engine import RISING, gaps, of

ENGINE = GapDetect()


def caused(found):
    return {(g["type"], g["requirement_id"]): g["suspended_evidence_ids"] for g in found}


def test_a_gap_caused_by_suspension_names_its_evidence_and_a_missing_one_does_not():
    world = World().node("1", "document", "document", "document")
    world.item(0, "1", "suspended", req=0).item(1, "1", req=1)
    found = gaps(world)
    assert caused(of(found, "missing_evidence")) == {
        ("missing_evidence", REQ[0]): [EV[0]], ("missing_evidence", REQ[2]): []}  # fmt: skip
    [held] = [g for g in found if g["requirement_id"] == REQ[0]]
    # النوع والشدة كما هما، والموقوف ليس سنداً
    assert held["severity"] == "high" and held["evidence_item_ids"] == []
    [partial] = of(found, "partial_practice")
    assert partial["suspended_evidence_ids"] == []  # المتطلب الثالث ناقص ولو احتُسب الموقوف
    assert "unsupported_claim" not in {g["type"] for g in found}  # الموقوف ليس مرفوضاً


def test_a_requirement_still_met_by_other_evidence_has_no_gap():
    world = World().node("1", "document").item(0, "1", "suspended", req=0).item(1, "1", req=0)
    assert gaps(world) == []


def test_periods_claims_and_effectiveness_follow_the_same_rule():
    world = World().node("1", "document", periods=("2025",))
    world.item(0, "1", req=0).item(1, "1", "suspended", date="2025", unit=0)
    world.kpi(2, "1", RISING, status="suspended", target="75")
    world.claims = [
        {"claim_key": "none", "node_code": "1", "evidence_item_ids": [EV[1]]},
        {"claim_key": "wide", "node_code": "1", "evidence_item_ids": [EV[0], EV[1]],
         "scope_unit_ids": [UNIT[0]]},
        {"claim_key": "gone", "node_code": "1", "evidence_item_ids": []},
    ]  # fmt: skip
    found = {(g["type"], g["subject"]): g for g in gaps(world)}
    held = {k: g["suspended_evidence_ids"] for k, g in found.items()}
    assert held == {
        ("incomplete_results_period", None): sorted([EV[1], EV[2]]),
        ("unsupported_claim", "claim:none"): [EV[1]],
        ("partial_practice", "claim:wide"): [EV[1]],
        ("unsupported_claim", "claim:gone"): [],
        ("existence_without_effectiveness", None): sorted([EV[1], EV[2]]),
    }
    assert found["partial_practice", "claim:wide"]["reason"] == "scope"  # السبب الأصلي يبقى


def test_a_suspended_kpi_still_needs_its_definition_but_is_not_cited():
    world = World().node("1", "document").item(0, "1", req=0)
    world.kpi(1, "1", RISING, status="suspended", baseline=False, methodology=False, target="70")
    found = gaps(world)
    for type_ in ("kpi_without_baseline", "kpi_without_methodology"):
        [gap] = of(found, type_)
        assert gap["evidence_item_ids"] == [] and gap["suspended_evidence_ids"] == []


def test_a_suspended_item_on_a_removed_node_is_still_reported():
    world = World().node("1", "document").item(0, "1", req=0).item(1, "9", "suspended")
    world.evidence[1]["review"] = ["changed", "removed"]
    [gap] = of(gaps(world), "undocumented_practice")
    assert (gap["reason"], gap["severity"], gap["evidence_item_ids"]) == ("removed", "low", [])


def test_the_snapshot_needs_the_second_coverage_exactly_when_something_is_suspended(monkeypatch):
    held = World().node("1", "document").item(0, "1", "suspended", req=0).inputs()
    plain = World().node("1", "document").item(0, "1", req=0).inputs()
    whole = held["coverage_with_suspended"]
    for bad in ({**held, "coverage_with_suspended": None},
                {**plain, "coverage_with_suspended": whole},
                {**held, "coverage_with_suspended": {**whole, "nodes": []}}):  # fmt: skip
        with pytest.raises(InvalidEngineInput):
            compute(ENGINE, bad)
    assert len(a2(monkeypatch, ENGINE, held)) == 1


# --- نظير المتطلب ---


def node(*requirements):
    return NS(requirements=[NS(id=uuid.uuid4(), description_ar=d, type=t)
                            for d, t in requirements])  # fmt: skip


def matched(old, new, i):
    found = match_requirement(old, new, old.requirements[i].id)
    return next((n for n, r in enumerate(new.requirements) if r.id == found), None)


def test_a_reworded_requirement_maps_only_when_its_successor_is_the_single_candidate():
    doc, kpi = "document", "kpi_series"
    old = node(("أ", doc), ("ب", doc), ("ج", kpi))
    assert [matched(old, node(("ب", doc), ("أ معدل", doc), ("ج", kpi)), i)
            for i in range(3)] == [1, 0, 2]  # fmt: skip
    assert matched(old, node(("س", doc), ("ص", doc)), 0) is None  # التباس
    assert matched(old, node(("ب", doc), ("س", doc), ("ص", doc)), 0) is None  # وزيادة متطلب
    assert matched(old, node(("ب", doc)), 0) is None  # حُذف
    assert matched(old, node(("أ", kpi), ("ب", doc), ("ج", kpi)), 0) is None  # تغيّر نوعه
    twice = node(("أ", doc), ("أ", doc))
    assert [matched(twice, node(("أ", doc), ("ب", doc)), i) for i in range(2)] == [0, 1]
    assert match_requirement(old, old, None) is None


# --- التفسير ---


def record(coverage, nodes, **inputs):
    out = [{"code": c, "coverage": v} for c, v in nodes.items()]
    return NS(id=uuid.uuid4(), inputs=inputs, output={"coverage": coverage, "nodes": out})


def told(keys=None, items=(), hidden=None, then=("e1",), low="0.0000"):
    criteria = [{"node_id": "n1", "code": "1.1", "criterion_key": "F:1.1"},
                {"node_id": "n2", "code": "1.2", "criterion_key": "F:1.2"}]  # fmt: skip
    evidence = [{"evidence_item_id": i, "node_id": "n1", "status": "suspended"} for i in then]
    gaps_ = record(None, {}, criteria=criteria, evidence=evidence)
    before = record("0.7500", {"1.1": "1.0000", "1.2": "0.5000"})
    after = record("0.2500", {"1.1": low, "1.2": "0.5000"})
    return explain(after, before if then else None, gaps_, items, hidden or {}, keys)


CHANGED = CAUSE["changed"]


def item(i="e1", key="F:1.1", lost=False, reason="changed"):
    return {"evidence_id": i, "criterion_key": key, "requirement_lost": lost, "reason": reason}


def test_the_drop_is_told_with_both_numbers_and_what_to_do():
    out = told(items=[item()])
    assert (out["coverage"]["counted"], out["coverage"]["with_suspended"]) == ("0.2500", "0.7500")
    assert [(n["code"], n["counted"], n["with_suspended"]) for n in out["nodes"]] == [
        ("1.1", "0.0000", "1.0000")]  # fmt: skip
    assert (
        out["message_ar"].startswith(LOWERED.format(cause=CHANGED))
        and not out["outdated"]
        and out["hidden"] == 0
    )
    assert told(items=[item()], low="1.0000")["message_ar"].startswith(
        UNCHANGED.format(cause=CHANGED)
    )
    assert LOST in told(items=[item(lost=True)])["message_ar"]


def test_a_partial_reader_sees_only_its_criteria():
    mine = told(keys={"F:1.1"}, hidden={"e1": "F:1.1"})
    assert mine["coverage"]["counted"] is None and mine["coverage"]["with_suspended"] is None
    assert mine["items"] == [] and mine["hidden"] == 1 and not mine["outdated"]
    assert told(keys={"F:1.2"}, items=[item()]) is None


def test_a_review_after_the_run_asks_for_a_new_one():
    assert told()["message_ar"] == RERUN.strip() and told()["outdated"]
    since = told(items=[item()], then=())  # أُوقف بعد التشغيل
    assert since["outdated"] and since["message_ar"].endswith(RERUN)
    assert told(then=()) is None


def test_the_reviewing_roles_come_from_the_policy_table():
    assert roles_with("evidence.approve") == ["reviewer"] and roles_with("engine.run") == []


def test_a_dispute_is_told_apart_from_a_changed_text():
    disputed = item(reason="disputed")
    alone = told(items=[disputed])["message_ar"]
    assert alone == LOWERED.format(cause=CAUSE["disputed"]) + DECIDE
    both = told(items=[item("e1"), item("e2", reason="disputed")], then=("e1", "e2"))["message_ar"]
    assert CHANGED in both and CAUSE["disputed"] in both and ACTION in both and DECIDE in both
    unseen = told(hidden={"e1": "F:1.1"})["message_ar"]  # خارج نطاق القارئ: لا يُدّعى سبب بعينه
    assert unseen.startswith(LOWERED.format(cause=UNKNOWN)) and CHANGED not in unseen
