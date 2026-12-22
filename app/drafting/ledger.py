"""سجل الادعاء (CR-004 البند 3، T-111؛ DS-01.R004، DS-01.R005): الأجزاء الحتمية من الادعاء، ولقطة
``claim.proof``، ووثيقة العقد ``claim``.

النموذج يكتب الادعاء والتقييم والتوصية وحدها. المتطلب من الإطار، وتحليل الكفاية وحدود الاستنتاج من
خطوات المحرك، والدرجة من مخرجه: لا شيء منها من النموذج.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from typing import Any
from uuid import UUID

from app.drafting.output import ProposedClaim
from app.drafting.record import ClaimRow, DraftRow, live_claims
from app.drafting.text_gate.judgement import DEGREE_AR
from app.gap_engine.api import ClaimSource
from app.shared.tenancy import Connection

REASON_AR = {
    "approved_evidence": "يوجد دليل معتمد يسند الادعاء",
    "no_approved_evidence": "لا دليل معتمداً يسند الادعاء",
    "measured_values": "يوجد مؤشر معتمد بقيم مقيسة",
    "no_measured_values": "لا مؤشر معتمداً بقيم مقيسة، والوثيقة وحدها لا تثبت التطبيق",
    "improving": "تحسن المؤشر في الفترات الأخيرة",
    "some_improving": "تحسن بعض المؤشرات في الفترات الأخيرة، وبلغ بعضها مستهدفه بلا تحسن مقيس",
    "target_reached": "بلغ المؤشر مستهدفه بلا تحسن مقيس في الفترات الأخيرة",
    "not_improving": "لم يتحسن المؤشر في الفترات الأخيرة، ولم يثبت بلوغه مستهدفه",
    "too_few_periods": "فترات القياس أقل مما يلزم للحكم على التحسن، ولم يثبت بلوغ المستهدف",
    "target_met": "بلغ المؤشر مستهدفه من خط أساس معلوم",
    "target_not_met": "لم يبلغ المؤشر مستهدفه بعد",
    "no_baseline_or_target": "المؤشر بلا خط أساس أو بلا مستهدف",
    "attribution_needs_human_method": "نسبة الأثر إلى الجهة تحتاج منهجية يقرها إنسان",
}  # fmt: skip


def proof_inputs(
    claim: ProposedClaim, evidence: Mapping[UUID, Mapping[str, Any]], trend_periods: int
) -> dict[str, Any]:
    """``evidence``: أدلة اللقطة التي ما زالت معتمدة، بمعرّفها."""
    ids = [e for e in claim.evidence if e in evidence]
    kpis = [
        {"evidence_item_id": e, "direction": k["direction"], "has_baseline": k["has_baseline"],
         "target": k["target"], "values": k["values"]}
        for e in ids if (k := evidence[e].get("kpi")) is not None
    ]  # fmt: skip
    return {"claim_key": str(claim.id), "evidence_item_ids": ids, "kpis": kpis,
            "trend_periods": trend_periods}  # fmt: skip


def analysis(steps: Sequence[Mapping[str, Any]], covered: bool, wide: bool) -> tuple[str, str]:
    """(تحليل الكفاية، حدود الاستنتاج) من خطوات المحرك."""
    met = [s for s in steps if s["met"]]
    missed = [s for s in steps if not s["met"]]
    sufficiency = "؛ ".join(
        f"{DEGREE_AR[s['degree']]}: {REASON_AR[s['reason']]}" for s in met
    ) or REASON_AR["no_approved_evidence"]  # fmt: skip
    limits = [f"الأدلة لا تثبت درجة «{DEGREE_AR[s['degree']]}»: {REASON_AR[s['reason']]}"
              for s in missed]  # fmt: skip
    if wide and not covered:
        limits.append("الأدلة لا تغطي كل إدارات الجهة، فلا يصح التعميم عليها")
    return f"{sufficiency}.", f"{'؛ '.join(limits)}." if limits else "لا حد إضافياً."


def requirement_text(node: Mapping[str, Any]) -> str:
    wanted = [r["description_ar"] for r in node["requirements"] if r["description_ar"]]
    text = "؛ ".join(wanted) or node["intent_ar"] or node["title_ar"]
    return str(text)[:4000]


def covers(
    evidence: Mapping[UUID, Mapping[str, Any]], ids: Collection[UUID], departments: Sequence[str]
) -> bool:
    """هل لكل إدارة دليل منها أو من وحدة فوقها؟ جهة بلا إدارات معروفة: لا."""
    units = {u for i in ids if i in evidence for u in evidence[i]["departments"]}
    return bool(departments) and set(departments) <= units


def claim_document(tenant_id: UUID, draft: DraftRow, c: ClaimRow) -> dict[str, Any]:
    return {
        "id": str(c.id), "tenant_id": str(tenant_id), "draft_id": str(draft.id),
        "framework_version_id": str(draft.framework_version_id), "node_id": str(draft.node_id),
        "node_code": draft.node_code, "criterion_key": draft.criterion_key, **c.text,
        "evidence_item_ids": [str(e) for e in c.evidence_item_ids],
        "proof_degree": c.proof_degree, "decision_record_id": str(c.decision_record_id),
        "entity_wide": c.entity_wide, "scope_unit_ids": [str(u) for u in c.scope_unit_ids],
        "kind": "llm_assisted", "created_at": c.created_at.isoformat(),
    }  # fmt: skip


class DraftClaims(ClaimSource):
    """ادعاءات المسودات لمحرك الفجوات (Q-291 البند 4) بدل ما كان يمرره المستدعي: من أحدث مسودة
    غير مبطلة اجتازت البوابات لكل بند. دليل ادعاء فقد اعتماده يصير فجوة ``unsupported_claim``."""

    def claims(
        self, conn: Connection, framework_id: UUID, codes: Collection[str]
    ) -> list[dict[str, Any]]:
        return [
            {"claim_key": str(claim), "node_code": code, "evidence_item_ids": evidence,
             "scope_unit_ids": scope}
            for claim, code, evidence, scope in live_claims(conn, framework_id, codes)
        ]  # fmt: skip
