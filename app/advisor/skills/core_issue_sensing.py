"""``skill-core-issue-sensing`` (DS-03.R018، DS-03.R023، DS-09.R009): إشارتان مبنيتان من أربع.

المبني: الفجوة نفسها متكررة في بنود كثيرة (من سجل ``gap.detect`` القائم)، والوحدة التي تتوقف عليها
وحدات كثيرة. الانحراف والترتيب متعدد المعايير يأتيان مع T-210.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from typing import Any
from uuid import UUID

from app.advisor.steps import Finding, SkillRun, Step, supply_graph, unit_sources
from app.engines.api import natural_key

RECURRING, BOTTLENECK = "الفجوات المتكررة", "الوحدات التي يتوقف عليها غيرها"
DETECT, DEPENDENCY = "gap.detect", "graph.dependency"


def run(r: SkillRun) -> None:
    _recurring(r)
    _bottleneck(r)
    r.stop("drift", "كشف انحراف المؤشرات", "drift.detect", "unavailable",
           "محرك الانحراف لم يُبنَ بعد (T-210)")  # fmt: skip
    r.stop("triage", "ترتيب القضايا بمعايير متعددة", "triage.mcda", "unavailable",
           "لا معايير موزونة لترتيب القضايا بعد (T-210)")  # fmt: skip


def _recurring(r: SkillRun) -> None:
    rows = r.rows("recurring", RECURRING, DETECT, "gaps")
    if rows is None:
        return
    gaps = [g for g in rows[0] if g["node_code"] is not None]
    record_id = UUID(rows[0][0]["decision_record_id"])
    r.steps.append(Step("recurring", RECURRING, DETECT, "done", None, (record_id,)))
    nodes = _group(gaps, lambda g: g["type"])
    for type_, items in sorted(nodes.items()):
        spread = {g["node_code"]: g["node_id"] for g in items}
        if len(spread) < r.settings.min_spread:
            continue
        cited = sorted({i for g in items for i in g["evidence_ids"]})
        sources = [{"kind": "framework_node", "ref": spread[c]}
                   for c in sorted(spread, key=natural_key)]  # fmt: skip
        r.findings.append(Finding("issue_recurring_gap", type_, r.load(record_id), sources,
                                  cited))  # fmt: skip


def _group(
    rows: list[dict[str, Any]], key: Callable[[Mapping[str, Any]], str]
) -> dict[str, list[dict[str, Any]]]:
    out: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        out.setdefault(key(row), []).append(row)
    return out


def _bottleneck(r: SkillRun) -> None:
    rows = r.rows("bottleneck", BOTTLENECK, DEPENDENCY, "links", "units")
    if rows is None:
        return
    links, units = rows
    graph = supply_graph(units, links)
    direct: dict[str, int] = {}
    for e in graph["edges"]:
        direct[e["source"]] = direct.get(e["source"], 0) + 1
    focus = min(direct, key=lambda n: (-direct[n], n))  # الأكثر توريداً مباشرة، ثم المعرّف
    for record in r.engine("bottleneck", BOTTLENECK, DEPENDENCY,
                           [{"graph": graph, "focus": focus}]):  # fmt: skip
        downstream = [n["node"] for n in record.output["downstream"]]
        if len(downstream) >= r.settings.min_spread:
            unit = unit_sources(units, [focus])[0]["ref"]
            r.findings.append(Finding(
                "issue_bottleneck", unit, record, unit_sources(units, [focus, *downstream]),
                unit_id=unit,
            ))  # fmt: skip
