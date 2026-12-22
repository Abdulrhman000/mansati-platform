"""``skill-value-chain`` (DS-03.R014، DS-03.R023): سلسلة القيمة من علاقات الوحدات المسجلة."""

from __future__ import annotations

from app.advisor.steps import Finding, SkillRun, supply_graph, unit_sources

NAME = "رسم سلسلة القيمة بين الوحدات"
ENGINE = "graph.value_chain"


def run(r: SkillRun) -> None:
    rows = r.rows("chain", NAME, ENGINE, "links", "units")
    if rows is not None:
        links, units = rows
        graph = supply_graph(units, links)
        sources = {e["source"] for e in graph["edges"]}
        targets = {e["target"] for e in graph["edges"]}
        inputs = {"graph": graph, "entries": sorted(sources - targets),
                  "exits": sorted(targets - sources)}  # fmt: skip
        for record in r.engine("chain", NAME, ENGINE, [inputs]):
            outside = record.output["unreachable_from_entries"]
            if outside:
                r.findings.append(Finding("value_chain_disconnected", "units", record,
                                          unit_sources(units, outside)))  # fmt: skip
    r.stop("impact", "أثر تعثر حلقة على ما بعدها", "graph.cascade", "unavailable",
           "لا معاملات أثر موثقة بأدلة بين الوحدات، ولا تُقدَّر هنا")  # fmt: skip
