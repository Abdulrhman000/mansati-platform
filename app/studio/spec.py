"""مواصفة الوكيل من مسار تحويل معتمد (C25 الخطوة 4، C22، ZB-8؛ T-204؛ DS-04.R003، DS-04.R006).

كل حقل من مصدر مسجل يُذكر معه، أو كتبه إنسان بعد ذلك باسمه ووقته، أو يبقى فارغاً ويُذكر في
``missing``. لا نموذج هنا ولا قيمة افتراضية ولا تخمين.

| الحقل | مصدره |
|---|---|
| الهدف والنطاق والوحدة | خطوة خط الأساس المجمّد وإجراؤها |
| المدخلات | مستندات الخطوة وبياناتها إن حُصرت القائمتان |
| حدود القرار | موافقات الخطوة التي تتخذ قراراً فعلياً، ومعها قابلية الرجوع كما سجلها المحلل |
| المشرف | وظيفة A للخطوة في RACI وشاغلها المعتمد اليوم |
| نقطة التصعيد | الوظيفة التي ترفع إليها وظيفة المشرف، وشاغلها المعتمد اليوم [افتراض] |
| المخرجات والمهارات ومؤشرات النجاح | لا مصدر مسجل لها: يكتبها إنسان |
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from datetime import date
from typing import Any
from uuid import UUID

from app.organization.api import Place, holder_on, position_place, unit_place
from app.shared.tenancy import Connection
from app.studio.plan import UnitRef
from app.zero_bureaucracy.api import Handoff

SOURCE = "agent_spec"
TITLES = {
    "goal": "الهدف", "scope": "النطاق", "inputs": "المدخلات", "outputs": "المخرجات",
    "success_indicators": "مؤشرات النجاح", "skills": "المهارات المطلوبة", "unit": "الوحدة",
    "decision_limits": "حدود القرار", "supervisor": "المشرف البشري",
    "escalation": "نقطة التصعيد",
}  # fmt: skip
WRITABLE = ("inputs", "outputs", "success_indicators", "skills", "decision_limits")
"""ما يكتبه إنسان حين لا مصدر مسجل له. الوظيفتان من الهيكل وحده، فتُصحَّحان في مصدرهما."""
POSITIONS = ("supervisor", "escalation")
REVERSIBILITY = {"reversible": "قابل للرجوع", "partial": "قابل للرجوع جزئياً",
                 "irreversible": "غير قابل للرجوع"}  # fmt: skip
CHANGED = {"code": "positions_changed", "message_ar": "تغيّرت وظيفة المشرف أو نقطة التصعيد أو شاغل "
           "إحداهما بعد آخر حفظ؛ حدّث المسودة وأعد تشغيلها الجاف"}  # fmt: skip


def fields(
    conn: Connection, place: Handoff, facts: Mapping[str, Any], entered: Mapping[str, Any],
    day: date,
) -> dict[str, dict[str, Any]]:  # fmt: skip
    """الحقول كلها بحالتها ومصادرها. ``entered`` ما كتبه إنسان؛ لا يحل محل حقل مسجل."""
    step, procedure = place.step, place.procedure
    at = f"{place.procedure_id}/{procedure['version']}/{step['step_no']}"
    baseline = {"kind": "baseline_step", "ref": at}
    assessed = {"kind": "decision_record", "ref": str(place.decision_record_id)}
    unit = unit_place(conn, UUID(procedure["unit_id"]))
    scope = [f"الإجراء {procedure['code']}: {procedure['title_ar']}",
             f"الخطوة {step['step_no']}: {step['title_ar']}"]  # fmt: skip
    if step["step_type_ar"] is not None:
        scope.append(f"نوع الخطوة: {step['step_type_ar']}")
    out = {
        "goal": _field("recorded", [step["title_ar"]], [baseline]),
        "scope": _field("recorded", scope, [baseline]),
        "inputs": _inputs(step, baseline),
        "outputs": _field("missing"), "success_indicators": _field("missing"),
        "skills": _field("missing"),
        "unit": _field("missing") if unit is None
        else _field("recorded", [f"{unit.code}: {unit.name_ar}"], [baseline]),
        "decision_limits": _limits(step, facts, baseline, assessed),
        **positions(conn, place, day),
    }  # fmt: skip
    for key, given in entered.items():
        if out[key]["state"] == "missing":
            added = [{"text_ar": t, "basis": "entered"} for t in given["items"]]
            out[key] |= {"state": "entered", "items": [*out[key]["items"], *added],
                         "entered_by": given["by"], "entered_at": given["at"]}  # fmt: skip
    return {k: {"title_ar": TITLES[k], **out[k]} for k in TITLES}


def _field(
    state: str, items: Sequence[str] = (), sources: Sequence[Mapping[str, str]] = ()
) -> dict[str, Any]:
    return {"state": state, "items": [{"text_ar": t, "basis": "recorded"} for t in items],
            "sources": [dict(s) for s in sources], "position": None, "entered_by": None,
            "entered_at": None}  # fmt: skip


def _inputs(step: Mapping[str, Any], source: Mapping[str, str]) -> dict[str, Any]:
    """قائمة لم تُحصر ليست قائمة فارغة: يظهر ما حُصر، ويبقى الحقل ناقصاً."""
    documents, data = step["documents"], step["data_fields"]
    known = [f"مستند: {d['name_ar']}" for d in documents or []]
    known += [f"بيان: {f['name_ar']}" for f in data or []]
    counted = documents is not None and data is not None
    return _field("recorded" if counted else "missing", known, [source] if counted or known else [])


def _limits(
    step: Mapping[str, Any], facts: Mapping[str, Any], source: Mapping[str, str],
    assessed: Mapping[str, str],
) -> dict[str, Any]:  # fmt: skip
    """الحد المسجل هو موافقة تتخذ قراراً فعلياً. قابلية الرجوع حقيقة تُعرض ولا تكفي حداً وحدها."""
    items, sources = [], []
    deciding = [a["approver_ar"] for a in step["approvals"] or [] if a["decides"]]
    if deciding:
        items += [f"القرار في هذه الخطوة لـ: {name}" for name in deciding]
        sources.append(source)
    if facts.get("reversibility") is not None:
        items.append(f"القرار {REVERSIBILITY[facts['reversibility']]}")
        sources.append(assessed)
    return _field("recorded" if deciding else "missing", items, sources)


def positions(conn: Connection, place: Handoff, day: date) -> dict[str, dict[str, Any]]:
    """``held`` بربط شاغلها المعتمد اليوم، أو ``vacant`` صراحة، أو ``missing``: لا وظيفة مسجلة."""
    held = None if place.accountable is None else position_place(conn, place.accountable)
    above = None if held is None or held.above is None else position_place(conn, held.above)
    return {
        "supervisor": _position(conn, held, day, "raci_accountable", str(place.sop_id)),
        "escalation": _position(conn, above, day, "reporting_line", str(held and held.id)),
    }


def _position(
    conn: Connection, position: Place | None, day: date, kind: str, ref: str
) -> dict[str, Any]:  # fmt: skip
    if position is None:
        return _field("missing")
    link = holder_on(conn, position.id, day)
    state, name = "vacant" if link is None else "recorded", f"{position.code}: {position.name_ar}"
    out = _field(state, [name], [{"kind": kind, "ref": ref}])
    if link is not None:
        out["sources"].append({"kind": "position_link", "ref": str(link.id)})
    return out | {"position": {"id": str(position.id),
                               "link_id": None if link is None else str(link.id)}}  # fmt: skip


def missing(filled: Mapping[str, Mapping[str, Any]]) -> list[str]:
    """بترتيب ``TITLES``: المخزّن لا يحفظ ترتيب المفاتيح."""
    return [k for k in TITLES if filled[k]["state"] in ("missing", "vacant")]


def supervisor_of(conn: Connection, filled: Mapping[str, Any], day: date) -> UUID | None:
    position = filled["supervisor"]["position"]
    link = None if position is None else holder_on(conn, UUID(position["id"]), day)
    return None if link is None else link.user_id


def unit_of(conn: Connection, place: Handoff) -> UnitRef | None:
    unit = unit_place(conn, UUID(place.procedure["unit_id"]))
    return None if unit is None else UnitRef(str(unit.id), unit.code, unit.name_ar)
