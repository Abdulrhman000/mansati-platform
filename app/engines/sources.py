"""مدخلات المحركات من سياقاتها، قراءةً فقط (C17، T-107؛ DS-10.R032، DS-10.R023، DS-01.R005).

المحركات صافية، وهذه الدوال تبني لقطة مدخلاتها من واجهات السياقات العامة دون كتابة:
- ``coverage_inputs``: بنود نسخة منشورة (``framework.api.published``) وحقائق أدلتها المعتمدة من
  فهرس البيانات الوصفية (``evidence.api.EvidenceIndex``، تعابير Polars؛ Q-281).
- ``analytics_rows``: صفوف ``analytics.query`` من الفهرس نفسه، المعتمد وحده وبلا محتوى.
- ``rubric_inputs``: مسطرة نسخة الإطار أو حزمته كما هي (``framework.api.Rubric``) مع الدرجات.
- ``org_graph``: الرسم العام لمحركات ``graph.*`` من الرسم التنظيمي (``organization.api.Graph``):
  الوحدات والاختصاصات والإجراءات، بلا أشخاص.

**ما يُعد:** الدليل ``counted`` وحده (معتمد حالي غير موقوف للمراجعة، Q-298)؛ المعلّق عدد
فقط، والمرفوض لا يدخل. المستدعي يقصر الفهرس على نطاق الفاعل (``restrict``) قبل
البناء، ثم يشغّل المحرك عبر ``EngineHub``.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from decimal import Decimal
from typing import Any

import polars as pl

from app.evidence.api import EvidenceIndex
from app.framework.api import NodeRef, Rubric
from app.organization.api import Graph

ROW_FIELDS = ("criterion_key", "requirement_id", "unit_id", "kind", "media_type", "size_bytes",
              "evidence_date")  # fmt: skip


def coverage_inputs(index: EvidenceIndex, nodes: Sequence[NodeRef]) -> dict[str, Any]:
    """لقطة ``coverage.weighted`` لبنود نسخة واحدة. البند الذي لم يُمرَّر أصله (شجرة جزئية لنطاق
    الفاعل) يصير جذراً فيها."""
    if not nodes:
        raise ValueError("لا بنود لحساب التغطية")
    versions = {n.version_id for n in nodes}
    if len(versions) != 1:
        raise ValueError("بنود التغطية من نسخة إطار واحدة")
    facts = index.coverage_facts(nodes)
    codes = {n.code for n in nodes}
    out = []
    for n in nodes:
        got = facts.get(str(n.id), {"requirements": {}, "periods": {}})
        reqs = []
        for r in n.requirements:
            approved, baseline, pending = got["requirements"].get(str(r.id), ([], [], 0))
            reqs.append({"requirement_id": str(r.id), "weight": optional(r.weight),
                         "requires_baseline": r.requires_baseline,
                         "approved_evidence_ids": approved, "baseline_evidence_ids": baseline,
                         "pending": pending})  # fmt: skip
        periods = [{"period": p, "evidence_item_ids": got["periods"].get(p, [])}
                   for p in n.results_periods]  # fmt: skip
        parent = n.parent_code if n.parent_code in codes else None
        out.append({"node_id": str(n.id), "code": n.code, "kind": n.kind, "parent_code": parent,
                    "weight": optional(n.weight), "requirements": reqs,
                    "results_periods": periods})  # fmt: skip
    first = nodes[0]
    return {"framework_version_id": str(first.version_id), "framework_code": first.framework_code,
            "nodes": out}  # fmt: skip


def dec(value: Decimal) -> str:
    return format(value.normalize(), "f")


def optional(weight: Decimal | None) -> str | None:
    """الوزن الغائب يبقى غائباً: لا وزن منشوراً في المصدر (T-105-cont2)."""
    return None if weight is None else dec(weight)


def analytics_rows(index: EvidenceIndex) -> list[dict[str, Any]]:
    """الأدلة المحتسبة وحدها، بأعمدة وصفية (``analytics.Row``)."""
    current = index.frame.filter(pl.col("counted")).sort("id")
    return [
        {"evidence_item_id": r["id"], "status": "approved",
         **{f: r[f] for f in ROW_FIELDS},
         "evidence_date": None if r["evidence_date"] is None else r["evidence_date"].isoformat()}
        for r in current.select("id", *ROW_FIELDS).to_dicts()
    ]  # fmt: skip


def rubric_inputs(
    scope: str, rubric: Rubric, scores: Sequence[Mapping[str, Any]], *,
    weights: Sequence[Mapping[str, Any]] = (), owner_confirmation_required: bool = False,
) -> dict[str, Any]:  # fmt: skip
    """``owner_confirmation_required`` من بيان الحزمة (``Pack.summary``، Q-268)."""
    return {"scope": scope, "rubric": rubric.as_dict(), "scores": [dict(s) for s in scores],
            "weights": [dict(w) for w in weights],
            "owner_confirmation_required": owner_confirmation_required}  # fmt: skip


def org_graph(graph: Graph, include_inactive: bool = False) -> dict[str, Any]:
    """عقد ``unit:`` و ``mandate:`` و ``sop:``، وأضلاع ``contains`` (الأم ← التابعة)، وعلاقات
    الوحدات كما هي (``depends_on`` و ``provides_to``)، و ``owns`` (الوحدة ← اختصاصها وإجراءها)، و
    ``implements`` (الإجراء ← اختصاص خطوته). الوحدة غير النشطة وما يخصها خارجه ما لم يُطلب."""
    units = {c for c, u in graph.units.items() if include_inactive or u.status != "inactive"}
    nodes = [{"id": f"unit:{c}", "kind": "unit"} for c in sorted(units)]
    edges = {(f"unit:{u.parent_code}", f"unit:{c}", "contains")
             for c, u in graph.units.items() if c in units and u.parent_code in units}  # fmt: skip
    edges |= {(f"unit:{k.from_code}", f"unit:{k.to_code}", k.kind) for k in graph.links
              if k.from_code in units and k.to_code in units}  # fmt: skip
    mandates = {c for c, m in graph.mandates.items() if m.unit_code in units}
    sops = {c for c, s in graph.sops.items() if s.unit_code in units}
    nodes += [{"id": f"mandate:{c}", "kind": "mandate"} for c in sorted(mandates)]
    nodes += [{"id": f"sop:{c}", "kind": "sop"} for c in sorted(sops)]
    edges |= {(f"unit:{graph.mandates[c].unit_code}", f"mandate:{c}", "owns") for c in mandates}
    edges |= {(f"unit:{graph.sops[c].unit_code}", f"sop:{c}", "owns") for c in sops}
    edges |= {(f"sop:{s.sop_code}", f"mandate:{s.mandate_code}", "implements")
              for s in graph.steps.values()
              if s.sop_code in sops and s.mandate_code in mandates}  # fmt: skip
    rows = [{"source": a, "target": b, "kind": k} for a, b, k in sorted(edges)]
    return {"nodes": nodes, "edges": rows}
