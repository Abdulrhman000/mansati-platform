"""مراجعة فاعلية المؤشر (T-108-cont2؛ DS-03.R026، DS-06.R007؛ Q-301، Q-302): بنود مسماة بمراجعها،
وبطاقة أبوظبي لإطارها وحده، والسقف، وبلا درجة، وما لا يحفظه النظام غير قابل للتقييم."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace as NS

import polars as pl
import pytest

from app.framework.api import default_registry
from app.gap_engine.effectiveness import (
    ADAEP,
    CARDS,
    FABRIC,
    RACER,
    KpiEffectiveness,
    card_of,
    review_inputs,
)
from app.gap_engine.review_texts import ADVICE, ITEMS, REACHED, REASONS, STATUSES
from app.gap_engine.sources import kpi_facts
from tests.engine_helpers import a2, compute, ids

E, S, V, B, P, N = ids(6, seed=108)
ROOT = Path(__file__).resolve().parents[2]
CARD = "adaep-model-2026-v2"
UP = {"2023": "80", "2024": "85", "2025": "91"}


def kpi(values=None, target="90", said=(), **changes):
    body = {
        "evidence_item_id": E, "series_id": S, "criterion_key": "FW:1.1", "node_code": "1.1.1",
        "direction": "higher_is_better", "target": target, "has_baseline": True,
        "has_formula": True, "has_source": True, "has_owner": True,
        "values": [{"period": p, "value": v}
                   for p, v in (UP if values is None else values).items()],
        "value_evidence_ids": [V], "baseline_evidence_ids": [B], "assessments": list(said),
    }  # fmt: skip
    return {**body, **changes}


def test_frequency_is_missing_only_where_the_contract_holds_it():
    def seen(**kw):
        return state(items(review(kpi(**kw)), "general")["frequency"])

    assert seen() == ("not_assessable", "not_held")
    assert seen(has_frequency=False) == ("missing", "not_recorded")
    assert seen(has_frequency=True) == ("met", None)


def says(aspect, confirmed=True, support=(), **extra):
    return {"aspect": aspect, "confirmed": confirmed, "evidence_item_ids": list(support), **extra}


ALL = (says("relevance"), says("target_justification"), says("attribution", support=[P]),
       says("benchmark", support=[N]))  # fmt: skip


def review(body=None, card=CARD):
    inputs = {"card": card, "kpis": [body or kpi()], "trend_periods": 3}
    output, _ = compute(KpiEffectiveness(), inputs)
    [found] = output["reviews"]
    return found


def items(found, scope):
    return {f["item"]: f for f in found["findings"] if f["scope"] == scope}


def state(f):
    return f["status"], f["reason"]


# --- فصل المراجع ---


def test_a_reached_target_without_benchmarking_names_it_under_adaep_only():
    adaep, other = review(), review(card=None)
    assert adaep["target_reached"] is True and other["target_reached"] is True
    missing = items(adaep, "framework")["benchmarking"]
    assert (missing["status"], missing["attribute"]) == ("missing", "I")
    assert missing["references"] == [ADAEP.model_dump()]
    assert items(other, "framework") == {}
    assert "benchmark" not in json.dumps(other)
    assert items(other, "general")["comparison"]["reason"] == "past_periods"  # FABRIC ص 22


def test_general_references_never_cite_the_award_card_and_the_reverse():
    found = review()
    general = {r["reference_id"] for f in items(found, "general").values() for r in f["references"]}
    card = {r["reference_id"] for f in items(found, "framework").values() for r in f["references"]}
    assert general == {RACER.reference_id, FABRIC.reference_id} and card == {CARD}
    assert all(f["attribute"] is None for f in items(found, "general").values())
    assert all(r["pages"] and r["edition"] for f in found["findings"] for r in f["references"])


def test_only_the_adaep_framework_has_a_card():
    assert dict(CARDS) == {CARD: CARD} and card_of("ADAEP-2026-V2") == CARD
    for other in ("ADAEP-COLLAB-2026", "GEM-2.1", "DGEP-2025", "ADAEP-2026", "FW"):
        assert card_of(other) is None
    for ref in (RACER, FABRIC):
        assert default_registry().rows[ref.reference_id].edition == ref.edition
    pack = json.loads(
        (ROOT / "config/framework_packs" / CARD / "framework.json").read_text(encoding="utf-8")
    )
    text = json.dumps(pack, ensure_ascii=False)
    assert "ADAEP-2026-V2" in text


# --- كل بند ---


def test_everything_recorded_and_confirmed_is_met_except_what_is_not_held():
    found = review(kpi(said=ALL))
    unknown = {f["item"] for f in found["findings"] if f["status"] != "met"}
    assert unknown == {"frequency", "metric_data", "learning"}
    assert {state(f) for f in found["findings"] if f["item"] in unknown} == {
        ("not_assessable", "not_held")}  # fmt: skip
    assert P in items(found, "general")["attribution"]["evidence_item_ids"]
    assert set(items(found, "general")["baseline"]["evidence_item_ids"]) == {E, B}


def test_an_empty_kpi_is_missing_by_name_not_invented():
    empty = kpi({}, None, has_baseline=False, has_formula=False, has_source=False, has_owner=False,
                value_evidence_ids=[], baseline_evidence_ids=[])  # fmt: skip
    found = review(empty)
    general, card = items(found, "general"), items(found, "framework")
    for name in ("definition", "source", "owner", "baseline", "target", "attribution"):
        assert state(general[name]) == ("missing", "not_recorded")
        assert general[name]["evidence_item_ids"] == []
    assert state(general["target_justification"]) == ("missing", "no_target")
    assert state(general["comparison"]) == ("missing", "no_comparison")
    assert state(general["relevance"]) == ("not_assessable", "awaiting_confirmation")
    assert general["unit"]["status"] == "met" and found["target_reached"] is None
    assert state(card["metric_data"]) == ("missing", "not_recorded")
    assert state(card["target_reached"]) == ("missing", "no_target")
    assert state(card["sustained_performance"]) == ("not_assessable", "too_few_periods")
    assert state(items(review(kpi({})), "framework")["target_reached"]) == (
        "not_assessable", "no_values")  # fmt: skip


def test_the_cap_holds_until_a_human_confirms_the_metric():
    card = items(review(kpi(said=ALL[1:])), "framework")
    assert state(card["metric_suitability"]) == ("not_assessable", "awaiting_confirmation")
    for name in ("target_ambition", "target_reached", "sustained_performance", "benchmarking"):
        assert (*state(card[name]), card[name]["capped_by"]) == ("not_assessable", "capped", "D")
    general = items(review(kpi(said=ALL[1:])), "general")
    assert general["target_justification"]["status"] == "met"  # السقف للبطاقة وحدها
    refused = items(review(kpi(said=[says("relevance", confirmed=False), *ALL[1:]])), "framework")
    assert state(refused["metric_suitability"]) == ("missing", "not_confirmed")
    assert refused["target_reached"]["reason"] == "capped"


def test_the_caps_match_the_pack():
    path = ROOT / "config/framework_packs" / CARD / "framework.json"
    caps = json.loads(path.read_text(encoding="utf-8"))["sheets"]["caps"]
    held = {f["attribute"] for f in review()["findings"] if f["scope"] == "framework"} - {"D"}
    assert {c["capped"] for c in caps if c["by"] == "D"} == held


@pytest.mark.parametrize(("values", "target", "expected"), [
    ({"2023": "90", "2024": "90", "2025": "90"}, "90", ("met", "sustained")),
    ({"2023": "60", "2024": "70", "2025": "80"}, "90", ("met", "improving")),
    ({"2023": "95", "2024": "70", "2025": "91"}, "90", ("missing", "not_sustained")),
    ({"2023": "60", "2024": "60", "2025": "60"}, None, ("missing", "not_sustained")),
    ({"2024": "95", "2025": "95"}, "90", ("not_assessable", "too_few_periods")),
])  # fmt: skip
def test_sustained_performance_over_the_existing_window(values, target, expected):
    found = review(kpi(values, target, said=ALL))
    assert state(items(found, "framework")["sustained_performance"]) == expected


def test_lower_is_better_is_read_in_its_direction():
    found = review(kpi({"2023": "30", "2024": "20", "2025": "9"}, "10", said=ALL,
                       direction="lower_is_better"))  # fmt: skip
    card = items(found, "framework")
    assert card["target_reached"]["status"] == "met"
    assert card["sustained_performance"]["reason"] == "improving"


def test_support_that_stopped_counting_is_asked_for_again():
    lapsed = [says("relevance", lapsed=True), says("target_justification", lapsed=True),
              says("attribution"), says("benchmark")]  # fmt: skip
    found = review(kpi(said=lapsed))
    general = items(found, "general")
    assert state(general["relevance"]) == ("not_assessable", "support_not_counted")
    assert state(general["target_justification"]) == ("missing", "support_not_counted")
    assert state(general["attribution"]) == ("missing", "support_not_counted")
    assert state(items(found, "framework")["benchmarking"]) == ("missing", "support_not_counted")


def test_an_unfavourable_benchmark_is_a_comparison_but_not_a_favourable_one():
    said = [says("relevance"), says("benchmark", confirmed=False, support=[N])]
    found = review(kpi({"2025": "91"}, said=said))
    assert state(items(found, "framework")["benchmarking"]) == ("missing", "not_favourable")
    assert items(found, "general")["comparison"]["reason"] == "similar_organisation"


# --- لا درجة، والنصوص، والحتمية ---


def test_the_output_has_no_score_and_every_code_has_a_text():
    found = review()
    keys = {k for f in found["findings"] for k in f} | set(found)
    assert not {k for k in keys if any(w in k for w in ("score", "weight", "rank", "percent"))}
    schema = KpiEffectiveness.outputs_model.model_json_schema()["$defs"]["Finding"]["properties"]
    assert set(schema["item"]["enum"]) == set(ITEMS)
    assert set(schema["status"]["enum"]) == set(STATUSES)
    assert set(schema["reason"]["anyOf"][0]["enum"]) == set(REASONS)
    assert "غير فعال" not in " ".join([ADVICE, REACHED, *REASONS.values()])


def test_a2_is_reproduced(monkeypatch):
    inputs = {"card": CARD, "kpis": [kpi(said=ALL)], "trend_periods": 3}
    assert len(a2(monkeypatch, KpiEffectiveness(), inputs)) == 1


# --- اللقطة من الفهرس ---


def index(*rows):
    base = {"criterion_key": "FW:1.1", "subcriterion_id": "n1", "unit_id": None}
    return NS(frame=pl.DataFrame([{**base, **r} for r in rows],
                                 schema_overrides={"unit_id": pl.String}))  # fmt: skip


def series(source=V):
    return {"id": S, "direction": "higher_is_better", "target": "90",
            "baseline": {"period": "2022", "value": "1", "source_evidence_item_id": source},
            "methodology": {"formula_ar": "أ ÷ ب", "source_ar": " ", "owner_unit_id": P},
            "values": [{"period": "2025", "value": "91",
                        "source_evidence_item_id": source}]}  # fmt: skip


NODE = [NS(id="n1", code="1.1.1", framework_code="ADAEP-2026-V2")]


def test_a_frozen_conflicting_kpi_is_not_reviewed():
    """قيمة أوقفها تعارض (T-116-cont) أو تغيّر نص (Q-298): ``counted`` خطأ، فلا مراجعة لها."""
    frozen = index({"id": E, "counted": False}, {"id": V, "counted": True})
    assert review_inputs(frozen, {E: series()}, NODE, {}, 3) is None


def test_the_snapshot_keeps_counted_evidence_only():
    said = {(E, "1.1.1"): [{"aspect": "benchmark", "outcome": "confirmed",
                            "evidence_item_ids": [N]}]}  # fmt: skip
    rows = index({"id": E, "counted": True}, {"id": V, "counted": True},
                 {"id": N, "counted": False})  # fmt: skip
    got = review_inputs(rows, {E: series()}, NODE, said, 3)
    [k] = got["kpis"]
    assert got["card"] == CARD and k["value_evidence_ids"] == [V]
    assert (k["has_formula"], k["has_source"], k["has_owner"]) == (True, False, True)
    assert k["assessments"] == [{"aspect": "benchmark", "confirmed": True,
                                 "evidence_item_ids": [], "lapsed": True}]  # fmt: skip
    KpiEffectiveness.inputs_model.model_validate(got)
    assert k["has_frequency"] is None
    assert review_inputs(rows, {E: series()}, NODE, {}, 3, {}, True)["kpis"][0][
        "has_frequency"] is False  # fmt: skip


def test_a_definition_agreed_in_a_conflict_decision_is_not_called_missing():
    """المنهجية قد تكون في قرار التعارض وحده (T-116-cont)، فلا يُقال إنها لم تُسجل."""
    doc = {**series(), "methodology": None}
    agreed = {E: {"formula_ar": "أ ÷ ب", "source_ar": "النظام", "frequency": "annual",
                  "has_owner": True}}  # fmt: skip
    rows = index({"id": E, "counted": True})
    [k] = review_inputs(rows, {E: doc}, NODE, {}, 3, agreed)["kpis"]
    assert k["has_formula"] and k["has_source"] and k["has_owner"] and k["has_frequency"]
    # والفجوة تقرأ التعريف نفسه (Q-309 البند 4)
    assert kpi_facts({E: doc}, agreed)[0]["methodology_documented"] is True
    assert kpi_facts({E: doc}, {"other": agreed[E]})[0]["methodology_documented"] is False
    half = {E: {"formula_ar": "أ ÷ ب", "source_ar": " "}}
    assert kpi_facts({E: doc}, half)[0]["methodology_documented"] is False
    outside = index({"id": E, "counted": True, "subcriterion_id": "gone"})
    assert review_inputs(outside, {E: series()}, NODE, {}, 3) is None
