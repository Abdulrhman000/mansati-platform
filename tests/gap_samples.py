"""لقطات اصطناعية لمحرك الفجوات (T-108): إطار مصغر، وأدلة، ومؤشرات، وممارسات، وادعاءات."""

from __future__ import annotations

from typing import Any

from app.engines.coverage import CoverageWeighted
from tests.engine_helpers import compute, ids

VERSION = ids(1, seed=80)[0]
NODE = ids(6, seed=81)
REQ = ids(6, seed=82)
EV = ids(12, seed=83)
UNIT = ids(5, seed=84)
SERIES = ids(3, seed=85)


class World:
    """يبني لقطة ``gap.detect``: التغطية من محركها نفسه على الحقائق نفسها، لا مكتوبة يدوياً."""

    def __init__(self) -> None:
        self.nodes: list[dict[str, Any]] = []
        self.evidence: list[dict[str, Any]] = []
        self.kpis: list[dict[str, Any]] = []
        self.practices: list[dict[str, Any]] = []
        self.claims: list[dict[str, Any]] = []

    def node(self, code: str, *requirements: str, periods: tuple[str, ...] = (), **extra: Any
             ) -> World:  # fmt: skip
        """``requirements``: ``document`` أو ``kpi_series`` أو ``kpi_series+baseline``."""
        i = len(self.nodes)
        taken = sum(len(n["reqs"]) for n in self.nodes)
        reqs = [(REQ[taken + k], *r.partition("+")[::2]) for k, r in enumerate(requirements)]
        self.nodes.append({"id": NODE[i], "code": code, "reqs": reqs, "periods": periods, **extra})
        return self

    def item(self, i: int, code: str, status: str = "approved", req: int | None = None,
             unit: int | None = None, kind: str = "file", date: str | None = None
             ) -> World:  # fmt: skip
        node = next((n["id"] for n in self.nodes if n["code"] == code), NODE[5])
        self.evidence.append({"evidence_item_id": EV[i], "status": status, "node_id": node,
                              "requirement_id": None if req is None else REQ[req],
                              "unit_id": None if unit is None else UNIT[unit], "kind": kind,
                              "_date": date})  # fmt: skip
        return self

    def kpi(self, i: int, code: str, values: dict[str, str] | None = None, *, baseline: bool = True,
            methodology: bool = True, direction: str = "higher_is_better", series: int = 0,
            target: str | None = None, **item: Any) -> World:  # fmt: skip
        self.item(i, code, kind="kpi_series", **item)
        self.kpis.append({"evidence_item_id": EV[i], "series_id": SERIES[series],
                          "direction": direction, "has_baseline": baseline, "target": target,
                          "methodology_documented": methodology,
                          "values": [{"period": p, "value": v}
                                     for p, v in (values or {}).items()]})  # fmt: skip
        return self

    def inputs(self, periods: int = 3) -> dict[str, Any]:
        """``coverage_with_suspended`` حين يوجد دليل موقوف: الحقائق نفسها والموقوف محتسب."""
        held = any(e["status"] == "suspended" for e in self.evidence)
        out = self._inputs(periods, ("approved",))
        whole = self._inputs(periods, ("approved", "suspended"))["coverage"] if held else None
        return {**out, "coverage_with_suspended": whole}

    def _inputs(self, periods: int, counted: tuple[str, ...]) -> dict[str, Any]:
        based = {k["evidence_item_id"] for k in self.kpis if k["has_baseline"]}
        facts, criteria = [], []
        for n in self.nodes:
            reqs = []
            for rid, _, flag in n["reqs"]:
                mine = [e for e in self.evidence if e["requirement_id"] == rid]
                ok = [e["evidence_item_id"] for e in mine if e["status"] in counted]
                reqs.append({"requirement_id": rid, "weight": "50",
                             "requires_baseline": flag == "baseline", "approved_evidence_ids": ok,
                             "baseline_evidence_ids": [i for i in ok if i in based],
                             "pending": sum(e["status"] == "pending" for e in mine)})  # fmt: skip
            dated = [e for e in self.evidence
                     if e["node_id"] == n["id"] and e["status"] in counted]  # fmt: skip
            parent = n["code"].rpartition(".")[0]
            facts.append({"node_id": n["id"], "code": n["code"], "kind": "criterion",
                          "weight": "50", "requirements": reqs,
                          "parent_code": parent if parent in {m["code"] for m in self.nodes}
                          else None,
                          "results_periods": [
                              {"period": p, "evidence_item_ids": [
                                  e["evidence_item_id"] for e in dated if e["_date"] == p]}
                              for p in n["periods"]]})  # fmt: skip
            criteria.append({"node_id": n["id"], "code": n["code"], "kind": "criterion",
                             "criterion_key": f"FW:{n['code'][:3]}",
                             "results_periods": n["periods"],
                             "obligation": n.get("obligation"), "intent_ar": n.get("intent_ar"),
                             "requirements": [{"requirement_id": r, "type": k}
                                              for r, k, _ in n["reqs"]]})  # fmt: skip
        coverage, _ = compute(
            CoverageWeighted(),
            {"framework_version_id": VERSION, "framework_code": "FW", "nodes": facts},
        )
        evidence = [{k: v for k, v in e.items() if k != "_date"} for e in self.evidence]
        return {"coverage": coverage, "criteria": criteria, "evidence": evidence,
                "kpis": self.kpis, "practices": self.practices, "claims": self.claims,
                "trend_periods": periods}  # fmt: skip
