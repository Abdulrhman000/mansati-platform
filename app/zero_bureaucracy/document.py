"""وثيقة الإجراء بنسخة واحدة (C25، T-201؛ عقد ``procedure`` المقترح): كل رقم بوسمه.

**قاعدة العرض (B-05):** لا رقم بلا ``basis`` و ``label_ar``. والمجموع يأخذ أضعف ما فيه: مقيس إن كانت
كل أجزائه مقيسة، وتقدير بأدنى ثقة إن كان فيها تقدير، وناقص بلا رقم إن غاب جزء واحد.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from decimal import Decimal
from typing import Any

from app.shared.contracts import load_schema
from app.zero_bureaucracy.content import (
    BASIS_AR,
    CONFIDENCE_AR,
    METHOD_AR,
    PERFORMER_AR,
    RECORD_AR,
    STEP_METRICS,
    STEP_TYPE_AR,
    UNIT_AR,
    UNSPECIFIED,
    VOLUME,
    Figure,
    Step,
    rounded,
)

_RANK = ("low", "medium", "high")
MINUTES = ("processing_minutes", "waiting_minutes")


def _plain(value: Decimal) -> int | float:
    return int(value) if value == value.to_integral_value() else float(value)


def _tag(basis: str, confidence: str | None) -> dict[str, Any]:
    label = BASIS_AR[basis] + ("" if confidence is None else f"، {CONFIDENCE_AR[confidence]}")
    return {"basis": basis, "confidence": confidence, "label_ar": label}


def figure(metric: str, f: Figure | None) -> dict[str, Any]:
    if f is None or f.value is None:
        return {"value": None, "unit_ar": UNIT_AR[metric], **_tag("missing", None)}
    doc = {"value": _plain(f.value), "unit_ar": UNIT_AR[metric], **_tag(f.basis, f.confidence),
           "source_ar": f.source_ar}  # fmt: skip
    if f.method is not None:
        doc |= {"method": f.method, "method_ar": METHOD_AR[f.method]}
    if f.inputs is not None:
        doc["inputs"] = dict(f.inputs)
        if "records" in f.inputs:
            doc["method_ar"] = f"{METHOD_AR['observed_count']}: {RECORD_AR[f.inputs['records']]}"
    return doc


def _weakest(figures: Iterable[Figure | None]) -> tuple[str, str | None]:
    """أساس مجموعة أرقام وثقتها: أضعف ما فيها."""
    known = list(figures)
    if not known or any(f is None for f in known):
        return "missing", None
    present = [f for f in known if f is not None]
    basis = "measured" if all(f.basis == "measured" for f in present) else "estimated"
    return basis, min((f.confidence or "low" for f in present), key=_RANK.index)


def _total(steps: tuple[Step, ...], metric: str) -> dict[str, Any]:
    """دقائق المعاملة الواحدة: مجموع (الزمن × التكرار) على الخطوات."""
    parts = [(s, s.figures.get(metric), s.figures.get("repetitions")) for s in steps]
    basis, confidence = _weakest(f for _, a, b in parts for f in (a, b))
    missing = [s.step_no for s, a, b in parts if a is None or b is None]
    value = None
    if basis != "missing":
        value = _plain(rounded(sum((a.value * b.value for _, a, b in parts
                                    if a and b and a.value is not None and b.value is not None),
                                   Decimal(0))))  # fmt: skip
    return {"value": value, "unit_ar": "دقيقة لكل معاملة", **_tag(basis, confidence),
            "missing_steps": missing}  # fmt: skip


def _count(steps: tuple[Step, ...], name: str) -> dict[str, Any]:
    """عدد المتطلبات المحصورة، والخطوات التي لم تُحصر فيها: العدد ناقص ما دامت القائمة غير فارغة."""
    lists = [(s.step_no, getattr(s, name)) for s in steps]
    return {"count": sum(len(v) for _, v in lists if v is not None),
            "unrecorded_steps": [no for no, v in lists if v is None]}  # fmt: skip


def body(
    code: str, title_ar: str | None, unit_id: str, sop_id: str | None, steps: tuple[Step, ...],
    volume: Figure | None, titles: Mapping[int, str],
) -> dict[str, Any]:  # fmt: skip
    """محتوى النسخة وحده، بلا حالتها. ``performer`` بعد ضم ``procedure`` 1.1.0."""
    performer = performer_wired()
    docs = []
    for s in steps:
        figures = {m: s.figures.get(m) for m in STEP_METRICS}
        docs.append({
            "step_no": s.step_no, "title_ar": s.title_ar or titles.get(s.step_no),
            "step_type": s.step_type,
            "step_type_ar": None if s.step_type is None else STEP_TYPE_AR[s.step_type],
            **({"performer": s.performer, "performer_ar": PERFORMER_AR[s.performer]}
               if performer else {}),
            **{n: None if (v := getattr(s, n)) is None else [dict(i) for i in v]
               for n in ("documents", "approvals", "data_fields")},
            **{m: figure(m, f) for m, f in figures.items()},
            "data_confidence": _tag(*_weakest(figures.values())),
        })  # fmt: skip
    return {
        "code": code, "title_ar": title_ar, "unit_id": unit_id, "sop_id": sop_id,
        VOLUME: figure(VOLUME, volume), "steps": docs,
        "totals": {"steps": len(steps), **{f"{m}_per_transaction": _total(steps, m)
                                           for m in MINUTES},
                   **{n: _count(steps, n) for n in ("documents", "approvals", "data_fields")}},
    }  # fmt: skip


def performer_wired() -> bool:
    """هل يضم عقد ``procedure`` المطبَّق حقل المنفذ (1.1.0)؟"""
    return "performer" in load_schema("procedure")["$defs"]["step"]["properties"]


def digest(
    code: str, title_ar: str, unit_id: str, sop_id: str | None, steps: tuple[Step, ...],
    volume: Figure | None, titles: Mapping[int, str],
) -> str:  # fmt: skip
    """بصمة ما أُدخل وحده: لا وسم ولا مجموع محسوب، فلا تتغير بتغير صياغة العرض. المنفذ يدخلها حين
    يُحدد وحده، فبصمة ما حُفظ قبل إضافته تبقى كما هي."""

    def raw(f: Figure | None) -> list[Any] | None:
        return None if f is None else [str(f.value), f.basis, f.confidence, f.method, f.source_ar,
                                       f.inputs]  # fmt: skip

    rows = [
        [s.step_no, s.title_ar or titles.get(s.step_no), s.step_type, s.documents, s.approvals,
         s.data_fields, *(raw(s.figures.get(m)) for m in STEP_METRICS),
         *([] if s.performer == UNSPECIFIED else [s.performer])]
        for s in steps
    ]  # fmt: skip
    facts = [code, title_ar, unit_id, sop_id, raw(volume), rows]
    return json_digest(facts)


def json_digest(value: Any) -> str:
    text = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
