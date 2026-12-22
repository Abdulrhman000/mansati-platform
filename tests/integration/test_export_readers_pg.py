# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-117: الملفات المُصدَّرة تُفتح بقارئ المنصة نفسه (``read_text`` و ``read_tables``، قارئ الرفع
والاستيراد) لا بالكاتب ولا بفاحصه، ومحتواها ما في السجل."""

from __future__ import annotations

import re

import pytest

from app.integration.api import ImportLimits, read_tables, read_text
from app.reports.export import texts
from tests.integration.test_drafting_pg import world  # noqa: F401 - مثبّت
from tests.integration.test_evidence_pg import approved
from tests.integration.test_export_pg import (
    approved_draft,
    export,
    finding,
    report,
    standard,  # noqa: F401 - مثبّت
)
from tests.integration.test_gap_engine_pg import detect, kpi
from tests.proposed_contracts import export_contracts  # noqa: F401 - مثبّت

pytestmark = pytest.mark.usefixtures("export_contracts")
LIMITS = ImportLimits.from_defaults()
BIDI = re.compile("[\u200e\u200f\u2066-\u2069]")


def words(file):
    """أسطر الوثيقة كما يقرؤها مستورد الأطر، بلا علامات الاتجاه."""
    return [BIDI.sub("", t) for t in read_text(file.data, file.name, LIMITS).splitlines()]


def sheets(file):
    return {
        t.name: [[BIDI.sub("", c) for c in row] for row in t.rows]
        for t in read_tables(file.data, file.name, LIMITS)
    }


def test_the_drafts_file_opens_with_the_text_and_its_annex(database, world):
    item = kpi(database, world, {"2024": "82", "2025": "85"}, code="1.1.1")["evidence_id"]
    approved_draft(database, world)
    text = words(export(database, world))
    assert any("85" in t and "[EV-1]" in t for t in text)
    assert str(item) in text and texts.CLASSIFICATION in text
    title = world["nodes"]["1.1.1"].title_ar
    assert any(t.startswith("1.1.1") and title in t for t in text)
    assert not any("[[" in t for t in text)  # لا إشارة خام


def test_the_gap_workbook_opens_with_every_gap_and_counted_evidence(database, world):
    item = str(approved(database, world))
    view = detect(database, world)
    book = sheets(export(database, world, "gaps"))
    assert list(book) == [texts.SHEET_SUMMARY, texts.SHEET_GAPS, texts.SHEET_COVERAGE,
                          texts.SHEET_EVIDENCE]  # fmt: skip
    head, *rows = book[texts.SHEET_GAPS]
    assert head[:3] == ["معرّف الفجوة", "البند", "عنوان البند"]
    assert {r[0] for r in rows} == {g["id"] for g in view["gaps"]}
    assert {r[4] for r in rows} <= set(texts.SEVERITIES.values())
    assert [r[0] for r in book[texts.SHEET_EVIDENCE][1:]] == [item]
    totals = {r[0]: r[1] for r in book[texts.SHEET_SUMMARY] if len(r) > 1}
    assert totals["عدد الفجوات"] == str(len(view["gaps"]))  # قيمة المعادلة المحفوظة


def test_the_audit_report_opens_with_clause_titles_and_no_score(database, standard):
    item = standard["item"]
    file = report(database, standard, finding(item, statement_ar=f"غابت 7 سجلات [[EV:{item}]]"))
    text = words(file)
    node = standard["nodes"]["4.1"]
    at = text.index(f"4.1 {node.title_ar}")
    block = text[at : at + 17]  # العنوان وثمانية صفوف بعمودين
    for expected in ("B: ملاحظة فرعية", "غابت 7 سجلات [EV-1]", "لا مسؤول عن الوثيقة",
                     "وُثق السياق", "تعيين مسؤول للوثيقة", texts.OPEN):  # fmt: skip
        assert expected in block
    assert str(item) in text and not any("%" in t for t in text)
