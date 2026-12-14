"""T-107: محركات ``graph.*``: الترابط، والأثر المتتابع، وسلسلة القيمة، وفجوة القدرات، و A2."""

from __future__ import annotations

import pytest

from app.engines.api import InvalidEngineInput
from app.engines.graph import GraphCascade, GraphDependency, bfs, topo
from app.engines.graph_chain import GraphCapabilityGap, GraphValueChain
from app.engines.port import validate_inputs
from tests.engine_helpers import a2, compute, hashes, ids

EV = ids(10, seed=21)
DEP, CAS, VC, CAP = GraphDependency(), GraphCascade(), GraphValueChain(), GraphCapabilityGap()


def nodes(*names: str, kind: str = "unit") -> list[dict]:
    return [{"id": n, "kind": kind} for n in names]


def edge(a: str, b: str, kind: str = "depends_on", **extra) -> dict:
    return {"source": a, "target": b, "kind": kind, **extra}


# --- الخوارزميات ---


def test_bfs_takes_the_lexicographically_first_shortest_path_and_respects_depth():
    adj = {"a": ["b", "c"], "b": ["d"], "c": ["d"], "d": ["e"], "e": []}
    assert bfs(adj, "a", 64) == {"b": ["a", "b"], "c": ["a", "c"], "d": ["a", "b", "d"],
                                 "e": ["a", "b", "d", "e"]}  # fmt: skip
    assert set(bfs(adj, "a", 1)) == {"b", "c"}


def test_topo_orders_smallest_first_and_detects_cycles():
    assert topo(["c", "a", "b"], {"a": ["c"], "b": ["c"], "c": []}) == ["a", "b", "c"]
    assert topo(["a", "b"], {"a": ["b"], "b": ["a"]}) is None


# --- graph.dependency ---

ORG = {
    "nodes": nodes("unit:FIN", "unit:HR", "unit:PROC", "unit:SEC") + nodes("sop:P-1", kind="sop"),
    "edges": [
        edge("unit:SEC", "unit:FIN", "contains"),
        edge("unit:SEC", "unit:PROC", "contains"),
        edge("unit:FIN", "unit:PROC"),
        edge("unit:HR", "unit:PROC"),
        edge("unit:PROC", "sop:P-1", "owns"),
    ],
}


def test_dependency_finds_affected_units_up_and_down():
    out, keys = compute(DEP, {"graph": ORG, "focus": "unit:PROC"})
    assert [(r["node"], r["distance"]) for r in out["downstream"]] == [("sop:P-1", 1)]
    assert [(r["node"], r["distance"]) for r in out["upstream"]] == [
        ("unit:FIN", 1), ("unit:HR", 1), ("unit:SEC", 1)]  # fmt: skip
    assert out["upstream"][0]["path"] == ["unit:PROC", "unit:FIN"]
    assert not out["in_cycle"] and keys[0] == "down:sop:P-1"
    only = compute(DEP, {"graph": ORG, "focus": "unit:PROC", "follow": ["depends_on"]})[0]
    assert [r["node"] for r in only["upstream"]] == ["unit:FIN", "unit:HR"]
    assert only["downstream"] == []


def test_dependency_reports_a_cycle_and_limits_depth():
    graph = {"nodes": nodes("a", "b", "c"), "edges": [edge("a", "b"), edge("b", "c"),
                                                      edge("c", "a")]}  # fmt: skip
    assert compute(DEP, {"graph": graph, "focus": "a"})[0]["in_cycle"]
    near = compute(DEP, {"graph": graph, "focus": "a", "max_depth": 1})[0]
    assert [r["node"] for r in near["downstream"]] == ["b"]


@pytest.mark.parametrize(
    "data",
    [
        {"graph": ORG, "focus": "unit:NONE"},
        {"graph": {"nodes": nodes("a"), "edges": [edge("a", "b")]}, "focus": "a"},
        {"graph": {"nodes": nodes("a"), "edges": [edge("a", "a")]}, "focus": "a"},
        {"graph": {"nodes": nodes("a", "a"), "edges": []}, "focus": "a"},
        {"graph": {"nodes": nodes("a", "b"), "edges": [edge("a", "b")] * 2}, "focus": "a"},
        {"graph": {"nodes": [], "edges": []}, "focus": "a"},
        {"graph": ORG, "focus": "unit:PROC", "max_depth": 0},
    ],
)
def test_invalid_graph_inputs_are_rejected(data):
    with pytest.raises(InvalidEngineInput):
        validate_inputs(DEP, data)


# --- graph.cascade ---


def cascade() -> dict:
    """المشتريات عنق زجاجة لإدارتين، وإحداهما تغذي الثالثة (DS-07.R007)."""

    def link(a, b, coef, conf, i):  # noqa: ANN001, ANN202
        return edge(a, b, "feeds", coefficient=coef, confidence=conf, evidence_item_ids=[EV[i]])

    return {
        "graph": {"nodes": nodes("proc", "fin", "ops", "cs"),
                  "edges": [link("proc", "fin", "0.5", "high", 1),
                            link("proc", "ops", "0.25", "medium", 2),
                            link("fin", "cs", "0.4", "high", 3),
                            link("ops", "cs", "1", "low", 4)]},
        "source": "proc",
        "impact": {"value": "100", "evidence_item_ids": [EV[0]]},
    }  # fmt: skip


def test_cascade_propagates_impact_depth_confidence_and_evidence():
    out, keys = compute(CAS, cascade())
    rows = {n["node"]: n for n in out["nodes"]}
    assert rows["fin"]["impact"] == "50.0000" and rows["ops"]["impact"] == "25.0000"
    assert rows["cs"]["impact"] == "45.0000"  # 50 × 0.4 + 25 × 1
    assert rows["cs"]["depth"] == 2 and rows["cs"]["confidence"] == "low"
    assert rows["fin"]["confidence"] == "high" and rows["ops"]["confidence"] == "medium"
    assert rows["cs"]["evidence_item_ids"] == sorted(EV[:5])
    assert out["total_downstream_impact"] == "120.0000"
    assert out["requires_human_approval"] is True
    assert [n["node"] for n in out["nodes"]] == ["fin", "ops", "cs"]
    assert keys == ("fin:high", "ops:medium", "cs:low")


def test_cascade_ignores_what_the_source_does_not_reach():
    data = cascade()
    data["source"] = "ops"
    out = compute(CAS, data)[0]
    assert [n["node"] for n in out["nodes"]] == ["cs"]
    assert out["nodes"][0]["impact"] == "100.0000"


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["graph"]["edges"][0].pop("coefficient"),
        lambda d: d["graph"]["edges"][0].pop("confidence"),
        lambda d: d["graph"]["edges"][0].update(evidence_item_ids=[]),
        lambda d: d["graph"]["edges"][0].update(coefficient="1.5"),
        lambda d: d["impact"].update(evidence_item_ids=[]),
        lambda d: d["graph"]["edges"].append(
            edge(
                "cs", "proc", "feeds", coefficient="1", confidence="low", evidence_item_ids=[EV[5]]
            )
        ),  # fmt: skip
        lambda d: d.update(source="nowhere"),
    ],
)
def test_invalid_cascades_are_rejected(change):
    data = cascade()
    change(data)
    with pytest.raises(InvalidEngineInput):
        validate_inputs(CAS, data)


# --- graph.value_chain ---


def chain() -> dict:
    return {
        "graph": {"nodes": [{"id": "in", "kind": "stage", "weight": "1"},
                            {"id": "a", "kind": "stage", "weight": "3",
                             "evidence_item_ids": [EV[1]]},
                            {"id": "b", "kind": "stage", "weight": "3"},
                            {"id": "out", "kind": "stage", "weight": "1"},
                            {"id": "orphan", "kind": "stage"},
                            {"id": "dead", "kind": "stage"}],
                  "edges": [edge("in", "a", "flow"), edge("in", "b", "flow"),
                            edge("a", "out", "flow"), edge("b", "out", "flow"),
                            edge("orphan", "out", "flow"), edge("in", "dead", "flow")]},
        "entries": ["in"],
        "exits": ["out"],
    }  # fmt: skip


def test_value_chain_layers_critical_path_and_breaks():
    out, keys = compute(VC, chain())
    assert out["layers"] == [["in", "orphan"], ["a", "b", "dead"], ["out"]]
    assert out["critical_path"] == ["in", "a", "out"]  # تعادل a و b: الأصغر معجمياً
    assert out["critical_length"] == "5.0000"
    assert out["unreachable_from_entries"] == ["orphan"]
    assert out["not_reaching_exits"] == ["dead"]
    assert out["evidence_item_ids"] == [EV[1]] and keys == ("critical:in", "critical:a",
                                                            "critical:out")  # fmt: skip


def test_value_chain_without_a_path_has_no_critical_length():
    data = chain()
    data["exits"] = ["dead"]
    data["entries"] = ["orphan"]
    out = compute(VC, data)[0]
    assert out["critical_path"] == [] and out["critical_length"] is None


def test_value_chain_rejects_cycles_and_unknown_entries():
    data = chain()
    data["graph"]["edges"].append(edge("out", "in", "flow"))
    with pytest.raises(InvalidEngineInput):
        validate_inputs(VC, data)
    with pytest.raises(InvalidEngineInput):
        validate_inputs(VC, {**chain(), "exits": ["nowhere"]})


# --- graph.capability_gap ---


def capabilities() -> dict:
    return {
        "required": [{"capability": "data", "requires": []},
                     {"capability": "kpi", "requires": ["data"]},
                     {"capability": "report", "requires": ["kpi"]},
                     {"capability": "survey"}],
        "covered": [{"capability": "report", "evidence_item_ids": [EV[2]]},
                    {"capability": "kpi", "evidence_item_ids": [EV[1]]},
                    {"capability": "survey", "evidence_item_ids": [EV[3]]},
                    {"capability": "extra", "evidence_item_ids": [EV[4]]}],
    }  # fmt: skip


def test_capability_gap_marks_missing_and_blocked_and_counts_the_effective_only():
    out, keys = compute(CAP, capabilities())
    status = {c["capability"]: (c["status"], c["blocked_by"]) for c in out["capabilities"]}
    assert status == {"data": ("missing", []), "kpi": ("blocked", ["data"]),
                      "report": ("blocked", ["data"]), "survey": ("covered", [])}  # fmt: skip
    assert out["coverage"] == "0.2500" and out["not_required"] == ["extra"]
    assert out["evidence_item_ids"] == [EV[3]]
    assert keys == ("missing:data", "blocked:kpi", "blocked:report")
    data = capabilities()
    data["covered"].append({"capability": "data", "evidence_item_ids": [EV[0]]})
    out = compute(CAP, data)[0]
    assert out["coverage"] == "1.0000" and out["missing"] == out["blocked"] == []


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d["required"][1].update(requires=["nowhere"]),
        lambda d: d["required"][0].update(requires=["report"]),  # دورة
        lambda d: d["covered"][0].update(evidence_item_ids=[]),
        lambda d: d.update(required=[]),
        lambda d: d["required"].append({"capability": "data"}),
    ],
)
def test_invalid_capability_inputs_are_rejected(change):
    data = capabilities()
    change(data)
    with pytest.raises(InvalidEngineInput):
        validate_inputs(CAP, data)


# --- A2 ---


@pytest.mark.parametrize(
    ("engine", "data"),
    [
        (DEP, {"graph": ORG, "focus": "unit:PROC"}),
        (CAS, cascade()),
        (VC, chain()),
        (CAP, capabilities()),
    ],
    ids=["dependency", "cascade", "value_chain", "capability_gap"],
)
def test_a2_and_order_independence(monkeypatch, engine, data):
    flipped = {k: v for k, v in data.items()}
    if "graph" in data:
        flipped["graph"] = {"nodes": list(reversed(data["graph"]["nodes"])),
                            "edges": list(reversed(data["graph"]["edges"]))}  # fmt: skip
    else:
        flipped = {k: list(reversed(v)) for k, v in data.items()}
    assert hashes(engine, data) == hashes(engine, flipped)
    assert len(a2(monkeypatch, engine, data)) == 1
