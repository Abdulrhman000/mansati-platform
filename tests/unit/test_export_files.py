"""T-113 بلا قاعدة بيانات: كاتبا DOCX و XLSX وفاحص الملف الناتج (C8؛ A1، DS-12.R006).
الاختبارات تفتح الملف وتقرأ XML نفسه."""

from __future__ import annotations

import io
import zipfile
from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from lxml import etree

from app.drafting.api import EvidenceFacts
from app.framework.api import NodeRef
from app.reports.export import content, texts
from app.reports.export.check import EVIDENCE_HEAD, FileCheck, read_xlsx
from app.reports.export.docx import Document, Ref, Text, W
from app.reports.export.ooxml import clean, digits, split
from app.reports.export.xlsx import (
    AFTER,
    BEFORE,
    MAX_CELL,
    Cell,
    CellTooLong,
    Count,
    Number,
    S,
    Sheet,
    Workbook,
    defuse,
    isolate,
)

TENANT = uuid4()
KPI, FILE = str(UUID(int=1)), str(UUID(int=2))
SHA = "a1" * 32
CITE = {"reference_id": "ref-x", "title_ar": "دليل عام", "edition": "2026", "page": None,
        "source_url": "https://example.org/x",
        "warnings": [{"code": "x", "message_ar": "الطبعة 2015 ملغاة"}]}  # fmt: skip
HEADER = content.Header("المسودات", "جهة 7", "إطار 2026", "FW-1", 3, False, "western", [CITE])


def w(tag):
    return f"{{{W}}}{tag}"


class Lookup:
    """أدلة معتمدة بقيمها: المؤشر 85، والملف بلا قيم مهيكلة."""

    def __init__(self, **status):
        self.status = status

    def facts(self, tenant_id, ids):
        assert tenant_id == TENANT
        rows = {KPI: frozenset({"85"}), FILE: None}
        return {UUID(i): EvidenceFacts(UUID(i), self.status.get("s", "approved"), v)
                for i, v in rows.items() if UUID(i) in set(ids)}  # fmt: skip


def node(code, parent=None, title=None):
    return NodeRef(uuid4(), UUID(int=9), "FW-1", UUID(int=8), 3, code, "subcriterion",
                   title or f"بند {code}", f"FW-1:{code[:1]}", (), (), parent)  # fmt: skip


def annex():
    return {KPI: content.Annexed(KPI, "مؤشر الرضا 2025", "2026-01-02", None, (FILE,)),
            FILE: content.Annexed(FILE, "تقرير", "2026-01-01", SHA)}  # fmt: skip


def section(code="1.1", text=f"## النتائج\n\nبلغ المؤشر 85% [[EV:{KPI}]] وفق ISO 9001 [[CL:C1]]."):
    return {"node_code": code, "text_ar": text, "evidence_item_ids": [FILE],
            "reviewed_at": datetime(2026, 12, 20, tzinfo=UTC)}  # fmt: skip


def build(text=None, header=HEADER, **kw):
    nodes = [node("1"), node("1.1", "1"), node("1.2", "1")]
    made = section() if text is None else section(text=text)
    return content.drafts(header, nodes, [made], kw.get("annex", annex()))


def part(data, name="word/document.xml"):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return etree.fromstring(archive.read(name))


def plain(node_):
    return "".join(t.text or "" for t in node_.iter(w("t")))


def rezip(data, name, change):
    """الملف نفسه بجزء معدّل: محاكاة خطأ في الكاتب."""
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as old, zipfile.ZipFile(out, "w") as new:
        for info in old.infolist():
            raw = old.read(info)
            if info.filename == name:
                changed = change(raw.decode())
                assert changed != raw.decode()
                raw = changed.encode()
            new.writestr(info, raw)
    return out.getvalue()


# --- النص ---


def test_text_is_split_by_direction_and_cleaned():
    assert split("بلغ 85% وفق ISO 9001 في 2025") == [
        ("بلغ ", False), ("85%", True), (" وفق ", False), ("ISO 9001", True), (" في ", False),
        ("2025", True)]  # fmt: skip
    assert [p for p, ltr in split("85 90") if ltr] == ["85", "90"]  # رقمان لا ينعكس ترتيبهما
    assert "".join(p for p, _ in split("أ (4.1)، -5 ب")) == "أ (4.1)، -5 ب"
    assert clean("أ\u202eب\u200f\x00\x1bج\u2067") == "أبج"


@pytest.mark.parametrize(("text", "western", "indic"), [
    ("بلغ ٨٥٫٥٪", "بلغ 85.5%", "بلغ ٨٥٫٥٪"),
    ("القيمة 1,200.5", "القيمة 1,200.5", "القيمة ١٬٢٠٠٫٥"),
    ("وفق ISO 9001:2026", "وفق ISO 9001:2026", "وفق ISO 9001:2026"),
    ("في 2026-12-22", "في 2026-12-22", "في ٢٠٢٦-١٢-٢٢"),
    ("في 11.12.2026", "في 11.12.2026", "في ١١.١٢.٢٠٢٦"),
])  # fmt: skip
def test_digits_follow_the_tenant_setting(text, western, indic):
    assert digits(text, "western") == western
    assert digits(text, "arabic_indic") == indic


# --- DOCX ---


def test_the_docx_is_right_to_left_everywhere():
    data, _ = build()
    for name in ("word/document.xml", "word/header1.xml", "word/footer1.xml"):
        for p in part(data, name).iter(w("p")):
            assert p.find(f"{w('pPr')}/{w('bidi')}") is not None
    document = part(data)
    assert all(t.find(f"{w('tblPr')}/{w('bidiVisual')}") is not None
               for t in document.iter(w("tbl")))  # fmt: skip
    assert document.find(f"{w('body')}/{w('sectPr')}/{w('bidi')}") is not None
    arabic = 0
    for run in document.iter(w("r")):
        text, rtl = plain(run), run.find(f"{w('rPr')}/{w('rtl')}") is not None
        has_arabic = any("\u0621" <= c <= "\u064a" for c in text)
        assert not (rtl and any(c.isdigit() or c.isascii() and c.isalpha() for c in text)), text
        assert rtl or not has_arabic, text
        arabic += has_arabic
    assert arabic > 5
    joined = plain(document)
    assert not any(c in joined for c in "\u200e\u200f\u202a\u202b\u202c\u202d\u202e\u2066\u2069")


def test_the_docx_marks_evidence_classification_and_references():
    data, known = build()
    document = part(data)
    lines = [plain(p) for p in document.iter(w("p"))]
    assert "بلغ المؤشر 85% [EV-1] وفق ISO 9001." in lines  # وسم الادعاء حُذف بمسافته
    assert f"{texts.CLAIM_EVIDENCE}[EV-2]" in lines  # دليل الادعاء ظاهر وإن لم يكن له رقم
    assert "1.2 بند 1.2" in lines and "1 بند 1" not in lines  # بند بلا مسودة، لا أصل البنود
    assert {KPI, FILE, SHA, "المصدر: EV-2", "https://example.org/x"} <= set(lines)
    assert "سري (confidential)" in plain(part(data, "word/header1.xml"))
    assert b"confidential" in etree.tostring(part(data, "docProps/core.xml"))
    assert texts.MODEL_NOTICE in lines and "الطبعة 2015 ملغاة" in lines
    assert not any("85" in k for k in known)  # نص المسودة ليس من المعرّفات
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        rels = [archive.read(n) for n in archive.namelist() if n.endswith(".rels")]
    assert not any(b"External" in r for r in rels)
    assert FileCheck(TENANT, Lookup(), known).docx(data) == []


def test_every_part_is_declared_and_related():
    book = Workbook("ع", "س", sheets=[Sheet("أ", (10,), [[Cell("ب", "head")]])])
    for data in (build()[0], book.save()):
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            names = set(archive.namelist())
            types = etree.fromstring(archive.read("[Content_Types].xml"))
            declared = {n.get("PartName")[1:] for n in types if n.get("PartName")}
            assert declared == {n for n in names if n.endswith(".xml")} - {"[Content_Types].xml"}
            for rel in (n for n in names if n.endswith(".rels")):
                base = rel.split("_rels/")[0]
                for r in etree.fromstring(archive.read(rel)):
                    assert base + r.get("Target") in names


def test_the_same_inputs_give_the_same_bytes():
    assert build()[0] == build()[0]
    with zipfile.ZipFile(io.BytesIO(build()[0])) as archive:
        assert {i.date_time for i in archive.infolist()} == {(1980, 1, 1, 0, 0, 0)}


def test_arabic_digits_change_prose_only():
    header = content.Header("م", "ج", "إ", "FW-1", 3, False, "arabic_indic")
    data, known = build(header=header)
    lines = [plain(p) for p in part(data).iter(w("p"))]
    assert any(line.startswith("بلغ المؤشر ٨٥٪ [EV-1]") for line in lines)
    assert SHA in lines and "2026-01-02" in lines
    assert FileCheck(TENANT, Lookup(), known).docx(data) == []


# --- A1 على الملف الناتج ---


def codes(problems):
    return {p.code for p in problems}


@pytest.mark.parametrize("text", [
    "بلغ المؤشر 85%.",  # بلا مرجع
    f"بلغ المؤشر 86% [[EV:{KPI}]].",  # قيمة لا تطابق دليلها
    "بلغ المؤشر 85% [EV-1].",  # نص يقلد شكل المرجع
])  # fmt: skip
def test_a_number_without_its_evidence_fails_the_file(text):
    data, known = build(text)
    problems = FileCheck(TENANT, Lookup(), known).docx(data)
    assert codes(problems) == {"number_without_evidence"}
    assert "بلغ المؤشر" in problems[0].as_dict()["text"]


def test_the_check_reads_the_file_not_the_inputs():
    data, known = build()
    check = FileCheck(TENANT, Lookup(), known)
    changed = rezip(data, "word/document.xml", lambda x: x.replace("85%", "95%"))
    assert codes(check.docx(changed)) == {"number_without_evidence"}
    lost = rezip(data, "word/document.xml", lambda x: x.replace("[EV-1]", "[EV-9]"))
    assert codes(check.docx(lost)) == {"unknown_evidence_ref", "number_without_evidence"}
    stray = rezip(data, "word/header1.xml", lambda x: x.replace("confidential", "secret 5"))
    assert codes(check.docx(stray)) == {"number_without_evidence"}


@pytest.mark.parametrize("status", ["suspended", "disputed", "superseded", "submitted"])
def test_annexed_evidence_must_still_be_usable(status):
    data, known = build()
    problems = FileCheck(TENANT, Lookup(s=status), known).docx(data)
    assert "evidence_not_approved" in codes(problems)


def test_an_unknown_ref_style_is_reported():
    document = Document("ع", "س")
    document.paragraph(Text("نص"), Ref("EV-4"))
    problems = FileCheck(TENANT, Lookup(), {"ع", "ع · "}).docx(document.save())
    assert codes(problems) == {"unknown_evidence_ref"}


# --- XLSX ---


def cells(data, number=1):
    return list(part(data, f"xl/worksheets/sheet{number}.xml").iter(f"{{{S}}}c"))


@pytest.mark.parametrize("text", ["=1+1", "+cmd", "-2", "@SUM(A1)", "\t=1", " =1", "＝1", "\n=A1"])
def test_formula_like_text_stays_text(text):
    data = Workbook("ع", "س", sheets=[Sheet("أ", (10,), [[Cell(text)]])]).save()
    [cell] = cells(data)
    assert cell.get("t") == "inlineStr" and cell.find(f"{{{S}}}f") is None
    assert "".join(cell.itertext()).startswith("'")
    assert read_xlsx(data)["أ"][0][0].text == text
    raw = rezip(data, "xl/worksheets/sheet1.xml", lambda x: x.replace(">'", ">"))
    assert "unsafe_cell" in codes(FileCheck(TENANT, Lookup(), {text}).xlsx(raw))


def test_plain_text_is_untouched_and_mixed_text_is_isolated():
    assert defuse("نص عادي") == "نص عادي"
    assert isolate("ISO 9001") == "ISO 9001" and isolate("نص") == "نص"
    assert isolate("وفق ISO 9001 فقط") == f"وفق {BEFORE}ISO 9001{AFTER} فقط"
    with pytest.raises(CellTooLong):
        Workbook("ع", "س", sheets=[Sheet("أ", (1,), [[Cell("ن" * (MAX_CELL + 1))]])]).save()


def view(**kw):
    leaf = {"code": "1.1", "coverage": "0.5000", "basis": "count", "evidence_item_ids": [FILE],
            "gaps": []}  # fmt: skip
    bare = {"code": "1.2", "coverage": "0.0000", "basis": "count", "evidence_item_ids": [],
            "gaps": []}  # fmt: skip
    top = {"code": "1", "coverage": None, "basis": "unweighted", "evidence_item_ids": [FILE],
           "gaps": [], "subcriteria": [leaf, bare]}  # fmt: skip
    return {"coverage": {"criteria": [top]}, "computed_at": "2026-12-20T09:00:00+00:00",
            "run_id": str(UUID(int=5)),
            "coverage_summary": {"covered_codes": ["1.1"], "uncovered_codes": ["1.2"]},
            **kw}  # fmt: skip


def gap(number, type_="missing_evidence", code="1.2", subject=None):
    return {"id": str(UUID(int=100 + number)), "node_code": code, "type": type_,
            "severity": "high", "violation": True, "period": "2024", "reason": None,
            "subject": subject, "evidence_item_ids": [], "suspended_evidence_ids": [],
            "decision_record_id": str(UUID(int=6))}  # fmt: skip


def workbook(digits_="western", places=None, shown=None):
    nodes = [node("1"), node("1.1", "1"), node("1.2", "1", "=HYPERLINK(1)")]
    header = content.Header("الفجوات", "جهة", "إطار", "FW-1", 3, True, digits_, [CITE])
    listed = [{"evidence": {"id": FILE, "subcriterion_id": str(nodes[1].id), "title_ar": "تقرير",
                            "kind": "file", "evidence_date": None, "file": {"sha256": SHA}}},
              {"evidence": {"id": KPI, "subcriterion_id": str(nodes[1].id), "title_ar": "@مؤشر",
                            "kind": "kpi_series", "evidence_date": "2026-01-01",
                            "file": None}}]  # fmt: skip
    places = [gap(1), gap(2), gap(3, "undocumented_practice", None, "sop:S-1")] if (
        places is None) else places  # fmt: skip
    weights = {"1.1": {**CITE, "page": 12}}
    return content.gaps(header, nodes, shown or view(), places, listed, {KPI: [FILE]}, weights)


def test_sheets_are_right_to_left_with_formula_totals():
    data, known = workbook()
    for number in range(1, 5):
        root = part(data, f"xl/worksheets/sheet{number}.xml")
        assert root.find(f"{{{S}}}sheetViews/{{{S}}}sheetView").get("rightToLeft") == "1"
        assert root.find(f"{{{S}}}sheetPr/{{{S}}}pageSetUpPr").get("fitToPage") == "1"
        assert "confidential" in root.find(f"{{{S}}}headerFooter/{{{S}}}oddHeader").text
    formulas = {}
    for row in read_xlsx(data)[texts.SHEET_SUMMARY]:
        if len(row) > 1 and row[1].formula:
            formulas[row[0].text] = (row[1].formula, row[1].raw)
    assert formulas["عدد الفجوات"] == ("COUNTA('الفجوات'!$A$2:$A$4)", "3")
    assert formulas["فجوات: متطلب بلا دليل معتمد"][1] == "2"
    assert (formulas["بنود مغطاة"][1], formulas["بنود غير مغطاة"][1]) == ("1", "1")
    assert formulas["أدلة معتمدة محتسبة"][1] == "2"
    assert "فجوات: خطر فوق الحد" not in formulas
    assert FileCheck(TENANT, Lookup(), known).xlsx(data) == []
    assert data == workbook()[0]


def test_coverage_shows_a_number_only_with_its_evidence():
    data, _ = workbook()
    rows = {r[0].text: r for r in read_xlsx(data)[texts.SHEET_COVERAGE]}
    assert rows["1.1"][3].number and Decimal(rows["1.1"][3].raw) == Decimal("0.5")
    assert rows["1.2"][3].text == texts.NO_EVIDENCE and rows["1"][3].text == texts.NOT_A_RATIO
    assert rows["1"][2].text == texts.UNMEASURED
    assert "الصفحة 12" in rows["1.1"][-1].text


def test_a_parent_with_a_number_is_not_called_unmeasured():
    """T-118: بند محسوب من بنوده كان «غير مقاس» وبجانبه نسبة، وأساسه «أوزان منشورة» ولو بلا مصدر."""
    shown = view()
    shown["coverage"]["criteria"][0].update(coverage="0.2500", basis="weighted")
    data, _ = workbook(shown=shown)
    row = {r[0].text: r for r in read_xlsx(data)[texts.SHEET_COVERAGE]}["1"]
    assert row[2].text == "محسوب من بنوده" and Decimal(row[3].raw) == Decimal("0.25")
    assert row[4].text == "أوزان الإطار"


def test_no_gaps_count_as_zero():
    data, known = workbook(places=[])
    counted = {r[0].text: r[1].raw for r in read_xlsx(data)[texts.SHEET_SUMMARY] if len(r) > 1}
    assert counted["عدد الفجوات"] == "0"
    assert FileCheck(TENANT, Lookup(), known).xlsx(data) == []


def test_number_format_follows_the_setting():
    styles = [etree.tostring(part(workbook(d)[0], "xl/styles.xml"))
              for d in ("western", "arabic_indic")]  # fmt: skip
    assert b"[$-2000401]" not in styles[0] and b"[$-2000401]0.00%" in styles[1]


def test_the_workbook_check_catches_writer_mistakes():
    data, known = workbook()
    check = FileCheck(TENANT, Lookup(), known)
    sheet = "xl/worksheets/sheet1.xml"
    assert codes(check.xlsx(rezip(data, sheet, lambda x: x.replace("<v>3</v>", "<v>4</v>")))) == {
        "formula_mismatch"}  # fmt: skip
    assert "formula_mismatch" in codes(check.xlsx(rezip(data, sheet, lambda x: x.replace(
        "COUNTA(", "SUM("))))  # fmt: skip
    book = Workbook("ع", "س", sheets=[Sheet("أ", (9, 9), [
        [Cell("القيمة", "head"), Cell(EVIDENCE_HEAD, "head")], [Number("0.5")],
        [Number("0.5"), Cell(FILE, "code")], [Cell("القيمة 7")],
        [Count("أ", 0)]])])  # fmt: skip
    found = [(p.code, p.where) for p in FileCheck(TENANT, Lookup(), ()).xlsx(book.save())]
    assert found == [("number_without_evidence", "أ!A2"), ("number_without_evidence", "القيمة 7")]
    assert "evidence_not_approved" in codes(
        FileCheck(TENANT, Lookup(s="draft"), known).xlsx(data))  # fmt: skip


# --- تقرير التدقيق ---


def finding(code, category, **kw):
    return {"clause_code": code, "category": category, "statement_ar": "لم يُوثق الإجراء",
            "evidence_item_ids": [FILE], "cause_ar": "غياب المسؤول", "correction_ar": "وُثق",
            "corrective_action_ar": "تعيين مسؤول", "due_on": "2027-01-15", "closed_on": None,
            **kw}  # fmt: skip


def clause(code, status):
    current = None if status is None else {"status": status, "status_ar": "مطبق جزئياً",
                                           "version_no": 1}  # fmt: skip
    return {"code": code, "title_ar": f"بند {code}", "assessment": current}


def test_the_audit_report_lists_findings_by_clause_without_a_score():
    clauses = [clause("4.1", "partial"), clause("7.5", "not_applied"), clause("10.2", None),
               clause("8", "applied")]  # fmt: skip
    found = [finding("10.2", "C"), finding("4.1", "B", closed_on="2026-12-01"),
             finding("4.1", "A")]  # fmt: skip
    data, known = content.audit_report(HEADER, clauses, found, "2026-12-22", annex())
    document = part(data)
    lines = [plain(p) for p in document.iter(w("p"))]
    order = [x for x in lines if x in ("4.1 بند 4.1", "10.2 بند 10.2")]
    assert order == ["4.1 بند 4.1", "4.1 بند 4.1", "10.2 بند 10.2"]
    grades = [x for x in lines if x.startswith(("A: ", "B: ", "C: "))]
    assert grades == ["A: ملاحظة رئيسية", "B: ملاحظة فرعية", "C: توصية"]
    assert {"2027-01-15", texts.OPEN, "2026-12-01", "[EV-2]"} <= set(lines)
    waiting = lines.index(texts.UNCLASSIFIED)
    assert "7.5 بند 7.5" in lines[waiting:] and "8 بند 8" not in lines
    assert "%" not in "".join(lines) and "٪" not in "".join(lines)
    assert FileCheck(TENANT, Lookup(), known).docx(data) == []


def test_an_audit_report_without_findings_says_so():
    data, _ = content.audit_report(HEADER, [clause("8", "applied")], [], "2026-12-22", {})
    joined = plain(part(data))
    assert "لا ملاحظات مسجلة" in joined and texts.UNCLASSIFIED not in joined
