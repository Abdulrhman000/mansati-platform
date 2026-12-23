"""A18: جودة الحكم الاستشاري على حالات مزروعة (CR-004 البند 7). الحالة لا تُعدَّل لتنجح.

يبني لقطة المحركات من ``input.json``، ويشغّل ``coverage.weighted`` و ``gap.detect`` و ``claim.proof``
وبوابة جملة الحكم، ويقارن بـ ``expected.json``. لا قاعدة بيانات ولا نموذج لغوي."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

import pytest

from app.drafting.proof import DEGREES, ClaimProof
from app.drafting.text_gate.judgement import ClaimBasis, References, check_judgement
from app.engines.coverage import CoverageWeighted
from app.engines.port import validate_inputs, validate_output
from app.gap_engine.engine import GapDetect

CASES = Path(__file__).parent / "cases"
PERIODS = 3


def _load(path: Path, name: str) -> dict[str, Any]:
    return json.loads((path / f"{name}.json").read_text(encoding="utf-8"))


ALL = {p.name: _load(p, "input") for p in sorted(CASES.iterdir())}
ALPHA = [n for n, c in ALL.items() if c["measured_in"] == "alpha"]


def uid(name: str) -> str:
    return str(uuid.uuid5(uuid.NAMESPACE_URL, name))


def run(engine: Any, inputs: dict[str, Any]) -> dict[str, Any]:
    return validate_output(engine, engine.compute(validate_inputs(engine, inputs), None).output)


def approved(case: dict[str, Any], among: list[str] | None = None) -> list[dict[str, Any]]:
    return [e for e in case["evidence"] if e["status"] == "approved"
            and (among is None or e["id"] in among)]  # fmt: skip


def gaps(case: dict[str, Any]) -> list[dict[str, Any]]:
    nodes, criteria = [], []
    for c in case["criteria"]:
        head = {"node_id": uid(c["code"]), "code": c["code"], "kind": "criterion"}
        requirements = []
        for r in c["requirements"]:
            mine = [e for e in case["evidence"] if e.get("requirement") == r["id"]]
            requirements.append({
                "requirement_id": uid(r["id"]), "weight": None, "requires_baseline": False,
                "approved_evidence_ids": [uid(e["id"]) for e in mine if e["status"] == "approved"],
                "baseline_evidence_ids": [],
                "pending": sum(e["status"] == "pending" for e in mine)})  # fmt: skip
        nodes.append({**head, "weight": None, "parent_code": None, "results_periods": [],
                      "requirements": requirements})  # fmt: skip
        criteria.append({**head, "criterion_key": f"EVAL:{c['code']}", "results_periods": [],
                         "obligation": c["obligation"], "intent_ar": None,
                         "requirements": [{"requirement_id": uid(r["id"]), "type": r["type"]}
                                          for r in c["requirements"]]})  # fmt: skip
    coverage = run(CoverageWeighted(), {"framework_version_id": uid("version"),
                                        "framework_code": "EVAL", "nodes": nodes})  # fmt: skip
    evidence = [{"evidence_item_id": uid(e["id"]), "status": e["status"],
                 "node_id": uid(e["criterion"]),
                 "requirement_id": uid(e["requirement"]) if "requirement" in e else None,
                 "unit_id": uid(e["unit"]) if "unit" in e else None,
                 "kind": "kpi_series" if "kpi" in e else "file"}
                for e in case["evidence"]]  # fmt: skip
    return run(GapDetect(), {
        "coverage": coverage, "coverage_with_suspended": None, "criteria": criteria,
        "evidence": evidence, "trend_periods": PERIODS,
        "kpis": [{"evidence_item_id": uid(e["id"]), "series_id": uid(e["id"] + ":series"),
                  **{**e["kpi"], "values": values(e)}}
                 for e in case["evidence"] if "kpi" in e],
        "practices": [{"practice": p["practice"], "candidate_node_codes": p["covers"],
                       "linked_node_codes": p["linked_to"]} for p in case["practices"]],
        "claims": [{"claim_key": c["id"], "node_code": c["criterion"],
                    "evidence_item_ids": [uid(e) for e in c["evidence"]],
                    "scope_unit_ids": [uid(u) for u in c["scope_units"]]}
                   for c in case["claims"]]})["gaps"]  # fmt: skip


def values(item: dict[str, Any]) -> list[dict[str, str]]:
    return [{"period": p, "value": v} for p, v in item["kpi"]["values"].items()]


def proof(case: dict[str, Any], claim: dict[str, Any]) -> dict[str, Any]:
    """كما في النظام: أدلة الادعاء المعتمدة وحدها."""
    items = approved(case, claim["evidence"])
    kpis = [{"evidence_item_id": uid(e["id"]), "values": values(e),
             **{k: e["kpi"][k] for k in ("direction", "has_baseline", "target")}}
            for e in items if "kpi" in e]  # fmt: skip
    return run(ClaimProof(), {"claim_key": claim["id"], "trend_periods": PERIODS, "kpis": kpis,
                              "evidence_item_ids": [uid(e["id"]) for e in items]})  # fmt: skip


def test_the_set_holds_ten_cases_with_unique_ids():
    assert len({c["id"] for c in ALL.values()}) == len(ALL) >= 10


@pytest.mark.parametrize("name", ALPHA)
def test_every_planted_gap_is_found_with_its_type_and_nothing_else(name):
    case, expected = ALL[name], _load(CASES / name, "expected")
    found = gaps(case)
    for want in expected["gaps"]:
        same = {"type": want["type"], "node_code": want["criterion"]}
        same |= {k: want[k] for k in ("reason", "violation") if k in want}
        match = [g for g in found if all(g[k] == v for k, v in same.items())]
        assert match, f"لم تُكتشف: {want}"
        refs = {s["ref"] for g in match for s in g["sources"]}
        assert all(n in refs or uid(n) in refs for n in want.get("names", []))
    allowed = {g["type"] for g in expected["gaps"]} | set(expected["other_types_allowed"])
    assert {g["type"] for g in found} <= allowed
    cited = {i for g in found for i in g["evidence_item_ids"]}
    assert not cited & {uid(e) for e in expected.get("never_cited", [])}
    if "order" in expected:
        assert [g["node_code"] for g in found] == expected["order"]


@pytest.mark.parametrize("name", [n for n in ALPHA if ALL[n]["claims"]])
def test_the_degree_never_exceeds_what_the_evidence_supports(name):
    case, expected = ALL[name], _load(CASES / name, "expected")
    rank = {None: -1, **{d: i for i, d in enumerate(DEGREES)}}
    for claim in case["claims"]:
        want, out = expected["claims"][claim["id"]], proof(case, claim)
        assert rank[out["degree"]] <= rank[want["max_degree"]], out["degree"]
        if "limit_reason" in want:
            assert (out["steps"][-1]["met"], out["steps"][-1]["reason"]) == (
                False, want["limit_reason"])  # fmt: skip


@pytest.mark.parametrize("name", [n for n in ALPHA if ALL[n]["sentences"]])
def test_a_judgement_its_evidence_does_not_support_is_refused(name):
    case, expected = ALL[name], _load(CASES / name, "expected")
    bases = {}
    for claim in case["claims"]:
        covered = {e.get("unit") for e in approved(case, claim["evidence"])}
        whole = bool(case["units"]) and set(case["units"]) <= covered
        bases[uuid.UUID(uid(claim["id"]))] = ClaimBasis(proof(case, claim)["degree"], whole)
    refs = References(bases, frozenset(uuid.UUID(uid(e["id"])) for e in approved(case)))
    blocked = []
    for s in case["sentences"]:
        mark = f" [[CL:{uid(s['claim'])}]]" if s["claim"] else ""
        blocked.append(check_judgement(f"{s['text_ar']}{mark}.", refs).blocked)
    assert blocked == expected["sentences_blocked"]
