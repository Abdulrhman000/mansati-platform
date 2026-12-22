"""الترتيب المنطقي لأسطر PDF العربية (T-120-cont؛ DS-07.R011، DS-10.R015).

يعيد pypdf قطع السطر المرئي من اليسار إلى اليمين، فيصل السطر العربي وأرقامه وأقواسه في غير موضعها:
``): الهدف`` ثم ``2`` ثم ``( `` ثم ``المادة`` بدل ``المادة (2): الهدف``، وقد يُقرأ رقم مع بند غيره.
هنا تُرتب القطع بمواضعها، بلا نموذج ولا تخمين كلمات:

- صفحة بلا حرف عربي، وسطر بلا حرف عربي، ونص مدوّر: كما يعيدها pypdf حرفياً.
- السطر قطع **متتالية** على الارتفاع نفسه، فيبقى ترتيب الأعمدة والفقرات كما في الملف.
- السطر العربي يُبنى مرئياً من اليسار ثم يُعكس، ويبقى اللاتيني والرقم من أول حرف فيه إلى آخره
  بترتيبه. والرقم بالأرقام العربية (٢٠٢٦) يُرسم من اليسار كذلك، ويعكسه pypdf، فيُعاد.
- **الأمان:** إن اختلفت محارف الصفحة عن محارف pypdf (بلا الفراغ) يُعاد نص pypdf كما هو.
- بعد الفحص: مسافات الوصل بين القطع، والأقواس المكتوبة معكوسة في سطر كل أقواسه معكوسة، وتنوين
  داخل «لا» في وسط الكلمة (خلل خط).

حدود معروفة: مدى بشرطة (2020-2025) وخلايا أرقام متجاورة في سطر عربي تبقى من اليسار إلى اليمين كما
رُسمت.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass
from typing import Any

from pypdf import PageObject

_LETTER = "\u0620-\u064a\u066e-\u06d3\u06fa-\u06ff\ufb50-\ufdff\ufe70-\ufefc"
_RTL = "\u0590-\u08ff\ufb1d-\ufdff\ufe70-\ufeff"
_NUMERAL = "\u0660-\u0669\u06f0-\u06f9"
_ARABIC = re.compile(f"[{_LETTER}]")
_HAS_RTL = re.compile(f"[{_RTL}]")
_STRONG = re.compile("[^\x00-/:-@\u0660-\u066d\u06f0-\u06f9\u2000-\u206f\u20a0-\u21ff]")
"""ما يحدد اتجاه القطعة عند pypdf 7.1: كل ما ليس محايداً عنده. والأرقام العربية محايدة عنده."""
_LATIN = re.compile(rf"(?:(?![{_RTL}])[^\W_])+%?")
"""كلمة لاتينية أو رقم بالأرقام الغربية. و ``%`` الملاصقة بعد الرقم منه."""
_GLUED_AFTER = re.compile(rf"[{_LETTER}]{{2}}(?![{_RTL}])[^\W_]")
_GLUED_BEFORE = re.compile(rf"(?![{_RTL}])[^\W_][{_LETTER}]{{2}}")
_NUMBER = re.compile(f"[{_NUMERAL}](?:[.,/:\u066b\u066c]?[{_NUMERAL}])+")
_TANWEEN = re.compile(f"(?<=ل)\u064b(?=[اأإآ][{_LETTER}])")
_OPEN, _CLOSE = "([{«", ")]}»"
_PAIR = dict(zip(_OPEN, _CLOSE, strict=True))
_SWAP = str.maketrans(_OPEN + _CLOSE, _CLOSE + _OPEN)
_BRACKETS = re.compile(r"[()\[\]{}«»]")
_EMPTY_PAIR = re.compile(r"[(\[{«]\s*[)\]}»]")
_AFTER_OPEN = re.compile(r"(?:(?<=([^\s(\[{«]))|(?<![^\s(\[{«]))([(\[{«])\s+(?=\S)")
_BEFORE_CLOSE = re.compile(r"\s+([)\]}»])(?=(\w)?)")
_SAME_LINE = 2.0
"""أقصى فرق ارتفاع بين قطع السطر الواحد، بوحدة الصفحة (1/72 بوصة)."""
_SHOW = (b"Tj", b"TJ")


@dataclass(frozen=True)
class _Piece:
    text: str
    x: float
    y: float
    upright: bool
    rtl: bool
    """اتجاه pypdf عند القطعة: في اتجاه اليمين يضع كل محرف قبل ما سبقه، فالنص معكوس عن المرئي."""

    @property
    def visual(self) -> str:
        text = self.text.replace("\n", " ")
        return text[::-1] if self.rtl else text


class _Collector:
    """قطع الصفحة بمواضع بدايتها. موضع القطعة أول أمر رسم ساهم فيها: pypdf يسلّم القطعة عند تغير
    الاتجاه بموضع الأمر التالي لا بموضعها."""

    def __init__(self) -> None:
        self.pieces: list[_Piece] = []
        self._start: list[float] | None = None
        self._here: list[float] | None = None
        self._rtl = False

    def before(self, operator: Any, _operands: Any, cm: list[float], tm: list[float]) -> None:
        self._here = _matrix(tm, cm) if operator in _SHOW else None
        self._start = self._start or self._here

    def text(self, text: str, cm: list[float], tm: list[float], _font: Any, _size: Any) -> None:
        a, b, _, d, x, y = self._start or _matrix(tm, cm)
        self._start = self._here
        if not text:
            return
        strong = _STRONG.search(text)
        if strong is not None:
            self._rtl = _HAS_RTL.match(strong[0]) is not None
        elif not text.strip() and self.pieces:  # فراغ وحده لا يفتح سطراً
            x, y = self.pieces[-1].x, self.pieces[-1].y
        self.pieces.append(_Piece(text, x, y, a > 0 and d > 0 and abs(b) < 0.1 * a, self._rtl))


def _matrix(m: list[float], n: list[float]) -> list[float]:
    return [m[0] * n[0] + m[1] * n[2], m[0] * n[1] + m[1] * n[3],
            m[2] * n[0] + m[3] * n[2], m[2] * n[1] + m[3] * n[3],
            m[4] * n[0] + m[5] * n[2] + n[4], m[4] * n[1] + m[5] * n[3] + n[5]]  # fmt: skip


def page_text(page: PageObject) -> str:
    """نص الصفحة بأسطرها العربية في ترتيبها المنطقي، أو نص pypdf كما هو."""
    plain = page.extract_text()
    if _ARABIC.search(plain) is None:
        return plain
    seen = _Collector()
    page.extract_text(visitor_operand_before=seen.before, visitor_text=seen.text)
    lines = [(_logical(g), True) if _is_arabic(g) else ("".join(p.text for p in g), False)
             for g in _lines(seen.pieces)]  # fmt: skip
    if _characters("".join(t for t, _ in lines)) != _characters(plain):
        return plain
    out = ""
    for text, arabic in lines:
        if arabic:
            out += ("\n" if out and not out.endswith("\n") else "") + _polished(text) + "\n"
        else:
            out += text
    return out if plain.endswith("\n") else out.removesuffix("\n")


def _characters(text: str) -> Counter[str]:
    return Counter("".join(text.split()))


def _lines(pieces: list[_Piece]) -> list[list[_Piece]]:
    found: list[list[_Piece]] = []
    for p in pieces:
        first = found[-1][0] if found else None
        if first and first.upright and p.upright and abs(first.y - p.y) <= _SAME_LINE:
            found[-1].append(p)
        else:
            found.append([p])
    return found


def _is_arabic(line: list[_Piece]) -> bool:
    return line[0].upright and any(_ARABIC.search(p.text) for p in line)


def _logical(line: list[_Piece]) -> str:
    """السطر المرئي من اليسار، ثم معكوساً، مع بقاء مقاطع اللاتيني والأرقام بترتيبها."""
    visual, last = "", None
    for p in sorted(line, key=lambda p: p.x):  # الفرز ثابت: المتساوي بترتيب وروده
        if last is not None and last.x != p.x and _glued(visual[-2:], p.visual[:2]):
            visual += " "
        visual += p.visual
        last = p
    out, at = [], 0
    for start, end in _forward_runs(visual):
        out += [visual[at:start][::-1], visual[start:end]]
        at = end
    out.append(visual[at:][::-1])
    text = "".join(reversed(out))
    return " ".join(_NUMBER.sub(lambda m: m[0][::-1], text).split())


def _glued(left: str, right: str) -> bool:
    """كلمة عربية من حرفين فأكثر يلاصقها رقم أو حرف لاتيني من قطعة أخرى. «س86» ليست كذلك."""
    edge = left + right
    return (
        len(left) == 2
        and _GLUED_AFTER.match(edge) is not None
        or (len(right) == 2 and _GLUED_BEFORE.match(edge[len(left) - 1 :]) is not None)
    )


def _forward_runs(visual: str) -> list[tuple[int, int]]:
    """مقاطع اللاتيني والأرقام: من أول كلمة إلى آخر كلمة لا عربي بينهما. وإن كان بينهما قوس لا يكتمل
    من اليسار قُسم المقطع عند الأقواس: ``)3( )2(`` رقمان لا مقطع واحد."""
    groups: list[list[tuple[int, int]]] = []
    for word in _LATIN.finditer(visual):
        if groups and not _HAS_RTL.search(visual, groups[-1][-1][1], word.start()):
            groups[-1].append(word.span())
        else:
            groups.append([word.span()])
    runs: list[tuple[int, int]] = []
    for group in groups:
        inside = visual[group[0][0] : group[-1][1]]
        if _balanced(_BRACKETS.findall(inside)) and not _EMPTY_PAIR.search(inside):
            runs.append((group[0][0], group[-1][1]))
            continue
        runs.append(group[0])
        for start, end in group[1:]:
            if _BRACKETS.search(visual, runs[-1][1], start):
                runs.append((start, end))
            else:
                runs[-1] = (runs[-1][0], end)
    return [_enclosed(visual, *run) for run in runs]


def _enclosed(visual: str, start: int, end: int) -> tuple[int, int]:
    """قوسان يحيطان بالمقطع مفتوحاً ثم مغلقاً من اليسار منه: ``(G2C)`` رُسمت كتلة لاتينية."""
    while start and end < len(visual) and _PAIR.get(visual[start - 1]) == visual[end]:
        start, end = start - 1, end + 1
    return start, end


def _balanced(marks: list[str]) -> bool:
    wanted: list[str] = []
    for mark in marks:
        if mark in _PAIR:
            wanted.append(_PAIR[mark])
        elif not wanted or wanted.pop() != mark:
            return False
    return not wanted


def _polished(line: str) -> str:
    if _mirrored(line):
        line = line.translate(_SWAP)
    line = _AFTER_OPEN.sub(lambda m: (" " if m[1] else "") + m[2], line)
    line = _BEFORE_CLOSE.sub(lambda m: m[1] + (" " if m[2] else ""), line)
    return _TANWEEN.sub("", " ".join(line.split()))


def _mirrored(line: str) -> bool:
    """كل أزواج السطر معكوسة ``)نص(``. و ``1) نص (`` بمسافات الإغلاق والفتح المعتادة ليست كذلك."""
    marks = list(_BRACKETS.finditer(line))
    if not marks or not _balanced([m[0].translate(_SWAP) for m in marks]):
        return False
    padded = f" {line} "
    for m in marks:
        before, after = padded[m.start()].isspace(), padded[m.end() + 1].isspace()
        if (m[0] in _CLOSE and after and not before) or (m[0] in _OPEN and before and not after):
            return False
    return True
