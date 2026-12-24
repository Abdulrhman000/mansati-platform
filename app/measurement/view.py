"""عرض الدفتر (C31، T-205): بطاقة القيد، والمجموع المعتمد. **قاعدة العرض:** كل مبلغ بأساسه ووسمه؛
المقيس وحده ``measured``، والتقدير يبقى تقديراً ولو اعتُمد (B-05)."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.engines.api import DecisionRecord
from app.measurement import net
from app.measurement.record import Reference, RoiEntry
from app.measurement.sources import (
    AVOIDANCE,
    CASCADE,
    DIRECT,
    HOUR_COST,
    MEDIAN,
    series_ids,
    unlinked,
)

KIND_AR = {DIRECT: "وفر مباشر", AVOIDANCE: "تجنب تكلفة", CASCADE: "أثر متتابع"}
LABEL_AR = {DIRECT: "مقيس", AVOIDANCE: "تقدير بوسيط إقليمي موثّق",
            CASCADE: "تقدير بأثر متتابع"}  # fmt: skip
HOURS_AR = "مقيس، ساعات بلا مبلغ: لا تكلفة ساعة معتمدة"
CONFIDENCE_AR = {"high": "ثقة عالية", "medium": "ثقة متوسطة", "low": "ثقة منخفضة"}
GROSS_AR = "قبل خصم تكلفة تشغيل النماذج"
"""وسم ``amount`` دائماً، ولو حُسب الصافي: الصافي رقم مستقل بوسمه."""
UNIT_AR = {HOUR_COST: "لكل ساعة عمل", MEDIAN: "لكل مخرج",
           net.LOCAL_COST: "لكل مليون توكن، المدخلة والمخرجة معاً",
           net.PRICE: "لكل مليون توكن، بسعر للمدخلة وسعر للمخرجة"}  # fmt: skip


def reference_view(r: Reference) -> dict[str, Any]:
    other = r.key[:3].upper() if r.kind == net.EXCHANGE else None
    adapter, _, model = r.key.partition("/")
    priced = {"adapter": adapter, "model": model, "output_value": str(r.output_value)}
    return {
        "base_currency": other, "unit_ar": UNIT_AR.get(r.kind, f"{r.currency} لكل وحدة {other}"),
        "id": str(r.id), "kind": r.kind, "key": r.key, "name_ar": r.name_ar, "value": str(r.value),
        "currency": r.currency, "tolerance": None if r.tolerance is None else str(r.tolerance),
        "source_ar": r.source_ar, "evidence_item_id": str(r.evidence_item_id),
        "effective_from": r.effective_from.isoformat(), "status": r.status,
        "created_at": r.created_at.isoformat(),
        "decided_at": None if r.decided_at is None else r.decided_at.isoformat(),
        "note_ar": r.note_ar, **(priced if r.kind == net.PRICE else {}),
    }  # fmt: skip


def entry_waiting(e: RoiEntry) -> dict[str, Any]:
    span = f"{e.from_date.isoformat()} إلى {e.to_date.isoformat()}"
    return {"id": str(e.id), "title_ar": f"{KIND_AR[e.kind]}، {span}",
            "text_ar": label(e), "since": e.created_at.isoformat()}  # fmt: skip


def reference_waiting(r: Reference) -> dict[str, Any]:
    shown = reference_view(r)
    return {"id": shown["id"], "title_ar": shown["name_ar"], "since": shown["created_at"],
            "text_ar": f"{shown['value']} {shown['unit_ar']}، المصدر: {shown['source_ar']}",
            "evidence_item_ids": [shown["evidence_item_id"]]}  # fmt: skip


def lapsed(
    entry: RoiEntry, counted: Collection[UUID], links: set[tuple[UUID, UUID, str]],
    source: RoiEntry | None = None,
) -> list[str]:  # fmt: skip
    """ما أوقف احتساب قيد معتمد بعد اعتماده: دليل لم يعد يُحتسب، أو سلسلة سُحب ربطها، أو مصدر أثر
    متتابع توقف احتسابه هو."""
    lost = [f"evidence:{i}" for i in entry.evidence_item_ids if i not in counted]
    if entry.kind == DIRECT:
        lost += unlinked(links, entry.request)
    if source is not None and (source.status != "approved" or lapsed(source, counted, links)):
        lost.append(f"entry:{source.id}")
    return lost


def series_of(entries: Iterable[RoiEntry]) -> set[UUID]:
    return {i for e in entries if e.kind == DIRECT for i in series_ids(e.request)}


def label(e: RoiEntry) -> str:
    if e.amount is None:
        return HOURS_AR
    known = "" if e.confidence is None else f"، {CONFIDENCE_AR[e.confidence]}"
    return LABEL_AR[e.kind] + known


def card(e: RoiEntry, lost: list[str]) -> dict[str, Any]:
    return {
        "id": str(e.id), "kind": e.kind, "kind_ar": KIND_AR[e.kind],
        "basis": "measured" if e.kind == DIRECT else "estimated", "label_ar": label(e),
        "amount": _text(e.amount), "currency": e.currency,
        "low": _text(e.low), "high": _text(e.high),
        "hours_saved": _text(e.hours_saved), "confidence": e.confidence,
        "from": e.from_date.isoformat(), "to": e.to_date.isoformat(), "status": e.status,
        "counts": e.status == "approved" and not lost, "lapsed": lost,
        "procedure_id": _text(e.procedure_id), "baseline_version": e.baseline_version,
        "reference_id": _text(e.reference_id), "source_entry_id": _text(e.source_entry_id),
        "evidence_item_ids": [str(i) for i in e.evidence_item_ids],
        "decision_record_id": str(e.decision_record_id),
        "attribution_record_id": _text(e.attribution_record_id),
        "created_at": e.created_at.isoformat(),
        "decided_at": None if e.decided_at is None else e.decided_at.isoformat(),
        "note_ar": e.note_ar,
        "withdrawn_at": None if e.withdrawn_at is None else e.withdrawn_at.isoformat(),
        "withdrawn_note_ar": e.withdrawn_note_ar,
        "gross_ar": None if e.kind == AVOIDANCE or e.amount is None else GROSS_AR,
    }  # fmt: skip


def proof(made: DecisionRecord) -> dict[str, Any]:
    """درج الإثبات: المحرك وإصداره ومدخلاته بأدلتها ومخرجه وبصمتاه."""
    return {"decision_record_id": str(made.id), **made.explain()}


def totals(
    entries: Iterable[tuple[RoiEntry, list[str]]],
    first: date,
    last: date,
    nets: Mapping[UUID, dict[str, Any]],
) -> dict[str, Any]:
    """مجموع ما يُحتسب وحده، لكل عملة. المقيس وتجنب التكلفة والأثر المتتابع
    أرقام لا تُجمع في رقم واحد (Q-331). والساعات بلا مبلغ في ``hours_only``، لا في عملة.
    قيد يتجاوز حدّي المدة لا يُجزَّأ: يُعدّ في ``partial`` ولا يُجمع."""
    counted: dict[str, list[RoiEntry]] = {}
    hours: list[RoiEntry] = []
    left: dict[str, list[str]] = {"pending": [], "lapsed": [], "partial": []}
    for e, lost in entries:
        if e.status not in ("pending", "approved") or e.to_date < first or e.from_date > last:
            continue
        if e.status == "pending":
            left["pending"].append(str(e.id))
        elif lost:
            left["lapsed"].append(str(e.id))
        elif e.from_date < first or e.to_date > last:
            left["partial"].append(str(e.id))
        elif e.currency is None:
            hours.append(e)
        else:
            counted.setdefault(e.currency, []).append(e)
    return {
        "from": first.isoformat(), "to": last.isoformat(), "gross_ar": GROSS_AR,
        "currencies": [{**_currency(c, counted[c]), "net": net.total(counted[c], nets)}
                       for c in sorted(counted)],
        "hours_only": {"basis": "measured", "label_ar": HOURS_AR, "hours_saved": _sum_hours(hours),
                       "entry_ids": [str(e.id) for e in hours]} if hours else None,
        "not_counted": {k: len(v) for k, v in left.items()}, "not_counted_ids": left,
    }  # fmt: skip


def _currency(currency: str, entries: list[RoiEntry]) -> dict[str, Any]:
    found: dict[str, Any] = {"currency": currency}
    for kind in (DIRECT, AVOIDANCE, CASCADE):
        mine = [e for e in entries if e.kind == kind]
        found[kind] = {
            "basis": "measured" if kind == DIRECT else "estimated", "label_ar": LABEL_AR[kind],
            "amount": str(sum((e.amount or Decimal(0) for e in mine), Decimal("0.00"))),
            "entry_ids": [str(e.id) for e in mine],
        }  # fmt: skip
        if kind == DIRECT:
            found[kind]["hours_saved"] = _sum_hours(mine)
        if kind == AVOIDANCE:
            for bound in ("low", "high"):
                values = (getattr(e, bound) or Decimal(0) for e in mine)
                found[kind][bound] = str(sum(values, Decimal("0.00")))
    return found


def _sum_hours(entries: list[RoiEntry]) -> str:
    return str(sum((e.hours_saved or Decimal(0) for e in entries), Decimal("0.0000")))


def shares(e: RoiEntry, made: DecisionRecord) -> list[dict[str, Any]]:
    given = {c["key"]: c for c in e.request["contributors"]}
    return [{"key": s["player"], "name_ar": given[s["player"]]["name_ar"].strip(),
             "agent_id": given[s["player"]].get("agent_id"), "share": s["share"],
             "hours": s["hours"], "amount": s["amount"]}
            for s in made.output["shares"]]  # fmt: skip


def _text(value: object) -> str | None:
    return None if value is None else str(value)
