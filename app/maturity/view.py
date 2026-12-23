"""ما تعرضه بوابة النضج للإنسان: الطلب بقراراته، والاقتراح بنصه، ورسائل الرفض."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from app.maturity.record import Notice, Request, Review

REFUSALS = {
    "not_one_step": "الترقية مستوى واحد فوق المستوى الحالي",
    "score_not_measured": "لا درجة مقيسة: بعد موزون بلا بيانات كافية، أو لم تُحسب درجة",
    "score_not_current": "ليست آخر درجة، أو رقّت الوكيل من قبل، أو تغيّرت السياسة بعدها، أو مضت "
    "مدة صلاحيتها؛ أعد الحساب",
    "score_below_threshold": "الدرجة دون عتبة المستوى المطلوب",
    "dry_run_missing": "لا تشغيل جافاً ناجحاً لهذا الوكيل في المصنع",
    "notice_open": "للوكيل اقتراح تخفيض أو إيقاف مفتوح؛ يقرره مشرفه أولاً",
    "delegation_missing": "L3 و L4 يلزمهما تفويض مكتوب سارٍ من الجهة بدليل معتمد",
    "approval_missing": "يلزم موافقة المشرف واعتماد الإدارة معاً",
    "approvers_not_separate": "الموافقان شخصان مختلفان، وليس أحدهما الطالب",
}
_NOTICES = {
    "score_below_safety": "هبطت درجة نضج الوكيل تحت عتبة الأمان لمستواه",
    "path_replaced": "أُعيد فرز الإجراء، فلم يعد المسار الذي بُني عليه الوكيل سارياً",
    "baseline_superseded": "جُمّد خط أساس أحدث للإجراء بعد المسار الذي بُني عليه الوكيل",
}
_PROPOSALS = {"demote": "يُقترح تخفيضه مستوى واحداً", "suspend": "يُقترح إيقافه"}


def notice_view(n: Notice) -> dict[str, Any]:
    cause = _NOTICES.get(n.detail_code, "زال المسار المعتمد الذي بُني عليه الوكيل")
    return {
        "id": str(n.id), "agent_id": str(n.agent_id), "cause": n.cause,
        "cause_ref": str(n.cause_ref), "code": n.detail_code, "proposal": n.proposal,
        "from_level": n.from_level, "status": n.status, "raised_at": n.raised_at.isoformat(),
        "text_ar": f"{cause}. {_PROPOSALS[n.proposal]}، والقرار للمشرف؛ لم يتغير الوكيل.",
        "decided_by": None if n.decided_by is None else str(n.decided_by),
        "reason_ar": n.reason_ar,
    }  # fmt: skip


def request_view(r: Request, reviews: Sequence[Review]) -> dict[str, Any]:
    return {
        "id": str(r.id), "agent_id": str(r.agent_id), "from_level": r.from_level,
        "to_level": r.to_level, "scorecard_id": str(r.scorecard_id), "build_id": str(r.build_id),
        "delegation_id": None if r.delegation_id is None else str(r.delegation_id),
        "reason_ar": r.reason_ar, "status": r.status, "requested_by": str(r.requested_by),
        "requested_at": r.requested_at.isoformat(),
        "decisions": [{"kind": d.kind, "decision": d.decision, "reason_ar": d.reason_ar,
                       "decided_by": str(d.decided_by), "decided_at": d.decided_at.isoformat()}
                      for d in reviews],
    }  # fmt: skip
