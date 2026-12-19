"""T-107: محرك ``coverage.weighted`` بلا قاعدة: الصيغة والحدود والإسناد و A2 (C17 ← C5)."""

from __future__ import annotations

import copy
import random

import pytest

from app.engines.api import InvalidEngineInput
from app.engines.coverage import CoverageWeighted
from app.engines.port import validate_inputs
from tests.engine_helpers import a2, compute, hashes, ids

ENGINE = CoverageWeighted()
EV = ids(8, seed=1)
NODE = ids(6, seed=2)
REQ = ids(6, seed=3)
VERSION = ids(1, seed=4)[0]


def snapshot() -> dict:
    """ثلاثة مستويات: معيار 1 بفرعيين (أحدهما بلا متطلبات)، ومعيار 2 بمتطلب يحتاج خط أساس."""
    return {
        "framework_version_id": VERSION,
        "framework_code": "ADAEP-2026-V2",
        "nodes": [
            {"node_id": NODE[0], "code": "1", "kind": "criterion", "weight": "60"},
            {"node_id": NODE[1], "code": "1.1", "kind": "subcriterion", "parent_code": "1",
             "weight": "50", "results_periods": [{"period": "2024", "evidence_item_ids": [EV[3]]},
                                                 {"period": "2025"}],
             "requirements": [
                 {"requirement_id": REQ[0], "weight": "70",
                  "approved_evidence_ids": [EV[1], EV[0]]},
                 {"requirement_id": REQ[1], "weight": "30", "pending": 2}]},
            {"node_id": NODE[2], "code": "1.2", "kind": "subcriterion", "parent_code": "1",
             "weight": "50"},
            {"node_id": NODE[3], "code": "2", "kind": "criterion", "weight": "40",
             "requirements": [{"requirement_id": REQ[2], "weight": "100", "requires_baseline": True,
                               "approved_evidence_ids": [EV[2]]}]},
        ],
    }  # fmt: skip


def by_code(output: dict) -> dict:
    return {n["code"]: n for n in output["nodes"]}


def test_weighted_coverage_follows_the_c5_formula():
    out, keys = compute(ENGINE, snapshot())
    nodes = by_code(out)
    assert nodes["1.1"]["coverage"] == "0.7000"  # 70 × 1 + 30 × 0 ÷ 100
    assert nodes["1.2"]["coverage"] is None  # بلا متطلبات: غير مقاس ولا يدخل أصله
    assert nodes["1"]["coverage"] == "0.7000"
    assert nodes["2"]["coverage"] == "0.0000"
    assert out["coverage"] == "0.4200"  # (60 × 0.7 + 40 × 0) ÷ 100
    assert keys == ("1.1:unapproved_evidence", "1.1:incomplete_results_period",
                    "2:kpi_without_baseline")  # fmt: skip


def test_shortfalls_use_the_coverage_result_gap_types():
    nodes = by_code(compute(ENGINE, snapshot())[0])
    assert nodes["1.1"]["shortfalls"] == [
        {"type": "unapproved_evidence", "requirement_id": REQ[1], "period": None},
        {"type": "incomplete_results_period", "requirement_id": None, "period": "2025"},
    ]
    assert nodes["2"]["shortfalls"][0]["type"] == "kpi_without_baseline"
    data = snapshot()
    data["nodes"][1]["requirements"][1]["pending"] = 0
    nodes = by_code(compute(ENGINE, data)[0])
    assert nodes["1.1"]["shortfalls"][0]["type"] == "missing_evidence"


def test_every_number_cites_its_approved_evidence():
    out = compute(ENGINE, snapshot())[0]
    nodes = by_code(out)
    assert nodes["1.1"]["evidence_item_ids"] == sorted([EV[0], EV[1], EV[3]])
    assert nodes["1"]["evidence_item_ids"] == nodes["1.1"]["evidence_item_ids"]
    assert out["evidence_item_ids"] == sorted([EV[0], EV[1], EV[2], EV[3]])
    assert nodes["1.1"]["requirements"][0]["evidence_item_ids"] == sorted([EV[0], EV[1]])


def test_completeness_needs_a_measure_no_shortfall_and_complete_children():
    data = snapshot()
    data["nodes"][1]["requirements"][1]["approved_evidence_ids"] = [EV[4]]
    data["nodes"][1]["results_periods"][1]["evidence_item_ids"] = [EV[5]]
    nodes = by_code(compute(ENGINE, data)[0])
    assert nodes["1.1"]["complete"] and nodes["1.1"]["coverage"] == "1.0000"
    assert not nodes["1.2"]["complete"]  # غير مقاس
    assert not nodes["1"]["complete"]


def test_baseline_satisfies_a_kpi_requirement():
    data = snapshot()
    data["nodes"][3]["requirements"][0]["baseline_evidence_ids"] = [EV[2]]
    out = compute(ENGINE, data)[0]
    assert by_code(out)["2"]["coverage"] == "1.0000"
    assert out["coverage"] == "0.8200"


def test_rounding_is_half_up_at_four_places_after_unrounded_aggregation():
    rows = ((REQ[0], "1", [EV[0]]), (REQ[1], "1", []), (REQ[2], "1", []))
    reqs = [{"requirement_id": r, "weight": w, "approved_evidence_ids": e} for r, w, e in rows]
    data = {"framework_version_id": VERSION, "framework_code": "X",
            "nodes": [{"node_id": NODE[0], "code": "1", "kind": "criterion", "weight": "100",
                       "requirements": reqs}]}  # fmt: skip
    assert compute(ENGINE, data)[0]["coverage"] == "0.3333"
    reqs[0]["weight"], reqs[2]["weight"] = "2", "0"  # 2 ÷ 3 = 0.66666…
    assert compute(ENGINE, data)[0]["coverage"] == "0.6667"
    reqs[0]["weight"], reqs[1]["weight"], reqs[2]["weight"] = "1", "1999", "0"
    assert compute(ENGINE, data)[0]["coverage"] == "0.0005"  # 0.0005 بالضبط يبقى


def test_half_up_rounds_the_midpoint_upwards():
    weights = ("1", "19999")  # 1 ÷ 20000 = 0.00005 ← 0.0001 لا 0.0000
    reqs = [{"requirement_id": REQ[i], "weight": w, "approved_evidence_ids": [EV[0]][:1 - i]}
            for i, w in enumerate(weights)]  # fmt: skip
    data = {"framework_version_id": VERSION, "framework_code": "X",
            "nodes": [{"node_id": NODE[0], "code": "1", "kind": "criterion", "weight": "100",
                       "requirements": reqs}]}  # fmt: skip
    assert compute(ENGINE, data)[0]["coverage"] == "0.0001"


def test_nothing_measured_gives_null_coverage_and_zero_weights_give_zero():
    data = {
        "framework_version_id": VERSION,
        "framework_code": "X",
        "nodes": [{"node_id": NODE[0], "code": "1", "kind": "criterion", "weight": "100"}],
    }
    out = compute(ENGINE, data)[0]
    assert out["coverage"] is None and out["evidence_item_ids"] == []
    data = snapshot()
    for n in data["nodes"]:
        n["weight"] = "0"
    out = compute(ENGINE, data)[0]
    assert by_code(out)["1"]["coverage"] == "0.0000" and out["coverage"] == "0.0000"


def test_input_order_does_not_change_either_hash():
    base = hashes(ENGINE, snapshot())
    rng = random.Random(7)  # noqa: S311 - ترتيب اختبار لا أمن
    for _ in range(10):
        data = copy.deepcopy(snapshot())
        rng.shuffle(data["nodes"])
        for n in data["nodes"]:
            rng.shuffle(n.get("requirements", []))
            for r in n.get("requirements", []):
                rng.shuffle(r.get("approved_evidence_ids", []))
        assert hashes(ENGINE, data) == base


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["nodes"].append(dict(d["nodes"][0])),  # رمز مكرر
        lambda d: d["nodes"][1].update(parent_code="9"),  # أصل غير موجود
        lambda d: d["nodes"][0].update(parent_code="1.1"),  # دورة
        lambda d: d["nodes"][1]["requirements"][0].update(weight="-1"),
        lambda d: d["nodes"][1]["requirements"][0].update(approved_evidence_ids=[EV[0], EV[0]]),
        lambda d: d["nodes"][3]["requirements"][0].update(baseline_evidence_ids=[EV[7]]),
        lambda d: d["nodes"][1]["requirements"].append(dict(d["nodes"][1]["requirements"][0])),
        lambda d: [r.update(weight="0") for r in d["nodes"][1]["requirements"]],
        lambda d: d["nodes"][1]["results_periods"][0].update(period="2024-Q5"),
        lambda d: d.update(nodes=[]),
        lambda d: d.update(extra=1),
    ],
)
def test_invalid_snapshots_are_rejected(change):
    data = snapshot()
    change(data)
    with pytest.raises(InvalidEngineInput):
        validate_inputs(ENGINE, data)


def test_a2_fifty_reruns_through_the_hub_give_one_output_hash(monkeypatch):
    assert len(a2(monkeypatch, ENGINE, snapshot())) == 1


def test_a_thousand_evidence_items_for_one_criterion_stay_within_the_default_input_budget():
    """DS-10.R032: 1000 دليل لمعيار واحد تُحسب برمجياً، بعدّ لا بساعة."""
    many = ids(1000, seed=9)
    data = {"framework_version_id": VERSION, "framework_code": "X",
            "nodes": [{"node_id": NODE[0], "code": "1", "kind": "criterion", "weight": "100",
                       "requirements": [{"requirement_id": REQ[0], "weight": "100",
                                         "approved_evidence_ids": many}]}]}  # fmt: skip
    out = compute(ENGINE, data)[0]
    assert out["coverage"] == "1.0000" and len(out["evidence_item_ids"]) == 1000
    from app.engines.api import EngineSettings
    from app.engines.port import canonical_json

    limit = EngineSettings.from_defaults().limits_for(ENGINE.engine_id).max_input_bytes
    model = validate_inputs(ENGINE, data)
    assert len(canonical_json(model.model_dump(mode="json"))) < limit


def test_output_gap_types_stay_open_for_c5_extensions():
    """CR-004 (T-108) يضيف أنواع فجوات: مخطط المخرج نمط لا قائمة مغلقة، فلا كسر."""
    from app.engines.coverage import ShortfallOut
    from app.engines.graph_chain import CapabilityOut

    assert ShortfallOut(type="unsupported_claim").type == "unsupported_claim"
    assert CapabilityOut(capability="x", status="partial", blocked_by=[],
                         evidence_item_ids=[]).status == "partial"  # fmt: skip
    schema = CoverageWeighted.describe()["outputs_schema"]
    assert "enum" not in str(schema["$defs"]["ShortfallOut"]["properties"]["type"])


def test_output_nodes_are_in_natural_order():
    """Q-284 البند 10: ``1.2`` قبل ``1.10``، و ``2`` قبل ``10``، ومفاتيح التبرير كذلك."""
    codes = ["1.10", "10", "1.2", "2", "1"]
    nodes = [{"node_id": n, "code": c, "kind": "criterion", "weight": "1",
              "requirements": [{"requirement_id": r, "weight": "1"}]}
             for n, r, c in zip(NODE, REQ, codes, strict=False)]  # fmt: skip
    out, keys = compute(ENGINE, {**snapshot(), "nodes": nodes})
    assert [n["code"] for n in out["nodes"]] == ["1", "1.2", "1.10", "2", "10"]
    assert [k.partition(":")[0] for k in keys] == ["1", "1.2", "1.10", "2", "10"]
