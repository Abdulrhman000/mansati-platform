"""مادة القوالب التي تستند إلى الفجوات والمقترحات والمسودات (C27، T-207-cont؛ DS-07.R005): الجاهزية
لكل إطار، وتقرير القيادة الشهري، وتقرير الإنذار المبكر، وملف الترشح.

- **الجاهزية** من آخر تشغيل مسجل للفجوات وسجل قراره وحدهما: عدد بنود، وتغطية متطلبات الأدلة حين ينشر
  المصدر أوزانه، بوسمهما القائم. ليست درجة ولا توقعاً لنتيجة جائزة. وبنود أيزو بلا وزن ولا نسبة
  (Q-308). إطار بلا تشغيل، أو تغير ما حُسب به، يُسمى ناقصاً.
- **المقترحات** المفتوحة كما في الصندوق، بلا تنفيذ (C23). وأرقام الإنذار من سجل محركه.
- **الملف** من مسودات اعتمدها إنسان وحدها، بقاعدة التصدير نفسها (Q-295).
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.evidence.api import period_bounds
from app.framework.api import PublishedFramework, published_frameworks
from app.gap_engine.api import GapNotFound
from app.policy.api import Resource, Subject, require
from app.register.cards import PROPOSAL
from app.reports.export import texts
from app.reports.export.content import leaves
from app.reports.export.service import ExportInvalid, ExportRefused, ExportService
from app.reports.premium.sources import Sources, closed_period, day_of
from app.reports.premium.story import Figure, Proposal, Prose, Story, Table
from app.shared.tenancy import Connection

ISO = "iso_standard"
AWARDS = ("award", "internal_award", "star_rating")
COUNT_BASIS = "عدد بنود لا درجة، ولا توقع لنتيجة جائزة"
RATIO_BASIS = "نسبة أدلة محسوبة، وليست درجة في جائزة"
LACKS = {
    "no_framework": "لا جائزة ولا معيار أيزو له نسخة منشورة",
    "gaps_not_computed": "لم تُحسب فجوات هذا الإطار بعد، فلا سجل يُبنى عليه",
    "gaps_outdated": "تغيّر ما حُسبت به الفجوات بعد آخر حساب لها",
    "no_requirements": "لا متطلب أدلة مسجلاً على بنود هذا الإطار، فلا بند يُقاس",
    "readiness_without_evidence": "لا دليل معتمداً في آخر حساب، فلا رقم يُعرض",
    "no_published_weights": "لم ينشر مصدر الإطار أوزاناً لكل المستويات، فلا نسبة كلية موزونة",
    "not_observed": "إنذار مفتوح لم يعد ملحوظاً في آخر حساب",
    "no_draft": "لا نص معتمد لهذا البند على النسخة المنشورة من الإطار",
}
UNIT_AR = {"percent": "%", "count": "عدد", "days": "يوم", "hours": "ساعة", "currency": "وحدة نقدية",
           "score": "درجة", "ratio": "نسبة"}  # fmt: skip
PAGE = 200
_MONTH = re.compile(r"[0-9]{4}-(?:0[1-9]|1[0-2])")
_RANK = {"high": 0, "medium": 1, "low": 2, None: 3}


def _lacks(story: Story, code: str, about: str) -> None:
    story.lacks(code, about, LACKS[code])


# --- الجاهزية ---


def _runs(
    src: Sources, conn: Connection, subject: Subject, story: Story, found: Iterable[Any]
) -> list[tuple[PublishedFramework, dict[str, Any]]]:
    """آخر تشغيل لكل إطار إن وصف الحال الآن كاملاً. غيره يُسمى ناقصاً بسببه."""
    out = []
    for fw in found:
        try:
            view = src.gaps.latest(conn, subject, fw.id)
        except GapNotFound:
            _lacks(story, "gaps_not_computed", fw.name_ar)
            continue
        if view["stale"] or view["partial"] or (view["suspension"] or {}).get("outdated"):
            _lacks(story, "gaps_outdated", fw.name_ar)
            continue
        out.append((fw, view))
    return out


def _published(conn: Connection, subject: Subject) -> list[PublishedFramework]:
    require(subject, "framework.read", Resource("framework", subject.tenant_id))
    return published_frameworks(conn)


def readiness(src: Sources, conn: Connection, subject: Subject, story: Story) -> None:
    """أرقام كل جائزة ومعيار أيزو منشور، من سجل ``coverage.weighted`` لآخر تشغيل."""
    mine = [f for f in _published(conn, subject) if f.framework_type in (*AWARDS, ISO)]
    if not mine:
        _lacks(story, "no_framework", "الجاهزية للجوائز والأيزو")
    for fw, view in _runs(src, conn, subject, story, mine):
        proof, record = _record(src, conn, subject, view["coverage"]["decision_record_id"])
        output, evidence = record["output"], record["output"]["evidence_item_ids"]
        if not output["measured_criteria"]:
            _lacks(story, "no_requirements", fw.name_ar)
            continue
        if not evidence:
            _lacks(story, "readiness_without_evidence", fw.name_ar)
            continue
        about = f"{fw.name_ar}، حُسبت في {day_of(conn, subject, view['computed_at'])}"
        shown = [("covered", "البنود المستوفاة كل متطلبات أدلتها", "covered_criteria"),
                 ("measured", "البنود المقيسة التي لها متطلبات أدلة",
                  "measured_criteria")]  # fmt: skip
        for key, claim, field in shown:
            story.context.append(story.figure(
                key, f"{claim}: {about}", COUNT_BASIS, "بند", 0,
                [(proof, f"output.{field}", Decimal(output[field]))], evidence))  # fmt: skip
        if fw.framework_type == ISO:
            continue
        if output["coverage"] is None:
            _lacks(story, "no_published_weights", f"نسبة تغطية متطلبات الأدلة: {fw.name_ar}")
            continue
        story.context.append(story.figure(
            "coverage", f"تغطية متطلبات الأدلة: {about}", RATIO_BASIS, "%", 1,
            [(proof, "output.coverage", Decimal(str(output["coverage"])))], evidence,
            factor=100))  # fmt: skip


def _record(
    src: Sources, conn: Connection, subject: Subject, record_id: str
) -> tuple[dict[str, str], Mapping[str, Any]]:
    system = Subject.for_system(subject.tenant_id, subject.license_state)
    made = src.gaps.hub.get(conn, system, UUID(record_id))
    return {"decision_record_id": str(made.id), "engine_id": made.engine_id,
            "engine_version": made.engine_version}, made.explain()  # fmt: skip


# --- المقترحات ---


def _open(src: Sources, conn: Connection, subject: Subject, **where: str) -> list[dict[str, Any]]:
    """كل المقترحات التي تنتظر قراراً، المفتوح ثم المؤجل."""
    return _boxed(src, conn, subject, ("open", "deferred"), **where)


def _accepted(
    src: Sources, conn: Connection, subject: Subject, day_from: str = "", day_to: str = "9",
    **where: str,
) -> list[Proposal]:  # fmt: skip
    """ما قبله إنسان بين اليومين، وما زال ملحوظاً أو يُسمى بسببه."""
    out = []
    for p in _boxed(src, conn, subject, ("accepted",), **where):
        decided = day_of(conn, subject, p["decisions"][-1]["decided_at"])
        if day_from <= decided <= day_to:
            barred = "not_observed" if p["still_observed"] is False else None
            out.append(Proposal(PROPOSAL, UUID(p["id"]), _titled(p), barred))
    return out


def _titled(p: Mapping[str, Any]) -> str:
    return f"{p['title_ar']}، {p['node_code'] or 'الإطار كله'}"


def _boxed(
    src: Sources, conn: Connection, subject: Subject, statuses: Iterable[str], **where: str
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for status in statuses:
        done, total = 0, 1
        while done < total:
            page = src.advisor.proposals(conn, subject, {"status": status, **where}, PAGE, done)
            out += page["items"]
            done, total = done + PAGE, page["total"]
    return out


def _await(story: Story, proposals: Iterable[Mapping[str, Any]]) -> None:
    """المقترح الواحد يُذكر مرة ببنوده كلها، والأشد أولاً. بلا عدد: العدد رقم يلزمه دليل."""
    grouped: dict[tuple[Any, str, str], list[str]] = {}
    for p in sorted(proposals, key=lambda p: _RANK[p["severity"]]):
        codes = grouped.setdefault((p["severity"], p["title_ar"], p["action_ar"]), [])
        codes.append(p["node_code"] or "الإطار كله")
    rows = [
        (title, texts.SEVERITIES.get(severity, "بلا شدة"), "، ".join(dict.fromkeys(codes)), action)
        for (severity, title, action), codes in grouped.items()
    ]
    if rows:
        head = ("المقترح", "الشدة", "البنود", "الإجراء المقترح")
        story.awaiting.append(Table(head, rows, (4, 1, 2, 4)))


def month(src: Sources, conn: Connection, subject: Subject, period: str, now: datetime) -> Story:
    if not _MONTH.fullmatch(period):
        raise ExportInvalid("invalid_period", "الشهر بصيغة 2026-03")
    story = closed_period(src, conn, subject, ("الشهر", period), now)
    readiness(src, conn, subject, story)
    waiting = _open(src, conn, subject)
    _await(story, waiting)
    first, last = period_bounds(period)
    story.proposals = [
        *_accepted(src, conn, subject, first.isoformat(), last.isoformat()),
        *(Proposal(PROPOSAL, UUID(p["id"]), _titled(p), p["status"]) for p in waiting)]  # fmt: skip
    return story


def warnings(src: Sources, conn: Connection, subject: Subject, now: datetime) -> Story:
    """الإنذارات المفتوحة التي ما زالت ملحوظة، على أطر حُسبت فجواتها ولم يتغير ما حُسبت به: دليل توقف
    احتسابه يجعل الحساب قديماً، فيغيب إطاره كله باسمه."""
    story = Story()
    runs = _runs(src, conn, subject, story, _published(conn, subject))
    story.details = [("يوم التقرير", day_of(conn, subject, now.isoformat()))]
    if runs:
        rows = [(fw.name_ar, day_of(conn, subject, view["computed_at"])) for fw, view in runs]
        story.context.append(Table(("الإطار", "يوم آخر حساب"), rows, (7, 3)))
    current = {str(fw.id) for fw, _ in runs}
    shown = []
    table: list[tuple[str | Figure, ...]] = []
    for p in _open(src, conn, subject, kind="early_warning"):
        if p["framework_id"] not in current:
            continue
        [item] = p["evidence_item_ids"]
        got = src.gaps.evidence.get(conn, subject, UUID(item))
        name = got["evidence"]["title_ar"]
        if not p["still_observed"]:
            _lacks(story, "not_observed", name)
            continue
        shown.append(p)
        table.append(_warned(src, conn, subject, story, p, name, got["kpi_series"]["unit"]))
    if table:
        head = ("المؤشر", "أول الفترة", "قيمتها", "آخر الفترة", "قيمتها", "المستهدف")
        story.effect.append(Table(head, table, (4, 2, 2, 2, 2, 2)))
    _await(story, shown)
    accepted = _accepted(src, conn, subject, kind="early_warning")
    story.proposals = [
        *accepted,
        *(Proposal(PROPOSAL, UUID(p["id"]), _titled(p), p["status"]) for p in shown),
    ]
    return story


def _warned(
    src: Sources, conn: Connection, subject: Subject, story: Story, p: Mapping[str, Any],
    name: str, unit: str,
) -> tuple[str | Figure, ...]:  # fmt: skip
    """صف المؤشر: ثلاثة أرقام من سجل الإنذار نفسه، بفتراتها. قيم السلسلة تُقفل بإرسال دليلها."""
    proof, record = _record(src, conn, subject, p["decision_record_id"])
    found = record["output"]["warnings"]
    index = next(i for i, w in enumerate(found) if w["id"] == p["subject_id"])
    first, last = found[index]["first"], found[index]["last"]

    def figure(key: str, claim: str, path: str, value: Any) -> Figure:
        return story.figure(
            key, f"{name}: {claim}", "مسجل في سلسلة المؤشر المعتمدة", UNIT_AR[unit], 6,
            [(proof, f"output.warnings.{index}.{path}", Decimal(str(value)))],
            p["evidence_item_ids"])  # fmt: skip

    return (
        name,
        first["period"],
        figure("first_value", f"قيمته في {first['period']}", "first.value", first["value"]),
        last["period"],
        figure("last_value", f"قيمته في {last['period']}", "last.value", last["value"]),
        figure("target", "المستهدف", "target", found[index]["target"]),
    )


# --- ملف الترشح ---


def submission(
    exports: ExportService, conn: Connection, subject: Subject, framework_id: UUID,
    draft_ids: list[UUID] | None, document_type: str,
) -> Story:  # fmt: skip
    scope = exports.scope(conn, subject, framework_id, "")
    if scope.nodes[0].framework_type not in AWARDS:
        raise ExportRefused("not_an_award", "ملف الترشح لإطار جائزة وحده")
    sections = exports.approved_sections(conn, subject, framework_id, draft_ids, document_type)
    head = scope.header
    story = Story(subject_id=framework_id)
    story.details = [("الإطار", head.framework), ("رمز الإطار", head.code),
                     ("نسخة الإطار", str(head.version_no))]  # fmt: skip
    titles = {n.code: n.title_ar for n in scope.nodes}
    story.prose = Prose(titles, sections, head.references)
    written = {s["node_code"] for s in sections}
    for node in leaves(scope.nodes):
        if node.code not in written:
            _lacks(story, "no_draft", f"{node.code} {node.title_ar}")
    return story
