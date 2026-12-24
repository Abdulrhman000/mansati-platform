"""بطاقات غرفة القيادة (C30، T-211؛ DS-08.R007): العائد من ``LedgerService.summary``، والجاهزية من
آخر تشغيل مسجل لكل إطار. لا حساب هنا: الرقم كما أعاده مالكه، ومعه قيوده أو سجل قراره.

- المقيس والمقدَّر والأثر المتتابع أرقام مستقلة لا تُجمع (Q-331)، والصافي حين يكتمل وحده (Q-337).
- مضاعف العائد ومؤشر الإنجاز على مستوى الجهة بلا محرك يحسبهما، فهما ``null`` بسببهما.
- جاهزية تغيّر ما حُسبت به لا تُعرض رقماً، كما في التقارير (Q-340)، ونسبة الأيزو لا تُعرض (Q-308).
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any

from app.cockpit.base import figure
from app.framework.api import PublishedFramework
from app.gap_engine.api import GapNotFound, GapService
from app.measurement.api import LedgerService
from app.policy.api import Resource, Subject, authorize
from app.shared.tenancy import Connection

ISO = "iso_standard"
KINDS = {"direct_saving": "وفر مباشر", "cost_avoidance": "تجنب تكلفة", "cascade": "أثر متتابع"}
HIDDEN = "قيود تمس وحدات نطاقك وحدها؛ قيد يمس وحدة أخرى لا يدخل المجموع هنا"
EMPTY = "لا قيد معتمداً يُحتسب من هذا النوع في المدة"
NO_ENGINE = {
    "roi_multiple": ("مضاعف العائد", "لا محرك مسجلاً يحسب مضاعف العائد، فلا يُحسب هنا"),
    "achievement": ("الإنجاز على مستوى الجهة",
                    "لا مقياس معتمداً لإنجاز الجهة كلها؛ أرقام كل وكيل في بطاقته على الخريطة"),
}  # fmt: skip
COUNT_AR = "عدد بنود لا درجة، ولا توقع لنتيجة جائزة"
RATIO_AR = "نسبة أدلة محسوبة، وليست درجة في جائزة"
NOT_RUN = "لم تُحسب فجوات هذا الإطار بعد، فلا سجل يُبنى عليه"
STALE = "تغيّر ما حُسبت به الفجوات بعد آخر حساب لها؛ أعد الحساب"
UNPROVED = "لا دليل معتمداً في آخر حساب، فلا رقم يُعرض"
UNMEASURED = "لا متطلب أدلة مسجلاً على بنود هذا الإطار، فلا بند يُقاس"
UNWEIGHTED = "لم ينشر مصدر الإطار أوزاناً لكل المستويات، فلا نسبة كلية موزونة"
PARTIAL = "نطاقك يغطي بعض المعايير، والنسبة الكلية للإطار كله"
NO_RATIO = "معايير أيزو بلا أوزان، فلا نسبة لها"


def returns(
    ledger: LedgerService, conn: Connection, subject: Subject, first: date, last: date
) -> dict[str, Any]:
    found = ledger.summary(conn, subject, first, last)
    out: list[dict[str, Any]] = []
    for c in found["currencies"]:
        out += _currency(c, found["gross_ar"])
    if (hours := found["hours_only"]) is not None:
        out.append(figure("hours_only", "ساعات موفرة بلا مبلغ", hours["hours_saved"], "ساعة",
                          hours["basis"], hours["label_ar"],
                          entries=hours["entry_ids"]))  # fmt: skip
    if not out:
        out = [figure(k, name, None, "", "none", "", reason=EMPTY) for k, name in KINDS.items()]
    out += [figure(k, name, None, "", "none", "", reason=why)
            for k, (name, why) in NO_ENGINE.items()]  # fmt: skip
    whole = authorize(subject, "roi.read", Resource("roi_entry", subject.tenant_id)).allowed
    return {"figures": out, "not_counted": found["not_counted_ids"], "partial": not whole,
            "hidden_ar": None if whole else HIDDEN}  # fmt: skip


def _currency(c: Mapping[str, Any], gross: str) -> list[dict[str, Any]]:
    unit, out = c["currency"], []
    for kind, name in KINDS.items():
        k = c[kind]
        ids = k["entry_ids"]
        note = k["label_ar"] if kind == "cost_avoidance" else f"{k['label_ar']}، {gross}"
        if not ids:
            out.append(figure(f"{kind}.{unit}", name, None, unit, k["basis"], note, reason=EMPTY))
            continue
        out.append(figure(f"{kind}.{unit}", name, k["amount"], unit, k["basis"], note,
                          entries=ids))  # fmt: skip
        if kind == "direct_saving":
            out.append(figure(f"hours.{unit}", f"ساعات موفرة في قيود {unit}", k["hours_saved"],
                              "ساعة", k["basis"], k["label_ar"], entries=ids))  # fmt: skip
        if kind == "cost_avoidance":
            for bound, name_ar in (("low", "أدنى"), ("high", "أعلى")):
                out.append(figure(f"{kind}.{bound}.{unit}", f"{name_ar} نطاق تجنب التكلفة",
                                  k[bound], unit, k["basis"], note, entries=ids))  # fmt: skip
    net, ids = c["net"], c["direct_saving"]["entry_ids"]
    if ids:
        lacking = [m["entry_id"] for m in net["missing"]]
        why = f"لا صافي لكل القيود: تنقص المدخلات في {len(lacking)} منها، وسبب كل قيد في درجه"
        out.append(figure(f"net.{unit}", "الصافي بعد خصم تكلفة تشغيل النماذج", net["amount"], unit,
                          "measured", net["label_ar"] or "", reason=why,
                          entries=ids if net["amount"] is not None else lacking))  # fmt: skip
    return out


def outdated(view: Mapping[str, Any]) -> bool:
    """آخر تشغيل لا يصف الحال: تغيّر ما حُسب به، أو أُوقف احتساب دليل بعده أو رُفع إيقافه."""
    return bool(view["stale"] or (view["suspension"] or {}).get("outdated"))


def readiness(
    gaps: GapService, conn: Connection, subject: Subject, fw: PublishedFramework
) -> dict[str, Any]:
    """جاهزية إطار واحد. ``figures`` بسبب واحد حين لا يصف آخر تشغيل الحال."""
    head: dict[str, Any] = {"framework_id": str(fw.id), "name_ar": fw.name_ar,
                            "computed_at": None, "partial": False, "notes_ar": []}  # fmt: skip
    label = "البنود المستوفاة كل متطلبات أدلتها"
    try:
        view = gaps.latest(conn, subject, fw.id)
    except GapNotFound:
        return {**head, "figures": [figure("covered", label, None, "بند", "count", COUNT_AR,
                                           reason=NOT_RUN)]}  # fmt: skip
    summary, coverage = view["coverage_summary"], view["coverage"]
    head |= {"computed_at": view["computed_at"], "partial": view["partial"],
             "notes_ar": [view["stale_scope_ar"]] if view["stale_scope_ar"] else []}  # fmt: skip
    nodes = [n for c in coverage["criteria"] for n in (c, *c["subcriteria"])]
    evidence = [i for n in nodes for i in n["evidence_item_ids"]]
    why = None if evidence else UNPROVED
    if outdated(view):
        why = STALE
    elif view["partial"] and not nodes:
        why = summary["message_ar"]
    elif not summary["measured_criteria"]:
        why = UNMEASURED
    record = {"decision_record_id": coverage["decision_record_id"],
              "engine_id": "coverage.weighted", "computed_at": coverage["computed_at"]}  # fmt: skip

    def shown(
        key: str, name: str, value: Any, unit: str, basis: str, reason: str
    ) -> dict[str, Any]:
        return figure(key, name, None if why else value, unit, "count" if unit == "بند" else
                      "ratio", basis, reason=why or reason, record=record,
                      evidence=evidence)  # fmt: skip

    ratio = None if fw.framework_type == ISO else coverage["coverage"]
    lacks = NO_RATIO if fw.framework_type == ISO else PARTIAL if view["partial"] else UNWEIGHTED
    return {**head, "figures": [
        shown("covered", label, summary["covered_criteria"], "بند", COUNT_AR, UNMEASURED),
        shown("measured", "البنود المقيسة التي لها متطلبات أدلة", summary["measured_criteria"],
              "بند", COUNT_AR, UNMEASURED),
        shown("coverage", "تغطية متطلبات الأدلة (من 0 إلى 1)", ratio, "", RATIO_AR, lacks),
    ]}  # fmt: skip
