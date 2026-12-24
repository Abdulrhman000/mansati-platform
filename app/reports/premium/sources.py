"""مادة القوالب التي تستند إلى الدفتر والفرز (C27، T-207؛ DS-07.R004، DS-07.R005): شهادة العائد،
وملخص الوفر الربعي، ومحفظة التصفير. كل قراءة بصلاحية قارئها في سياقها، ولا حساب هنا غير الجمع.

- الوفر المباشر وتجنب التكلفة والأثر المتتابع لا تُجمع معاً (Q-331)، ولا عملتان.
- الصافي حين يحسبه الدفتر لكل قيد في المجموع؛ وإلا يغيب بسببه (Q-337).
- رقم بلا دليل محتسب الآن لا يصير ``Figure``، بل ``Missing``.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.advisor.api import AdvisorService
from app.evidence.api import counted_items, period_bounds
from app.gap_engine.api import GapService
from app.identity.api import local_day
from app.measurement.api import LedgerService, figure_links
from app.policy.api import Subject
from app.register.api import path_labels
from app.register.cards import STEP
from app.reports.export.service import ExportInvalid, ExportRefused
from app.reports.premium.story import Figure, Proposal, Story, Table
from app.shared.tenancy import Connection
from app.zero_bureaucracy.api import (
    ApprovedWork,
    ProcedureNotFound,
    TriageService,
    approved_work,
    frozen_baseline,
)

MAX_ENTRIES = 200
_QUARTER = re.compile(r"[0-9]{4}-Q[1-4]")
Entry = Mapping[str, Any]
KINDS = {
    "direct_saving": ("direct", "وفر مباشر مقيس، قبل خصم تكلفة تشغيل النماذج", "output.amount"),
    "cost_avoidance": ("avoidance", "تجنب تكلفة، تقدير بوسيط موثّق", "output.amount"),
    "cascade": ("cascade", "أثر متتابع، تقدير", "output.total_downstream_impact"),
}
MEASURED = "مقيس"
STATE_AR = {
    "pending": "قيد ينتظر الاعتماد، فلا يُحتسب",
    "lapsed": "قيد معتمد توقف احتسابه: دليله أو مصدره لم يعد يُحتسب",
    "partial": "قيد يتجاوز حدود المدة، ولا يُجزَّأ",
}
FIGURE_AR = {
    "processing_minutes": ("مدة المعالجة", "دقيقة"),
    "waiting_minutes": ("مدة الانتظار", "دقيقة"),
    "repetitions": ("التكرار", "مرة"),
}
BASIS_AR = {
    "missing": ("not_recorded", "الرقم غير مسجل في خط الأساس"),
    "estimated": ("estimated", "الرقم تقدير وليس قياساً"),
}
UNPROVED = ("without_evidence", "الرقم بلا دليل معتمد يُحتسب الآن")


@dataclass(frozen=True)
class Sources:
    ledger: LedgerService
    triage: TriageService
    gaps: GapService
    advisor: AdvisorService


def certificate(src: Sources, conn: Connection, subject: Subject, entry_id: UUID) -> Story:
    """قيد واحد محتسب الآن، أُعيد حسابه من مدخلاته المحفوظة وطابق بصمته."""
    e = src.ledger.entry(conn, subject, entry_id)
    if not e["counts"]:
        items = [{"code": "lapsed", "message_ar": STATE_AR["lapsed"], "text": i}
                 for i in e["lapsed"]]  # fmt: skip
        raise ExportRefused("entry_not_counted", "الشهادة لقيد معتمد يُحتسب الآن وحده", items)
    if not src.ledger.verification(conn, subject, entry_id)["reproduced"]:
        raise ExportRefused("not_reproduced", "إعادة حساب القيد لم تعطِ بصمته المحفوظة")
    story = Story(subject_id=entry_id)
    story.details = [
        ("القيد", e["id"]), ("نوع القيد", e["kind_ar"]),
        ("الإجراء", procedure_of(conn, subject, e)), ("المدة", _span(e)),
        ("يوم الاعتماد", day_of(conn, subject, e["decided_at"])), ("أساس الرقم", e["label_ar"]),
    ]  # fmt: skip
    saving(story, [e], _name(conn, subject, e))
    _net_missing(story, conn, subject, [e])
    return story


def quarter(src: Sources, conn: Connection, subject: Subject, period: str, now: datetime) -> Story:
    if not _QUARTER.fullmatch(period):
        raise ExportInvalid("invalid_period", "الربع بصيغة 2026-Q1")
    return closed_period(src, conn, subject, ("الربع", period), now)


def closed_period(
    src: Sources, conn: Connection, subject: Subject, period: tuple[str, str], now: datetime
) -> Story:
    """وفر مدة انتهت بتوقيت الجهة: ما احتُسب فيها كاملاً، وما لم يُحتسب بسببه."""
    first, last = period_bounds(period[1])
    story, _ = closed(src, conn, subject, first, last, period[0], now)
    story.details.append(period)
    return story


def closed(
    src: Sources, conn: Connection, subject: Subject, first: date, last: date, label: str,
    now: datetime,
) -> tuple[Story, list[dict[str, Any]]]:  # fmt: skip
    """ما احتُسب كاملاً بين اليومين، وقيوده بدرج إثباتها."""
    if last >= local_day(conn, subject.tenant_id, now):
        raise ExportRefused("period_open", f"{label}: لم تنتهِ المدة بتوقيت الجهة")
    totals = src.ledger.summary(conn, subject, first, last)
    ids = [i for c in totals["currencies"] for k in KINDS for i in c[k]["entry_ids"]]
    ids += (totals["hours_only"] or {"entry_ids": []})["entry_ids"]
    entries = _details(src, conn, subject, ids)
    story = Story()
    story.details = [("المدة", f"{first.isoformat()} إلى {last.isoformat()}")]
    if entries:
        rows = [(e["kind_ar"], procedure_of(conn, subject, e), _span(e)) for e in entries]
        story.context.append(Table(("نوع القيد", "الإجراء", "المدة"), rows, (3, 4, 3)))
    saving(story, entries, f"مجموع قيود {label}")
    for e in _cards(src, conn, subject):
        if (state := _uncounted(e, first, last)) is not None:
            story.lacks(state, _name(conn, subject, e), STATE_AR[state])
    _net_missing(story, conn, subject, entries)
    return story, entries


def portfolio(src: Sources, conn: Connection, subject: Subject) -> Story:
    ranked = src.triage.portfolio(conn, subject)
    work = approved_work(conn, subject.tenant_id)
    order = [r["id"] for r in ranked["ranking"]]
    waiting = {r["id"] for r in ranked["unranked"]}
    counted = [e for e in _cards(src, conn, subject)
               if e["counts"] and e["kind"] == "direct_saving"]  # fmt: skip
    entries = _details(src, conn, subject, [e["id"] for e in counted])
    story = Story()
    story.details = [("سجل قرار الترتيب", ranked["decision_record_id"]),
                     ("يوم الترتيب", day_of(conn, subject, ranked["ranked_at"]))]  # fmt: skip
    rows, savings, labels = [], [], path_labels()
    for code in [c for c in order if c in work]:
        w = work[code]
        paths = "، ".join(dict.fromkeys(labels[s.path] for s in w.steps)) or "لا مسار معتمداً"
        rows.append((code, w.title_ar or code, paths))
    if rows:
        story.context.append(
            Table(("رمز الإجراء", "الإجراء", "المسارات المعتمدة"), rows, (2, 4, 4))
        )
        reason = "درجة محسوبة من مدخلات فرز لا يلزمها دليل معتمد، فيظهر الترتيب بلا رقم"
        story.lacks("score_without_evidence", "درجة ترتيب الإجراءات", reason)
    saving(story, entries, "مجموع القيود المحتسبة للإجراءات")
    for code in [*(c for c in order if c in work), *sorted(waiting & set(work))]:
        w = work[code]
        name = f"{code} {w.title_ar or ''}".strip()
        if code in waiting:
            story.lacks("unranked", name, "معايير ترتيب ناقصة، فلا موضع له في الترتيب")
        if not w.steps:
            story.lacks("no_approved_path", name, "لا مسار اعتمده إنسان لهذا الإجراء")
        elif not w.current:
            story.lacks("stale_baseline", name, "المسارات المعتمدة على خط أساس أقدم من المجمّد")
        _measured_steps(story, conn, src, subject, name, w)
        story.proposals += [
            Proposal(STEP, s.decision_id, f"{name}، الخطوة {s.step_no}: {labels[s.path]}")
            for s in w.steps] + [
            Proposal(STEP, i, f"{name}، الخطوة {no}: {labels[path]}", status)
            for i, no, path, status in w.unapproved]  # fmt: skip
        mine = [e for e in entries if e["procedure_id"] == str(w.procedure_id)]
        if mine:
            savings.append((name, mine))
        elif w.steps:
            story.lacks("no_counted_saving", name, "لا وفر محتسباً في الدفتر لهذا الإجراء")
    for name, mine in savings:
        saving(story, mine, name)
    _net_missing(story, conn, subject, entries)
    return story


# --- الدفتر ---


def saving(story: Story, entries: Sequence[Entry], name: str) -> None:
    """رقم لكل نوع وعملة، ورقم واحد للساعات. قائمة بلا قيد لا تعطي صفراً."""
    timed = [e for e in entries if e["kind"] == "direct_saving"]
    if timed:
        story.effect.append(story.figure(
            "hours", f"{name}: ساعات عمل موفرة", MEASURED, "ساعة", 4,
            [(e["proof"], "output.hours_saved", Decimal(e["hours_saved"])) for e in timed],
            _evidence(timed)))  # fmt: skip
    for currency in sorted({e["currency"] for e in entries if e["currency"]}):
        for kind, (key, label, path) in KINDS.items():
            mine = [e for e in entries if (e["kind"], e["currency"]) == (kind, currency)]
            if not mine:
                continue
            basis = "، ".join(dict.fromkeys(e["label_ar"] for e in mine))
            parts = [(key, label, "amount", path)]
            if kind == "cost_avoidance":
                parts += [("avoidance_low", "أدنى نطاق تجنب التكلفة", "low", "output.low"),
                          ("avoidance_high", "أعلى نطاق تجنب التكلفة", "high",
                           "output.high")]  # fmt: skip
            for name_key, claim, field, at in parts:
                story.effect.append(story.figure(
                    name_key, f"{name}: {claim}", basis, currency, 2,
                    [(e["proof"], at, Decimal(e[field])) for e in mine],
                    _evidence(mine)))  # fmt: skip
            if kind == "direct_saving" and all(e["net"]["amount"] is not None for e in mine):
                nets = [e["net"] for e in mine]
                label = "، و".join(dict.fromkeys(n["label_ar"] for n in nets))
                spent = [n for n in nets if n["no_model_statement_id"] is None]
                # الإقرار ليس قياساً لتكلفة، فلا تُعرض له تكلفة نماذج بصفر
                for name_key, claim, field, of in (
                    ("model_cost", "تكلفة تشغيل النماذج المربوطة", "model_cost", spent),
                    ("net", label, "amount", nets),
                ):
                    if of:
                        story.effect.append(story.figure(
                            name_key, f"{name}: {claim}", MEASURED, currency, 2,
                            [(n["proof"], f"output.{field}", Decimal(n[field])) for n in of],
                            [i for n in of for i in n["proof"]["output"]["evidence_item_ids"]],
                        ))  # fmt: skip


def _net_missing(
    story: Story, conn: Connection, subject: Subject, entries: Sequence[Entry]
) -> None:
    for e in entries:
        for lack in (e["net"] or {"missing": []})["missing"]:
            about = f"الصافي: {_name(conn, subject, e)}"
            story.lacks(lack["code"], about, lack["message_ar"])


def _details(
    src: Sources, conn: Connection, subject: Subject, ids: Sequence[str]
) -> list[dict[str, Any]]:
    if len(ids) > MAX_ENTRIES:
        raise ExportRefused("too_many_entries", "قيود أكثر من سعة التقرير، ولا يُحذف منها بصمت")
    return [src.ledger.entry(conn, subject, UUID(i)) for i in ids]


def _cards(src: Sources, conn: Connection, subject: Subject) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    while True:
        page = src.ledger.entries(conn, subject, offset=len(out))
        out += page["items"]
        if len(out) >= page["total"] or not page["items"]:
            return out


def _uncounted(e: Entry, first: date, last: date) -> str | None:
    start, end = date.fromisoformat(e["from"]), date.fromisoformat(e["to"])
    if e["status"] not in ("pending", "approved") or end < first or start > last:
        return None
    if e["status"] == "pending":
        return "pending"
    if e["lapsed"]:
        return "lapsed"
    return "partial" if start < first or end > last else None


def _evidence(entries: Sequence[Entry]) -> list[str]:
    return [i for e in entries for i in e["evidence_item_ids"]]


def procedure_of(conn: Connection, subject: Subject, e: Entry) -> str:
    if e["procedure_id"] is None:
        return "لا إجراء"
    found = frozen_baseline(conn, subject.tenant_id, UUID(e["procedure_id"]))
    return "إجراء بلا خط أساس" if found is None else f"{found['code']} {found['title_ar'] or ''}"


def _name(conn: Connection, subject: Subject, e: Entry) -> str:
    where = "" if e["procedure_id"] is None else f"، {procedure_of(conn, subject, e).strip()}"
    return f"{e['kind_ar']}{where}، {_span(e)}"


def _span(e: Entry) -> str:
    return f"{e['from']} إلى {e['to']}"


def day_of(conn: Connection, subject: Subject, moment: str) -> str:
    return local_day(conn, subject.tenant_id, datetime.fromisoformat(moment)).isoformat()


# --- المحفظة ---


def _measured_steps(
    story: Story, conn: Connection, src: Sources, subject: Subject, name: str, w: ApprovedWork
) -> None:
    """رقم خطوة معتمدة المسار: مقيس، وبدليل مربوط يُحتسب الآن، ومن مدخلات سجل الفرز."""
    if w.record_id is None:
        return
    links = figure_links(conn, w.procedure_id, w.version)
    counted = counted_items(conn, set(links.values()))
    system = Subject.for_system(subject.tenant_id, subject.license_state)
    made = src.triage.hub.get(conn, system, w.record_id)
    proof = {"decision_record_id": str(made.id), "engine_id": made.engine_id,
             "engine_version": made.engine_version}  # fmt: skip
    rows: list[tuple[str | Figure | None, ...]] = []
    for s in w.steps:
        cells: list[Figure | None] = []
        for metric, (label, unit) in FIGURE_AR.items():
            figure, link = s.figures[metric], links.get((s.step_no, metric))
            about = f"{name}، الخطوة {s.step_no}: {label}"
            lack = BASIS_AR.get(figure["basis"])
            if lack is None and (link is None or link not in counted):
                lack = UNPROVED
            if lack is not None:
                story.lacks(lack[0], about, lack[1])
                cells.append(None)
                continue
            path = f"inputs.steps.{s.index}.{metric}.value"
            value = Decimal(str(figure["value"]))
            cells.append(story.figure(metric, about, MEASURED, unit, 4, [(proof, path, value)],
                                      [str(link)]))  # fmt: skip
        if any(cells):
            rows.append((f"الخطوة {s.step_no}: {s.title_ar or 'بلا عنوان'}", *cells))
    if rows:
        head = (name, *(label for label, _ in FIGURE_AR.values()))
        story.effect.append(Table(head, rows, (4, 2, 2, 2)))


__all__ = ["ProcedureNotFound", "Sources", "certificate", "portfolio", "quarter"]
