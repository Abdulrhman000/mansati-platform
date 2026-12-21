"""محرك الإنذار المبكر ``kpi.early_warning`` (C5 خلف S4، T-115؛ DS-03.R018، DS-06.R007؛ Q-297).

حتمي بلا نموذج ولا توقع: مؤشر بلغ مستهدفه في آخر فترة، وقيمته تتراجع عبر آخر ``trend_periods``
فترات. من بلغ مستهدفه فعّال ولو لم يتحسن (Q-297)، فهذا **إنذار لا فجوة**: لا شدة له ولا مخالفة، ولا
يدخل ``gap.detect``.

- المؤشر بلا مستهدف، أو بقيم أقل من ``trend_periods`` بطول الفترة نفسه، لا يُحكم عليه: يُذكر في
  ``not_judged`` ولا يُسكت عنه.
- **المعرّف** ``uuid5`` من سلسلة المؤشر وحدها: ثابت عبر التشغيلات ونسخ الإطار.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from typing import Annotated, Any, Literal
from uuid import UUID, uuid5

import polars as pl
from pydantic import Field

from app.engines.api import Amount, Engine, EngineResult, Frozen, sorted_by
from app.evidence.api import EvidenceIndex
from app.framework.api import NodeRef
from app.gap_engine.engine import improved, period_key
from app.gap_engine.facts import KpiValue

ENGINE = "kpi.early_warning"
NAMESPACE = UUID("a3f1c0de-7b51-5f0e-8d5a-2f6f0f1c9b15")
OPPOSITE = {"higher_is_better": "lower_is_better", "lower_is_better": "higher_is_better"}


class WatchedKpi(Frozen):
    evidence_item_id: UUID
    series_id: UUID
    criterion_key: str = Field(min_length=3, max_length=61)
    node_code: str | None = Field(default=None, max_length=20)
    unit_id: UUID | None = None
    direction: Literal["higher_is_better", "lower_is_better"]
    target: Amount | None = None
    values: Annotated[list[KpiValue], sorted_by("period")] = Field(default_factory=list)


class WatchInputs(Frozen):
    kpis: Annotated[list[WatchedKpi], Field(min_length=1), sorted_by("evidence_item_id")]
    trend_periods: int = Field(ge=2, le=12)


class EarlyWarning(Frozen):
    id: UUID
    kind: Literal["declining_at_target"] = "declining_at_target"
    evidence_item_id: UUID
    series_id: UUID
    criterion_key: str
    node_code: str | None
    unit_id: UUID | None
    target: Amount
    first: KpiValue
    last: KpiValue


class WatchOutput(Frozen):
    warnings: list[EarlyWarning]
    not_judged: list[UUID]
    """أدلة مؤشرات بلا مستهدف أو بقيم لا تكفي للحكم."""


def window(values: Sequence[KpiValue], periods: int) -> list[KpiValue]:
    """آخر ``periods`` قيم بطول آخر فترة نفسه، بترتيب الزمن (قاعدة ``improved``)."""
    ordered = sorted(values, key=lambda v: period_key(v.period))
    if not ordered:
        return []
    length = period_key(ordered[-1].period)[1]
    return [v for v in ordered if period_key(v.period)[1] == length][-periods:]


class KpiEarlyWarning(Engine[WatchInputs, WatchOutput]):
    engine_id = ENGINE
    version = "1.0.0"
    determinism = "exact"
    inputs_model = WatchInputs
    outputs_model = WatchOutput

    def compute(self, inputs: WatchInputs, seed: int | None) -> EngineResult[WatchOutput]:
        found: list[EarlyWarning] = []
        skipped: list[UUID] = []
        for k in inputs.kpis:
            worse = improved(OPPOSITE[k.direction], k.values, inputs.trend_periods)
            if k.target is None or worse is None:
                skipped.append(k.evidence_item_id)
                continue
            span = window(k.values, inputs.trend_periods)
            last = span[-1].value
            met = last >= k.target if k.direction == "higher_is_better" else last <= k.target
            if worse and met:
                found.append(EarlyWarning(
                    id=uuid5(NAMESPACE, str(k.series_id)), evidence_item_id=k.evidence_item_id,
                    series_id=k.series_id, criterion_key=k.criterion_key, node_code=k.node_code,
                    unit_id=k.unit_id, target=k.target, first=span[0], last=span[-1],
                ))  # fmt: skip
        keys = tuple(f"declining_at_target:{w.series_id}" for w in found)
        return EngineResult(WatchOutput(warnings=found, not_judged=skipped), keys)


def watched(
    index: EvidenceIndex, docs: Mapping[str, Mapping[str, Any]], nodes: Collection[NodeRef]
) -> list[dict[str, Any]]:
    """المؤشرات **المعتمدة الحالية** وحدها من الوثائق التي قرأها الطالب بصلاحيته."""
    codes = {str(n.id): n.code for n in nodes}
    rows = index.frame.filter(pl.col("current") & pl.col("id").is_in(list(docs)))
    return [
        {"evidence_item_id": r["id"], "series_id": docs[r["id"]]["id"],
         "criterion_key": r["criterion_key"], "node_code": codes.get(r["subcriterion_id"]),
         "unit_id": r["unit_id"], "direction": docs[r["id"]]["direction"],
         "target": docs[r["id"]].get("target"),
         "values": [{"period": v["period"], "value": v["value"]}
                    for v in docs[r["id"]]["values"]]}
        for r in rows.sort("id").to_dicts()
    ]  # fmt: skip
