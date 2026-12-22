"""T-105-cont2: وزن بمصدره وصفحته أو بلا وزن، بلا أوزان متساوية مخترعة: النموذج والقالب والفروق،
والتغطية بلا أوزان، ووثائقها قبل العقد وبعده (C3، C5، C17؛ DS-06.R002، DS-06.R003، DS-10.R004)."""

from __future__ import annotations

import uuid
from dataclasses import replace
from decimal import Decimal as D
from types import SimpleNamespace as NS

import pytest

from app.engines.api import InvalidEngineInput
from app.engines.coverage import CoverageWeighted
from app.engines.port import validate_inputs
from app.framework.extract import parse_proposal
from app.framework.model import (
    Draft,
    EvidenceRequirement,
    Node,
    WeightSource,
    check,
    check_weights,
    diff,
    leaf_weights,
    without_weights,
)
from app.gap_engine.documents import coverage_document, coverage_summary
from app.gap_engine.engine import GapDetect
from app.gap_engine.suspension import explain
from app.shared.contracts import validate
from tests import framework_samples as f
from tests.engine_helpers import compute, ids
from tests.proposed_contracts import sourced_weights, without_sourced_weights  # noqa: F401
from tests.unit.test_framework_model import parse

SOURCE = WeightSource("adaep-collab-2026", "2026-09-21", 12)
EV, NODE, REQ = ids(6, seed=101), ids(8, seed=102), ids(8, seed=103)
VERSION = ids(1, seed=104)[0]


def tree(*weights):
    return [Node(str(i), "بند", "criterion", None, None if w is None else D(w))
            for i, w in enumerate(weights, start=1)]  # fmt: skip


def codes(issues):
    return [i.code for i in issues]


def test_siblings_are_all_weighted_or_all_unweighted():
    assert check_weights(tree(None, None, None)) == []
    assert check_weights(tree(60, 40)) == []
    assert codes(check_weights(tree(60, 30))) == ["weights_sum"]
    mixed = check_weights(tree(60, None, 40))
    assert codes(mixed) == ["weights_mixed"]
    assert "بعضها بلا وزن (2)" in mixed[0].message
    # الصفر وزن معلن لا وزن غائب
    assert codes(check_weights(tree(0, None))) == ["weights_mixed"]


def test_evidence_requirements_follow_the_same_rule():
    def node(*weights):
        needs = tuple(EvidenceRequirement("و", None if w is None else D(w)) for w in weights)
        return [Node("1", "أ", "criterion", None, D(100), evidence=needs)]

    assert check_weights(node(None, None)) == [] == check_weights(node(70, 30))
    assert codes(check_weights(node(70, None))) == ["evidence_weights_mixed"]


def test_iso_has_no_weights_and_internal_award_cannot_publish_without_them():
    assert codes(check("iso_standard", Draft("أ", tuple(tree(100))), 8)) == ["iso_weight"]
    assert check("iso_standard", Draft("أ", tuple(tree(None, None))), 8, publishing=True) == []
    award = Draft("أ", tuple(tree(None, None)))
    assert check("internal_award", award, 8) == []  # مسودة تُحرَّر
    assert codes(check("internal_award", award, 8, publishing=True)) == ["weights_required"]
    assert check("award", award, 8, publishing=True) == []
    full = Draft("أ", (*tree(60, 40), Node("1.1", "فرع", "criterion", "1")))
    assert codes(check("internal_award", full, 8, publishing=True)) == ["weights_required"]


def test_a_published_digest_does_not_change_and_the_source_enters_only_when_given():
    node = Node("1", "أ", "criterion", None, D(100))
    assert "weight_source" not in node.content()
    assert replace(node, weight_source=SOURCE).content()["weight_source"] == SOURCE.as_dict()
    assert replace(node, weight=None).content()["weight"] is None


def test_diff_survives_a_field_that_appears_or_disappears():
    old = Draft("أ", (Node("1", "أ", "criterion", None, D(100), weight_source=SOURCE,
                           obligation="advisory"),))  # fmt: skip
    new = Draft("أ", without_weights(old.nodes))
    for a, b in ((old, new), (new, old)):
        change = diff(a, b)["changed"][0]
        assert change["fields"] == ["weight", "weight_source"]
    assert diff(old, new)["weight_changes"] == [{"code": "1", "from": "100", "to": None}]


def test_leaf_weight_is_unknown_when_any_level_has_none():
    nodes = [Node("1", "أ", "dimension", None, D(100)), Node("1.1", "ب", "criterion", "1"),
             Node("2", "ج", "criterion", None, D(0))]  # fmt: skip
    assert leaf_weights(nodes) == {"1.1": None, "2": D(0)}


def with_source(values, weight="100"):
    rows = f.minimal_rows("SRC")
    head, first, *rest = rows["البنود"]
    rows["البنود"] = [[*head, "مرجع الوزن", "إصدار مرجع الوزن", "صفحة الوزن"], [*first, *values],
                      *rest]  # fmt: skip
    rows["البنود"][1][5] = weight
    return rows


def test_xlsx_reads_the_weight_source_and_refuses_half_of_one():
    got = parse(with_source(["adaep-collab-2026", "2026-09-21", "12"]))
    assert got.issues == [] and got.draft.nodes[0].weight_source == SOURCE
    assert got.draft.nodes[1].weight_source is None  # وزن المستأجر بلا مصدر مقبول ومعلن
    for values, code in (
        (["adaep-collab-2026", "2026-09-21", ""], "weight_source_incomplete"),
        (["Adaep", "1", "1"], "invalid_reference"),
        (["x", "1", "0"], "invalid_page"),
    ):
        assert codes(parse(with_source(values)).issues) == [code]
    orphan = parse(with_source(["x", "1", "3"], weight=""))
    assert codes(orphan.issues) == ["weight_source_incomplete"]


def test_a_model_proposal_without_a_weight_stays_without_one():
    text = '{"nodes": [{"code": "1", "title_ar": "محور", "kind": "dimension", "weight": null}]}'
    nodes, issues = parse_proposal(text, 8)
    assert issues == [] and nodes[0].weight is None


# --- التغطية بلا أوزان ---


def facts(code, *satisfied, parent=None, weight=None, req_weight=None):
    i = int("".join(c for c in code if c.isdigit())) % 8
    reqs = [{"requirement_id": str(uuid.uuid5(uuid.UUID(REQ[i]), str(k))), "weight": req_weight,
             "approved_evidence_ids": [EV[k]] if ok else []}
            for k, ok in enumerate(satisfied)]  # fmt: skip
    return {"node_id": str(uuid.uuid5(uuid.UUID(NODE[0]), code)), "code": code,
            "kind": "criterion", "parent_code": parent, "weight": weight,
            "requirements": reqs}  # fmt: skip


def run(*nodes):
    out, _ = compute(CoverageWeighted(), {"framework_version_id": VERSION, "framework_code": "FW",
                                          "nodes": list(nodes)})  # fmt: skip
    return out, {n["code"]: (n["coverage"], n["basis"]) for n in out["nodes"]}


def test_coverage_without_weights_is_a_count_and_never_a_total():
    out, got = run(facts("1"), facts("1.1", True, False, parent="1"),
                   facts("1.2", True, parent="1"), facts("1.3", parent="1"),
                   facts("2", False))  # fmt: skip
    assert got == {"1": (None, "unweighted"), "1.1": ("0.5000", "count"),
                   "1.2": ("1.0000", "count"), "1.3": (None, None),
                   "2": ("0.0000", "count")}  # fmt: skip
    assert (out["coverage"], out["basis"]) == (None, "unweighted")
    assert (out["covered_criteria"], out["measured_criteria"]) == (1, 3)
    missing = {n["code"]: [s["type"] for s in n["shortfalls"]] for n in out["nodes"]}
    assert missing["1.1"] == ["missing_evidence"] == missing["2"]


def test_one_measured_sibling_does_not_become_the_total():
    out, _ = run(facts("1", True), facts("2"), facts("3"))
    assert (out["coverage"], out["basis"], out["measured_criteria"]) == (None, "unweighted", 1)
    out, _ = run(facts("1", True))  # بند بلا إخوة لا يحتاج وزناً
    assert (out["coverage"], out["basis"]) == ("1.0000", "count")
    out, got = run(facts("1"), facts("1.1", True, False, parent="1"))
    assert got["1"] == ("0.5000", "count")


def test_requirements_beside_unweighted_children_give_no_figure():
    _, got = run(facts("1", True), facts("1.1", True, parent="1"))
    assert got["1"] == (None, "unweighted")


def test_weighted_parents_over_counted_children_say_so():
    out, _ = run(facts("1", True, False, weight="60"), facts("2", True, weight="40"))
    assert (out["coverage"], out["basis"]) == ("0.7000", "count")
    out, _ = run(facts("1", True, weight="60", req_weight="100"),
                 facts("2", False, weight="40", req_weight="100"))  # fmt: skip
    assert (out["coverage"], out["basis"]) == ("0.6000", "weighted")


@pytest.mark.parametrize(
    "nodes",
    [
        [facts("1", weight="60"), facts("2")],
        [facts("1"), facts("1.1", parent="1", weight="1"), facts("1.2", parent="1")],
    ],
)
def test_the_engine_refuses_mixed_siblings_in_arabic(nodes):
    data = {"framework_version_id": VERSION, "framework_code": "FW", "nodes": nodes}
    with pytest.raises(InvalidEngineInput, match="بعضها بلا وزن"):
        validate_inputs(CoverageWeighted(), data)


def test_the_engine_refuses_mixed_requirement_weights():
    node = facts("1", True, False)
    node["requirements"][0]["weight"] = "50"
    data = {"framework_version_id": VERSION, "framework_code": "FW", "nodes": [node]}
    with pytest.raises(InvalidEngineInput, match="متطلبات أدلة البند"):
        validate_inputs(CoverageWeighted(), data)


# --- الفجوات والوثائق ---


def records():
    out, _ = run(facts("1"), facts("1.1", True, parent="1"), facts("1.2", False, parent="1"),
                 facts("2"), facts("3", False))  # fmt: skip
    criteria = [{"node_id": n["node_id"], "code": n["code"], "kind": "criterion",
                 "criterion_key": f"FW:{n['code'][0]}",
                 "requirements": [{"requirement_id": r["requirement_id"], "type": "document"}
                                  for r in n["requirements"]]} for n in out["nodes"]]  # fmt: skip
    inputs = {
        "coverage": out,
        "criteria": criteria,
        "trend_periods": 3,
        "evidence": [
            {"evidence_item_id": EV[0], "status": "approved", "node_id": criteria[1]["node_id"]}
        ],
    }
    gaps, _ = compute(GapDetect(), inputs)
    common = {"tenant_id": uuid.uuid4(), "engine_version": "1.3.0", "input_hash": "0" * 64,
              "to_contract": lambda: {"computed_at": "2026-12-22T00:00:00+00:00"}}  # fmt: skip
    return (NS(id=uuid.uuid4(), output=out, inputs={}, **common),
            NS(id=uuid.uuid4(), output=gaps, inputs=inputs, **common))  # fmt: skip


def test_a_criterion_without_a_weight_stays_in_gaps_and_in_the_summary():
    _, gaps = records()
    assert [g["node_code"] for g in gaps.output["gaps"]] == ["1.2", "3"]
    whole = coverage_summary(gaps)
    assert whole["uncovered_codes"] == ["1.2", "3"] and whole["covered_codes"] == ["1.1"]
    assert whole["measured_codes"] == ["1", "1.1", "1.2", "3"]  # 2 بلا متطلبات فقط
    assert (whole["covered_criteria"], whole["measured_criteria"]) == (1, 3)
    assert whole["basis"] == "unweighted"
    assert "1 من 3" in whole["message_ar"] and "لا درجة" in whole["message_ar"]
    mine = coverage_summary(gaps, {"FW:3"})
    assert mine["basis"] is None and mine["measured_codes"] == ["3"]


def test_the_document_gains_the_basis_only_with_the_contract(request):
    coverage, gaps = records()
    request.getfixturevalue("without_sourced_weights")
    before = coverage_document(uuid.uuid4(), coverage, gaps)
    validate("coverage-result", before)
    assert "basis" not in before and "basis" not in before["criteria"][0]
    assert before["coverage"] is None


def test_the_document_after_the_contract(sourced_weights):  # noqa: F811
    coverage, gaps = records()
    after = coverage_document(uuid.uuid4(), coverage, gaps)
    validate("coverage-result", after)
    assert (after["basis"], after["covered_criteria"], after["measured_criteria"]) == (
        "unweighted", 1, 3)  # fmt: skip
    entries = {c["code"]: c["basis"] for c in after["criteria"]}
    assert entries == {"1": "unweighted", "2": None, "3": "count"}
    partial = coverage_document(uuid.uuid4(), coverage, gaps, {"FW:3"})
    validate("coverage-result", partial)
    assert partial["basis"] is None and partial["measured_criteria"] == 1


def test_records_from_before_1_2_0_read_as_weighted():
    _, gaps = records()
    old = {**gaps.inputs["coverage"], "coverage": "0.5000", "nodes": [
        {k: v for k, v in n.items() if k != "basis"} | {"coverage": "0.5000"}
        for n in gaps.inputs["coverage"]["nodes"]]}  # fmt: skip
    del old["basis"]
    got = coverage_summary(NS(inputs={**gaps.inputs, "coverage": old}))
    assert got["basis"] == "weighted" and "موزونة" not in got["message_ar"]


def test_suspension_compares_counts_where_there_is_no_ratio():
    held = {"evidence": [{"evidence_item_id": EV[0], "status": "suspended", "node_id": "n"}],
            "criteria": [{"node_id": "n", "code": "1", "criterion_key": "FW:1"}]}  # fmt: skip

    def rec(count, value):
        return NS(id=uuid.uuid4(), inputs=held, output={
            "coverage": None, "covered_criteria": count,
            "nodes": [{"code": "1", "coverage": value}]})  # fmt: skip

    out = explain(rec(0, "0.0000"), rec(1, "1.0000"), rec(0, None), [], {EV[0]: "FW:1"}, None)
    assert out["coverage"]["covered_criteria"] == 0
    assert out["coverage"]["covered_criteria_with_suspended"] == 1
    assert out["coverage"]["counted"] is None and out["nodes"][0]["with_suspended"] == "1.0000"
