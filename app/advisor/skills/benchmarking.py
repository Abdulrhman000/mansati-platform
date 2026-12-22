"""``skill-benchmarking`` (DS-03.R023، DS-03.R026): مقارنات من سجل الأدلة وحده.

- **داخلية:** الفترة السابقة للمؤشر نفسه، والمؤشر نفسه في وحدات أخرى للفترة نفسها (``macro``).
- **خارجية** (تنافسية وريادية): سلسلة معتمدة يسميها العميل من سجل أدلته. بلا مرجع كهذا تُعلن الخطوة
  غير متاحة: لا رقم خارجي يُكتب في الطلب ولا يُجلب ولا يُخترع.

المقارنة بفترات سابقة أو بجهات مماثلة من ``kpi-fabric`` (ص 22)، ولا تُنتج درجة.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from app.advisor.steps import Finding, SkillRun
from app.gap_engine.api import period_key

ENGINE = "benchmark.gap"
INTERNAL, EXTERNAL = "المقارنة الداخلية", "المقارنة الخارجية"
Values = Mapping[str, str]


def run(r: SkillRun) -> None:
    rows = r.rows("internal", INTERNAL, ENGINE, "kpis", "kpi_values")
    if rows is None:
        r.stop("external", EXTERNAL, ENGINE, r.steps[-1].status, r.steps[-1].reason_ar or "")
        return
    r.cite("kpi-fabric", "benchmarking", 22)
    kpis, points = rows
    values: dict[str, dict[str, str]] = {}
    for p in points:
        values.setdefault(p["series_id"], {})[p["period"]] = p["value"]
    measured = [k for k in kpis if values.get(k["series_id"])]
    _compare(r, "internal", INTERNAL, values, [
        (k, _previous(k, values[k["series_id"]]) + _peers(r, k, measured, values))
        for k in measured], "لا فترة سابقة ولا وحدة أخرى للمقارنة")  # fmt: skip
    if not r.references:
        r.stop("external", EXTERNAL, ENGINE, "unavailable",
               "لا مقارنة خارجية مختارة؛ ارفع سلسلتها بدليلها في سجل الأدلة")  # fmt: skip
        return
    _compare(r, "external", EXTERNAL, values,
             [(k, _external(r, k, values[k["series_id"]])) for k in measured],
             "لا فترة مشتركة بين المؤشر ومقارنته")  # fmt: skip


def _latest(values: Values) -> str:
    return max(values, key=period_key)


def _previous(k: Mapping[str, Any], values: Values) -> list[dict[str, Any]]:
    last = _latest(values)
    end, length = period_key(last)
    before = [p for p in values if period_key(p)[1] == length and period_key(p)[0] < end]
    if not before:
        return []
    period = _latest({p: values[p] for p in before})
    return [_benchmark(f"previous:{period}", "internal", period, values[period],
                       k["evidence_id"])]  # fmt: skip


def _peers(
    r: SkillRun, k: Mapping[str, Any], kpis: Sequence[Mapping[str, Any]],
    values: Mapping[str, Values],
) -> list[dict[str, Any]]:  # fmt: skip
    if r.view.lens != "macro":
        return []
    period = _latest(values[k["series_id"]])
    return [_benchmark(f"peer:{p['series_id']}", "internal", period,
                       values[p["series_id"]][period], p["evidence_id"])
            for p in kpis
            if p["metric_key"] == k["metric_key"] and p["unit_id"] != k["unit_id"]
            and period in values[p["series_id"]]]  # fmt: skip


def _external(r: SkillRun, k: Mapping[str, Any], values: Values) -> list[dict[str, Any]]:
    period = _latest(values)
    found = []
    for ref in r.references.get(k["series_id"], ()):
        value = {v["period"]: v["value"] for v in ref.document["values"]}.get(period)
        if value is not None:
            found.append(_benchmark(f"{ref.kind}:{ref.series_id}", ref.kind, period, value,
                                    ref.evidence_id))  # fmt: skip
    return found


def _benchmark(key: str, kind: str, period: str, value: str, evidence: str) -> dict[str, Any]:
    return {"benchmark_id": key, "kind": kind, "value": value, "evidence_item_ids": [evidence],
            "period": period}  # fmt: skip


def _compare(
    r: SkillRun, step: str, name: str, values: Mapping[str, Values],
    pairs: Sequence[tuple[Mapping[str, Any], list[dict[str, Any]]]], empty: str,
) -> None:  # fmt: skip
    pairs = [(k, b) for k, b in pairs if b]
    if not pairs:
        r.stop(step, name, ENGINE, "no_data", empty)
        return
    batch = []
    for k, benchmarks in pairs:
        own = values[k["series_id"]]
        batch.append({
            "metric_key": f"kpi:{k['series_id']}", "unit": k["measure"][:40],
            "direction": k["direction"],
            "actual": {"value": own[_latest(own)], "evidence_item_ids": [k["evidence_id"]]},
            "benchmarks": [{f: v for f, v in b.items() if f != "period"} for b in benchmarks],
        })  # fmt: skip
    for (k, benchmarks), record in zip(pairs, r.engine(step, name, ENGINE, batch), strict=False):
        behind = {g["benchmark_id"] for g in record.output["gaps"] if g["status"] == "behind"}
        late = [b for b in benchmarks if b["benchmark_id"] in behind]
        if not late:
            continue
        own, period = values[k["series_id"]], _latest(values[k["series_id"]])
        cited = sorted({k["evidence_id"], *(b["evidence_item_ids"][0] for b in late)})
        facts = [{"key": "actual", "period": period, "value": own[period],
                  "evidence_item_ids": [k["evidence_id"]]}]  # fmt: skip
        facts += [{"key": "benchmark", "period": b["period"], "value": b["value"],
                   "evidence_item_ids": b["evidence_item_ids"]} for b in late]  # fmt: skip
        r.findings.append(Finding(
            "benchmark_behind", f"{step}:{k['series_id']}", record,
            [{"kind": "kpi_series", "ref": k["series_id"]}], cited, facts,
            k["criterion_key"], k["node_code"], k["unit_id"],
        ))  # fmt: skip
