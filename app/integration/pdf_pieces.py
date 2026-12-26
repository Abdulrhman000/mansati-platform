"""قطع صفحة PDF بمواضعها وعرضها (T-407؛ DS-07.R011، DS-10.R015): ما يبني منه ``pdf_lines`` السطر.

يسلّم pypdf القطعة بموضع أولها فقط، ويجمع في القطعة الواحدة خلايا رُسمت بأوامر متباعدة: ``71`` ثم
``84`` إلى يساره يصيران ``7184``. هنا يُحسب موضع كل محرف من أوامر الرسم نفسها وعرضه من خط الملف (أو
العرض الافتراضي عند pypdf)، ثم تُقسم القطعة حيث يقفز الرسم إلى اليسار أو يترك فراغ خلية.

محرف لا يُطابق نص القطعة أو لا يُعرف عرضه (أمرا ``'`` و ``"``، وخط Type3): قطعته كما سلّمها pypdf،
بلا قسمة أو بلا عرض (``nan``)، فلا تُبنى عليها حدود خلايا.
"""

from __future__ import annotations

import math
import re
from collections import deque
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, NamedTuple

from pypdf.generic._font import Font

RTL = "\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufeff"
NUMERAL = "\u0660-\u0669\u06f0-\u06f9"
CELL_GAP = 0.7
"""أصغر فراغ بين خليتين، بحجم الخط `[تقدير]`: المسافة المعتادة نحو 0.25، وهوامش Word نحو 0.9."""
WORD_GAP = 0.1
"""أصغر فراغ بين كلمتين، بحجم الخط `[تقدير]`."""
HAS_RTL = re.compile(f"[{RTL}]")
_STRONG = re.compile("[^\x00-/:-@\u0660-\u066d\u06f0-\u06f9\u2000-\u206f\u20a0-\u21ff]")
"""ما يحدد اتجاه القطعة عند pypdf 7.2: كل ما ليس محايداً عنده. والأرقام العربية محايدة عنده."""
_WORD = re.compile(f"(?![{NUMERAL}])[{RTL}]")
_FORWARD = re.compile(f"[{NUMERAL}]|(?![{RTL}])[^\\W_]")
"""رقم أو حرف لاتيني."""
_MOVES = (b"BT", b"Td", b"TD", b"Tm", b"T*", b"cm", b"Q", b"Do", b"'", b'"')
_SHOW = (b"Tj", b"TJ")
_NAN = math.nan


@dataclass(frozen=True)
class Piece:
    text: str
    x: float
    """بداية أمر الرسم، وبها تُرتب القطع: لا تتأثر بخطأ في عرض الحروف."""
    y: float
    upright: bool
    rtl: bool
    """اتجاه pypdf عند القطعة: في اتجاه اليمين يضع كل محرف قبل ما سبقه، فالنص معكوس عن المرئي."""
    left: float = _NAN
    right: float = _NAN
    size: float = _NAN
    """حجم الخط بوحدة الصفحة."""
    word_gap: float = math.inf
    """أضيق فراغ بين كلمتين عربيتين داخل القطعة."""
    turn: tuple[int, int] = (0, 0)
    """موضع القطعة في نص pypdf بعد القسمة."""

    @property
    def visual(self) -> str:
        text = self.text.replace("\n", " ")
        return text[::-1] if self.rtl else text


class _Glyph(NamedTuple):
    text: str
    start: float
    left: float
    right: float
    size: float


@dataclass(frozen=True)
class _Show:
    """أمر رسم: نصوصه وإزاحاتها، ومصفوفته، وتباعد الحروف والكلمات والتمديد وقته."""

    parts: list[Any]
    matrix: list[float]
    moved: bool
    spacing: tuple[float, float, float]


class _Ruler:
    """محارف الصفحة بترتيب رسمها ومواضعها، تُستهلك بنص القطع كما يسلّمها pypdf."""

    def __init__(self) -> None:
        self._shows: deque[_Show] = deque()
        self._glyphs: deque[_Glyph] = deque()
        self._fonts: dict[int, tuple[Any, Font]] = {}
        self._spacing = (0.0, 0.0, 1.0)
        self._saved: list[tuple[float, float, float]] = []
        self._moved = True
        self._pen = self._start = 0.0
        self._last: _Glyph | None = None

    def see(self, operator: bytes, operands: Any, matrix: list[float]) -> None:
        first = operands[0] if operands else None
        if operator in _SHOW:
            parts = first if isinstance(first, list) else [first]
            self._shows.append(_Show(list(parts), matrix, self._moved, self._spacing))
            self._moved = False
        elif operator in (b"Tc", b"Tw", b"Tz") and isinstance(first, int | float):
            tc, tw, tz = self._spacing
            value = float(first)
            self._spacing = {b"Tc": (value, tw, tz), b"Tw": (tc, value, tz),
                             b"Tz": (tc, tw, value / 100)}[operator]  # fmt: skip
        elif operator == b"q":
            self._saved.append(self._spacing)
        elif operator == b"Q" and self._saved:
            self._spacing = self._saved.pop()
        self._moved = self._moved or operator in _MOVES

    def take(self, text: str, rtl: bool, font: Any, size: float) -> list[tuple[int, _Glyph]]:
        """محارف القطعة بترتيب رسمها، ومع كل منها موضع حدّه في النص. فارغ إن لم يطابقها النص."""
        found: list[tuple[int, _Glyph]] = []
        at, end = 0, len(text)
        while at < end:
            if text[end - 1 if rtl else at].isspace():
                at, end = (at, end - 1) if rtl else (at + 1, end)
                continue
            glyph = self._next(font, size)
            fits = text.endswith if rtl else text.startswith
            if glyph is None or not fits(glyph.text, at, end):
                self._shows.clear()
                self._glyphs.clear()
                self._moved = True
                return []
            at, end = (at, end - len(glyph.text)) if rtl else (at + len(glyph.text), end)
            found.append((end + len(glyph.text) if rtl else at - len(glyph.text), glyph))
        return found

    def _next(self, font: Any, size: float) -> _Glyph | None:
        while True:
            while self._glyphs:
                glyph = self._glyphs.popleft()
                if glyph.text.strip():
                    return glyph
            if not self._shows or font is None:
                return None
            self._draw(self._shows.popleft(), self._font(font), size)

    def _font(self, resource: Any) -> Font:
        if id(resource) not in self._fonts:
            self._fonts[id(resource)] = (resource, Font.from_font_resource(resource))
        return self._fonts[id(resource)][1]

    def _draw(self, show: _Show, font: Font, size: float) -> None:
        tc, tw, tz = show.spacing
        scale = tz * show.matrix[0]
        em = size * show.matrix[0] if size > 0 and font.sub_type != "Type3" else _NAN
        if show.moved:
            self._pen = self._start = show.matrix[4]
            self._last = None
        for part in show.parts:
            if isinstance(part, int | float):
                self._pen -= part / 1000 * size * scale
            elif isinstance(part, bytes):
                for text, width, is_space in _codes(font, part):
                    self._add(text, (width / 1000 * size + tc + tw * is_space) * scale, em)

    def _add(self, text: str, advance: float, em: float) -> None:
        last, left = self._last, self._pen + 0 * em  # em مجهول ← موضع مجهول
        self._pen += advance
        if text.strip():
            if last is not None and (left - last.right >= CELL_GAP * em
                                     or last.left - left >= CELL_GAP * em):  # fmt: skip
                self._start = left
            self._last = _Glyph(text, self._start, left, left + advance, em)
            self._glyphs.append(self._last)


def _codes(font: Font, data: bytes) -> Iterator[tuple[str, float, bool]]:
    """نص كل رمز كما يقرؤه pypdf، وعرضه بجزء من ألف، وهل يشمله تباعد الكلمات."""
    codes = ([(chr(b), font.encoding.get(b, chr(b)), b == 32) for b in data]
             if isinstance(font.encoding, dict)
             else [(c, c, False) for c in data.decode(font.encoding, "replace")])  # fmt: skip
    for raw, char, is_space in codes:
        width = float(font.space_width if raw == font.space_char else font.get_text_width(raw))
        for n, c in enumerate(char):
            text = str(font.character_map.get(c, c))
            if text.isdigit() and not 200 <= width <= 1200:  # عرض تالف في الملف
                width = 500.0
            yield text, width if n == 0 else 0.0, is_space and n == 0


class Collector:
    """قطع الصفحة بمواضعها. موضع القطعة أول أمر رسم ساهم فيها: pypdf يسلّم القطعة عند تغير الاتجاه
    بموضع الأمر التالي لا بموضعها."""

    def __init__(self) -> None:
        self.pieces: list[Piece] = []
        self._ruler = _Ruler()
        self._start: list[float] | None = None
        self._here: list[float] | None = None
        self._rtl = False
        self._count = 0

    def before(self, operator: Any, operands: Any, cm: list[float], tm: list[float]) -> None:
        self._here = matrix(tm, cm) if operator in _SHOW else None
        self._start = self._start or self._here
        self._ruler.see(operator, operands, self._here or [])

    def text(self, text: str, cm: list[float], tm: list[float], font: Any, size: Any) -> None:
        a, b, _, d, x, y = self._start or matrix(tm, cm)
        self._start = self._here
        if not text:
            return
        strong = _STRONG.search(text)
        if strong is not None:
            self._rtl = HAS_RTL.match(strong[0]) is not None
        elif not text.strip() and self.pieces:  # فراغ وحده لا يفتح سطراً
            x, y = self.pieces[-1].x, self.pieces[-1].y
        upright = a > 0 and d > 0 and abs(b) < 0.1 * a
        self._count += 1
        glyphs = self._ruler.take(text, self._rtl, font, float(size))
        if not upright or not glyphs:
            glyphs = [(len(text) if self._rtl else 0, _Glyph("", x, _NAN, _NAN, _NAN))]
        self.pieces += _split(text, self._rtl, glyphs, (x, y), upright, self._count)


def _split(text: str, rtl: bool, glyphs: list[tuple[int, _Glyph]], at: tuple[float, float],
           upright: bool, count: int) -> Iterator[Piece]:  # fmt: skip
    """القطعة، أو أجزاؤها بترتيب رسمها. ما رُسم إلى اليسار بلا فراغ خلية يُفصل إن جاور
    رقماً أو لاتينياً وحده، لأن نقاط الحروف ترجع كذلك. و ``x`` كما كان ما لم يبعد المحرف عنه."""
    ends: dict[float, float] = {}
    for _, g in glyphs:
        ends[g.start] = max(ends.get(g.start, g.right), g.right)
    groups: list[tuple[int, list[_Glyph]]] = []
    last = None
    for edge, glyph in glyphs:
        if last is None or _jump(last, glyph, ends[glyph.start]):
            groups.append((edge, []))
        groups[-1][1].append(glyph)
        last = glyph
    edges = [edge for edge, _ in groups[1:]]
    if rtl:
        spans = list(zip([*edges, 0], [len(text), *edges], strict=True))
    else:
        spans = list(zip([0, *edges], [*edges, len(text)], strict=True))
    for turn, ((lo, hi), (_, group)) in enumerate(zip(spans, groups, strict=True)):
        gaps = [q.left - p.right for p, q in zip(group, group[1:], strict=False)
                if _WORD.match(p.text) and _WORD.match(q.text)]  # fmt: skip
        first = group[0]
        near = turn == 0 and not abs(first.start - at[0]) >= CELL_GAP * first.size
        yield Piece(text[lo:hi], at[0] if near else first.start, at[1], upright, rtl,
                    min(g.left for g in group), max(g.right for g in group), first.size,
                    min((g for g in gaps if g >= WORD_GAP * first.size), default=math.inf),
                    (count, -turn if rtl else turn))  # fmt: skip


def _jump(last: _Glyph, now: _Glyph, end: float) -> bool:
    """``end`` نهاية الأمر الذي فيه ``now``."""
    cell = CELL_GAP * now.size
    if now.left - last.right >= cell or last.start - end >= cell:
        return True
    beside = _FORWARD.match(last.text) or _FORWARD.match(now.text)
    return now.start < last.start and beside is not None


def matrix(m: list[float], n: list[float]) -> list[float]:
    return [m[0] * n[0] + m[1] * n[2], m[0] * n[1] + m[1] * n[3],
            m[2] * n[0] + m[3] * n[2], m[2] * n[1] + m[3] * n[3],
            m[4] * n[0] + m[5] * n[2] + n[4], m[4] * n[1] + m[5] * n[3] + n[5]]  # fmt: skip
