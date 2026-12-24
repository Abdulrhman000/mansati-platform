"""T-202 بلا قاعدة: كل فرع من قواعد التشخيص والسلّم والترتيب، والمسارات الثمانية، والحتمية
(C17، C25؛ DS-04.R003، DS-04.R004، DS-04.R006)."""

from __future__ import annotations

import copy
import itertools

import pytest
from pydantic import ValidationError

from app.engines.api import PATHS, Facts, RuleSet, v1_hub
from app.engines.mcda import McdaInputs, TriageMcda
from app.engines.port import digest
from app.engines.triage import LadderInputs, TriageLadder
from app.integration.api import Table
from app.zero_bureaucracy.content import parse
from app.zero_bureaucracy.document import digest as content_digest
from app.zero_bureaucracy.sheets import read
from tests import zb_samples as z
from tests import zb_triage_samples as t

NONE = {"total": 0, "flagged": 0, "unknown": 0}


def measured(value, basis="measured"):
    return {"value": value, "basis": basis}


def step(no=1, given=None, **changes):
    base = {"step_no": no, "title_ar": f"خطوة {no}", "performer": "employee", "documents": NONE,
            "approvals": NONE, "processing_minutes": measured(10), "waiting_minutes": measured(0),
            "repetitions": measured(1), "facts": t.facts() if given is None else given}  # fmt: skip
    return {**base, **changes}


def run(*steps, volume=6000, rules=None):
    inputs = LadderInputs.model_validate({
        "ruleset": rules or t.rules(), "steps": list(steps),
        "annual_volume": None if volume is None else measured(volume)})  # fmt: skip
    return TriageLadder().compute(inputs, None).output


def one(given=None, volume=6000, rules=None, **changes):
    return run(step(given=given, **changes), volume=volume, rules=rules).steps[0]


def pattern(out, code):
    found = next(p for p in out.patterns if p.code == code)
    return found.state, found.missing


def rung(out, path):
    found = next(r for r in out.ladder if r.path == path)
    return found.state, found.missing or found.because


# --- القواعد ---


def test_the_platform_ruleset_states_the_source_of_every_value():
    rules = RuleSet.model_validate(t.rules())
    values = [getattr(rules.thresholds, k) for k in type(rules.thresholds).model_fields]
    values += [p.threshold for p in rules.patterns]
    assert all(("[تقدير]" in v.source_ar) == (v.basis == "estimated") for v in values)
    unset = {c.key for c in rules.ranking if c.weight is None}
    assert unset == {"digital_readiness", "risk", "regulatory_dependency"}
    assert "[تقدير]" in rules.waste_source_ar
    assert "48_Pattern_Library" in rules.dictionary_source_ar


@pytest.mark.parametrize(
    "change",
    [
        lambda r: r["path_order"].reverse(),
        lambda r: r["path_order"].pop(),
        lambda r: r["dictionary"][0].update(priority=r["dictionary"][1]["priority"]),
        lambda r: r["dictionary"][0].update(pattern="WP-01"),
        lambda r: r["thresholds"]["auto_readiness"].update(value=None),
        lambda r: r["thresholds"]["auto_readiness"].update(basis="unset"),
        lambda r: r["thresholds"]["auto_readiness"].pop("source_ar"),
        lambda r: r["patterns"].append(r["patterns"][0]),
        lambda r: r.update(extra=1),
    ],
)
def test_a_ruleset_out_of_shape_is_refused(change):
    rules = t.rules()
    change(rules)
    with pytest.raises(ValidationError):
        RuleSet.model_validate(rules)


# --- المسارات الثمانية ---


def test_every_path_is_reached_in_its_order():
    steps = [step(n, t.BY_PATH[p]) for n, p in enumerate(PATHS, 1)]
    out = run(*steps)
    assert [s.path for s in out.steps] == list(PATHS)
    assert {s.outcome for s in out.steps} == {"path"}


@pytest.mark.parametrize(("lower", "higher"), list(itertools.combinations(PATHS, 2)))
def test_no_higher_path_while_a_lower_one_applies(lower, higher):
    changed = {k: v for p in (higher, lower) for k, v in t.BY_PATH[p].items() if v != t.facts()[k]}
    if lower == "automate_deterministic":
        changed["readiness"] = t.READY
    out = one(t.facts(**changed))
    if (lower, higher) != ("eliminate", "simplify"):  # لخطوة واحدة نمط وصف واحد
        assert rung(out, higher)[0] == "applies"
    assert out.path == lower


def test_a_step_with_nothing_to_treat_goes_to_analysis_and_a_retired_one_to_nothing():
    assert (one().outcome, one().path) == ("further_analysis", None)
    gone = one(t.facts(maturity=6, touchpoints=5))
    assert (gone.outcome, gone.path) == ("abolished", None)


def test_an_undecided_lower_path_stops_the_ladder():
    out = one(t.facts(touchpoints=None, reentries=1))
    assert (out.outcome, out.path, out.blocked_at) == ("missing", None, "merge")
    assert rung(out, "merge") == ("missing", ["touchpoints"])
    assert rung(out, "zero_input") == ("applies", ["WP-07"])


def test_an_empty_assessment_is_missing_not_scored():
    empty = Facts().model_dump(mode="json")
    nothing = {"documents": None, "approvals": None, "processing_minutes": None,
               "waiting_minutes": None, "repetitions": None,
               "performer": "unspecified"}  # fmt: skip
    result = run(step(given=empty, **nothing), volume=None)
    out = result.steps[0]
    assert (out.outcome, out.path, out.complexity) == ("missing", None, None)
    assert {r.state for r in out.ladder} == {"missing"}
    assert all(m.value is None for m in (*result.effort.values(), *result.measures.values()))


# --- الأنماط ---

HELD = {"total": 1, "flagged": 1, "unknown": 0}
VAGUE = {"total": 1, "flagged": 0, "unknown": 1}
CLEAR = {"total": 1, "flagged": 0, "unknown": 0}


@pytest.mark.parametrize(
    ("code", "changes", "state"),
    [
        ("WP-01", {"documents": HELD}, ("fired", [])),
        ("WP-01", {"documents": VAGUE}, ("missing", ["documents.detail"])),
        ("WP-01", {"documents": None}, ("missing", ["documents"])),
        ("WP-01", {}, ("clear", [])),
        ("WP-02", {"approvals": HELD}, ("fired", [])),
        ("WP-02", {"approvals": VAGUE}, ("missing", ["approvals.detail"])),
        ("WP-02", {"approvals": CLEAR}, ("clear", [])),
        ("WP-02", {"approvals": None}, ("missing", ["approvals"])),
        # يوم تقويمي واحد = 480 دقيقة عمل؛ الحد 20% منها 96
        ("WP-03", {"waiting_minutes": measured(1440), "processing_minutes": measured(95)},
         ("fired", [])),
        ("WP-03", {"waiting_minutes": measured(1440), "processing_minutes": measured(96)},
         ("clear", [])),
        ("WP-03", {"waiting_minutes": measured(7200), "processing_minutes": None}, ("fired", [])),
        ("WP-03", {"waiting_minutes": measured(7199), "processing_minutes": None}, ("clear", [])),
        ("WP-03", {"waiting_minutes": None}, ("missing", ["waiting_minutes"])),
        ("WP-03", {}, ("clear", [])),
    ],
)  # fmt: skip
def test_baseline_patterns(code, changes, state):
    assert pattern(one(**changes), code) == state


@pytest.mark.parametrize(
    ("code", "changes", "state"),
    [
        ("WP-04", {"touchpoints": 2}, ("fired", [])),
        ("WP-04", {"touchpoints": 1}, ("clear", [])),
        ("WP-04", {"touchpoints": None}, ("missing", ["touchpoints"])),
        ("WP-05", {"readiness": {"data": 4}, "maturity": 3}, ("fired", [])),
        ("WP-05", {"readiness": {"data": 4}, "maturity": 4}, ("clear", [])),
        ("WP-05", {"readiness": {"data": 3}, "maturity": None}, ("clear", [])),
        ("WP-05", {"readiness": {}, "maturity": 3}, ("missing", ["readiness.data"])),
        ("WP-05", {"readiness": {"data": 4}, "maturity": None}, ("missing", ["maturity"])),
        ("WP-06", {"exception_rate": 0.16}, ("fired", [])),
        ("WP-06", {"exception_rate": 0.15}, ("clear", [])),
        ("WP-06", {"exception_rate": None}, ("missing", ["exception_rate"])),
        ("WP-07", {"reentries": 1}, ("fired", [])),
        ("WP-07", {"reentries": 0}, ("clear", [])),
        ("WP-07", {"reentries": None}, ("missing", ["reentries"])),
        ("WP-08", {"entities": 3}, ("fired", [])),
        ("WP-08", {"entities": 2}, ("clear", [])),
        ("WP-08", {"entities": None}, ("missing", ["entities"])),
        *((f"WP-{n}", {"pattern": f"WP-{n}"}, ("fired", [])) for n in ("09", 11, 12, 13, 14)),
        ("WP-10", {"pattern": "WP-10"}, ("clear", [])),
    ],
)  # fmt: skip
def test_assessed_patterns(code, changes, state):
    assert pattern(one(t.facts(**changes)), code) == state


def test_repeated_checks_are_counted_in_the_procedure():
    twice = run(step(1, t.facts(pattern="WP-10")), step(2, t.facts(pattern="WP-10")))
    assert [s.path for s in twice.steps] == ["merge", "merge"]
    unknown = run(step(1, t.facts(pattern="WP-10")), step(2, t.facts(pattern=None)))
    assert pattern(unknown.steps[0], "WP-10") == ("missing", ["pattern"])  # قد تكون الثانية مثلها


def test_the_dictionary_suggests_by_priority_and_never_decides():
    title = {"title_ar": "تدقيق الطلب بعد الانتظار"}  # WP-12 قبل WP-10
    out = one(t.facts(pattern=None), **title)
    assert pattern(out, "WP-12") == ("suggested", ["pattern"])
    assert pattern(out, "WP-10") == ("missing", ["pattern"])
    assert (out.outcome, out.blocked_at) == ("missing", "eliminate")
    assert one(t.facts(), **title).outcome == "further_analysis"  # حكم المحلل يعلو الاقتراح
    for silent in ({}, {"title_ar": None}):  # لا عبارة مطابقة لا يعني لا هدر
        assert one(t.facts(pattern=None), **silent).blocked_at == "eliminate"


def test_an_unset_threshold_gives_missing():
    rules = t.rules()
    unset = {"value": None, "basis": "unset", "source_ar": "لم تحدده الجهة"}
    for code in (2, 3, 5, 8):
        rules["patterns"][code]["threshold"] = unset
    rules["thresholds"]["auto_maturity_max"] = unset
    rules["thresholds"]["reference_chars"] = unset
    out = one(t.facts(pattern="WP-09", readiness=t.READY, replacement=t.REPLACED), rules=rules,
              waiting_minutes=measured(1440))  # fmt: skip
    for code in ("WP-03", "WP-04", "WP-06", "WP-09"):
        assert pattern(out, code) == ("missing", [f"ruleset.{code}"])
    assert rung(out, "automate_deterministic") == ("missing", ["ruleset.auto_maturity_max"])
    assert rung(out, "replace") == ("missing", ["replacement.reference_ar"])


# --- التبسيط والتعقيد ---

BUSY = {"digitised": True, "screens": 9, "fields": 90, "back_approvals": 9,
        "manual_interventions": 9, "data_rerequests": 9, "systems": 9}  # fmt: skip


@pytest.mark.parametrize(
    ("digital", "score", "state"),
    [
        (BUSY, "100", ("applies", ["digital"])),  # كل حد عند سقفه
        ({**BUSY, "screens": 5, "fields": 40, "back_approvals": 0, "manual_interventions": 1,
          "data_rerequests": 1, "systems": 1}, "52", ("no", [])),  # 20 + 20 + 0 + 5 + 7 + 0
        ({**BUSY, "manual_interventions": 0, "data_rerequests": 0, "systems": 0}, "60",
         ("applies", ["digital"])),
        ({**BUSY, "screens": None}, None, ("missing", ["digital.screens"])),
        ({"digitised": False}, None, ("no", [])),
        (None, None, ("missing", ["digital"])),
    ],
)  # fmt: skip
def test_complexity_drives_simplification(digital, score, state):
    out = one(t.facts(digital=digital))
    assert out.complexity == score
    assert rung(out, "simplify") == state


# --- الاستبدال والاستباق والفعل البشري ---


@pytest.mark.parametrize(
    ("replacement", "state"),
    [
        (t.REPLACED, "applies"),
        ({**t.REPLACED, "reference_ar": "قصير"}, "missing"),
        ({**t.REPLACED, "reference_ar": None}, "missing"),
        ({**t.REPLACED, "alternative_ar": None}, "missing"),
        ({"available": False}, "no"),
        (None, "missing"),
    ],
)
def test_replacement_needs_a_written_alternative(replacement, state):
    assert rung(one(t.facts(replacement=replacement)), "replace")[0] == state


@pytest.mark.parametrize(
    ("event", "state", "missing"),
    [
        (t.EVENT, "applies", []),
        ({**t.EVENT, "legal_basis_ar": None}, "missing", ["life_event.legal_basis_ar"]),
        ({**t.EVENT, "legal_basis_ar": "نص"}, "missing", ["life_event.legal_basis_ar"]),
        ({**t.EVENT, "owner_ar": None}, "missing", ["life_event.owner_ar"]),
        ({**t.EVENT, "event_ar": None}, "missing", ["life_event.event_ar"]),
        ({"applies": False}, "no", []),
        (None, "missing", ["life_event"]),
    ],
)
def test_proactive_needs_a_legal_basis_and_a_named_owner(event, state, missing):
    out = one(t.facts(life_event=event))
    found = next(r for r in out.ladder if r.path == "proactive")
    assert (found.state, found.missing) == (state, missing)


@pytest.mark.parametrize("path", ["automate_deterministic", "agentic_handoff"])
@pytest.mark.parametrize("kind", ["physical_inspection", "personal_judgement", "personal_presence"])
def test_a_binding_human_act_blocks_automation_only_and_needs_a_reference(path, kind):
    act = {"kind": kind, "reference_ar": t.REFERENCE}
    out = one({**t.BY_PATH[path], "human_act": act})
    assert out.outcome == "further_analysis" and rung(out, path)[0] == "no"
    claimed = one({**t.BY_PATH[path], "human_act": {"kind": kind}})
    assert claimed.outcome == "missing" and claimed.path is None
    assert rung(claimed, path) == ("missing", ["human_act.reference_ar"])
    assert rung(one({**t.BY_PATH[path], "human_act": None}), path)[0] == "missing"
    for lower in PATHS[:6]:
        assert one({**t.BY_PATH[lower], "human_act": act}).path == lower


# --- الأتمتة والوكيل ---


@pytest.mark.parametrize(
    ("changes", "state"),
    [
        ({}, "applies"),
        ({"readiness": {**t.READY, "data": 3}}, "no"),  # المتوسط 3.75
        ({"readiness": {"data": 5, "integration": 5, "systems": 5}}, "missing"),  # 3 أبعاد
        ({"readiness": {}}, "missing"),
        ({"maturity": 4}, "applies"),
        ({"maturity": 5}, "no"),
        ({"maturity": None}, "missing"),
    ],
)
def test_automation_conditions(changes, state):
    out = one({**t.BY_PATH["automate_deterministic"], **changes})
    assert rung(out, "automate_deterministic")[0] == state


@pytest.mark.parametrize(
    ("changes", "volume", "state"),
    [
        ({}, 5000, "applies"),
        ({}, 4999, "no"),
        ({}, None, "missing"),
        ({"fixed_pattern": False}, 6000, "no"),
        ({"fixed_pattern": None}, 6000, "missing"),
        ({"clear_rules": False}, 6000, "no"),
        ({"clear_rules": None}, 6000, "missing"),
        ({"readiness": {"data": 3, "integration": 1, "systems": 1, "change": 1}}, 6000, "no"),
        ({"acceptable_risk": False}, 6000, "no"),
        ({"acceptable_risk": None}, 6000, "missing"),
        ({"reversibility": "partial"}, 6000, "no"),
        ({"reversibility": "irreversible"}, 6000, "no"),
        ({"reversibility": None}, 6000, "missing"),
    ],
)
def test_the_agent_needs_all_its_conditions(changes, volume, state):
    out = one({**t.BY_PATH["agentic_handoff"], **changes}, volume=volume)
    assert rung(out, "agentic_handoff")[0] == state
    assert (out.path == "agentic_handoff") == (state == "applies")


def test_estimates_behind_a_decision_are_named():
    guess = {"processing_minutes": measured(10, "estimated")}
    assert one(t.BY_PATH["merge"], **guess).estimated == ["processing_minutes"]
    assert one(t.BY_PATH["merge"]).estimated == []
    assert one().estimated == []


# --- الجهد والمقاييس ---


def test_effort_and_measures_multiply_repetitions_and_keep_gaps():
    first = step(1, t.facts(touchpoints=2), performer="customer", documents=HELD,
                 waiting_minutes=measured(30), repetitions=measured(2))  # fmt: skip
    out = run(first, step(10), step(2))
    assert [s.step_no for s in out.steps] == [1, 2, 10]
    values = {k: m.value for k, m in out.effort.items()}
    assert values == {"speed_minutes": "100", "customer_steps": "1", "documents": "1",
                      "touchpoints": "4", "staff_professionalism": None}  # fmt: skip
    measures = {k: m.value for k, m in out.measures.items()}
    assert measures == {  # الهدر: WP-01 و WP-04 من 14؛ 15×1 + 45×4 + 20×1
        "fired_patterns": "2", "pattern_share": "14.29", "annual_volume": "6000",
        "customer_minutes": "215", "customer_minutes_yearly": "1290000",
        "processing_minutes": "40"}  # fmt: skip
    gap = run(step(1), step(2, performer="unspecified", repetitions=None))
    assert (gap.effort["customer_steps"].value, gap.effort["customer_steps"].missing_steps) == (
        None, [2])  # fmt: skip
    assert gap.measures["processing_minutes"].missing_steps == [2]
    assert gap.measures["customer_minutes"].value is None


# --- الترتيب ---


def ranked(alternatives, criteria=None, minimum=3):
    criteria = criteria or [criterion("a", 3, "x"), criterion("b", 1, "y")]
    inputs = {"criteria": criteria, "minimum": minimum,
              "alternatives": [{"id": k, "values": v}
                               for k, v in alternatives.items()]}  # fmt: skip
    return TriageMcda().compute(McdaInputs.model_validate(inputs), None).output


def criterion(key, weight, *measures, scale="percentile", direction="higher_is_better"):
    parts = [{"key": m, "weight": 1, "scale": scale, "direction": direction} for m in measures]
    return {"key": key, "name_ar": key, "weight": weight, "source_ar": "اختبار", "measures": parts}


def test_ranking_is_a_weighted_sum_of_percentiles():
    out = ranked({"p1": {"x": 1, "y": 9}, "p2": {"x": 5, "y": 1}, "p3": {"x": 5, "y": 9},
                  "p4": {"x": 5, "y": 9}})  # fmt: skip
    assert [(r.id, r.rank, r.score) for r in out.ranking] == [
        ("p3", 1, "100.00"), ("p4", 1, "100.00"), ("p2", 3, "81.25"),
        ("p1", 4, "43.75")]  # fmt: skip
    assert not out.few_alternatives and out.unranked == []


def test_a_missing_measure_is_not_ranked_and_an_unset_weight_is_named():
    criteria = [criterion("a", 1, "x"), criterion("risk", None, "r"), criterion("empty", 2)]
    out = ranked({"p1": {"x": 1}, "p2": {"x": None}, "p3": {}}, criteria)
    assert [r.id for r in out.ranking] == ["p1"]
    assert [(u.id, u.missing) for u in out.unranked] == [("p2", ["x"]), ("p3", ["x"])]
    assert out.unset_criteria == ["empty", "risk"] and out.few_alternatives
    nothing = ranked({"p1": {"x": 1}}, [criterion("a", None, "x")], None)
    assert (nothing.ranking, [u.id for u in nothing.unranked]) == ([], ["p1"])
    assert nothing.few_alternatives is False


@pytest.mark.parametrize(
    ("scale", "direction", "scores"),
    [
        ("percentile", "lower_is_better", ["100.00", "50.00"]),
        ("direct", "higher_is_better", ["100.00", "20.00"]),
        ("direct", "lower_is_better", ["80.00", "0.00"]),
    ],
)
def test_scales_and_directions(scale, direction, scores):
    out = ranked({"p1": {"x": 20}, "p2": {"x": 150}},
                 [criterion("a", 1, "x", scale=scale, direction=direction)])  # fmt: skip
    assert [r.score for r in out.ranking] == scores


# --- الحتمية ---


def test_the_same_inputs_give_the_same_hashes_in_any_order():
    steps = [step(n, t.BY_PATH[p]) for n, p in enumerate(PATHS, 1)]
    engine, seen = TriageLadder(), set()
    for ordered in (steps, steps[::-1]):
        inputs = LadderInputs.model_validate(
            {"ruleset": t.rules(), "annual_volume": measured(6000), "steps": ordered}
        )
        output = engine.compute(inputs, None).output
        seen.add((digest(inputs.model_dump(mode="json")), digest(output.model_dump(mode="json"))))
    assert len(seen) == 1
    assert {"triage.ladder", "triage.mcda"} <= {e["engine_id"] for e in v1_hub().catalog()}


# --- المنفذ والبصمة (Q-328 البندان 9 و 11) ---


def test_the_performer_is_optional_and_keeps_old_fingerprints():
    def seal(**fields):
        draft, issues = parse(z.form(steps=[z.step(1, **fields)], annual_volume=None))
        assert issues == []
        return content_digest("X", "ع", "u", None, draft.steps, draft.volume, {})

    assert seal() == seal(performer="unspecified") != seal(performer="customer")
    _, issues = parse(z.form(steps=[z.step(1, performer="robot")]))
    assert [(i.path, i.code) for i in issues] == [("steps[0].performer", "unknown_value")]


def test_the_fingerprint_has_its_shape_and_the_file_carries_both():
    assert parse(z.form(base_sha256="0" * 64))[0].base == "0" * 64
    assert [i.code for i in parse(z.form(base_sha256="x"))[1]] == ["invalid_digest"]
    rows = copy.deepcopy(z.rows())  # الرؤوس ثوابت مشتركة
    rows["الإجراءات"][0].append("بصمة المسودة")
    rows["الإجراءات"][1].append("0" * 64)
    rows["خطوات الإجراءات"][0].append("المنفذ")
    rows["خطوات الإجراءات"][1].append("المتعامل")
    tables = [Table(name, tuple(tuple(r) for r in values)) for name, values in rows.items()]
    entries, issues, _ = read(tables)
    assert issues == []
    body = next(e.body for e in entries if e.body["code"] == "PR-1")
    assert (body["base_sha256"], body["steps"][0]["performer"]) == ("0" * 64, "customer")
