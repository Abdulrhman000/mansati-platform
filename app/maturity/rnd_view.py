"""وثيقة الدراسة للواجهة (C24، T-209): الإشارة بأرقامها وسجلها، ثم كل حساب للأثر الصافي بسببه.

الأرقام كلها من سجلات القرار. و ``llm_assisted`` و ``requires_human_approval`` ثابتان: لا نموذج هنا،
ولا اعتماد ضمنياً. ومن أدخل الأرقام لا يظهر معرّفه لغيره، بل ``mine`` وحده.
وقرين في وحدة لا يقرؤها القارئ يُحجب: يبقى الفرق ودرجة وكيله، بلا معرّف القرين ولا نسبته ولا سجلاته.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from typing import Any
from uuid import UUID

from app.engines.api import DecisionRecord
from app.maturity.rnd_record import Assessment, Study

TITLES = {
    "drift": "ارتفع معدل الرفض أو التوقف لدى الوكيل عن فترته السابقة",
    "framework_change": "تغيّرت بنود يعمل عليها الوكيل في نسخة الإطار الجديدة",
    "bottleneck": "بيان ناقص في وحدة تعتمد عليها وحدات أخرى",
    "peer": "وكيل مماثل في وحدة أخرى نسبة قبوله أعلى",
}
REASONS = {
    "not_measured": "مدخل لم يُقس بعد أو اختصاصات لم تُراجع؛ لا حكم قبل اكتمالها",
    "mandate_conflict": "يتعارض مع اختصاص قانوني",
    "below_threshold": "صافي أثره لا يتجاوز عتبة الجدوى المعتمدة",
}


def _proof(made: DecisionRecord) -> dict[str, Any]:
    return {"decision_record_id": str(made.id), "engine_id": made.engine_id,
            "engine_version": made.engine_version, "input_hash": made.input_hash,
            "output_hash": made.output_hash}  # fmt: skip


def study_view(
    s: Study, signal: DecisionRecord,
    assessed: Sequence[tuple[Assessment, DecisionRecord, DecisionRecord | None]], reader: UUID,
    hidden: Collection[str] = (),
) -> dict[str, Any]:  # fmt: skip
    figures = dict(signal.output)
    if (masked := figures.get("best_agent_id") in hidden) is True:
        figures |= {"best_agent_id": None, "best_acceptance": None}
    return {
        "id": str(s.id), "signal": s.signal, "title_ar": TITLES[s.signal], "status": s.status,
        "agent_id": None if s.agent_id is None else str(s.agent_id),
        "unit_id": None if s.unit_id is None else str(s.unit_id),
        "still_observed": s.present, "policy_version": s.policy_version,
        "figures": figures, "peer_hidden": masked,
        "records": _records(signal, hidden), "proof": _proof(signal),
        "opened_at": s.opened_at.isoformat(),
        "assessments": [_assessment(a, net, reach, reader) for a, net, reach in assessed],
        "llm_assisted": False, "requires_human_approval": True,
    }  # fmt: skip


def peers(signal: DecisionRecord) -> list[str]:
    """معرّفات أقران المقارنة، أو لا شيء لغيرها."""
    return [p["agent_id"] for p in signal.inputs.get("peers", ())]


def _records(signal: DecisionRecord, hidden: Collection[str]) -> list[str]:
    """معرّفات السجلات التي قامت عليها الإشارة."""
    i = signal.inputs
    if signal.engine_id == "drift.detect":
        return [o["id"] for part in ("before", "after") for o in i[part]]
    if signal.engine_id == "peer.compare":
        return [
            o["id"]
            for p in (i["agent"], *i["peers"])
            if p["agent_id"] not in hidden
            for o in p["reviews"]
        ]
    if signal.engine_id == "graph.bottleneck":
        return list(i["missing"])
    return [f"{i['framework_code']}:{code}" for code in signal.output["codes"]]


def _assessment(
    a: Assessment, net: DecisionRecord, reach: DecisionRecord | None, reader: UUID
) -> dict[str, Any]:
    out = net.output
    return {
        "number": a.number, "verdict": a.verdict,
        "reason_ar": None if out["reason"] is None else REASONS[out["reason"]],
        "drop_reason": a.drop_reason, "note_ar": a.note_ar,
        "months": net.inputs["months"], "currency": net.inputs["currency"],
        "inputs": net.inputs["figures"], "conflicts": net.inputs["conflicts"],
        "hour_rate": net.inputs["hour_rate"], "result": out,
        "affected": None if reach is None else {
            "upstream": [r["node"] for r in reach.output["upstream"]],
            "downstream": [r["node"] for r in reach.output["downstream"]],
            "proof": _proof(reach)},
        "policy_version": a.policy_version, "proof": _proof(net),
        "mine": a.assessed_by == reader, "assessed_at": a.assessed_at.isoformat(),
    }  # fmt: skip
