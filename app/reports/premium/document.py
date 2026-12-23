"""كتابة التقرير بأقسام C27 (T-207؛ DS-05.R008): الملخص حسب السجل، ثم أبرز الأرقام، ثم السياق
← الفجوة ← الدليل ← التوصية ← الأثر، ثم درج الإثبات، ثم ملحق الأدلة.
كل رقم يليه مرجع حاشيته ``[F-n]``."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from app.reports.export import texts
from app.reports.export.content import Annexed, Page
from app.reports.export.docx import NOTE_STYLE, Inline, Ref, Text
from app.reports.premium.check import DRAWER_HEAD
from app.reports.premium.story import Cell, Figure, Story, Table
from app.reports.premium.templates import Template

SUMMARY, KEY_FIGURES, DRAWER = "الملخص التنفيذي", "أبرز الأرقام", "درج الإثبات"
NO_FIGURES = "لا رقم بدليل معتمد يُعرض هنا."
DRAWER_NOTE = "الادعاء، ثم رقمه، ثم المحرك الذي حسبه، ثم سجل قراره، ثم أدلته في ملحق الأدلة."
_FIELDS = {"direct", "hours", "net", "avoidance", "cascade"}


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
    """أرقام الملخص بترتيب القالب للسجل: الأول من كل مفتاح ووحدة، وهو المجموع حيث يوجد مجموع."""
    out: dict[tuple[str, str], Figure] = {}
    for key in template.summary[register]["figures"]:
        for f in story.figures:
            if f.key == key:
                out.setdefault((key, f.unit_ar), f)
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
    if not chosen:
        page.note(NO_FIGURES)
    whole = [f for f in story.figures if f.key in _FIELDS]
    if whole:
        page.heading(KEY_FIGURES)
        rows = [(f.claim_ar, f, f.basis_ar) for f in whole]
        _table(page, Table(("البيان", "الرقم", "أساسه"), rows, (5, 3, 2)))
    for section in template.sections:
        page.heading(section["title_ar"])
        _section(page, header, story, section)
    page.heading(DRAWER)
    page.note(DRAWER_NOTE)
    if story.figures:
        head = [page.record(h) for h in (DRAWER_HEAD, "الادعاء", "الرقم", "المحرك", "سجل القرار",
                                         "الدليل")]  # fmt: skip
        page.out.table([head, *(_drawer(page, f) for f in story.figures)], (7, 20, 16, 17, 25, 15))
    else:
        page.note(NO_FIGURES)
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
        filled = bool(story.figures)
    elif kind == "recommendation":
        body = [*recommendations(header.template, story)]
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


def _figure(f: Figure) -> list[Inline]:
    return [Text(f.shown, verbatim=False), Text(f" {f.unit_ar} "), Ref(f.label, NOTE_STYLE)]


def _cell(page: Page, cell: Cell) -> list[Inline]:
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
