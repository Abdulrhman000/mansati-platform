"""المستندات والجداول: البيانات الوصفية لـ PDF و OOXML، وصفوف CSV و XLSX (C19، T-016؛ DS-10.R021).

**حتمي:** من البايتات وحدها، فالملف نفسه يعطي البيانات نفسها. لا تقييم لمعادلة ولا تنفيذ
لماكرو (الماكرو مرفوض في الفحص)، ولا جلب لعلاقة خارجية: قيمة الخلية هي القيمة
المخزنة نصاً كما هي (``<v>``)، والتاريخ رقمه التسلسلي
كما خزنه Excel؛ تفسيره لسياق الاستيراد (T-101، T-104).

**PDF** في ``pdf.py`` بـ pypdf (T-016-cont، CR-002).
"""

from __future__ import annotations

import csv
import io
import posixpath
import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from typing import Any
from xml.etree.ElementTree import Element  # noqa: S405 - نوع فقط، التحليل في safety

from app.integration.port import FileRejected, ImportLimits
from app.integration.safety import Archive, parse_xml
from app.integration.sniff import DOCX, PPTX, XLSX, delimiter

_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG_REL = "http://schemas.openxmlformats.org/package/2006/relationships"
_CORE = {
    "title": "{http://purl.org/dc/elements/1.1/}title",
    "creator": "{http://purl.org/dc/elements/1.1/}creator",
    "last_modified_by": "{http://schemas.openxmlformats.org/package/2006/metadata/core-properties}"
    "lastModifiedBy",
    "created": "{http://purl.org/dc/terms/}created",
    "modified": "{http://purl.org/dc/terms/}modified",
}
_APP = "{http://schemas.openxmlformats.org/officeDocument/2006/extended-properties}"
_COUNTS = {DOCX: ("Pages", "Words"), PPTX: ("Slides",), XLSX: ()}
_FORMATS = {DOCX: "docx", XLSX: "xlsx", PPTX: "pptx"}
_CELL_REF = re.compile(r"^([A-Z]{1,3})\d+$")
_RANGE = re.compile(r"^'?([^!']+(?:''[^!']*)*)'?!(\$?[A-Z]{1,3}\$?\d+(?::\$?[A-Z]{1,3}\$?\d+)?)$")
_MAX_TEXT = 300


@dataclass(frozen=True)
class Table:
    name: str
    rows: tuple[tuple[str, ...], ...]


@dataclass(frozen=True)
class Cell:
    """قيمة الخلية المخزنة، ونص معادلتها إن كانت معادلة. النص بيانات: لا يُحسب ولا يُنفَّذ."""

    value: str | None
    formula: str | None = None


@dataclass(frozen=True)
class Book:
    """خلايا أوراق بعينها بعناوينها، لملف معروف البنية (T-203)."""

    sheets: tuple[str, ...]
    names: Mapping[str, tuple[str, str]]
    """النطاقات المسماة على مستوى المصنف: الورقة، والعنوان بلا ``$`` (``B24:B83``)."""
    cells: Mapping[str, Mapping[str, Cell]]


def _text(node: Element | None) -> str | None:
    if node is None or node.text is None:
        return None
    return node.text.strip()[:_MAX_TEXT] or None


def ooxml(media_type: str, archive: Archive, limits: ImportLimits) -> dict[str, Any]:
    meta: dict[str, Any] = {"kind": "document", "format": _FORMATS[media_type]}
    types = archive.read("[Content_Types].xml").lower()
    if b"macroenabled" in types or b"vbaproject" in types:
        raise FileRejected("macro_content")
    core = parse_xml(archive.read("docProps/core.xml"), limits) \
        if "docProps/core.xml" in archive else None  # fmt: skip
    for key, tag in _CORE.items():
        meta[key] = None if core is None else _text(core.find(tag))
    app = parse_xml(archive.read("docProps/app.xml"), limits) \
        if "docProps/app.xml" in archive else None  # fmt: skip
    for name in _COUNTS[media_type]:
        value = None if app is None else _text(app.find(_APP + name))
        meta[name.lower()] = int(value) if value and value.isdigit() else None
    if media_type == XLSX:
        sheets = [name for name, _ in _sheets(archive, limits)]
        meta.update(sheet_count=len(sheets), sheets=sheets)
    return meta


def _sheets(archive: Archive, limits: ImportLimits) -> list[tuple[str, str]]:
    """``(اسم الورقة، مسار جزئها)`` بترتيب المصنف."""
    book = parse_xml(archive.read("xl/workbook.xml"), limits)
    rels = parse_xml(archive.read("xl/_rels/workbook.xml.rels"), limits)
    relations = rels.iter(f"{{{_PKG_REL}}}Relationship")
    targets = {rel.get("Id"): rel.get("Target", "") for rel in relations}
    found = []
    for sheet in book.iter(f"{{{_MAIN}}}sheet"):
        target = targets.get(sheet.get(f"{{{_REL}}}id"))
        if target is None:
            raise FileRejected("malformed")
        path = target.lstrip("/") if target.startswith("/") else posixpath.join("xl", target)
        found.append((sheet.get("name", "")[:_MAX_TEXT], posixpath.normpath(path)))
    if len(found) > limits.max_sheets:
        raise FileRejected("table_limits")
    return found


def _column(ref: str | None, fallback: int) -> int:
    """عمود الخلية من مرجعها (``C7`` ← 2)، وبلا مرجع: العمود التالي لسابقتها."""
    match = _CELL_REF.match(ref or "")
    if match is None:
        return fallback
    index = 0
    for letter in match[1]:
        index = index * 26 + ord(letter) - 64
    return index - 1


def _cell_text(cell: Element, shared: list[str]) -> str:
    kind = cell.get("t", "n")
    if kind == "inlineStr":
        return "".join(t.text or "" for t in cell.iter(f"{{{_MAIN}}}t"))
    value = cell.find(f"{{{_MAIN}}}v")
    raw = "" if value is None or value.text is None else value.text
    if kind == "s":
        if not raw.isdigit() or int(raw) >= len(shared):
            raise FileRejected("malformed")
        return shared[int(raw)]
    return raw


def _checked(rows: list[tuple[str, ...]], limits: ImportLimits) -> tuple[tuple[str, ...], ...]:
    if len(rows) > limits.max_rows:
        raise FileRejected("table_limits")
    for row in rows:
        if len(row) > limits.max_columns or any(len(c) > limits.max_cell_chars for c in row):
            raise FileRejected("table_limits")
        if any("\x00" in c for c in row):  # sniff يفحص أول الملف وحده، والقاعدة ترفض NUL
            raise FileRejected("malformed")
    return tuple(rows)


def _shared(archive: Archive, limits: ImportLimits) -> list[str]:
    if "xl/sharedStrings.xml" not in archive:
        return []
    strings = parse_xml(archive.read("xl/sharedStrings.xml"), limits)
    return ["".join(t.text or "" for t in item.iter(f"{{{_MAIN}}}t"))
            for item in strings.iter(f"{{{_MAIN}}}si")]  # fmt: skip


def xlsx_book(archive: Archive, limits: ImportLimits, wanted: Collection[str]) -> Book:
    """الخلايا غير الفارغة في الأوراق المطلوبة وحدها، بالحدود نفسها. ورقة غائبة لا خلايا لها."""
    shared, found = _shared(archive, limits), _sheets(archive, limits)
    book = parse_xml(archive.read("xl/workbook.xml"), limits)
    names = {}
    for node in book.iter(f"{{{_MAIN}}}definedName"):
        match = _RANGE.match(node.text or "")
        if match is not None and node.get("localSheetId") is None:
            names[node.get("name", "")] = (match[1].replace("''", "'"),
                                           match[2].replace("$", ""))  # fmt: skip
    cells: dict[str, dict[str, Cell]] = {}
    for name, path in found:
        if name not in wanted:
            continue
        here: dict[str, Cell] = {}
        for count, row in enumerate(parse_xml(archive.read(path), limits).iter(f"{{{_MAIN}}}row")):
            if count >= limits.max_rows:
                raise FileRejected("table_limits")
            for cell in row.iter(f"{{{_MAIN}}}c"):
                ref = cell.get("r", "")
                if _CELL_REF.match(ref) is None or ref in here:
                    raise FileRejected("malformed")
                value = _cell_text(cell, shared)
                formula = cell.find(f"{{{_MAIN}}}f")
                if _column(ref, 0) >= limits.max_columns or len(value) > limits.max_cell_chars:
                    raise FileRejected("table_limits")
                if value.strip() or formula is not None:
                    here[ref] = Cell(value.strip() or None,
                                     None if formula is None else formula.text or "")  # fmt: skip
        cells[name] = here
    return Book(tuple(n for n, _ in found), names, cells)


def xlsx_tables(archive: Archive, limits: ImportLimits) -> list[Table]:
    shared = _shared(archive, limits)
    tables = []
    for name, path in _sheets(archive, limits):
        sheet = parse_xml(archive.read(path), limits)
        rows: list[tuple[str, ...]] = []
        for row in sheet.iter(f"{{{_MAIN}}}row"):
            if len(rows) >= limits.max_rows:
                raise FileRejected("table_limits")
            cells: dict[int, str] = {}
            column = -1
            for cell in row.iter(f"{{{_MAIN}}}c"):
                column = _column(cell.get("r"), column + 1)
                if column >= limits.max_columns:
                    raise FileRejected("table_limits")
                cells[column] = _cell_text(cell, shared)
            width = max(cells, default=-1) + 1
            rows.append(tuple(cells.get(i, "") for i in range(width)))
        tables.append(Table(name, _checked(rows, limits)))
    return tables


_WORD = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"


def docx_text(archive: Archive, limits: ImportLimits) -> str:
    """نص فقرات DOCX (``w:p`` ← سطر) كما هو، للاستخراج من وثيقة (T-104)؛ بلا تنسيق ولا كائنات."""
    body = parse_xml(archive.read("word/document.xml"), limits)
    lines = ("".join(t.text or "" for t in p.iter(f"{{{_WORD}}}t")).strip()
             for p in body.iter(f"{{{_WORD}}}p"))  # fmt: skip
    return "\n".join(line for line in lines if line)


def _decode(data: bytes) -> tuple[str, str]:
    """النص واسم الترميز كما في ``evidence-item`` 1.3.0 (``utf-8`` أو ``windows-1256``)."""
    try:
        return data.decode("utf-8-sig"), "utf-8"
    except UnicodeDecodeError:
        return data.decode("cp1256"), "windows-1256"


def decode_csv(data: bytes) -> str:
    """UTF-8 (بعلامة BOM أو بدونها) أولاً، وإن فشل فـ Windows-1256 احتياطاً حتمياً (Q-154): ملفات Excel
    العربية الحكومية. Windows-1256 يعرّف البايتات الـ 256 كلها، فلا رفض بالترميز. الترميز المكتشف
    يُسجل في ``encoding`` بشكل ``table`` (Q-176)."""
    return _decode(data)[0]


def csv_table(data: bytes, limits: ImportLimits) -> Table:
    return _csv_rows(decode_csv(data), limits)


def _csv_rows(text: str, limits: ImportLimits) -> Table:
    lines = text.splitlines()
    separator = delimiter(lines[0] if lines else "")
    reader = csv.reader(io.StringIO(text, newline=""), delimiter=separator)
    rows: list[tuple[str, ...]] = []
    try:
        for row in reader:
            if len(rows) >= limits.max_rows:
                raise FileRejected("table_limits")
            rows.append(tuple(row))
    except csv.Error:  # منها حقل أطول من csv.field_size_limit()
        raise FileRejected("table_limits") from None
    return Table("", _checked(rows, limits))


def csv_metadata(data: bytes, limits: ImportLimits) -> dict[str, Any]:
    text, encoding = _decode(data)
    table = _csv_rows(text, limits)
    columns = max((len(row) for row in table.rows), default=0)
    return {"kind": "table", "format": "csv", "rows": len(table.rows), "columns": columns,
            "encoding": encoding}  # fmt: skip
