"""كاتب XLSX عربي (C8، T-113): أوراق من اليمين إلى اليسار، ومجاميع بمعادلات، ونص لا يُنفَّذ.

- كل نص ``inlineStr`` فلا يُقرأ معادلة، وما بدأ بـ ``=`` أو ``+`` أو ``-`` أو ``@`` أو جدولة تسبقه
  ``'`` كي لا يصير معادلة إن حُفظ الملف CSV (``defuse``).
- المعادلات من هذا الكود وحده، وبصيغتين: ``COUNTA`` و ``COUNTIF`` على مدى في ورقة؛ والقيمة المخزنة
  معها يحسبها الكاتب ويعيد الفاحص حسابها من خلايا الملف.
- خلية يختلط فيها العربي برمز: الرمز بين علامتي LRM وخارجهما RLM، فيبقى الرمز سليماً وترتيب ما حوله
  عربياً. عوازل Unicode (LRI و PDI) لا يحترمها Excel ويرسمها مربعات ظاهرة.
- خلية الرمز وحده اتجاهها من اليسار.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

from app.reports.export import ooxml
from app.reports.export.ooxml import OFFICE_RELS, clean, split, text_el

S = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
FONT = "Arial"
MAX_CELL = 32767  # حد Excel لنص الخلية
BEFORE, AFTER = "\u200f\u200e", "\u200e\u200f"
_TYPE = "application/vnd.openxmlformats-officedocument.spreadsheetml"
_RISKY = ("=", "+", "-", "@", "\t", "\r", "＝", "＋", "－", "＠")
Style = Literal["text", "code", "head", "title", "ratio", "count"]
_STYLES: tuple[Style, ...] = ("text", "code", "head", "title", "ratio", "count")
_INDIC = "[$-2000401]"  # أرقام عربية هندية في تنسيق Excel [افتراض]


class CellTooLong(ValueError):  # noqa: N818 - رفض بقرار لا خطأ
    """نص لا تسعه خلية: لا يُقص بصمت."""


@dataclass(frozen=True)
class Cell:
    value: str
    style: Style = "text"


@dataclass(frozen=True)
class Number:
    """قيمة من محرك حتمي كما حسبها، نصاً عشرياً."""

    value: str
    style: Style = "ratio"


@dataclass(frozen=True)
class Count:
    """عدد خلايا مدى في ورقة: غير الفارغة، أو التي تساوي ``equals``."""

    sheet: str
    column: int
    equals: str | None = None


Value = Cell | Number | Count | None


@dataclass
class Sheet:
    name: str
    widths: Sequence[int]
    rows: list[Sequence[Value]] = field(default_factory=list)
    header: int | None = 1
    """رقم صف الترويسة المجمّد؛ ``None`` لورقة بلا ترويسة."""


def defuse(text: str) -> str:
    return f"'{text}" if text.lstrip(" \n").startswith(_RISKY) or text.startswith(_RISKY) else text


def isolate(text: str) -> str:
    parts = split(text)
    if len(parts) < 2:
        return text
    return "".join(f"{BEFORE}{part}{AFTER}" if ltr else part for part, ltr in parts)


def column(index: int) -> str:
    return chr(ord("A") + index)  # أقل من 26 عموداً في كل ورقة


def _s(tag: str, attrs: dict[str, Any] | None = None, *children: Any) -> Any:
    return ooxml.el(S, tag, attrs, *children)


@dataclass
class Workbook:
    title: str
    classification: str
    digits: str = "western"
    sheets: list[Sheet] = field(default_factory=list)

    def _counted(self, count: Count) -> tuple[str, int]:
        sheet = next(s for s in self.sheets if s.name == count.sheet)
        first = (sheet.header or 0) + 1
        last = max(first, len(sheet.rows))
        letter = column(count.column)
        area = f"'{sheet.name}'!${letter}${first}:${letter}${last}"
        cells = [r[count.column] for r in sheet.rows[first - 1 :]]
        if count.equals is None:
            return f"COUNTA({area})", sum(c is not None for c in cells)
        same = sum(isinstance(c, Cell) and c.value == count.equals for c in cells)
        return f'COUNTIF({area},"{count.equals}")', same

    def _cell(self, ref: str, value: Value) -> Any:
        if value is None:
            return None
        style = "count" if isinstance(value, Count) else value.style
        attrs = {"r": ref, "s": _STYLES.index(style) + 1}
        if isinstance(value, Count):
            formula, result = self._counted(value)
            return _s("c", attrs, _s("f", None, formula), _s("v", None, str(result)))
        if isinstance(value, Number):
            return _s("c", attrs, _s("v", None, value.value))
        text = defuse(clean(value.value))
        text = text if value.style == "code" else isolate(text)
        if len(text) > MAX_CELL:
            raise CellTooLong(ref)
        return _s("c", attrs | {"t": "inlineStr"}, _s("is", None, text_el(S, "t", text)))

    def _sheet(self, sheet: Sheet, active: bool) -> bytes:
        view = _s("sheetView", {"rightToLeft": 1, "workbookViewId": 0,
                                **({"tabSelected": 1} if active else {})})  # fmt: skip
        if sheet.header is not None:
            view.append(_s("pane", {"ySplit": sheet.header, "state": "frozen",
                                    "topLeftCell": f"A{sheet.header + 1}",
                                    "activePane": "bottomLeft"}))  # fmt: skip
        cols = _s("cols", None, *(_s("col", {"min": i, "max": i, "width": w, "customWidth": 1})
                                  for i, w in enumerate(sheet.widths, 1)))  # fmt: skip
        data = _s("sheetData")
        for number, row in enumerate(sheet.rows, 1):
            data.append(_s("row", {"r": number}, *(
                self._cell(f"{column(i)}{number}", v) for i, v in enumerate(row))))  # fmt: skip
        head = self.classification.replace("&", "&&")
        return ooxml.xml(_s(
            "worksheet", None, _s("sheetPr", None, _s("pageSetUpPr", {"fitToPage": 1})),
            _s("sheetViews", None, view), cols, data,
            _s("pageSetup", {"paperSize": 9, "orientation": "landscape", "fitToHeight": 0}),
            _s("headerFooter", None, _s("oddHeader", None, f"&C{head}")),
        ))  # fmt: skip

    def save(self) -> bytes:
        names = [f"sheet{i}.xml" for i in range(1, len(self.sheets) + 1)]
        listing = _s("sheets")
        for number, sheet in enumerate(self.sheets, 1):
            listing.append(_s("sheet", {"name": sheet.name, "sheetId": number,
                                        f"{{{OFFICE_RELS}}}id": f"rId{number}"}))  # fmt: skip
        book = _s("workbook", None, _s("bookViews", None, _s("workbookView", {"activeTab": 0})),
                  listing, _s("calcPr", {"calcId": 0, "fullCalcOnLoad": 1}))  # fmt: skip
        links = [(f"{OFFICE_RELS}/worksheet", f"worksheets/{n}") for n in names]
        parts = {
            "xl/workbook.xml": ooxml.xml(book),
            "xl/_rels/workbook.xml.rels": ooxml.relationships(
                [*links, (f"{OFFICE_RELS}/styles", "styles.xml")]),
            "xl/styles.xml": ooxml.xml(self._styles()),
            **{f"xl/worksheets/{n}": self._sheet(s, i == 0)
               for i, (n, s) in enumerate(zip(names, self.sheets, strict=True))},
        }  # fmt: skip
        overrides = {"xl/workbook.xml": f"{_TYPE}.sheet.main+xml",
                     "xl/styles.xml": f"{_TYPE}.styles+xml",
                     **{f"xl/worksheets/{n}": f"{_TYPE}.worksheet+xml" for n in names}}  # fmt: skip
        return ooxml.package(parts, overrides, "xl/workbook.xml", self.title,
                             self.classification)  # fmt: skip

    def _styles(self) -> Any:
        indic = _INDIC if self.digits == "arabic_indic" else ""

        def font(size: int, bold: bool = False) -> Any:
            return _s("font", None, _s("b") if bold else None, _s("sz", {"val": size}),
                      _s("name", {"val": FONT}))  # fmt: skip

        def fill(pattern: str, color: str | None = None) -> Any:
            inner = _s("patternFill", {"patternType": pattern},
                       _s("fgColor", {"rgb": color}) if color else None)  # fmt: skip
            return _s("fill", None, inner)

        def xf(number: int, font_id: int, order: int, fill_id: int = 0) -> Any:
            align = {"horizontal": "right", "vertical": "top", "wrapText": 1,
                     "readingOrder": order}  # fmt: skip
            return _s("xf", {"numFmtId": number, "fontId": font_id, "fillId": fill_id,
                             "borderId": 0, "xfId": 0, "applyAlignment": 1, "applyFont": 1,
                             "applyFill": 1, "applyNumberFormat": 1},
                      _s("alignment", align))  # fmt: skip

        plain = {"numFmtId": 0, "fontId": 0, "fillId": 0, "borderId": 0}
        # بترتيب ``_STYLES``: 1 يمين إلى يسار في readingOrder رقمها 2
        styles = [xf(49, 0, 2), xf(49, 0, 1), xf(49, 1, 2, 2), xf(49, 2, 2), xf(164, 0, 1),
                  xf(165, 0, 1)]  # fmt: skip
        return _s(
            "styleSheet", None,
            _s("numFmts", {"count": 2},
               _s("numFmt", {"numFmtId": 164, "formatCode": f"{indic}0.00%"}),
               _s("numFmt", {"numFmtId": 165, "formatCode": f"{indic}0"})),
            _s("fonts", {"count": 3}, font(11), font(11, bold=True), font(15, bold=True)),
            _s("fills", {"count": 3}, fill("none"), fill("gray125"), fill("solid", "FFDCE8E2")),
            _s("borders", {"count": 1}, _s("border", None, *(
                _s(side) for side in ("left", "right", "top", "bottom", "diagonal")))),
            _s("cellStyleXfs", {"count": 1}, _s("xf", plain)),
            _s("cellXfs", {"count": 1 + len(styles)}, _s("xf", {**plain, "xfId": 0}), *styles),
            _s("cellStyles", {"count": 1},
               _s("cellStyle", {"name": "Normal", "xfId": 0, "builtinId": 0})),
        )  # fmt: skip
