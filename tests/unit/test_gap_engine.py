"""T-108: محرك الفجوات ``gap.detect`` بلا قاعدة: كل نوع بحالاته الحدية، والإلزام، والمعرّفات الثابتة،
و A2 (C5؛ DS-03.R026، DS-06.R007، DS-07.R007؛ CR-004 البندان 1 و 2، والحالات CJ-001..CJ-008)."""

from __future__ import annotations

import random
from decimal import Decimal

import pytest

from app.engines.api import InvalidEngineInput, natural_key
from app.engines.port import validate_inputs
from app.gap_engine.engine import GapDetect, improved, period_key, reached
from app.gap_engine.facts import KpiValue
from tests.engine_helpers import a2, compute, hashes, ids
from tests.gap_samples import EV, NODE, REQ, SERIES, UNIT, World

ENGINE = GapDetect()
FLAT = {"2023": "70", "2024": "70", "2025": "68"}
RISING = {"2023": "70", "2024": "66", "2025": "75"}


def gaps(world: World, **kw) -> list[dict]:
    return compute(ENGINE, world.inputs(**kw))[0]["gaps"]


def of(found: list[dict], type_: str) -> list[dict]:
    return [g for g in found if g["type"] == type_]


def refs(gap: dict, kind: str) -> list[str]:
    return [s["ref"] for s in gap["sources"] if s["kind"] == kind]


# --- التغطية ---


def test_missing_and_unapproved_evidence_name_their_requirement_and_records():
    world = World().node("1", "document", "document").item(0, "1", "pending", req=1)
    found = gaps(world)
    [missing], [waiting] = of(found, "missing_evidence"), of(found, "unapproved_evidence")
    assert missing["requirement_id"] == REQ[0] and missing["severity"] == "high"
    assert refs(missing, "framework_node") == [NODE[0]]
    assert waiting["requirement_id"] == REQ[1]
    # CJ-005: المسودة مرجع في المصادر، ولا تدخل سنداً
    assert refs(waiting, "evidence_item") == [EV[0]] and waiting["evidence_item_ids"] == []
    assert len(found) == 2


def test_a_node_without_requirements_is_not_measured_and_has_no_coverage_gap():
    inputs = World().node("1").inputs()
    assert inputs["coverage"]["nodes"][0]["coverage"] is None
    assert compute(ENGINE, inputs)[0]["gaps"] == []


def test_an_uncovered_period_is_its_own_gap_and_leaves_the_number_alone():
    world = World().node("1", "document", periods=("2024", "2025"))
    world.item(0, "1", req=0, date="2024")
    inputs = world.inputs()
    assert inputs["coverage"]["coverage"] == "1.0000"
    [gap] = of(compute(ENGINE, inputs)[0]["gaps"], "incomplete_results_period")
    assert gap["period"] == "2025" and refs(gap, "results_period") == ["2025"]


# --- الأنواع الأربعة (CR-004 البند 1) ---


def test_an_unlinked_sop_is_undocumented_and_a_linked_one_is_not():
    """CJ-001: إجراء قائم بلا ربط ولا دليل."""
    world = World().node("1", "document")
    world.practices = [{"practice": "sop:SOP-1"},
                       {"practice": "sop:SOP-2", "linked_node_codes": ["1"]},
                       {"practice": "mandate:M1", "linked_node_codes": ["9"]}]  # fmt: skip
    found = of(gaps(world), "undocumented_practice")
    assert [g["subject"] for g in found] == ["mandate:M1", "sop:SOP-1"]  # بند 9 خارج النسخة
    assert found[1]["node_code"] is None and found[1]["violation"] is False
    assert refs(found[1], "sop") == ["SOP-1"] and refs(found[0], "mandate") == ["M1"]


def test_a_candidate_criterion_places_the_undocumented_practice_on_it():
    world = World().node("1", "document").node("2", "document")
    world.practices = [{"practice": "sop:SOP-1", "candidate_node_codes": ["2", "1", "2"],
                        "linked_node_codes": ["1"]}]  # fmt: skip
    [gap] = of(gaps(world), "undocumented_practice")
    assert gap["node_code"] == "2" and gap["violation"] is False


def test_approved_evidence_outside_the_published_version_is_an_undocumented_practice():
    world = World().node("1").item(0, "gone").item(1, "gone", "pending")
    [gap] = gaps(world)
    assert gap["type"] == "undocumented_practice" and gap["evidence_item_ids"] == [EV[0]]


def test_partial_practice_when_some_requirements_are_met():
    world = World().node("1", "document", "document").item(0, "1", req=0)
    [gap] = of(gaps(world), "partial_practice")
    assert gap["reason"] == "requirements" and refs(gap, "evidence_requirement") == [REQ[1]]
    assert gap["evidence_item_ids"] == [EV[0]]
    assert not of(gaps(World().node("1", "document", "document")), "partial_practice")
    world.item(1, "1", req=1)
    assert gaps(world) == []


def test_partial_practice_when_a_claim_covers_more_units_than_its_evidence():
    """CJ-002: «مطبقة في كل الإدارات» وأدلة من وحدتين من خمس."""
    world = World().node("1").item(0, "1", unit=0).item(1, "1", unit=1)
    world.claims = [{"claim_key": "c1", "node_code": "1", "evidence_item_ids": EV[:2],
                     "scope_unit_ids": UNIT}]  # fmt: skip
    [gap] = gaps(world)
    assert (gap["type"], gap["reason"]) == ("partial_practice", "scope")
    assert sorted(refs(gap, "organization_unit")) == sorted(UNIT[2:])
    world.claims[0]["scope_unit_ids"] = UNIT[:2]
    assert gaps(world) == []


@pytest.mark.parametrize("status", [None, "pending", "rejected", "superseded"])
def test_a_claim_without_approved_evidence_is_unsupported(status):
    """CJ-003: بلا دليل، أو بدليل غير معتمد أو مُحَل أو غير موجود."""
    world = World().node("1")
    if status:
        world.item(0, "1", status).item(1, "1")  # المعتمد الآخر لا يُحسب لادعاء لم يذكره
    world.claims = [{"claim_key": "c1", "node_code": "1",
                     "evidence_item_ids": [EV[0]] if status else [EV[9]]}]  # fmt: skip
    found = [g for g in of(gaps(world), "unsupported_claim") if g["subject"] == "claim:c1"]
    assert len(found) == 1 and found[0]["severity"] == "high"
    assert found[0]["reason"] == "no_approved_evidence" and found[0]["evidence_item_ids"] == []


def test_a_requirement_with_only_rejected_evidence_is_an_unsupported_claim():
    world = World().node("1", "document").item(0, "1", "rejected", req=0)
    [gap] = of(gaps(world), "unsupported_claim")
    assert gap["reason"] == "rejected_evidence" and refs(gap, "evidence_item") == [EV[0]]
    world.item(1, "1", "pending", req=0)  # محاولة جديدة معلّقة: لم يعد كله مرفوضاً
    assert not of(gaps(world), "unsupported_claim")


def test_existence_without_effectiveness_when_the_kpi_did_not_improve():
    """CJ-004: سياسة معتمدة، ومؤشر لم يتحسن ثلاث فترات."""
    world = World().node("1").item(0, "1").kpi(1, "1", FLAT)
    [gap] = gaps(world)
    assert gap["type"] == "existence_without_effectiveness" and gap["reason"] == "not_improving"
    assert refs(gap, "kpi_series") == [SERIES[0]]
    assert gap["evidence_item_ids"] == sorted(EV[:2])
    world.kpi(2, "1", RISING, series=1)  # مؤشر واحد تحسن يكفي لنفي الفجوة
    assert gaps(world) == []


@pytest.mark.parametrize(
    ("values", "direction", "expected"),
    [
        (FLAT, "higher_is_better", True),
        (FLAT, "lower_is_better", False),  # انخفض من 70 إلى 68
        (RISING, "higher_is_better", False),
        ({"2024": "1", "2025": "1"}, "higher_is_better", False),  # أقل من ثلاث فترات: لا حكم
        ({"2023": "70", "2024": "70", "2025-Q1": "1"}, "higher_is_better", False),  # أطوال مختلطة
        ({"2022": "1", **FLAT}, "higher_is_better", True),  # آخر ثلاث فترات وحدها
    ],
)
def test_the_trend_uses_the_last_periods_of_one_length(values, direction, expected):
    world = World().node("1").item(0, "1").kpi(1, "1", values, direction=direction)
    assert bool(of(gaps(world), "existence_without_effectiveness")) is expected


def test_existence_without_results_where_the_framework_asks_for_them():
    world = World().node("1", "document", periods=("2025",)).item(0, "1", req=0, date="2025")
    [gap] = gaps(world)
    assert gap["reason"] == "no_results" and gap["evidence_item_ids"] == [EV[0]]
    assert gaps(World().node("1", "document").item(0, "1", req=0)) == []  # الإطار لا يطلب نتائج
    only_kpi = World().node("1", periods=("2025",)).kpi(0, "1", FLAT, date="2025")
    assert gaps(only_kpi) == []  # نتائج بلا دليل ممارسة: ليست وجوداً بلا فاعلية


# --- المؤشر الذي بلغ مستهدفه فعال (Q-297 البند 3) ---

AT_TARGET = {"2023": "90", "2024": "90", "2025": "90"}


@pytest.mark.parametrize(
    ("values", "target", "direction", "gap"),
    [
        (AT_TARGET, "90", "higher_is_better", False),  # ثابت عند مستهدفه
        (AT_TARGET, "91", "higher_is_better", True),
        (AT_TARGET, None, "higher_is_better", True),
        ({"2023": "99", "2024": "96", "2025": "92"}, "90", "higher_is_better", False),  # يسوء فوقه
        ({"2023": "95", "2024": "91", "2025": "89"}, "90", "higher_is_better", True),  # نزل عنه
        ({"2023": "2", "2024": "2", "2025": "2"}, "2", "lower_is_better", False),
        ({"2023": "2", "2024": "2", "2025": "3"}, "2", "lower_is_better", True),
    ],
)
def test_a_kpi_whose_latest_value_reached_its_target_is_effective(values, target, direction, gap):
    world = World().node("1").item(0, "1")
    world.kpi(1, "1", values, target=target, direction=direction)
    found = gaps(world)
    assert [g["reason"] for g in found] == (["not_improving"] if gap else [])


def test_one_kpi_at_its_target_is_enough_even_with_few_periods():
    world = World().node("1").item(0, "1").kpi(1, "1", FLAT)
    assert len(gaps(world)) == 1
    world.kpi(2, "1", {"2025": "90"}, target="90", series=1)
    assert gaps(world) == []


def test_reaching_a_target_needs_a_target_and_a_value():
    value = [KpiValue(period="2025", value="9")]
    assert reached("higher_is_better", Decimal(9), value)
    assert not reached("higher_is_better", None, value)
    assert not reached("lower_is_better", Decimal(9), [])


# --- شدة الممارسة غير الموثقة (Q-297 البند 2) ---


@pytest.mark.parametrize(
    ("numbers", "obligation", "severity"),
    [
        ("approved", None, "medium"), ("approved", "advisory", "low"),
        ("none", None, "high"), ("none", "advisory", "medium"),
        ("pending", None, "high"),  # أرقام لم تُعتمد
        ("empty", None, "high"),  # مؤشر معتمد بلا قيمة
        ("elsewhere", None, "high"),  # أرقام بند آخر
    ],
)  # fmt: skip
def test_severity_of_an_undocumented_practice_follows_the_approved_numbers(
    numbers, obligation, severity
):
    world = World().node("1", obligation=obligation).node("2")
    if numbers != "none":
        world.kpi(0, "2" if numbers == "elsewhere" else "1",
                  {} if numbers == "empty" else {"2025": "90"},
                  status="pending" if numbers == "pending" else "approved")  # fmt: skip
    world.practices = [{"practice": "sop:SOP-1", "candidate_node_codes": ["1"]}]
    [gap] = of(gaps(world), "undocumented_practice")
    assert (gap["severity"], gap["violation"]) == (severity, False)
    # الأساس ظاهر: المؤشرات في المصادر والسند، أو لا شيء
    based = numbers == "approved"
    assert refs(gap, "kpi_series") == ([SERIES[0]] if based else [])
    assert gap["evidence_item_ids"] == ([EV[0]] if based else [])


def test_a_practice_without_a_candidate_is_high_and_moved_evidence_stays_low():
    inputs = World().node("1").kpi(0, "1", {"2025": "90"}).item(1, "gone").inputs()
    inputs["practices"] = [{"practice": "sop:SOP-1"}]
    for flags in ([], ["moved"], ["removed"]):
        inputs["evidence"][1]["review"] = flags
        found = of(compute(ENGINE, inputs)[0]["gaps"], "undocumented_practice")
        assert [(g["subject"], g["severity"], g["violation"]) for g in found] == [
            ("sop:SOP-1", "high", False), (f"evidence:{EV[1]}", "low", False)]  # fmt: skip


def test_period_order_and_window():
    order = ["2024-H2", "2024-Q1", "2025-01", "2024", "2024-H1"]
    assert sorted(order, key=period_key) == ["2024-Q1", "2024-H1", "2024-H2", "2024", "2025-01"]
    assert improved("higher_is_better", [], 2) is None
    months = [KpiValue(period=f"2025-{m:02}", value=str(m)) for m in (10, 2, 9)]
    assert improved("higher_is_better", months, 2) is True


# --- المؤشر (CR-004 البند 2) ---


def test_a_kpi_without_baseline_or_methodology_is_two_gaps_and_no_number():
    """CJ-006."""
    world = World().node("1").kpi(0, "1", {"2025": "42"}, baseline=False, methodology=False)
    found = gaps(world)
    assert [g["type"] for g in found] == ["kpi_without_baseline", "kpi_without_methodology"]
    assert "42" not in str([{**g, "id": "", "sources": [], "evidence_item_ids": []}
                            for g in found])  # fmt: skip
    rejected = World().node("1").kpi(0, "1", baseline=False, methodology=False, status="rejected")
    assert [g["type"] for g in gaps(rejected)] == ["unsupported_claim"]


def test_a_requirement_level_baseline_gap_is_not_repeated_for_its_kpi():
    world = World().node("1", "kpi_series+baseline").kpi(0, "1", baseline=False, req=0)
    found = of(gaps(world), "kpi_without_baseline")
    assert len(found) == 1 and found[0]["requirement_id"] == REQ[0]
    assert found[0]["evidence_item_ids"] == [EV[0]]


# --- الإلزام والأولوية (CR-004 البند 2) ---


def test_mandatory_comes_first_and_advisory_is_never_a_violation():
    """CJ-008، والغائب يُعامل إلزامياً."""
    world = World()
    world.node("1", "document", obligation="advisory", intent_ar="نية المعيار الأول")
    world.node("10", "document", obligation="mandatory").node("2", "document")
    found = gaps(world)
    assert [g["node_code"] for g in found] == ["2", "10", "1"]  # 2 قبل 10
    assert [g["violation"] for g in found] == [True, True, False]
    assert [g["severity"] for g in found] == ["high", "high", "medium"]
    assert found[0]["obligation"] == "mandatory" and found[2]["intent_ar"] == "نية المعيار الأول"


def test_natural_order_is_total():
    codes = ["1.10", "1.2", "01", "1", "1.2a", "A", "1V"]
    ordered = sorted(codes, key=natural_key)
    assert ordered.index("1.2") < ordered.index("1.10")
    assert sorted(reversed(codes), key=natural_key) == ordered


# --- الثبات و A2 ---


def full() -> World:
    world = World().node("1", "document", "kpi_series+baseline", periods=("2024", "2025"))
    world.node("1.2", "document").node("1.10", "document", obligation="advisory")
    world.item(0, "1", req=0, date="2024").kpi(1, "1", FLAT, req=1, methodology=False)
    world.item(2, "1.2", "rejected", req=2).item(3, "gone").item(4, "1.10", "pending", req=3)
    world.practices = [{"practice": "sop:SOP-1"}, {"practice": "mandate:M1"}]
    world.claims = [{"claim_key": "c1", "node_code": "1.2"},
                    {"claim_key": "c2", "node_code": "1", "evidence_item_ids": [EV[0]],
                     "scope_unit_ids": UNIT}]  # fmt: skip
    return world


def test_ids_are_unique_and_survive_a_change_of_severity_or_evidence():
    before = gaps(full())
    assert len({g["id"] for g in before}) == len(before)
    world = full()
    world.nodes[1]["obligation"] = "advisory"
    world.item(5, "1.2", "rejected", req=2)
    after = gaps(world)
    assert {g["id"] for g in after} == {g["id"] for g in before}
    assert [g["severity"] for g in after] != [g["severity"] for g in before]


def test_input_order_does_not_change_the_hashes():
    inputs = full().inputs()
    expected = hashes(ENGINE, inputs)
    rng = random.Random(7)  # noqa: S311 - ترتيب اختبار ثابت
    for key in ("criteria", "evidence", "kpis", "practices", "claims"):
        rng.shuffle(inputs[key])
    assert hashes(ENGINE, inputs) == expected


def test_a2_fifty_reruns_give_one_hash(monkeypatch):
    assert len(a2(monkeypatch, ENGINE, full().inputs())) == 1


def test_rationale_lists_each_place_and_type_once():
    out, keys = compute(ENGINE, full().inputs())
    assert len(set(keys)) == len(keys) and "*:undocumented_practice" in keys
    assert sum(out["by_type"].values()) == len(out["gaps"])


@pytest.mark.parametrize("broken", ["nodes", "kpi", "claim", "candidate", "window"])
def test_inconsistent_snapshots_are_refused(broken):
    inputs = full().inputs()
    if broken == "nodes":
        inputs["criteria"][0]["node_id"] = ids(1, seed=99)[0]
    elif broken == "kpi":
        inputs["kpis"][0]["evidence_item_id"] = EV[0]  # دليل ملف لا سلسلة
    elif broken == "claim":
        inputs["claims"][0]["node_code"] = "7"
    elif broken == "candidate":
        inputs["practices"][0]["candidate_node_codes"] = ["7"]
    else:
        inputs["trend_periods"] = 1
    with pytest.raises(InvalidEngineInput):
        validate_inputs(ENGINE, inputs)


def test_sub_evidence_neither_meets_a_requirement_nor_counts_as_a_practice():
    """مرفق مستخرج معتمد: كما في التغطية؛ لكنه سند صالح لادعاء ذكره."""
    inputs = World().node("1").item(0, "gone").item(1, "1").inputs()
    for e in inputs["evidence"]:
        e["sub_evidence"] = True
    inputs["claims"] = [{"claim_key": "c1", "node_code": "1", "evidence_item_ids": [EV[1]]}]
    assert compute(ENGINE, inputs)[0]["gaps"] == []


@pytest.mark.parametrize(("flags", "reason"), [([], None), (["removed"], "removed"),
                                               (["changed", "moved"], "moved")])  # fmt: skip
def test_evidence_left_on_an_old_node_says_why(flags, reason):
    """T-106-cont: نقل الأدلة يسم ما بقي على بند حُذف أو انتقل؛ ``changed`` يبقى محسوباً."""
    inputs = World().node("1", "document").item(0, "gone").item(1, "1", req=0).inputs()
    inputs["evidence"][0]["review"] = flags
    inputs["evidence"][1]["review"] = ["changed"]
    [gap] = compute(ENGINE, inputs)[0]["gaps"]
    assert (gap["type"], gap["reason"], gap["evidence_item_ids"]) == (
        "undocumented_practice", reason, [EV[0]])  # fmt: skip
