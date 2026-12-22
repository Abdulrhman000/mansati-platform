"""بناء لقطة ``gap.detect`` من واجهات السياقات العامة، قراءةً فقط (C5، T-108؛ DS-03.R026،
DS-06.R007، DS-10.R032).

- **الإطار:** بنود آخر نسخة منشورة (``framework.api.published``) بإلزامها ونيتها.
- **الأدلة:** فهرس البيانات الوصفية (``evidence.api.EvidenceIndex``) لأدلة هذا الإطار، بلا محتوى.
- **المؤشرات:** وثائق ``kpi-series`` 1.1.0 من سجل الأدلة بقراءة دفعة (``series_batch``، Q-293)،
  بلا عنوان الدليل ولا وصفه. ``methodology`` يحفظها C4، ومؤشر بلا معادلة ومصدر موثقين
  فيها ولا في التعريف الموحد من قرار تعارض (Q-309) فجوة.
- **الممارسات:** الإجراءات والاختصاصات في الوحدات النشطة من الرسم التنظيمي (``organization.api``)،
  وما ربطه بها إنسان (``practice_links``)، وما اقترحته ``candidates``. اختصاص تنفذه
  خطوة إجراء يمثله الإجراء، فلا يتكرر.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Sequence
from typing import Any
from uuid import UUID

import polars as pl

from app.evidence.api import EvidenceIndex
from app.framework.api import NodeRef, default_registry, enforceable
from app.organization.api import Graph

FLAGS = ("changed", "moved", "removed")
"""أعلام سجل الأدلة التي تخص الفجوات؛ ``source_replaced`` يخص الربط لا البند."""
METHODOLOGY = ("formula_ar", "source_ar")  # kpi-series 1.1.0: الإلزامي في methodology


def own_evidence(index: EvidenceIndex, framework_code: str) -> EvidenceIndex:
    """أدلة معايير هذا الإطار (كل نسخه): مفتاح المعيار ``<رمز الإطار>:<رمز المعيار>``."""
    return index.restrict([k for k in index.keys() if k.startswith(f"{framework_code}:")])


def obligation_of(node: NodeRef, entity: str | None = None) -> str | None:
    """إلزام البند، أو ``advisory`` حين يخص دليل الإطار نطاقاً غير نطاق الجهة (``entity``). وجهة
    اختصاصها غير محدد (``None``): الاتحادي ``advisory``، وغيره على إلزامه (``enforceable``)."""
    if enforceable(node.framework_code, entity, default_registry()):
        return node.obligation
    return "advisory"


def criteria_facts(nodes: Sequence[NodeRef], entity: str | None = None) -> list[dict[str, Any]]:
    return [
        {"node_id": str(n.id), "code": n.code, "kind": n.kind, "criterion_key": n.criterion_key,
         "parent_code": n.parent_code, "weight": n.published_weight,
         "obligation": obligation_of(n, entity), "intent_ar": n.intent_ar,
         "results_periods": list(n.results_periods),
         "requirements": [{"requirement_id": str(r.id), "type": r.type}
                          for r in n.requirements]}
        for n in nodes
    ]  # fmt: skip


def evidence_facts(
    index: EvidenceIndex, review: Mapping[str, Collection[str]] | None = None
) -> list[dict[str, Any]]:
    """``review``: معرّف الدليل ← أعلام مراجعته المفتوحة (``needs_review`` في سجل الأدلة)."""
    flags = review or {}
    status = (
        pl.when(pl.col("counted")).then(pl.lit("approved"))
        .when(pl.col("current")).then(pl.lit("suspended"))
        .when(pl.col("status") == "approved").then(pl.lit("superseded"))
        .when(pl.col("status") == "rejected").then(pl.lit("rejected"))
        .otherwise(pl.lit("pending"))
    )  # fmt: skip
    rows = index.frame.select(
        pl.col("id").alias("evidence_item_id"), status.alias("status"),
        pl.col("subcriterion_id").alias("node_id"), "requirement_id", "unit_id",
        pl.when(pl.col("kind") == "kpi_series").then(pl.lit("kpi_series"))
        .otherwise(pl.lit("file")).alias("kind"),
        pl.col("parent_evidence_id").is_not_null().alias("sub_evidence"),
    ).sort("evidence_item_id").to_dicts()  # fmt: skip
    for row in rows:
        row["review"] = sorted(set(flags.get(row["evidence_item_id"], ())) & set(FLAGS))
    return rows


def documented(methodology: object) -> bool:
    """منهجية موثقة: معادلة ومصدر غير فارغين (``kpi-series`` 1.1.0)."""
    return all(has_text(methodology, f) for f in METHODOLOGY)


def has_text(methodology: object, field: str) -> bool:
    return isinstance(methodology, Mapping) and bool(str(methodology.get(field) or "").strip())


def agreed_methodology(doc: Mapping[str, Any], ruled: Mapping[str, Any] | None) -> dict[str, Any]:
    """منهجية السلسلة، وما غاب منها من التعريف الموحد في قرار التعارض (Q-309 البند 4)."""
    return {k: v for part in (ruled, doc.get("methodology"))
            for k, v in (part or {}).items() if v}  # fmt: skip


def kpi_facts(
    docs: Mapping[str, Mapping[str, Any]], agreed: Mapping[str, Mapping[str, Any]] | None = None
) -> list[dict[str, Any]]:
    """``docs``: معرّف دليل السلسلة ← وثيقة ``kpi-series``، و ``agreed``: الدليل ← تعريفه الموحد."""
    ruled = agreed or {}
    return [
        {"evidence_item_id": evidence_id, "series_id": d["id"], "direction": d["direction"],
         "has_baseline": d.get("baseline") is not None, "target": d.get("target"),
         "methodology_documented": documented(agreed_methodology(d, ruled.get(evidence_id))),
         "values": [{"period": v["period"], "value": v["value"]} for v in d["values"]]}
        for evidence_id, d in docs.items()
    ]  # fmt: skip


def practice_facts(
    graph: Graph, links: Iterable[tuple[str, str]],
    suggested: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    units: Mapping[str, UUID] | None = None,
) -> list[dict[str, Any]]:  # fmt: skip
    """``suggested``: ممارسة ← اقتراحاتها (``candidates.suggest``)، و ``units``: رمز الوحدة
    ← معرّفها."""
    linked: dict[str, set[str]] = {}
    for practice, code in links:
        linked.setdefault(practice, set()).add(code)
    ids, why = units or {}, suggested or {}
    return [{"practice": p, "unit_id": ids.get(unit),
             "linked_node_codes": sorted(linked.get(p, ())),
             "candidate_node_codes": [s["node_code"] for s in why.get(p, ())],
             "suggestions": [dict(s) for s in why.get(p, ())]}
            for p, unit in sorted(practice_units(graph).items())]  # fmt: skip


def practice_units(graph: Graph) -> dict[str, str]:
    """الممارسات القائمة: الإجراء، والاختصاص الذي لا ينفذه إجراء، في وحدة نشطة ← رمز وحدتها."""
    active = {c for c, u in graph.units.items() if u.status != "inactive"}
    sops = {c for c, s in graph.sops.items() if s.unit_code in active}
    implemented = {s.mandate_code for s in graph.steps.values() if s.sop_code in sops}
    found = {f"sop:{c}": graph.sops[c].unit_code for c in sops}
    return found | {f"mandate:{c}": m.unit_code for c, m in graph.mandates.items()
                    if m.unit_code in active and c not in implemented}  # fmt: skip


def live_kpis(index: EvidenceIndex) -> dict[str, str]:
    """دليل السلسلة ← معرّف السلسلة، للمعتمدة الحالية (ومنها الموقوفة) والمعلّقة: ما تُقرأ وثيقته."""
    live = pl.col("current") | pl.col("status").is_in(["draft", "submitted"])
    rows = index.frame.filter((pl.col("kind") == "kpi_series") & live).sort("id")
    return dict(zip(rows["id"], rows["kpi_series_id"], strict=True))


def gap_inputs(
    nodes: Sequence[NodeRef], coverage: Mapping[str, Any], index: EvidenceIndex, *,
    kpis: Mapping[str, Mapping[str, Any]], graph: Graph, links: Collection[tuple[str, str]],
    claims: Sequence[Mapping[str, Any]], trend_periods: int,
    review: Mapping[str, Collection[str]] | None = None,
    with_suspended: Mapping[str, Any] | None = None,
    suggested: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    units: Mapping[str, UUID] | None = None, entity: str | None = None,
    agreed: Mapping[str, Mapping[str, Any]] | None = None,
) -> dict[str, Any]:  # fmt: skip
    """``entity``: اختصاص الجهة، و ``agreed``: التعريفات الموحدة من قرارات التعارض."""
    return {"coverage": dict(coverage),
            "coverage_with_suspended": None if with_suspended is None else dict(with_suspended),
            "criteria": criteria_facts(nodes, entity),
            "evidence": evidence_facts(index, review), "kpis": kpi_facts(kpis, agreed),
            "practices": practice_facts(graph, links, suggested, units),
            "claims": [dict(c) for c in claims],
            "trend_periods": trend_periods}  # fmt: skip
