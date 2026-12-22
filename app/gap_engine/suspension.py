"""تفسير هبوط التغطية بسبب دليل ينتظر إنساناً (C5، T-106-cont3، T-116-cont؛ DS-06.R007؛ Q-298 البند
2): تغيّر نص بنده (``reason: changed``)، أو رقمه محل تعارض (``disputed``)؛ لكل منهما سببه ومن
يبت فيه.

الرقمان من سجلي قرار ``coverage.weighted`` في التشغيل نفسه: المحتسب، ولو احتُسب الموقوف. لا حساب هنا.
التغطية الكلية لمن يرى الإطار كله، كما في ``coverage-result``؛ وغيره يرى معاييره وحدها.

قائمة الموقوف حيّة لا من لقطة التشغيل، فهي ما ينتظر المراجعة الآن: ``outdated`` إن أُوقف دليل أو روجع
بعد التشغيل، فالرقمان يلزمهما تشغيل جديد. ما لا يقرؤه القارئ (``evidence.read``) من معاييره عدد بلا
معرّف (``hidden``).
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from typing import Any

from app.engines.api import DecisionRecord

CAUSE = {
    "changed": "تغيّر نص بنودها أو متطلباتها في نسخة الإطار الجديدة",
    "disputed": "أرقامها محل تعارض بين مصدرين معتمدين لم يحسمه إنسان",
}
UNKNOWN = "تغيّر نص بنودها أو صارت أرقامها محل تعارض"  # ما خرج عن نطاق القارئ: لا يُعرف سببه له
LOWERED = (
    "هبطت نتيجة التغطية لأن أدلة معتمدة {cause}، فتوقف احتسابها حتى تُراجع. الأدلة لم تُرفض ولم يتغير"
    " اعتمادها."
)
UNCHANGED = (
    "توجد أدلة معتمدة {cause}، فتوقف احتسابها حتى تُراجع. نسبة التغطية في هذا التشغيل لا تتغير"
    " باحتسابها."
)
DECIDE = (
    " المطلوب لتعارض الأرقام: مراجع يغطي نطاق المصادر كلها ولم يقدّم أياً من الأرقام يحسم هل هو"
    " المؤشر"
    " نفسه فيعتمد قيمة واحدة، أو مؤشران مختلفان فيعيد التسمية."
)
ACTION = (
    " المطلوب: يفتح مراجع غير رافع الدليل كل دليل في القائمة، ويؤكد أنه ما زال يثبت البند بنصه"
    " الجديد فيعود احتسابه، أو يُرفع له بديل."
)
LOST = (
    " بعضها أُعيدت صياغة متطلبه أو حُذف، فلا يكفي تأكيده ليعود إلى متطلب: يربطه مالك المعيار بالمتطلب"
    " الجديد."
)
RERUN = " تغيرت حالة المراجعة بعد هذا التشغيل؛ أعد تشغيل التغطية لتحديث النتيجة."


def _nodes(record: DecisionRecord) -> dict[str, Any]:
    return {n["code"]: n["coverage"] for n in record.output["nodes"]}


def _covered(record: DecisionRecord) -> int | None:
    """عدد البنود المغطاة، وهو وحده ما يُقارن في إطار بلا أوزان؛ ``None`` لسجل قبل 1.2.0."""
    count: int | None = record.output.get("covered_criteria")
    return count


def explain(
    coverage: DecisionRecord, counterfactual: DecisionRecord | None, gaps: DecisionRecord,
    items: Sequence[Mapping[str, Any]], hidden: Mapping[str, str],
    keys: Collection[str] | None,
) -> dict[str, Any] | None:  # fmt: skip
    """``None`` حين لا دليل موقوفاً الآن ولا وقت التشغيل في معايير القارئ (``keys``؛
    ``None`` الكل)."""

    def seen(key: str | None) -> bool:
        return keys is None or key in keys

    shown = [dict(i) for i in items if seen(i["criterion_key"])]
    unseen = {i for i, key in hidden.items() if seen(key)}
    now = {i["evidence_id"] for i in shown} | unseen
    place = {c["node_id"]: c["criterion_key"] for c in gaps.inputs["criteria"]}
    then = {e["evidence_item_id"] for e in gaps.inputs["evidence"]
            if e["status"] == "suspended" and seen(place.get(e["node_id"]))}  # fmt: skip
    if not now and not then:
        return None
    before = coverage if counterfactual is None else counterfactual
    counted, whole = _nodes(coverage), _nodes(before)
    nodes = [
        {"node_id": c["node_id"], "code": c["code"], "criterion_key": c["criterion_key"],
         "counted": counted[c["code"]], "with_suspended": whole[c["code"]]}
        for c in gaps.inputs["criteria"]
        if seen(c["criterion_key"]) and counted[c["code"]] != whole[c["code"]]
    ]  # fmt: skip
    total = keys is None
    outdated = now != then
    reasons = [r for r in CAUSE if any(i["reason"] == r for i in shown)]
    cause = "، أو ".join(CAUSE[r] for r in reasons) or UNKNOWN
    message = (LOWERED if nodes else UNCHANGED).format(cause=cause) if now else ""
    if "changed" in reasons or (now and not reasons):
        message += ACTION
    if "disputed" in reasons:
        message += DECIDE
    if any(i["requirement_lost"] for i in shown):
        message += LOST
    return {
        "coverage": {
            "counted": coverage.output["coverage"] if total else None,
            "with_suspended": before.output["coverage"] if total else None,
            "covered_criteria": _covered(coverage) if total else None,
            "covered_criteria_with_suspended": _covered(before) if total else None,
            "counted_record_id": str(coverage.id), "with_suspended_record_id": str(before.id),
        },
        "nodes": nodes, "items": shown, "hidden": len(unseen), "outdated": outdated,
        "message_ar": (message + (RERUN if outdated else "")).strip(),
    }  # fmt: skip
