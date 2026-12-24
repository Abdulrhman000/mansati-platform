# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-115 بلا قاعدة: محرك الإنذار المبكر (Q-297)، وقرار الرادار، والمهارات الخمس على جداول عدسة."""

from __future__ import annotations

import re
import sys
import uuid
from dataclasses import fields, replace
from datetime import UTC, datetime
from types import SimpleNamespace

import polars as pl
import pytest

from app.advisor import documents, radar, record
from app.advisor.base import AdvisorSettings
from app.advisor.lens import COLUMNS, LensView, Table, metric_key
from app.advisor.record import Seen
from app.advisor.skills import NAMES_AR, SKILLS, activate
from app.advisor.steps import Reference, SkillRun, supply_graph
from app.advisor.texts import PREFIX, TEXTS, action
from app.agents.api import SkillCatalog
from app.engines.api import EngineBudgetExceeded, InvalidEngineInput, canonical_json
from app.engines.port import validate_inputs, validate_output
from app.gap_engine.api import GapNotFound, GapRunCompleted, gap_hub
from app.gap_engine.engine import SEVERITY
from app.gap_engine.watch import KpiEarlyWarning, watched
from app.shared.contracts import load_schema
from tests.proposed_contracts import proposed_advisor  # noqa: F401

SETTINGS = AdvisorSettings.from_defaults()
HUB = gap_hub()
U = {c: str(uuid.uuid5(uuid.NAMESPACE_DNS, c)) for c in ("A", "B", "C", "D", "E", "A1")}
E1, E2, S1, S2 = (str(uuid.uuid4()) for _ in range(4))


# --- kpi.early_warning ---


def watch(values, target="80", direction="higher_is_better", periods=3):
    inputs = {"trend_periods": periods, "kpis": [
        {"evidence_item_id": E1, "series_id": S1, "criterion_key": "FW:1.1", "node_code": "1.1",
         "direction": direction, "target": target,
         "values": [{"period": p, "value": v} for p, v in values.items()]}]}  # fmt: skip
    engine = KpiEarlyWarning()
    return engine.compute(validate_inputs(engine, inputs), None)


@pytest.mark.parametrize(
    ("values", "kw", "warned", "judged"),
    [
        ({"2023": "95", "2024": "90", "2025": "85"}, {}, True, True),
        ({"2023": "95", "2024": "90", "2025": "80"}, {}, True, True),  # على المستهدف تماماً
        ({"2023": "95", "2024": "90", "2025": "79"}, {}, False, True),  # تحته: فجوة لا إنذار
        ({"2023": "85", "2024": "85", "2025": "85"}, {}, False, True),  # بلغه بلا تحسن: فعّال
        ({"2023": "85", "2024": "90", "2025": "95"}, {}, False, True),
        ({"2024": "95", "2025": "85"}, {}, False, False),
        ({"2023": "95", "2024": "90", "2025": "85"}, {"target": None}, False, False),
        ({"2022": "99", "2025-Q1": "95", "2025-Q2": "90", "2025-Q3": "85"}, {}, True, True),
        ({"2023": "3", "2024": "4", "2025": "5"},
         {"target": "6", "direction": "lower_is_better"}, True, True),
        ({"2023": "3", "2024": "4", "2025": "7"},
         {"target": "6", "direction": "lower_is_better"}, False, True),
    ],
)  # fmt: skip
def test_only_a_kpi_at_target_and_worsening_warns(values, kw, warned, judged):
    result = watch(values, **kw)
    assert bool(result.output.warnings) is warned
    assert (result.output.not_judged == []) is judged


def test_the_warning_is_not_a_gap_and_its_id_is_the_series_alone():
    values = {"2023": "95", "2024": "90", "2025": "85"}
    [first] = watch(values).output.warnings
    [second] = watch({**values, "2026": "84"}).output.warnings
    assert first.id == second.id and second.last.period == "2026"
    assert not {"severity", "violation"} & set(type(first).model_fields)
    assert first.kind not in SEVERITY


# --- قرار الرادار ---


def seen(severity="medium", present=True, status="open"):
    return Seen(severity, present, uuid.uuid4(), status)


@pytest.mark.parametrize(
    ("severity", "before", "expected"),
    [
        ("medium", None, "gap_new"),
        ("medium", seen(), None),
        ("medium", seen(status="rejected"), None),
        ("low", seen(), None),
        ("high", seen(), "gap_worsened"),
        ("high", seen(status="accepted"), "gap_worsened"),
        ("medium", seen(present=False), None),  # عاد ومقترحه ما زال بانتظار قرار
        ("medium", seen(present=False, status="accepted"), "gap_returned"),
        ("high", seen(present=False), "gap_worsened"),
    ],
)
def test_radar_verdict(severity, before, expected):
    d = SimpleNamespace(kind="gap_new", severity=severity, criterion_key=None)
    assert radar.verdict(d, before) == expected


def test_a_node_that_moved_to_another_criterion_is_raised_again_only_while_undecided():
    """قارئ البند تغيّر: المفتوح يُرفع بمعياره الجديد، وما بُتّ فيه يبقى على قراره (T-209-cont)."""
    d = SimpleNamespace(kind="gap_new", severity="medium", criterion_key="F:1.5")
    moved = [replace(seen(status=s), criterion_key="F:1.4") for s in ("open", "rejected")]
    assert [radar.verdict(d, before) for before in moved] == ["gap_new", None]


def test_a_returning_warning_stays_a_warning():
    d = SimpleNamespace(kind="early_warning", severity=None, criterion_key=None)
    assert radar.verdict(d, seen(None, False, "accepted")) == "early_warning"
    assert radar.verdict(d, seen(None)) is None


def event(**kw):
    ids = {k: str(uuid.uuid4()) for k in ("framework_id", "version_id", "run_id",
                                          "gap_record_id")}  # fmt: skip
    return GapRunCompleted(**ids, watch_record_id=None, gaps=0, warnings=0, **kw)


def test_the_radar_waits_for_its_contract_then_for_its_configuration(proposed_advisor, monkeypatch):
    ctx = SimpleNamespace(tenant_id=uuid.uuid4(), conn=None, now=datetime.now(UTC))
    radar.configure(None)
    with pytest.raises(radar.RadarNotConfigured):
        radar.on_run(ctx, SimpleNamespace(payload=event()))
    monkeypatch.setattr(radar, "wired", lambda: False)
    radar.on_run(ctx, SimpleNamespace(payload=event()))  # لا أثر ولا خطأ يوقف التيار


# --- النصوص والملفات ---


def test_texts_cover_every_gap_type_and_carry_no_number():
    assert set(TEXTS) >= set(SEVERITY)
    assert set(PREFIX) == {"gap_new", "gap_worsened", "gap_returned", "early_warning", "skill"}
    for text in (*PREFIX.values(), *(t for pair in TEXTS.values() for t in pair)):
        assert not re.search(r"[0-9٠-٩]", text)


def test_five_on_demand_manifests_with_registered_engines():
    catalog = SkillCatalog.load()
    assert set(SKILLS) == set(NAMES_AR) and len(SKILLS) == 5
    engines = {e["engine_id"] for e in HUB.catalog()}
    for skill_id in SKILLS:
        m = catalog[skill_id]
        assert (m.kind, m.activation, m.requires_human_approval) == (
            "deterministic", "on_demand", True)  # fmt: skip
        assert m.engine_ref in engines and m.allowed_tools == ("library.search",)


def test_steps_load_only_on_activation():
    name = f"app.advisor.skills.{SKILLS['excellence.value_chain']}"
    sys.modules.pop(name, None)
    import app.advisor.service  # noqa: F401

    assert name not in sys.modules
    assert callable(activate("excellence.value_chain")) and name in sys.modules
    with pytest.raises(KeyError):
        activate("excellence.gap_detection")


# --- المهارات على جداول ---


class View:
    """عدسة في الذاكرة بأعمدة ``COLUMNS`` نفسها."""

    def __init__(self, lens="macro", denied=(), **tables):
        self.lens, self.denied, self.tables = lens, denied, tables
        for name, rows in tables.items():
            assert all(set(r) == set(COLUMNS[name]) for r in rows), name

    def table(self, name):
        if name in self.denied:
            return Table(name, "not_permitted")
        rows = tuple(self.tables.get(name, ()))
        return Table(name, "ok" if rows else "no_data", rows)


def compute(engine_id, inputs):
    engine = HUB.engine(engine_id)
    model = validate_inputs(engine, inputs)
    output = validate_output(engine, engine.compute(model, None).output)
    canonical_json(output)
    return SimpleNamespace(id=uuid.uuid4(), engine_id=engine_id, engine_version=engine.version,
                           output=output)  # fmt: skip


def run(skill, view, references=None, compute_=compute):
    r = SkillRun(view, SETTINGS, compute_, lambda i: SimpleNamespace(id=i), references or {})
    activate(f"excellence.{skill}")(r)
    return r, {s.id: s.status for s in r.steps}


def unit(code, parent=None):
    return {"unit_id": U[code], "code": code, "parent_id": parent and U[parent]}


def link(a, kind, b):
    return {"from_unit_id": U[a], "kind": kind, "to_unit_id": U[b]}


UNITS = [unit(c) for c in "ABCDE"] + [unit("A1", "A")]
CHAIN = [link("A", "provides_to", "B"), link("C", "depends_on", "B"), link("D", "depends_on", "C")]


def kpi(series, evidence, unit_code="A", key="metric:x", target="80"):
    return {"series_id": series, "evidence_id": evidence, "criterion_key": "FW:1.1",
            "node_code": "1.1", "unit_id": U[unit_code], "metric_key": key, "measure": "percent",
            "direction": "higher_is_better", "target": target}  # fmt: skip


def points(series, **values):
    return [{"series_id": series, "period": p[1:], "value": v} for p, v in values.items()]


def refs(finding):
    return [s["ref"] for s in finding.sources]


def test_supply_graph_reverses_dependence_and_keeps_only_true_orphans():
    graph = supply_graph(UNITS, CHAIN)
    pairs = [(e["source"], e["target"]) for e in graph["edges"]]
    assert pairs == [("unit:A", "unit:B"), ("unit:B", "unit:C"), ("unit:C", "unit:D")]
    assert [n["id"] for n in graph["nodes"]] == ["unit:A", "unit:B", "unit:C", "unit:D", "unit:E"]


def test_value_chain_names_the_units_outside_it():
    r, steps = run("value_chain", View(links=CHAIN, units=UNITS))
    assert steps == {"chain": "done", "impact": "unavailable"}
    [finding] = r.findings
    assert finding.code == "value_chain_disconnected" and refs(finding) == [U["E"]]
    assert finding.record.engine_id == "graph.value_chain"


def test_value_chain_refuses_a_cycle_and_says_so():
    links = [link("A", "provides_to", "B"), link("B", "provides_to", "A")]
    r, steps = run("value_chain", View(links=links, units=UNITS))
    assert steps["chain"] == "invalid_data" and r.findings == []
    assert run("value_chain", View(units=UNITS))[1]["chain"] == "no_data"


def test_benchmarking_compares_only_evidenced_values_and_declares_the_external_step():
    view = View(kpis=[kpi(S1, E1), kpi(S2, E2, "B")],
                kpi_values=points(S1, _2024="90", _2025="85") + points(S2, _2025="88"))  # fmt: skip
    r, steps = run("benchmarking", view)
    assert steps == {"internal": "done", "external": "unavailable"}
    [finding] = r.findings
    assert finding.key == f"internal:{S1}" and finding.evidence_item_ids == sorted([E1, E2])
    assert [(f["key"], f["value"]) for f in finding.facts] == [
        ("actual", "85"), ("benchmark", "90"), ("benchmark", "88")]  # fmt: skip
    assert all(f["evidence_item_ids"] for f in finding.facts)


def test_benchmarking_micro_has_no_peers_and_a_first_period_has_nothing_to_compare():
    view = View("micro", kpis=[kpi(S1, E1), kpi(S2, E2, "B")],
                kpi_values=points(S1, _2025="85") + points(S2, _2025="88"))  # fmt: skip
    r, steps = run("benchmarking", view)
    assert steps["internal"] == "no_data" and r.findings == []


def test_benchmarking_external_uses_the_chosen_ledger_series():
    ref = Reference(S2, "leading", {"values": [{"period": "2025", "value": "97"}]}, E2)
    view = View("micro", kpis=[kpi(S1, E1)], kpi_values=points(S1, _2025="85"))
    r, steps = run("benchmarking", view, {S1: [ref]})
    assert steps == {"internal": "no_data", "external": "done"}
    assert r.findings[0].facts[1]["value"] == "97"
    old = Reference(S2, "leading", {"values": [{"period": "2019", "value": "97"}]}, E2)
    assert run("benchmarking", view, {S1: [old]})[1]["external"] == "no_data"


def test_scenarios_follow_a_warning_to_the_units_that_depend_on_it():
    falling = points(S1, _2023="95", _2024="90", _2025="85")
    view = View(kpis=[kpi(S1, E1)], kpi_values=falling, links=CHAIN, units=UNITS)
    r, steps = run("proactive_scenarios", view)
    assert steps == {"warnings": "done", "exposure": "done", "forecast": "unavailable",
                     "what_if": "unavailable", "plan": "unavailable"}  # fmt: skip
    [finding] = r.findings
    assert refs(finding) == [S1, U["B"], U["C"], U["D"]]
    assert finding.record.engine_id == "graph.dependency"
    alone = View(kpis=[kpi(S1, E1, "A1")], kpi_values=falling, links=CHAIN, units=UNITS)
    assert run("proactive_scenarios", alone)[1]["exposure"] == "no_data"
    calm = View(kpis=[kpi(S1, E1)], kpi_values=points(S1, _2025="85"))
    assert run("proactive_scenarios", calm)[1]["exposure"] == "no_data"
    assert run("proactive_scenarios", View())[1]["warnings"] == "no_data"
    unlinked = View(kpis=[kpi(S1, E1)], kpi_values=falling, units=UNITS)
    assert run("proactive_scenarios", unlinked)[1]["exposure"] == "no_data"


def gap(code, type_="missing_evidence"):
    return {"gap_id": str(uuid.uuid4()), "type": type_, "severity": "high",
            "criterion_key": "FW:1.1", "node_code": code, "node_id": f"n{code}", "reason": None,
            "period": None, "evidence_ids": [E1], "decision_record_id": E2}  # fmt: skip


def test_issue_sensing_needs_a_spread_and_names_the_missing_engines():
    gaps = [gap("1.10"), gap("1.2"), gap("1.1"), gap("1.1", "partial_practice")]
    r, steps = run("core_issue_sensing", View(gaps=gaps, links=CHAIN, units=UNITS))
    assert steps == {"recurring": "done", "bottleneck": "done", "drift": "unavailable",
                     "triage": "unavailable"}  # fmt: skip
    recurring, bottleneck = r.findings
    assert refs(recurring) == ["n1.1", "n1.2", "n1.10"] and str(recurring.record.id) == E2
    assert refs(bottleneck) == [U[c] for c in "ABCD"]
    quiet, steps = run("core_issue_sensing", View(gaps=gaps[:2], links=CHAIN[:1], units=UNITS))
    assert quiet.findings == [] and steps["bottleneck"] == "done"
    assert run("core_issue_sensing", View())[1]["recurring"] == "no_data"


def test_innovation_lists_uncovered_nodes_and_writes_no_idea():
    rows = [{"node_code": c, "node_id": f"n{c}", "covered": c == "1.1", "evidence_ids": [E1]}
            for c in ("1.1", "1.2")]  # fmt: skip
    r, steps = run("institutional_innovation", View(coverage=rows))
    assert steps == {"capabilities": "done", "ideas": "unavailable", "signals": "unavailable"}
    assert refs(r.findings[0]) == ["n1.2"]
    done, _ = run("institutional_innovation", View(coverage=rows[:1]))
    assert done.findings == []
    assert run("institutional_innovation", View("micro"))[1]["capabilities"] == "no_data"
    assert run("institutional_innovation", View())[1]["capabilities"] == "no_data"


@pytest.mark.parametrize("skill", [s.partition(".")[2] for s in SKILLS])
def test_a_refused_table_is_reported_and_never_read_as_empty(skill):
    r, steps = run(skill, View(denied=tuple(COLUMNS)))
    assert "not_permitted" in steps.values() and r.findings == []
    assert all(s.reason_ar for s in r.steps if s.status != "done")
    assert "done" not in steps.values()


@pytest.mark.parametrize(
    ("error", "status"), [(EngineBudgetExceeded, "too_large"), (InvalidEngineInput, "invalid_data")]
)
def test_an_engine_refusal_stops_the_step_with_its_reason(error, status):
    def refuse(engine_id, inputs):
        raise error("x")

    r, steps = run("value_chain", View(links=CHAIN, units=UNITS), compute_=refuse)
    assert steps["chain"] == status and r.findings == []


# --- العدسة ---


def test_lens_tables_have_declared_columns_only(monkeypatch):
    view = LensView(None, None, None, "macro", uuid.uuid4(), [])
    monkeypatch.setitem(view._builders, "units", lambda: [{"unit_id": "1", "name_ar": "نص"}])
    with pytest.raises(ValueError, match="أعمدة غير معلنة"):
        view.table("units")

    def missing():
        raise GapNotFound("x")

    monkeypatch.setitem(view._builders, "gaps", missing)
    assert view.table("gaps").status == "no_data"
    free = {"title_ar", "name_ar", "description_ar", "intent_ar", "text_ar"}
    assert not free & {c for columns in COLUMNS.values() for c in columns}


def test_metric_key_hides_the_name_and_ignores_spacing():
    a = metric_key("رضا  المتعاملين", "percent", "higher_is_better")
    assert a == metric_key(" رضا المتعاملين", "percent", "higher_is_better")
    assert "رضا" not in a and a != metric_key("رضا المتعاملين", "count", "higher_is_better")


def test_proposed_contract_requires_a_decision_record(proposed_advisor):
    schema = load_schema("proposal")
    assert "decision_record_id" in schema["required"]
    assert schema["properties"]["decision_record_id"]["type"] == "string"
    assert schema["properties"]["requires_human_approval"]["const"] is True


def test_a_gap_caused_by_suspension_asks_for_a_review_not_for_new_evidence(proposed_advisor):
    """Q-298، Q-304: الدليل موجود وموقوف؛ المقترح في وحدته ويطلب مراجعته."""
    held, home, framework = str(uuid.uuid4()), str(uuid.uuid4()), uuid.uuid4()
    base = {"type": "missing_evidence", "severity": "high", "reason": None, "period": None,
            "criterion_key": "FW:1", "node_code": "1.1", "evidence_item_ids": [],
            "sources": [{"kind": "requirement", "ref": str(uuid.uuid4())}]}  # fmt: skip
    gaps = SimpleNamespace(
        id=uuid.uuid4(), engine_id="gap.detect", engine_version="1.2.0",
        inputs={"evidence": [{"evidence_item_id": held, "unit_id": home}]},
        output={"gaps": [{**base, "id": str(uuid.uuid4()), "suspended_evidence_ids": [held]},
                         {**base, "id": str(uuid.uuid4())},
                         {**base, "id": str(uuid.uuid4()), "suggestion": {"node_code": "1.1"}}]},
    )  # fmt: skip
    suspended, missing, suggested = radar.gap_drafts(gaps, framework)
    assert (suspended.lens, str(suspended.unit_id)) == ("micro", home)
    assert (missing.lens, missing.unit_id) == ("macro", None)
    assert suspended.evidence_item_ids == []  # ليس سنداً ما دام موقوفاً
    now = datetime(2026, 12, 22, tzinfo=UTC)
    texts = []
    for d in (suspended, missing, suggested):
        values = {f.name: getattr(d, f.name) for f in fields(record.Draft)}
        p = record.Proposal(
            **values, id=uuid.uuid4(), status="open", suggested_register="department_head",
            situation="early_warning", supersedes=None, superseded_by=None, created_at=now,
            updated_at=now,
        )  # fmt: skip
        doc = documents.view(uuid.uuid4(), p, [], present=True, reader=uuid.uuid4(), unmask=False)
        texts.append(doc["action_ar"])
    assert "راجعه" in texts[0]
    assert texts[1] == action("missing_evidence")
    assert "لم يؤكده إنسان" in texts[2]  # بند مقترح للممارسة (T-108-cont2)


def test_only_counted_kpis_are_watched():
    """دليل موقوف للمراجعة لا يُبنى عليه إنذار (Q-298)."""
    row = {"criterion_key": "FW:1", "subcriterion_id": "n", "unit_id": None, "current": True}
    frame = pl.DataFrame(
        [{**row, "id": "a", "counted": True}, {**row, "id": "b", "counted": False}]
    )
    doc = {"id": "s", "direction": "higher_is_better", "values": []}
    rows = watched(SimpleNamespace(frame=frame), {"a": doc, "b": doc}, [])
    assert [r["evidence_item_id"] for r in rows] == ["a"]
