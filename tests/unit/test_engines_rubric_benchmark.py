"""T-107: ``maturity.rubric`` على مسطرة حزمة أبوظبي كما خزّنها محرك الأطر، و ``benchmark.gap``."""

from __future__ import annotations

import pytest

from app.engines.api import InvalidEngineInput
from app.engines.benchmark import BenchmarkGap
from app.engines.port import validate_inputs
from app.engines.rubric import MaturityRubric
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
    # (20 + 20 + 20 + 90 + 90 + 60 × 4) ÷ 9 = 53.33
    assert out["score"] == "53.33" and out["band"] == "most"
    assert out["weights_rule"] == "equal" and out["provisional"]
    assert "cap:A>B" in keys and "band:most" in keys and keys[-1] == "provisional"


def test_q269_band_edges_are_read_from_the_pack_not_the_code():
    out = compute(RUBRIC_ENGINE, rubric_inputs(dict.fromkeys("ABCDEFGHI", "0")))[0]
    assert out["band"] == "none" and out["score"] == "0.00"
    out = compute(RUBRIC_ENGINE, rubric_inputs(dict.fromkeys("ABCDEFGHI", "85")))[0]
    assert out["band"] == "all"
    out = compute(RUBRIC_ENGINE, rubric_inputs(dict.fromkeys("ABCDEFGHI", "84")))[0]
    assert out["band"] == "most"
    data = rubric_inputs(dict.fromkeys("ABCDEFGHI", "84"))
    data["rubric"]["bands"][-1]["low"] = "84"  # قراءة العربية: البيانات تحكم لا الكود
    data["rubric"]["bands"][-2]["high"] = "83"
    assert compute(RUBRIC_ENGINE, data)[0]["band"] == "all"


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
        lambda d: d.update(aggregation="formula"),  # T-105-cont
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
