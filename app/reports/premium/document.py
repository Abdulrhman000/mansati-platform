"""كتابة التقرير بأقسام C27 (T-207؛ DS-05.R008): الملخص حسب السجل، ثم أبرز الأرقام، ثم السياق
← الفجوة ← الدليل ← التوصية ← الأثر، ثم درج الإثبات، ثم ملحق الأدلة.
كل رقم يليه مرجع حاشيته ``[F-n]``."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.reports.export import texts
from app.reports.export.content import Annexed, Page, write_sections
from app.reports.export.docx import NOTE_STYLE, Inline, Ref, Text
from app.reports.premium.check import DRAWER_HEAD
from app.reports.premium.story import CardLink, Cell, Figure, Refs, Story, Table
from app.reports.premium.templates import Template

SUMMARY, KEY_FIGURES, DRAWER = "الملخص التنفيذي", "أبرز الأرقام", "درج الإثبات"
PROSE = "نص الملف المعتمد"
PROSE_FIGURES = "أرقام النص المعتمد يلي كل رقم منها مرجع دليله، ولا رقم محسوباً غيرها."
NO_FIGURES = "لا رقم بدليل معتمد يُعرض هنا."
DRAWER_NOTE = "الادعاء، ثم رقمه، ثم المحرك الذي حسبه، ثم سجل قراره، ثم أدلته في ملحق الأدلة."
CARDS = "بطاقات التبرير"
CARDS_NOTE = (
    "بطاقة كل اقتراح اعتمده إنسان: لماذا، وكيف يخدمك. تُضم بمرجعها وبصمة محتواها، وهي شرح للاقتراح "
    "وليست قراراً. كل رقم فيها يليه مرجع دليله."
)
NO_CARDS = "لا بطاقة اقتراح معتمد تُضم هنا."
LEFT_OUT = "بطاقات لم تُضم"
_FIELDS = {"direct", "hours", "net", "avoidance", "cascade", "covered", "coverage",
           "last_value"}  # fmt: skip
_EACH = {"covered", "coverage", "last_value"}
"""مفاتيح لا مجموع لها: لكل إطار أو مؤشر رقمه."""


@dataclass(frozen=True)
class ReportHeader:
    """ما يعرّف التقرير: الجهة والقالب والسجل. بواجهة ``content.Header``."""

    template: Template
    tenant: str
    digits: str
    register_ar: str
    details: Sequence[tuple[str, str]]
    references: Sequence[Mapping[str, Any]] = ()

    @property
    def heading(self) -> str:
        return f"{self.template.title_ar}: {self.tenant}"

    def rows(self) -> list[tuple[str, str]]:
        return [("الجهة", self.tenant), ("كُتب الملخص لـ", self.register_ar), *self.details,
                ("القالب", f"{self.template.id} v{self.template.version}"),
                ("التصنيف", texts.CLASSIFICATION)]  # fmt: skip


def recommendations(template: Template, story: Story) -> list[str]:
    codes = dict.fromkeys(m.code for m in story.missing)
    found = [template.recommendations[c] for c in codes if c in template.recommendations]
    return list(dict.fromkeys(found)) or [template.no_recommendation_ar]


def highlights(template: Template, story: Story, register: str) -> list[Figure]:
    """أرقام الملخص بترتيب القالب للسجل: الأول من كل مفتاح ووحدة، وهو المجموع حيث يوجد مجموع، وما لا
    مجموع له كله."""
    out: dict[tuple[str, str, str], Figure] = {}
    for key in template.summary[register]["figures"]:
        for f in story.figures:
            if f.key == key:
                out.setdefault((key, f.unit_ar, f.label if key in _EACH else ""), f)
    return list(out.values())


def build(
    header: ReportHeader, story: Story, register: str, annex: Mapping[str, Annexed]
) -> tuple[bytes, set[str]]:
    template = header.template
    page = Page(header, annex)
    page.opening([], template.notes_ar)
    page.heading(SUMMARY)
    page.out.paragraph(*page.record(template.summary[register]["text_ar"]))
    chosen = highlights(template, story, register)
    for f in chosen:
        page.out.paragraph(*page.record(f"{f.claim_ar} ({f.basis_ar})"), style="Heading2")
        page.out.paragraph(*_figure(f))
    without = NO_FIGURES if story.prose is None else PROSE_FIGURES
    if not chosen:
        page.note(without)
    whole = [f for f in story.figures if f.key in _FIELDS]
    if whole:
        page.heading(KEY_FIGURES)
        rows = [(f.claim_ar, f, f.basis_ar) for f in whole]
        _table(page, Table(("البيان", "الرقم", "أساسه"), rows, (5, 3, 2)))
    if story.prose is not None:
        page.heading(PROSE)
        page.note(texts.MODEL_NOTICE)
        page.note(texts.EVIDENCE_NOTICE)
        write_sections(page, story.prose.titles, story.prose.sections)
    for section in template.sections:
        page.heading(section["title_ar"])
        _section(page, header, story, section)
    if story.cards:
        _cards(page, story.cards)
    page.heading(DRAWER)
    page.note(DRAWER_NOTE)
    if story.figures:
        head = [page.record(h) for h in (DRAWER_HEAD, "الادعاء", "الرقم", "المحرك", "سجل القرار",
                                         "الدليل")]  # fmt: skip
        page.out.table([head, *(_drawer(page, f) for f in story.figures)], (7, 20, 16, 17, 25, 15))
    else:
        page.note(without)
    return page.closing()


def _section(page: Page, header: ReportHeader, story: Story, section: Mapping[str, str]) -> None:
    kind = section["id"]
    body: list[Table | Figure | str] = []
    filled = False
    if kind == "context":
        body, filled = [*story.context], bool(story.details)
    elif kind == "gap":
        body = [Table(("البند", "سبب غيابه"), [(m.about_ar, m.reason_ar) for m in story.missing],
                      (5, 5))] if story.missing else []  # fmt: skip
    elif kind == "evidence":
        body, filled = [*story.evidence], bool(story.figures)
    elif kind == "recommendation":
        body = [*story.awaiting, *recommendations(header.template, story)]
    else:
        body = [*story.effect]
    page.note(section["intro_ar"] if body or filled else section["empty_ar"])
    loose = [b for b in body if isinstance(b, Figure)]
    if loose:
        rows = [(f.claim_ar, f, f.basis_ar) for f in loose]
        _table(page, Table(("البيان", "الرقم", "أساسه"), rows, (5, 3, 2)))
    for item in body:
        if isinstance(item, Table):
            _table(page, item)
        elif isinstance(item, str):
            page.out.paragraph(*page.record(item))


def _cards(page: Page, links: Sequence[CardLink]) -> None:
    """نص البطاقة نص حر أمام الفاحص: رقمها يُقبل بدليله وحده، لا بحاشية محسوبة."""
    page.heading(CARDS)
    page.note(CARDS_NOTE if any(c.card for c in links) else NO_CARDS)
    for link in links:
        if link.card is None:
            continue
        card, sources = link.card, link.card["sources"]
        page.heading(link.proposal.title_ar, "Heading2")
        missing = " ".join(f"{m['message_ar']}." for m in card["missing"])
        rows = [("الاقتراح", page.prose(card["proposal_ar"])),
                ("لماذا", page.prose(card["why_ar"])),
                ("كيف يخدمك", page.prose(card["serves_you_ar"])),
                ("ما لم يُعرض فيها", page.record(missing)),
                ("مرجع البطاقة", page.record(f"{link.proposal.kind} {link.proposal.id}")),
                ("سجل القرار", page.record(sources["decision_record_id"])),
                ("بصمة البطاقة sha256", page.record(link.sha256)),
                ("الدليل", page.refs(sources["evidence_item_ids"]) or page.record(None)),
                ]  # fmt: skip
        page.out.table([[page.record(a), b] for a, b in rows], (2, 8), header=False)
    absent = list(dict.fromkeys((c.proposal.title_ar, c.reason_ar) for c in links if not c.card))
    if absent:
        page.heading(LEFT_OUT, "Heading2")
        _table(page, Table(("الاقتراح", "سبب غياب بطاقته"), absent, (5, 5)))


def _figure(f: Figure) -> list[Inline]:
    return [Text(f.shown, verbatim=False), Text(f" {f.unit_ar} "), Ref(f.label, NOTE_STYLE)]


def _cell(page: Page, cell: Cell) -> list[Inline]:
    if isinstance(cell, Refs):
        return page.refs(cell.ids)
    return _figure(cell) if isinstance(cell, Figure) else page.record(cell)


def _table(page: Page, table: Table) -> None:
    rows = [[page.record(h) for h in table.head]]
    rows += [[_cell(page, c) for c in row] for row in table.rows]
    page.out.table(rows, table.widths)


def _drawer(page: Page, f: Figure) -> list[list[Inline]]:
    records = " ".join(dict.fromkeys(str(t.record_id) for t in f.terms))
    return [page.record(f.label), page.record(f.claim_ar), _figure(f),
            page.record("، ".join(f.engines)), page.record(records),
            page.refs(f.evidence)]  # fmt: skip
