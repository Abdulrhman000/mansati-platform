"""``skill-proactive-scenarios`` (DS-03.R018، DS-03.R023): من يتأثر إن استمر تراجع قائم.

المبني: الإنذار المبكر على مؤشرات العدسة، ثم من يعتمد على وحدة المؤشر. التوقع الكمي و «ماذا لو»
وخطة الاستجابة لا محرك لها بعد، فتُعلن غير متاحة.
"""

from __future__ import annotations

from app.advisor.steps import Finding, SkillRun, supply_graph, unit_sources
from app.gap_engine.api import EARLY_WARNING

WATCH, EXPOSURE = "الإنذار المبكر على المؤشرات", "الوحدات المتأثرة بالتراجع"
DEPENDENCY = "graph.dependency"


def run(r: SkillRun) -> None:
    affected = _warnings(r)
    if affected:
        _exposure(r, affected)
    else:
        r.stop("exposure", EXPOSURE, DEPENDENCY, "no_data", "لا إنذار مبكراً على مؤشر له وحدة")
    r.stop("forecast", "توقع القيم القادمة", None, "unavailable", "لا محرك توقع مبني بعد")
    r.stop("what_if", "محاكاة «ماذا لو»", "graph.cascade", "unavailable",
           "لا معاملات أثر موثقة بأدلة بين الوحدات")  # fmt: skip
    r.stop("plan", "خطة استجابة بقيود", "schedule.cpsat", "unavailable",
           "محرك الجدولة لم يُبنَ بعد (T-216)")  # fmt: skip


def _warnings(r: SkillRun) -> dict[str, dict[str, str]]:
    """الوحدة ← آخر إنذار فيها."""
    rows = r.rows("warnings", WATCH, EARLY_WARNING, "kpis", "kpi_values")
    if rows is None:
        return {}
    kpis, points = rows
    batch = [{
        "trend_periods": r.settings.trend_periods,
        "kpis": [{"evidence_item_id": k["evidence_id"],
                  **{f: k[f] for f in ("series_id", "criterion_key", "node_code", "unit_id",
                                       "direction", "target")},
                  "values": [{"period": p["period"], "value": p["value"]} for p in points
                             if p["series_id"] == k["series_id"]]} for k in kpis],
    }]  # fmt: skip
    return {w["unit_id"]: w for record in r.engine("warnings", WATCH, EARLY_WARNING, batch)
            for w in record.output["warnings"] if w["unit_id"] is not None}  # fmt: skip


def _exposure(r: SkillRun, affected: dict[str, dict[str, str]]) -> None:
    rows = r.rows("exposure", EXPOSURE, DEPENDENCY, "links", "units")
    if rows is None:
        return
    links, units = rows
    graph = supply_graph(units, links)
    known = {n["id"] for n in graph["nodes"]}
    code = {u["unit_id"]: f"unit:{u['code']}" for u in units}
    focus = [u for u in sorted(affected) if code.get(u) in known]
    if not focus:
        r.stop("exposure", EXPOSURE, DEPENDENCY, "no_data", "الوحدة بلا علاقات مسجلة في الهيكل")
        return
    batch = [{"graph": graph, "focus": code[u]} for u in focus]
    records = r.engine("exposure", EXPOSURE, DEPENDENCY, batch)
    for unit, record in zip(focus, records, strict=False):
        downstream = [n["node"] for n in record.output["downstream"]]
        if downstream:
            w = affected[unit]
            sources = [{"kind": "kpi_series", "ref": w["series_id"]}]
            r.findings.append(Finding(
                "scenario_exposure", unit, record, sources + unit_sources(units, downstream),
                [w["evidence_item_id"]], (), w["criterion_key"], w["node_code"], unit,
            ))  # fmt: skip
