"""تفسير هبوط التغطية بسبب دليل ينتظر المراجعة (C5، T-106-cont3؛ DS-06.R007؛ Q-298 البند 2).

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

LOWERED = (
    "هبطت نتيجة التغطية لأن أدلة معتمدة تغيّر نص بنودها أو متطلباتها في نسخة الإطار الجديدة، فتوقف"
    " احتسابها حتى تُراجع. الأدلة لم تُرفض ولم يتغير اعتمادها."
)
UNCHANGED = (
    "توجد أدلة معتمدة تغيّر نص بنودها أو متطلباتها في نسخة الإطار الجديدة، فتوقف احتسابها حتى تُراجع."
    " نسبة التغطية في هذا التشغيل لا تتغير باحتسابها."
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
    message = (LOWERED if nodes else UNCHANGED) + ACTION if now else ""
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
