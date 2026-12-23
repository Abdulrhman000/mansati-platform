"""كاتب DOCX عربي (C8، T-113؛ DS-12.R006): WordprocessingML من اليمين إلى اليسار.

كل فقرة ``w:bidi``، وكل جدول ``w:bidiVisual``، والمقطع العربي ``w:rtl``، والرقم أو الرمز اللاتيني
مقطع مستقل بلا ``w:rtl``. المرجع إلى دليل مقطع بنمط ``EvidenceRef`` نصه ``[EV-n]``؛ النمط هو ما
يعتمده الفاحص (``check``)، فنص يقلد شكل المرجع لا يُعد مرجعاً.
الخط مذكور بلا تضمين [افتراض]: لا ملف خط في المستودع.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from app.reports.export import ooxml
from app.reports.export.ooxml import OFFICE_RELS, clean, digits, split, text_el

W = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
MEDIA_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
FONT = "Arial"
REF_STYLE = "EvidenceRef"
NOTE_STYLE = "FigureRef"
"""حاشية رقم محسوب إلى صفه في درج الإثبات (T-207)."""
_TYPE = "application/vnd.openxmlformats-officedocument.wordprocessingml"
_WIDTH = 9638  # عرض النص في A4 بهامش 2 سم، بوحدة dxa
_COLOR = "1F3B33"


@dataclass(frozen=True)
class Ref:
    """مرجع إلى سطر في ملحق الأدلة."""

    label: str
    style: str = REF_STYLE


@dataclass(frozen=True)
class Text:
    """``verbatim``: رمز أو معرّف أو عنوان من السجل، لا تتغير أرقامه بإعداد المستأجر."""

    value: str
    verbatim: bool = True


Inline = Text | Ref


def _w(tag: str, attrs: dict[str, Any] | None = None, *children: Any) -> Any:
    return ooxml.el(W, tag, attrs, *children, prefix="w")


def _runs(items: Sequence[Inline], system: str) -> list[Any]:
    out = []
    for item in items:
        if isinstance(item, Ref):
            out.append(_w("r", None, _w("rPr", None, _w("rStyle", {"val": item.style})),
                          text_el(W, "t", f"[{item.label}]", "w")))  # fmt: skip
            continue
        value = clean(item.value)
        for part, ltr in split(value if item.verbatim else digits(value, system)):
            mark = None if ltr else _w("rPr", None, _w("rtl"))
            out.append(_w("r", None, mark, text_el(W, "t", part, "w")))
    return out


@dataclass
class Document:
    title: str
    classification: str
    digits: str = "western"
    body: list[Any] = field(default_factory=list)

    def paragraph(self, *items: Inline, style: str | None = None) -> None:
        self.body.append(self._paragraph(items, style))

    def _paragraph(self, items: Sequence[Inline], style: str | None = None) -> Any:
        named = None if style is None else _w("pStyle", {"val": style})
        return _w("p", None, _w("pPr", None, named, _w("bidi")), *_runs(items, self.digits))

    def table(
        self, rows: Sequence[Sequence[Sequence[Inline]]], widths: Sequence[int],
        header: bool = True,
    ) -> None:  # fmt: skip
        """``rows`` خلاياها قوائم مقاطع، و ``widths`` حصص الأعمدة. الصف الأول ترويسة تتكرر."""
        sizes = [_WIDTH * w // sum(widths) for w in widths]
        out = _w("tbl", None, _w("tblPr", None, _w("tblStyle", {"val": "Grid"}), _w("bidiVisual"),
                                 _w("tblW", {"w": sum(sizes), "type": "dxa"}),
                                 _w("tblLayout", {"type": "fixed"})),
                 _w("tblGrid", None, *(_w("gridCol", {"w": s}) for s in sizes)))  # fmt: skip
        for index, row in enumerate(rows):
            head = header and index == 0
            style = "TableHead" if head else "TableText"
            line = _w("tr", None, _w("trPr", None, _w("cantSplit"),
                                     _w("tblHeader") if head else None))  # fmt: skip
            for size, cell in zip(sizes, row, strict=True):
                line.append(_w("tc", None, _w("tcPr", None, _w("tcW", {"w": size, "type": "dxa"})),
                               self._paragraph(cell, style)))  # fmt: skip
            out.append(line)
        self.body += [out, self._paragraph(())]

    def save(self) -> bytes:
        section = _w(
            "sectPr", None,
            _reference("header", 2), _reference("footer", 3),
            _w("pgSz", {"w": 11906, "h": 16838}),
            _w("pgMar", {"top": 1134, "right": 1134, "bottom": 1134, "left": 1134,
                         "header": 567, "footer": 567, "gutter": 0}),
            _w("bidi"),
        )  # fmt: skip
        document = _w("document", None, _w("body", None, *self.body, section))
        page = _w("fldSimple", {"instr": "PAGE"}, _w("r", None, text_el(W, "t", "", "w")))
        footer = self._paragraph([Text(self.title)], "Footer")
        footer.append(_w("r", None, _w("rPr", None, _w("rtl")), text_el(W, "t", " · ", "w")))
        footer.append(page)
        parts = {
            "word/document.xml": ooxml.xml(document),
            "word/_rels/document.xml.rels": ooxml.relationships(
                [(f"{OFFICE_RELS}/styles", "styles.xml"),
                 (f"{OFFICE_RELS}/header", "header1.xml"),
                 (f"{OFFICE_RELS}/footer", "footer1.xml")]
            ),
            "word/styles.xml": ooxml.xml(_styles()),
            "word/header1.xml": ooxml.xml(
                _w("hdr", None, self._paragraph([Text(self.classification)], "Header"))),
            "word/footer1.xml": ooxml.xml(_w("ftr", None, footer)),
        }  # fmt: skip
        kinds = {"document": "document.main", "styles": "styles", "header1": "header",
                 "footer1": "footer"}  # fmt: skip
        overrides = {f"word/{n}.xml": f"{_TYPE}.{k}+xml" for n, k in kinds.items()}
        return ooxml.package(parts, overrides, "word/document.xml", self.title,
                             self.classification)  # fmt: skip


def _reference(kind: str, number: int) -> Any:
    return _w(f"{kind}Reference", {"type": "default", f"{{{OFFICE_RELS}}}id": f"rId{number}"})


def _style(
    name: str, size: int, *, kind: str = "paragraph", bold: bool = False, color: str | None = None,
    before: int = 0, after: int = 80, outline: int | None = None,
) -> Any:  # fmt: skip
    weight = [_w("b"), _w("bCs")] if bold else []
    run = _w("rPr", None, *weight, _w("color", {"val": color}) if color else None,
             _w("sz", {"val": size}), _w("szCs", {"val": size}))  # fmt: skip
    para = None
    if kind == "paragraph":
        para = _w("pPr", None, _w("keepNext") if outline is not None else None, _w("bidi"),
                  _w("spacing", {"before": before, "after": after}),
                  None if outline is None else _w("outlineLvl", {"val": outline}))  # fmt: skip
    label = {"Heading1": "heading 1", "Heading2": "heading 2"}.get(name, name)
    return _w("style", {"type": kind, "styleId": name}, _w("name", {"val": label}),
              _w("basedOn", {"val": "Normal"}) if kind == "paragraph" else None, para,
              run)  # fmt: skip


def _styles() -> Any:
    fonts = _w("rFonts", {"ascii": FONT, "hAnsi": FONT, "cs": FONT, "eastAsia": FONT})
    defaults = _w("docDefaults", None, _w("rPrDefault", None, _w(
        "rPr", None, fonts, _w("sz", {"val": 24}), _w("szCs", {"val": 24}),
        _w("lang", {"val": "en-US", "bidi": "ar-SA"}))),
        _w("pPrDefault", None, _w("pPr", None, _w("spacing", {"after": 120, "line": 300,
                                                              "lineRule": "auto"}))))  # fmt: skip
    normal = _w("style", {"type": "paragraph", "default": 1, "styleId": "Normal"},
                _w("name", {"val": "Normal"}), _w("pPr", None, _w("bidi")))  # fmt: skip
    borders = _w("tblBorders", None, *(
        _w(side, {"val": "single", "sz": 4, "space": 0, "color": "9AA8A2"})
        for side in ("top", "left", "bottom", "right", "insideH", "insideV")))  # fmt: skip
    margins = _w("tblCellMar", None, *(_w(side, {"w": 85, "type": "dxa"})
                                       for side in ("left", "right")))  # fmt: skip
    grid = _w("style", {"type": "table", "styleId": "Grid"}, _w("name", {"val": "Grid"}),
              _w("tblPr", None, borders, margins))  # fmt: skip
    return _w(
        "styles", None, defaults, normal,
        _style("Title", 40, bold=True, color=_COLOR, after=160),
        _style("Heading1", 32, bold=True, color=_COLOR, before=320, after=120, outline=0),
        _style("Heading2", 27, bold=True, color=_COLOR, before=200, after=80, outline=1),
        _style("Notice", 21, color="555555"),
        _style("TableText", 19, after=20), _style("TableHead", 19, bold=True, after=20),
        _style("Header", 19, bold=True, color="9C2F1F"), _style("Footer", 18, color="555555"),
        _style(REF_STYLE, 18, kind="character", color="2F6B57"),
        _style(NOTE_STYLE, 18, kind="character", color="2F6B57"), grid,
    )  # fmt: skip
