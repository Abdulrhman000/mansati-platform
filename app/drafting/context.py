"""لقطة سياق المسودة وما يراه النموذج منها (C6، T-111؛ ADR-003، DS-10.R017، DS-10.R032).

``snapshot`` تُؤخذ وقت الطلب **بصلاحية الطالب نفسه**: أدلة البند المحتسبة
(معتمدة حالية غير موقوفة للمراجعة، Q-298، ولا رقمها محل تعارض، T-116-cont) في نطاقه وحدها،
وقيم مؤشراتها، وفجوات البند من آخر تشغيل. المهمة لا تقرأ أوسع منها، وتُسقط منها ما فقد اعتماده.
الحقول الشخصية مخفية دائماً، حتى لطالب يملك كشفها.

``for_model``: ما يُرسل فعلاً. المستهدف لا يُرسل: ليس قيمة دليل يسندها المدقق الرقمي. ومع أعلى درجة لكل
دليل ``measured_improvement``: هل يجوز وصفه بالتحسن (Q-297).
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from typing import Any
from uuid import UUID

from app.drafting.base import Ports
from app.drafting.proof import ClaimProof, ProofInputs, measured_improvement
from app.evidence.api import mask_personal
from app.framework.api import NodeRef
from app.gap_engine.api import GapConflict, GapNotFound, confirmed_places
from app.organization.api import unit_path
from app.policy.api import PermissionDenied, Subject
from app.shared.tenancy import Connection


def _departments(conn: Connection, subject: Subject, ports: Ports) -> dict[str, set[str]]:
    """إدارات الجهة النشطة ← الإدارة وما فوقها. بلا هيكل أو بلا صلاحية قراءته: فارغ، فلا تعميم."""
    if ports.org is None:
        return {}
    try:
        units = ports.org.graph(conn, subject)["units"]
    except PermissionDenied:
        return {}
    return {u["id"]: set(unit_path(conn, UUID(u["id"])) or ())
            for u in units if u["level"] == "department"}  # fmt: skip


def _kpi(doc: Mapping[str, Any]) -> dict[str, Any]:
    baseline = doc["baseline"]
    return {
        "name_ar": doc["name_ar"], "unit": doc["unit"], "direction": doc["direction"],
        "has_baseline": baseline is not None, "target": doc["target"],
        "baseline": None if baseline is None else
        {"period": baseline["period"], "value": baseline["value"]},
        "values": [{"period": v["period"], "value": v["value"]} for v in doc["values"]],
    }  # fmt: skip


def _gaps(conn: Connection, subject: Subject, ports: Ports, node: NodeRef) -> list[dict[str, Any]]:
    if ports.gaps is None:
        return []
    try:
        found = confirmed_places(ports.gaps.latest(conn, subject, node.framework_id))
    except (GapNotFound, GapConflict, PermissionDenied):
        return []
    return [{k: g[k] for k in ("type", "severity", "reason", "decision_record_id")}
            for g in found if g["node_code"] == node.code]  # fmt: skip


def snapshot(
    conn: Connection, subject: Subject, ports: Ports, node: NodeRef, limit: int,
    ip: str | None = None,
) -> dict[str, Any]:  # fmt: skip
    page = ports.evidence.list_items(
        conn, subject, {"subcriterion_id": str(node.id), "counted": "1"}, limit, 0, ip
    )
    items = [mask_personal(e["evidence"]) for e in page["items"]]
    series = [UUID(i["kpi_series_id"]) for i in items if i["kpi_series_id"]]
    kpis = ports.evidence.series_batch(conn, subject, series) if series else {}
    departments = _departments(conn, subject, ports)
    evidence = [
        {"id": i["id"], "title_ar": i["title_ar"], "description_ar": i["description_ar"],
         "evidence_date": i["evidence_date"],
         "departments": sorted(d for d, path in departments.items() if i["unit_id"] in path),
         "kpi": _kpi(kpis[i["kpi_series_id"]]["series"]) if i["kpi_series_id"] else None}
        for i in items
    ]  # fmt: skip
    return {
        "node": {"code": node.code, "title_ar": node.title_ar, "intent_ar": node.intent_ar,
                 "requirements": [{"type": r.type, "description_ar": r.description_ar}
                                  for r in node.requirements]},
        "evidence": evidence, "evidence_total": page["total"],
        "departments": sorted(departments), "gaps": _gaps(conn, subject, ports, node),
    }  # fmt: skip


def proof(evidence_id: UUID, item: Mapping[str, Any], trend_periods: int) -> dict[str, Any]:
    """درجة الدليل وحده وتحسنه المقيس بالمحرك نفسه: توجيه للنموذج لا حكم؛ درجة كل ادعاء تُحسب
    وتُسجل بعده."""
    k = item["kpi"]
    kpis = [] if k is None else [
        {"evidence_item_id": evidence_id, "direction": k["direction"], "target": k["target"],
         "has_baseline": k["has_baseline"], "values": k["values"]}
    ]  # fmt: skip
    inputs = ProofInputs.model_validate({"claim_key": "single", "evidence_item_ids": [evidence_id],
                                         "kpis": kpis, "trend_periods": trend_periods})  # fmt: skip
    output = ClaimProof().compute(inputs, None).output.model_dump(mode="json")
    return {"max_degree": output["degree"], "measured_improvement": measured_improvement(output)}


def approved_items(
    context: Mapping[str, Any], approved: Collection[UUID]
) -> dict[UUID, dict[str, Any]]:
    return {UUID(e["id"]): e for e in context["evidence"] if UUID(e["id"]) in approved}


def for_model(
    context: Mapping[str, Any], evidence: Mapping[UUID, Mapping[str, Any]], trend_periods: int
) -> dict[str, Any]:
    hidden = {"target", "has_baseline"}
    items = [
        {"id": str(i), "title_ar": e["title_ar"], "description_ar": e["description_ar"],
         **proof(i, e, trend_periods),
         "covers_all_departments": bool(context["departments"])
         and set(context["departments"]) <= set(e["departments"]),
         "kpi": None if e["kpi"] is None else
         {k: v for k, v in e["kpi"].items() if k not in hidden}}
        for i, e in evidence.items()
    ]  # fmt: skip
    return {"node": context["node"], "approved_evidence": items, "gaps": context["gaps"]}
