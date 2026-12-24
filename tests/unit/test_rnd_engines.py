"""T-209 (C24): محركات الإشارات الأربع والأثر الصافي وعتباتها
(DS-09.R007، DS-09.R009، DS-09.R010)."""

from __future__ import annotations

import copy
import json
import re
import uuid
from pathlib import Path

import pytest

from app.engines.api import EngineSettings, InvalidEngineInput, v1_hub
from app.maturity.api import MaturityInvalid
from app.maturity.policy import RND_PLATFORM, RndPolicyService, _parsed

ROOT = Path(__file__).resolve().parents[2]
RAW = json.loads(RND_PLATFORM.read_text(encoding="utf-8"))
AGENT, OTHER, FRAMEWORK = (str(uuid.UUID(int=n)) for n in (1, 2, 3))
_ids = iter(range(100, 10**9))


def compute(engine_id, inputs):
    hub = v1_hub(EngineSettings.from_defaults())
    made = hub._compute(hub.engine(engine_id), inputs, None)
    return made.output, made


def seen(adverse, total):
    return [{"id": str(uuid.UUID(int=next(_ids))), "adverse": n < adverse} for n in range(total)]


def drift(before, after, threshold=10, least=20):
    return {"agent_id": AGENT, "metric": "rejection", "before": seen(*before),
            "after": seen(*after), "min_records": least, "threshold": threshold}  # fmt: skip


# --- الانحراف ---


@pytest.mark.parametrize(("before", "after", "value", "exceeded"), [
    ((2, 20), (4, 20), "10.00", False),  # المساوي للعتبة لا يفتح دراسة
    ((2, 20), (5, 20), "15.00", True),
    ((10, 20), (2, 20), "-40.00", False),  # تحسن
    ((0, 20), (0, 20), "0.00", False),
])  # fmt: skip
def test_drift_compares_the_agent_with_its_own_earlier_window(before, after, value, exceeded):
    out, made = compute("drift.detect", drift(before, after))
    assert (out["value"], out["exceeded"], out["reason"]) == (value, exceeded, None)
    assert ("exceeded" in made.rationale_keys) is exceeded


@pytest.mark.parametrize(("before", "after"), [((0, 19), (20, 20)), ((0, 20), (19, 19)),
                                               ((0, 0), (20, 20))])  # fmt: skip
def test_too_few_records_are_not_measured_and_never_zero(before, after):
    out, _ = compute("drift.detect", drift(before, after))
    assert (out["value"], out["exceeded"], out["reason"]) == (None, False, "too_few_records")


def test_one_record_does_not_sit_in_both_windows():
    given = drift((0, 20), (0, 20))
    with pytest.raises(InvalidEngineInput):
        compute("drift.detect", {**given, "after": given["before"]})


# --- فروق الأطر ---


def change(criteria, threshold=0):
    return {"agent_id": AGENT, "framework_id": FRAMEWORK, "framework_code": "ISO",
            "from_version": 1, "to_version": 2, "criteria": criteria, "threshold": threshold,
            "changes": [{"criterion": "1.1", "codes": ["1.1.b", "1.1.a"]},
                        {"criterion": "2.1", "codes": ["2.1", "1.1.a"]}]}  # fmt: skip


@pytest.mark.parametrize(("criteria", "threshold", "codes", "exceeded"), [
    (["1.1"], 0, ["1.1.a", "1.1.b"], True), (["1.1"], 2, ["1.1.a", "1.1.b"], False),
    (["9"], 0, [], False), ([], 2, ["1.1.a", "1.1.b", "2.1"], True),
])  # fmt: skip
def test_a_new_version_reaches_only_the_agents_of_its_changed_nodes(
    criteria, threshold, codes, exceeded
):
    out, _ = compute("framework.change", change(criteria, threshold))
    assert (out["codes"], out["exceeded"]) == (codes, exceeded)


# --- الاختناق ---


def bottleneck(edges, focus="unit:D", threshold=1, **over):
    names = sorted({"unit:D", *(n for e in edges for n in e)})
    return {"graph": {"nodes": [{"id": n, "kind": "unit"} for n in names],
                      "edges": [{"source": a, "target": b, "kind": "needs"} for a, b in edges]},
            "focus": focus, "missing": [OTHER], "threshold": threshold, **over}  # fmt: skip


def test_a_bottleneck_counts_every_unit_that_waits_even_through_a_cycle():
    edges = [("unit:A", "unit:D"), ("unit:B", "unit:A"), ("unit:D", "unit:B"), ("unit:D", "unit:E")]
    out, _ = compute("graph.bottleneck", bottleneck(edges))
    assert out["waiting"] == [{"unit": "unit:A", "distance": 1}, {"unit": "unit:B", "distance": 2}]
    assert (out["value"], out["exceeded"]) == ("2.00", True)
    alone, _ = compute("graph.bottleneck", bottleneck([("unit:A", "unit:D")]))
    assert (alone["value"], alone["exceeded"]) == ("1.00", False)


def test_a_bottleneck_needs_a_missing_record_and_only_needs_edges():
    with pytest.raises(InvalidEngineInput):
        compute("graph.bottleneck", bottleneck([], missing=[]))
    given = bottleneck([("unit:A", "unit:D")])
    given["graph"]["edges"][0]["kind"] = "contains"
    with pytest.raises(InvalidEngineInput):
        compute("graph.bottleneck", given)
    with pytest.raises(InvalidEngineInput):
        compute("graph.bottleneck", bottleneck([], focus="unit:Z"))


# --- الأقران ---


def peers(mine, others, threshold=15):
    return {"agent": {"agent_id": AGENT, "reviews": seen(*mine)}, "min_records": 20,
            "threshold": threshold,
            "peers": [{"agent_id": str(uuid.UUID(int=50 + n)), "reviews": seen(*o)}
                      for n, o in enumerate(others)]}  # fmt: skip


def test_peers_compare_with_the_best_measured_peer():
    out, _ = compute("peer.compare", peers((8, 20), [(4, 20), (2, 20), (0, 5)]))
    assert out["best_agent_id"] == str(uuid.UUID(int=51))  # صاحب خمسة سجلات لا يُقارن به
    assert (out["acceptance"], out["best_acceptance"]) == ("60.00", "90.00")
    assert (out["value"], out["exceeded"]) == ("30.00", True)
    edge, _ = compute("peer.compare", peers((5, 20), [(2, 20)]))
    assert (edge["value"], edge["exceeded"]) == ("15.00", False)
    better, _ = compute("peer.compare", peers((0, 20), [(2, 20)]))
    assert (better["value"], better["exceeded"]) == ("-10.00", False)


@pytest.mark.parametrize(("mine", "others", "reason"), [
    ((0, 5), [(0, 20)], "too_few_records"), ((0, 20), [(0, 5)], "no_peer"),
    ((0, 20), [], "no_peer"),
])  # fmt: skip
def test_no_comparison_without_enough_records(mine, others, reason):
    out, _ = compute("peer.compare", peers(mine, others))
    assert (out["value"], out["exceeded"], out["reason"]) == (None, False, reason)


def test_an_agent_is_not_its_own_peer():
    given = peers((0, 20), [(0, 20)])
    given["peers"][0]["agent_id"] = AGENT
    with pytest.raises(InvalidEngineInput):
        compute("peer.compare", given)


# --- الأثر الصافي ---

RATE = {"reference_id": OTHER, "value": 100, "evidence_item_ids": [str(uuid.UUID(int=99))]}


def figure(value, unit="amount", basis="measured"):
    return {"value": value, "unit": unit, "basis": basis, "evidence_item_ids": [OTHER]}


def net(time=40, cost=0, sla=0, friction=0, risk=0, execution=0, **over):
    """الاحتكاك وكسب مستوى الخدمة بالساعات، والبقية بالمبلغ."""
    figures = {"time_saved": figure(time, "hours"), "cost_saved": figure(cost),
               "sla_gain": figure(sla, "hours"), "friction": figure(friction, "hours"),
               "compliance_risk": figure(risk), "execution_cost": figure(execution)}  # fmt: skip
    figures |= over.pop("figures", {})
    return {"study_id": AGENT, "months": 12, "currency": "SAR", "figures": figures,
            "mandates_reviewed": True, "conflicts": [], "hour_rate": None, "min_hours": 0,
            "min_amount": 0, **over}  # fmt: skip


def verdict(**given):
    out, made = compute("roi.net_institutional", net(**given))
    assert f"verdict:{out['verdict']}" in made.rationale_keys
    return out


def test_hours_and_money_are_never_added_without_an_approved_rate():
    out = verdict(time=40, sla=10, friction=20, cost=500, risk=100, execution=300)
    assert (out["net_hours"], out["net_amount"], out["net_total"]) == ("30.00", "100.00", None)
    assert out["verdict"] == "passed"
    priced = verdict(time=40, friction=10, cost=0, execution=2900, hour_rate=RATE)
    assert (priced["net_total"], priced["verdict"]) == ("100.00", "passed")
    assert RATE["evidence_item_ids"][0] in priced["evidence_item_ids"]
    # بلا سعر ساعة: ساعات موجبة لا تغطي مبلغاً سالباً
    assert verdict(time=40, friction=10, execution=2900)["verdict"] == "dropped"


@pytest.mark.parametrize(("given", "expected"), [
    ({"time": 10, "min_hours": 10}, "dropped"), ({"time": "10.01", "min_hours": 10}, "passed"),
    ({"time": 0}, "dropped"), ({"time": 5, "friction": 6, "cost": 900}, "dropped"),
    ({"time": 0, "cost": 1}, "passed"),
    ({"time": 10, "execution": 1000, "hour_rate": RATE}, "dropped"),
    ({"time": 10, "execution": 999, "hour_rate": RATE}, "passed"),
])  # fmt: skip
def test_the_net_must_exceed_the_threshold_not_equal_it(given, expected):
    out = verdict(**given)
    assert out["verdict"] == expected
    assert out["reason"] == ("below_threshold" if expected == "dropped" else None)


def test_a_missing_input_is_named_and_leaves_no_net():
    absent = {"value": None, "reason_ar": "لا قياس للاحتكاك بعد"}
    out = verdict(figures={"friction": absent}, hour_rate=RATE)
    assert (out["verdict"], out["reason"], out["missing"]) == (
        "incomplete", "not_measured", ["friction"])  # fmt: skip
    assert [out[k] for k in ("net_hours", "net_amount", "net_total")] == [None] * 3
    assert verdict(mandates_reviewed=False)["verdict"] == "incomplete"


def test_a_conflict_with_a_mandate_drops_whatever_the_net():
    absent = {"value": None, "reason_ar": "لا قياس بعد"}
    for given in ({"time": 10_000}, {"figures": {"friction": absent}}):
        out = verdict(conflicts=["M1"], **given)
        assert (out["verdict"], out["reason"]) == ("dropped", "mandate_conflict")


def test_estimates_stay_named_as_estimates():
    out = verdict(figures={"friction": figure(1, "hours", "estimated")})
    assert out["estimated"] == ["friction"]


@pytest.mark.parametrize("bad", [
    {"value": 5, "unit": "hours", "basis": "measured", "evidence_item_ids": []},
    {"value": 5, "unit": "hours", "evidence_item_ids": [OTHER]},
    {"value": None}, {"value": None, "reason_ar": "لم يُقس", "unit": "hours"},
    {"value": -1, "unit": "hours", "basis": "measured", "evidence_item_ids": [OTHER]},
    {"value": 5, "unit": "amount", "basis": "measured", "evidence_item_ids": [OTHER]},
])  # fmt: skip
def test_a_figure_carries_its_unit_basis_and_evidence_or_its_reason(bad):
    with pytest.raises(InvalidEngineInput):
        compute("roi.net_institutional", net(figures={"time_saved": bad}))


def test_all_six_inputs_are_required_and_a_conflict_needs_a_review():
    short = net()
    del short["figures"]["friction"]
    for bad in (short, net(conflicts=["M1"], mandates_reviewed=False), net(months=0)):
        with pytest.raises(InvalidEngineInput):
            compute("roi.net_institutional", bad)


# --- الحتمية ---


@pytest.mark.parametrize(("engine_id", "given"), [
    ("drift.detect", drift((2, 20), (9, 20))), ("framework.change", change(["2.1", "1.1"])),
    ("graph.bottleneck", bottleneck([("unit:A", "unit:D"), ("unit:B", "unit:A")])),
    ("peer.compare", peers((8, 20), [(4, 20), (2, 20)])),
    ("roi.net_institutional", net(hour_rate=RATE)),
])  # fmt: skip
def test_the_same_input_in_any_order_gives_the_same_hashes(engine_id, given):
    def turned(value):
        if isinstance(value, dict):
            return {k: turned(v) for k, v in reversed(value.items())}
        return [turned(v) for v in reversed(value)] if isinstance(value, list) else value

    first, second = compute(engine_id, given)[1], compute(engine_id, turned(given))[1]
    assert (first.input_hash, first.output_hash) == (second.input_hash, second.output_hash)
    assert v1_hub().engine(engine_id).determinism == "exact"


def test_no_model_is_reachable_from_the_signals():
    """DS-09.R007: صفر توكنز. لا استيراد لبوابة النماذج في محركات الإشارات ولا في الرصد."""
    files = [ROOT / "app/engines/rnd.py", ROOT / "app/engines/net_impact.py",
             *(ROOT / "app/maturity").glob("rnd*.py")]  # fmt: skip
    assert len(files) == 7
    for path in files:
        code = path.read_text(encoding="utf-8")
        assert not re.search(r"model_gateway|litellm|GatewayProposer|ModelGateway", code), path


# --- السياسة ---


def test_every_platform_threshold_is_marked_an_estimate():
    parsed = _parsed(RAW, RndPolicyService.model)
    assert len(parsed) == 8
    assert all(s["basis"] == "estimated" and s["source_ar"].startswith("[تقدير] ")
               for s in RAW.values())  # fmt: skip


@pytest.mark.parametrize(("name", "value"), [
    ("window_days", 0), ("min_records", 0), ("drift_points", 101), ("peer_points", -1),
    ("net_amount", -1), ("extra", 1),
])  # fmt: skip
def test_an_impossible_threshold_is_refused(name, value):
    content = copy.deepcopy(RAW)
    content[name] = {**RAW["net_hours"], "value": value}
    with pytest.raises(MaturityInvalid):
        _parsed(content, RndPolicyService.model)
