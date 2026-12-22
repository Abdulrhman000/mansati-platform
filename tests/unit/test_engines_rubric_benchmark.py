"""T-107: ``maturity.rubric`` على مسطرة حزمة أبوظبي كما خزّنها محرك الأطر، و ``benchmark.gap``."""

from __future__ import annotations

from dataclasses import replace
from decimal import Decimal
from uuid import UUID

import pytest

from app.engines.api import InvalidEngineInput
from app.engines.benchmark import BenchmarkGap
from app.engines.port import validate_inputs
from app.engines.rubric import MaturityRubric, framework_inputs
from app.framework.api import leaf_weights
from app.framework.packs import PACKS_DIR, load
from tests.engine_helpers import a2, compute, hashes, ids

RUBRIC_ENGINE = MaturityRubric()
GAP_ENGINE = BenchmarkGap()
EV = ids(12, seed=11)


def adaep_rubric() -> dict:
    """المسطرة العامة لحزمة منظومة أبوظبي كما يقرؤها محرك الأطر (T-105): بيانات لا ثوابت."""
    draft = load(PACKS_DIR / "adaep-model-2026-v2", 10).frameworks[0].parsed.draft
    assert draft is not None and draft.rubric is not None
    return draft.rubric.as_dict()


def rubric_inputs(scores: dict[str, str], **extra) -> dict:
    rows = [{"attribute": a, "score": s, "evidence_item_ids": [EV[i]] if s != "0" else []}
            for i, (a, s) in enumerate(sorted(scores.items()))]  # fmt: skip
    return {"scope": "ADAEP-2026-V2:1.2", "rubric": adaep_rubric(), "scores": rows, **extra}


ALL_60 = dict.fromkeys("ABCDEFGHI", "60")


def test_the_pack_rubric_drives_bands_and_caps():
    data = rubric_inputs({**ALL_60, "A": "20", "D": "90", "E": "95"})
    out, keys = compute(RUBRIC_ENGINE, data)
    attrs = {a["attribute"]: a for a in out["attributes"]}
    assert attrs["B"]["raw"] == "60.00" and attrs["B"]["score"] == "20.00"
    assert attrs["B"]["capped_by"] == "A" and attrs["C"]["capped_by"] == "A"
    assert attrs["E"]["score"] == "90.00" and attrs["E"]["capped_by"] == "D"
    assert attrs["F"]["capped_by"] is None  # 60 دون سقف D (90)
    assert attrs["A"]["band"] == "some" and attrs["B"]["band"] == "some"
    assert attrs["D"]["band"] == "all" and attrs["F"]["band"] == "most"
    # الدليل لا ينشر أوزاناً للخصائص: لا درجة كلية ولا نطاق لها (T-105-cont2)
    assert out["score"] is None and out["band"] is None and attrs["A"]["weight"] is None
    assert out["weights_rule"] == "unpublished" and out["provisional"]
    assert "cap:A>B" in keys and keys[-1] == "provisional"


def test_q269_band_edges_are_read_from_the_pack_not_the_code():
    def bands(data):
        return {a["band"] for a in compute(RUBRIC_ENGINE, data)[0]["attributes"]}

    for value, band in (("0", "none"), ("84", "most"), ("85", "all")):
        assert bands(rubric_inputs(dict.fromkeys("ABCDEFGHI", value))) == {band}
    data = rubric_inputs(dict.fromkeys("ABCDEFGHI", "84"))
    data["rubric"]["bands"][-1]["low"] = "84"  # قراءة العربية: البيانات تحكم لا الكود
    data["rubric"]["bands"][-2]["high"] = "83"
    assert bands(data) == {"all"}


def test_no_weights_means_no_total_unless_there_is_one_attribute():
    rubric = {"attributes": [{"code": "X", "label_ar": "س"}],
              "stars": [{"stars": 2, "min_score": "31"}],
              "levels": [{"code": "L1", "label_ar": "أولي", "score": "10"}]}  # fmt: skip
    one = {"attribute": "X", "score": "40", "evidence_item_ids": [EV[0]]}
    out = compute(RUBRIC_ENGINE, {"scope": "S", "rubric": rubric, "scores": [one]})[0]
    assert (out["score"], out["stars"], out["level"]) == ("40.00", 2, "L1")
    assert out["weights_rule"] == "single" and not out["provisional"]
    rubric["attributes"].append({"code": "Y", "label_ar": "ص"})
    data = {"scope": "S", "rubric": rubric, "scores": [one, {**one, "attribute": "Y"}]}
    out = compute(RUBRIC_ENGINE, data)[0]
    assert (out["score"], out["stars"], out["level"], out["band"]) == (None,) * 4


def test_a_formula_refuses_a_node_without_a_published_weight():
    draft = initiative(0)[0]
    nodes = tuple(replace(n, weight=None, weight_source=None) for n in draft.nodes)
    with pytest.raises(ValueError, match="بلا وزن"):
        framework_inputs("X", replace(draft, nodes=nodes), {}, owner_confirmation_required=False)


def test_stated_weights_stars_and_levels():
    rubric = {"attributes": [{"code": "X", "label_ar": "س"}, {"code": "Y", "label_ar": "ص"}],
              "stars": [{"stars": 1, "min_score": "20"}, {"stars": 3, "min_score": "60"},
                        {"stars": 5, "min_score": "90"}],
              "levels": [{"code": "L1", "label_ar": "أولي", "score": "0"},
                         {"code": "L2", "label_ar": "متقدم", "score": "70"}]}  # fmt: skip
    data = {"scope": "STAR:1", "rubric": rubric,
            "scores": [{"attribute": "Y", "score": "40", "evidence_item_ids": [EV[1]]},
                       {"attribute": "X", "score": "80", "evidence_item_ids": [EV[0]]}],
            "weights": [{"attribute": "X", "weight": "3"},
                        {"attribute": "Y", "weight": "1"}]}  # fmt: skip
    out, keys = compute(RUBRIC_ENGINE, data)
    assert out["score"] == "70.00" and out["stars"] == 3 and out["level"] == "L2"
    assert out["weights_rule"] == "stated" and not out["provisional"]
    assert out["band"] is None and out["evidence_item_ids"] == sorted(EV[:2])
    data["owner_confirmation_required"] = True  # Q-268: أوزان حزمة بانتظار المالك
    assert compute(RUBRIC_ENGINE, data)[0]["provisional"]
    data["scores"][0]["score"] = data["scores"][1]["score"] = "0"
    out = compute(RUBRIC_ENGINE, data)[0]
    assert out["stars"] is None and out["level"] == "L1"


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["scores"][0].update(evidence_item_ids=[]),  # درجة موجبة بلا دليل
        lambda d: d["scores"].pop(),  # خاصية بلا درجة
        lambda d: d["scores"].append(dict(d["scores"][0])),
        lambda d: d["scores"][0].update(score="101"),
        lambda d: d["rubric"]["caps"].append({"by": "B", "capped": "A"}),  # دورة سقوف
        lambda d: d["rubric"]["bands"][1].update(low="0"),  # تداخل نطاقين
        lambda d: d.update(weights=[{"attribute": "A", "weight": "1"}]),
        lambda d: d.update(weights=[{"attribute": a, "weight": "0"} for a in "ABCDEFGHI"]),
        lambda d: d.update(aggregation="formula"),  # المسطرة بلا معادلة
    ],
)
def test_invalid_rubric_inputs_are_rejected(change):
    data = rubric_inputs(ALL_60)
    change(data)
    with pytest.raises(InvalidEngineInput):
        validate_inputs(RUBRIC_ENGINE, data)


def test_rubric_order_does_not_change_the_hashes(monkeypatch):
    data = rubric_inputs({**ALL_60, "A": "20"})
    flipped = {**data, "scores": list(reversed(data["scores"]))}
    assert hashes(RUBRIC_ENGINE, data) == hashes(RUBRIC_ENGINE, flipped)
    assert len(a2(monkeypatch, RUBRIC_ENGINE, data)) == 1


def test_inputs_without_formula_keep_their_recorded_hashes():
    """بصمتان ثابتتان من قبل ``dimensions`` و ``formula``: السجلات السابقة يُعاد إنتاجها (A2)."""
    data = {"scope": "PIN:1",
            "rubric": {"attributes": [{"code": "X", "label_ar": "س"},
                                      {"code": "Y", "label_ar": "ص"}],
                       "stars": [{"stars": 1, "min_score": "20"}]},
            "scores": [{"attribute": "X", "score": "80", "evidence_item_ids": [EV[0]]},
                       {"attribute": "Y", "score": "0"}],
            "weights": [{"attribute": "X", "weight": "3"},
                        {"attribute": "Y", "weight": "1"}]}  # fmt: skip
    assert hashes(RUBRIC_ENGINE, data) == (
        "1bf69335fbf7c7c821aa4c09462bd27d918527f6edd434e8b4d02680ac4cf269",
        "ea8f872c11d9bfb88e3b72a487c5123460d1862dcb61eb179813ee5c59ed9225",
    )


# --- درجة المبادرة من معادلة الحزمة (T-105-cont؛ Q-271، Q-272) ---

SI_SCORES = {"A.1": "3", "A.2": "2.5", "A.3": "4", "B.1": "3.5", "B.2": "2", "C.1": "1",
             "C.2": "0", "C.3": "4"}  # fmt: skip


def initiative(index: int = 0):
    pack = load(PACKS_DIR / "adaep-collaborative-initiatives-2026", 10)
    draft = pack.frameworks[index].parsed.draft
    assert draft is not None
    return draft, pack.summary()["owner_confirmation_required"]


def initiative_inputs(scores: dict[str, str], index: int = 0, **change) -> dict:
    draft, confirm = initiative(index)
    draft = replace(draft, **change)
    cited = {c: (Decimal(s), [UUID(EV[i])] if s != "0" else [])
             for i, (c, s) in enumerate(sorted(scores.items()))}  # fmt: skip
    return framework_inputs("ADGCI-2026-SI", draft, cited, owner_confirmation_required=confirm)


def test_an_initiative_score_is_computed_from_the_pack_data():
    out, keys = compute(RUBRIC_ENGINE, initiative_inputs(SI_SCORES))
    # A = .35×3 + .40×2.5 + .25×4 = 3.05؛ B = .45×3.5 + .55×2 = 2.675؛ C = .4×1 + .3×0 + .3×4 = 1.6
    # 100 × (.30×3.05 + .50×2.675 + .20×1.6) ÷ 4 = 100 × 2.5725 ÷ 4 = 64.3125
    assert out["score"] == "64.31"
    assert "formula:weighted_sum" in keys and out["weights_rule"] == "stated"
    assert out["provisional"]  # أوزان الدليل بانتظار تأكيد المالك (Q-270)
    assert out["level"] is None and all(a["band"] is None for a in out["attributes"])
    weights = {a["attribute"]: a["weight"] for a in out["attributes"]}
    assert weights["A.1"] == "10.50" and weights["B.2"] == "27.50"
    assert len(out["evidence_item_ids"]) == 7  # كل درجة موجبة بدليلها


@pytest.mark.parametrize("index", [0, 1, 2])
@pytest.mark.parametrize(("point", "score"), [("0", "0.00"), ("2", "50.00"), ("4", "100.00")])
def test_every_category_spans_0_to_100(index, point, score):
    leaves = leaf_weights(initiative(index)[0].nodes)
    assert sum(leaves.values()) == 100
    data = initiative_inputs(dict.fromkeys(leaves, point), index)
    assert compute(RUBRIC_ENGINE, data)[0]["score"] == score


def test_the_formula_and_weights_come_from_the_data_not_the_engine():
    draft, _ = initiative()
    half = replace(draft.rubric.formula, multiplier=Decimal(50))
    data = initiative_inputs(SI_SCORES, rubric=replace(draft.rubric, formula=half))
    assert compute(RUBRIC_ENGINE, data)[0]["score"] == "32.16"  # 32.15625
    swap = {"A": Decimal(50), "B": Decimal(30)}
    nodes = tuple(replace(n, weight=swap.get(n.code, n.weight)) for n in draft.nodes)
    data = initiative_inputs(SI_SCORES, nodes=nodes)
    assert compute(RUBRIC_ENGINE, data)[0]["score"] == "66.19"  # 100 × 2.6475 ÷ 4 = 66.1875


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["scores"][0].update(score="2.7"),  # ليست على خطوة 0.5
        lambda d: d["scores"][0].update(score="4.5"),
        lambda d: d["scores"].pop(),  # بند بلا درجة
        lambda d: d["scores"][0].update(attribute="A"),  # معيار لا بند طرفي
        lambda d: d["scores"][0].update(evidence_item_ids=[]),
        lambda d: d.pop("weights"),
        lambda d: d.pop("aggregation"),  # معادلة لا يحل محلها المتوسط صامتاً
        lambda d: d["rubric"]["formula"].update(divisor="0"),
        lambda d: d["rubric"]["formula"].update(kind="python"),
    ],
)
def test_invalid_formula_inputs_are_rejected(change):
    data = initiative_inputs(SI_SCORES)
    change(data)
    with pytest.raises(InvalidEngineInput):
        validate_inputs(RUBRIC_ENGINE, data)


def test_a_framework_without_a_formula_has_no_formula_inputs():
    draft = load(PACKS_DIR / "adaep-model-2026-v2", 10).frameworks[0].parsed.draft
    with pytest.raises(ValueError, match="بلا معادلة"):
        framework_inputs("ADAEP", draft, {}, owner_confirmation_required=True)


def test_initiative_score_is_reproducible(monkeypatch):
    assert len(a2(monkeypatch, RUBRIC_ENGINE, initiative_inputs(SI_SCORES))) == 1


# --- benchmark.gap ---


def gap_inputs(**extra) -> dict:
    return {
        "metric_key": "kpi.response_time",
        "unit": "يوم",
        "direction": "lower_is_better",
        "actual": {"value": "5.9", "evidence_item_ids": [EV[0]]},
        "benchmarks": [
            {"benchmark_id": b, "kind": k, "value": v, "evidence_item_ids": [EV[i]]}
            for b, k, v, i in (("lead.gcc", "leading", "5", 3), ("int.2024", "internal", "6.5", 1),
                               ("peer.a", "competitive", "5.9", 2))
        ],
        **extra,
    }  # fmt: skip


def test_gaps_are_signed_by_direction_and_relative_to_the_benchmark():
    out, keys = compute(GAP_ENGINE, gap_inputs())
    gaps = {g["benchmark_id"]: g for g in out["gaps"]}
    assert [g["kind"] for g in out["gaps"]] == ["internal", "competitive", "leading"]
    assert gaps["lead.gcc"] == {"benchmark_id": "lead.gcc", "kind": "leading", "gap": "0.9",
                                "relative_gap": "0.1800", "status": "behind",
                                "evidence_item_ids": sorted([EV[0], EV[3]])}  # fmt: skip
    assert gaps["int.2024"]["gap"] == "-0.6" and gaps["int.2024"]["status"] == "ahead"
    assert gaps["peer.a"]["gap"] == "0" and gaps["peer.a"]["status"] == "at_par"
    assert out["largest_gap"] == "lead.gcc" and out["actual"] == "5.9"
    assert keys == ("internal:int.2024:ahead", "competitive:peer.a:at_par",
                    "leading:lead.gcc:behind")  # fmt: skip


def test_higher_is_better_tolerance_and_zero_benchmark():
    data = gap_inputs(direction="higher_is_better", tolerance="0.5")
    data["benchmarks"].append({"benchmark_id": "zero", "kind": "internal", "value": "0",
                               "evidence_item_ids": [EV[4]]})  # fmt: skip
    gaps = {g["benchmark_id"]: g for g in compute(GAP_ENGINE, data)[0]["gaps"]}
    assert gaps["int.2024"]["gap"] == "0.6" and gaps["int.2024"]["status"] == "behind"
    assert gaps["lead.gcc"]["status"] == "ahead"
    assert gaps["zero"]["relative_gap"] is None and gaps["zero"]["status"] == "ahead"


def test_nothing_behind_has_no_largest_gap():
    data = gap_inputs()
    data["benchmarks"] = data["benchmarks"][1:2]
    assert compute(GAP_ENGINE, data)[0]["largest_gap"] is None


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["actual"].update(evidence_item_ids=[]),
        lambda d: d["benchmarks"][0].update(evidence_item_ids=[]),
        lambda d: d["benchmarks"].append(dict(d["benchmarks"][0])),
        lambda d: d["benchmarks"][0].update(kind="national"),
        lambda d: d.update(benchmarks=[]),
        lambda d: d.update(tolerance="-1"),
        lambda d: d["actual"].update(value="NaN"),
    ],
)
def test_invalid_benchmark_inputs_are_rejected(change):
    data = gap_inputs()
    change(data)
    with pytest.raises(InvalidEngineInput):
        validate_inputs(GAP_ENGINE, data)


def test_benchmark_a2(monkeypatch):
    data = gap_inputs()
    flipped = {**data, "benchmarks": list(reversed(data["benchmarks"]))}
    assert hashes(GAP_ENGINE, data) == hashes(GAP_ENGINE, flipped)
    assert len(a2(monkeypatch, GAP_ENGINE, data)) == 1
