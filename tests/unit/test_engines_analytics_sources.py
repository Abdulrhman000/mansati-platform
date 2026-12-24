"""T-107: ``analytics.query`` بتعابير Polars، ومدخلات المحركات من سياقاتها، والفهرس، و A2."""

from __future__ import annotations

import uuid
from datetime import date
from decimal import Decimal

import polars as pl
import pytest

from app.engines.analytics import AnalyticsQuery
from app.engines.api import (
    V1_ENGINES,
    EngineSettings,
    InvalidEngineInput,
    analytics_rows,
    coverage_inputs,
    org_graph,
    rubric_inputs,
    v1_hub,
)
from app.engines.coverage import CoverageWeighted
from app.engines.graph import GraphDependency
from app.engines.port import canonical_json, validate_inputs
from app.engines.rubric import MaturityRubric
from app.evidence.api import EvidenceIndex
from app.evidence.index import _frame
from app.framework.api import NodeRef, Requirement, Rubric
from app.organization.api import Graph, Link, Unit
from app.organization.graph import Mandate, Sop, Step
from tests.engine_helpers import T0, a2, compute, ids

ENGINE = AnalyticsQuery()
EV = ids(12, seed=31)
UNIT = ids(2, seed=32)
REQ = ids(2, seed=33)


def row(i: int, key: str = "FW:1", kind: str = "file", media: str | None = "application/pdf",
        size: int | None = 100, day: str | None = "2024-02-10", unit: int = 0) -> dict:  # fmt: skip
    return {"evidence_item_id": EV[i], "status": "approved", "criterion_key": key,
            "requirement_id": REQ[0], "unit_id": UNIT[unit], "kind": kind, "media_type": media,
            "size_bytes": size, "evidence_date": day}  # fmt: skip


ROWS = [
    row(0),
    row(1, day="2024-05-01", size=50),
    row(2, key="FW:2", kind="kpi_series", media=None, size=None, day=None, unit=1),
    row(3, key="FW:2", day="2025-11-30", unit=1),
]


def query(**q) -> dict:
    return {"rows": ROWS, "query": {"metrics": ["count"], **q}}


def test_group_by_criterion_and_year_with_metrics_and_citations():
    out, keys = compute(ENGINE, query(group_by=["criterion_key", "year"],
                                      metrics=["count", "size_bytes_sum", "earliest_date",
                                               "latest_date"]))  # fmt: skip
    groups = [(g["key"], g["count"], g["size_bytes_sum"]) for g in out["groups"]]
    assert groups == [
        ({"criterion_key": "FW:1", "year": "2024"}, 2, 150),
        ({"criterion_key": "FW:2", "year": None}, 1, 0),
        ({"criterion_key": "FW:2", "year": "2025"}, 1, 100),
    ]
    assert out["groups"][0]["evidence_item_ids"] == sorted(EV[:2])
    assert out["groups"][0]["earliest_date"] == "2024-02-10"
    assert out["groups"][0]["latest_date"] == "2024-05-01"
    assert out["rows_considered"] == 4 and out["evidence_item_ids"] == sorted(EV[:4])
    assert keys[0] == "group:FW:1|2024" and not out["truncated"]


def test_filters_dates_quarters_and_limit():
    out = compute(ENGINE, query(group_by=["quarter"], filters=[
        {"field": "criterion_key", "op": "eq", "values": ["FW:1"]}]))[0]  # fmt: skip
    assert [g["key"]["quarter"] for g in out["groups"]] == ["2024-Q1", "2024-Q2"]
    out = compute(ENGINE, query(date_from="2024-03-01", date_to="2025-12-31"))[0]
    assert out["groups"][0]["count"] == 2 and out["rows_considered"] == 2
    out = compute(ENGINE, query(group_by=["unit_id"], limit=1, filters=[
        {"field": "kind", "op": "in", "values": ["kpi_series", "file"]}]))[0]  # fmt: skip
    assert out["truncated"] and len(out["groups"]) == 1
    out = compute(ENGINE, query(filters=[{"field": "kind", "op": "eq", "values": ["x"]}]))[0]
    assert out["groups"][0]["count"] == 0 and out["evidence_item_ids"] == []


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["rows"][0].update(status="submitted"),  # المعتمد وحده
        lambda d: d["rows"].append(dict(d["rows"][0])),
        lambda d: d["query"].update(group_by=["title"]),  # لا عمود محتوى
        lambda d: d["query"].update(group_by=["kind", "kind"]),
        lambda d: d["query"].update(group_by=["kind", "year", "quarter", "unit_id"]),
        lambda d: d["query"].update(metrics=[]),
        lambda d: d["query"].update(metrics=["avg"]),
        lambda d: d["query"].update(filters=[{"field": "kind", "op": "eq", "values": ["a", "b"]}]),
        lambda d: d["query"].update(filters=[{"field": "kind", "op": "like", "values": ["a"]}]),
        lambda d: d["query"].update(sql="SELECT 1"),
        lambda d: d["query"].update(limit=0),
    ],
)
def test_invalid_queries_are_rejected(change):
    data = query()
    data["rows"] = [dict(r) for r in ROWS]
    change(data)
    with pytest.raises(InvalidEngineInput):
        validate_inputs(ENGINE, data)


def test_analytics_a2_and_row_order(monkeypatch):
    data = query(group_by=["criterion_key", "quarter"], metrics=["count", "size_bytes_sum"])
    flipped = {**data, "rows": list(reversed(ROWS))}
    assert compute(ENGINE, data) == compute(ENGINE, flipped)
    assert len(a2(monkeypatch, ENGINE, data)) == 1


def test_a_thousand_rows_for_one_criterion_fit_the_engine_budget():
    """DS-10.R032: 1000+ دليل للمعيار الواحد برمجياً، بعدّ لا بساعة."""
    many = [{**row(0), "evidence_item_id": i} for i in ids(1500, seed=34)]
    out = compute(ENGINE, {"rows": many, "query": {"metrics": ["count"]}})[0]
    assert out["groups"][0]["count"] == 1500 and len(out["evidence_item_ids"]) == 1500
    limit = EngineSettings.from_defaults().limits_for(ENGINE.engine_id).max_input_bytes
    model = validate_inputs(ENGINE, {"rows": many, "query": {"metrics": ["count"]}})
    assert len(canonical_json(model.model_dump(mode="json"))) < limit


# --- الفهرس ← المدخلات ---

NODE = ids(3, seed=35)
VERSION, FRAMEWORK = ids(2, seed=36)


def index_row(i, node, requirement, status="approved", current=True, baseline=False,
              day=date(2024, 3, 1), parent=None, suspended=False):  # noqa: ANN001, ANN202 # fmt: skip
    return (EV[i], "FW:1", node, requirement, None, "file", "application/pdf", 10, status,
            current, current and not suspended, day, parent, baseline, None)  # fmt: skip


def make_index() -> EvidenceIndex:
    rows = [
        index_row(0, NODE[1], REQ[0]),
        index_row(1, NODE[1], REQ[0], baseline=True),
        index_row(2, NODE[1], REQ[1], status="submitted", current=False),
        index_row(3, NODE[1], REQ[1], status="rejected", current=False),
        index_row(4, NODE[1], REQ[0], status="approved", current=False),  # حلّ محله بديل
        index_row(5, NODE[1], REQ[0], parent=EV[0], day=date(2025, 6, 1)),  # دليل فرعي
        index_row(6, NODE[1], REQ[1], suspended=True),  # أوقفه تغيّر نص البند (Q-298)
    ]
    periods = pl.DataFrame([(EV[1], date(2023, 1, 1), date(2023, 12, 31))],
                           schema={"id": pl.String, "start": pl.Date, "end": pl.Date},
                           orient="row")  # fmt: skip
    return EvidenceIndex(_frame(rows), periods)


def node_ref(i: int, code: str, kind: str, parent: str | None, weight: str, reqs=(), periods=()):  # noqa: ANN001
    return NodeRef(uuid.UUID(NODE[i]), uuid.UUID(FRAMEWORK), "FW", uuid.UUID(VERSION), 1, code,
                   kind, "عنوان", "FW:1", tuple(periods), tuple(reqs), parent,
                   Decimal(weight))  # fmt: skip


def refs() -> list[NodeRef]:
    reqs = (Requirement(uuid.UUID(REQ[0]), "وثيقة", Decimal(60), "document", True),
            Requirement(uuid.UUID(REQ[1]), "مؤشر", Decimal(40), "kpi_series", False))  # fmt: skip
    return [node_ref(0, "1", "criterion", None, "100"),
            node_ref(1, "1.1", "subcriterion", "1", "100", reqs,
                     ("2023", "2024", "2025"))]  # fmt: skip


def test_coverage_facts_and_inputs_count_only_current_approved_evidence():
    data = coverage_inputs(make_index(), refs())
    sub = data["nodes"][1]
    r0, r1 = sub["requirements"]
    assert r0["approved_evidence_ids"] == sorted([EV[0], EV[1]])  # لا البديل ولا الفرعي
    assert r0["baseline_evidence_ids"] == [EV[1]] and r0["requires_baseline"]
    assert r1["approved_evidence_ids"] == [] and r1["pending"] == 1
    periods = {p["period"]: p["evidence_item_ids"] for p in sub["results_periods"]}
    assert periods == {"2023": [EV[1]], "2024": sorted([EV[0], EV[1]]), "2025": [EV[5]]}
    out = compute(CoverageWeighted(), data)[0]
    assert out["coverage"] == "0.6000" and out["framework_version_id"] == VERSION
    assert make_index().suspended() == [EV[6]]
    restored = compute(CoverageWeighted(), coverage_inputs(make_index().with_suspended(), refs()))
    assert restored[0]["coverage"] == "1.0000"  # الأثر لو احتُسب الموقوف


def test_coverage_inputs_make_a_partial_tree_and_refuse_mixed_versions():
    partial = coverage_inputs(make_index(), refs()[1:])
    assert partial["nodes"][0]["parent_code"] is None
    with pytest.raises(ValueError):
        coverage_inputs(make_index(), [])
    other = refs()[0]
    mixed = NodeRef(**{**other.__dict__, "version_id": uuid.uuid4()})
    with pytest.raises(ValueError):
        coverage_inputs(make_index(), [mixed, refs()[1]])


def test_analytics_rows_carry_metadata_of_current_approved_only():
    rows = analytics_rows(make_index())
    assert [r["evidence_item_id"] for r in rows] == sorted([EV[0], EV[1], EV[5]])
    assert set(rows[0]) == {"evidence_item_id", "status", "criterion_key", "requirement_id",
                            "unit_id", "kind", "media_type", "size_bytes",
                            "evidence_date"}  # fmt: skip
    out = compute(ENGINE, {"rows": rows, "query": {"metrics": ["count"],
                                                   "group_by": ["year"]}})[0]  # fmt: skip
    assert [(g["key"]["year"], g["count"]) for g in out["groups"]] == [("2024", 2), ("2025", 1)]


def test_rubric_inputs_keep_the_framework_rubric_as_data():
    rubric = Rubric.from_dict({"attributes": [{"code": "A", "label_ar": "أ"}],
                               "bands": [{"code": "low", "label_ar": "منخفض", "low": "0",
                                          "high": "100"}]})  # fmt: skip
    data = rubric_inputs("FW:1", rubric, [{"attribute": "A", "score": "40",
                                           "evidence_item_ids": [EV[0]]}],
                         owner_confirmation_required=True)  # fmt: skip
    assert data["rubric"] == rubric.as_dict() and data["weights"] == []
    out = compute(MaturityRubric(), data)[0]
    assert out["score"] == "40.00" and out["band"] == "low" and out["provisional"]


def test_org_graph_reads_units_mandates_and_sops_without_people():
    graph = Graph(
        units={"S": Unit("S", "قطاع", "sector"), "D": Unit("D", "إدارة", "department", None, "S"),
               "X": Unit("X", "منحلة", "department", None, "S", "inactive")},
        links=frozenset({Link("D", "depends_on", "S"), Link("X", "depends_on", "D")}),
        mandates={"M1": Mandate("M1", "D", "نص"), "M9": Mandate("M9", "X", "نص")},
        sops={"P1": Sop("P1", "إجراء", "D")},
        steps={("P1", 1): Step("P1", 1, "خطوة", "M1", "scheduled")},
    )  # fmt: skip
    data = org_graph(graph)
    assert [n["id"] for n in data["nodes"]] == ["unit:D", "unit:S", "mandate:M1", "sop:P1"]
    assert {(e["source"], e["target"], e["kind"]) for e in data["edges"]} == {
        ("unit:S", "unit:D", "contains"), ("unit:D", "unit:S", "depends_on"),
        ("unit:D", "mandate:M1", "owns"), ("unit:D", "sop:P1", "owns"),
        ("sop:P1", "mandate:M1", "implements")}  # fmt: skip
    assert len(org_graph(graph, include_inactive=True)["nodes"]) == 6
    out = compute(GraphDependency(), {"graph": data, "focus": "mandate:M1"})[0]
    assert [r["node"] for r in out["upstream"]] == ["sop:P1", "unit:D", "unit:S"]


def test_v1_catalog_registers_every_engine_once_with_its_schema():
    hub = v1_hub(clock=lambda: T0)
    described = hub.catalog()
    assert len(described) == len(V1_ENGINES) == 23
    assert {d["engine_id"] for d in described} == {
        "coverage.weighted", "maturity.rubric", "benchmark.gap", "graph.dependency",
        "graph.cascade", "graph.value_chain", "graph.capability_gap",
        "analytics.query", "triage.ladder", "triage.mcda", "roi.direct_saving",
        "roi.cost_avoidance", "roi.hours_saved", "attribution.shapley",
        "maturity.score", "roi.net_saving", "roi.net_without_model", "roi.net_priced",
        "drift.detect", "framework.change", "graph.bottleneck", "peer.compare",
        "roi.net_institutional"}  # fmt: skip
    assert all(d["determinism"] == "exact" for d in described)
    versions = {d["engine_id"]: d["version"] for d in described}
    assert versions.pop("coverage.weighted") == "1.2.0"  # بلا أوزان منشورة (T-105-cont2)
    assert versions.pop("maturity.rubric") == "1.1.0"  # لا أوزان متساوية مخترعة
    assert set(versions.values()) == {"1.0.0"}
