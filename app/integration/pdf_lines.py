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

**خلايا الجدول (T-407):** رقمان بينهما فراغ خلية يُقرآن من اليمين كما يُقرأ رأس الجدول، ولا يلتصقان.
الحد من مواضع القطع وعرضها (``pdf_pieces``) لا من الكلمات:

- الفراغ خلية إن بلغ 0.7 من حجم الخط، وزاد على مرة ونصف من أضيق فراغ بين كلمتين عربيتين في السطر
  نفسه. فالسطر المضبوط الهوامش فراغاته متساوية، وليس جدولاً. وما بلغ ضعف حجم الخط خلية دائماً.
- شرطة أو نقطتان أو شرطة مائلة منفردة بين رقمين في سطر بلا كلمتين عربيتين: مدى ما لم يبلغ الفراغ
  ضعف حجم الخط.
- إشارة ملاصقة قبل رقم الخلية (``-5`` و ``≥90``) منه، إلا في الخلية اليمنى فقد تكون ترقيماً (``5-``).
- سطر أرقام بلا حرف عربي (رأس السنوات، أو المجموع) على أعمدة صف عربي قريب يُقرأ مثله.
- وبالحد نفسه تُفصل خلايا الكلمات: ``المفهوم السعودية`` لا ``المفهومالسعودية``.

حدود معروفة:

- مدى بشرطة، وأرقام بينها فراغ دون حد الخلية، تبقى من اليسار إلى اليمين كما رُسمت. فمدى رسمه
  البرنامج من اليمين (``2025 – 2020`` على الصفحة) يُقرأ كذلك.
- لا يُميز فراغ دون 0.2 من حجم الخط بين رقمين عن رقم واحد، وسطر مضبوط بلغ فراغه ضعف حجم الخط يُقرأ
  جدولاً، وجدول ضيق فراغات كلماته كفراغات أعمدته لا يُقرأ جدولاً (ورقماه منفصلان).
- الخلية الفارغة لا أثر لها في النص، فلا يُعرف منه لأي عمود تعود القيمة الباقية.
- **نص pypdf كما هو قد يعود فيه التصاق الأرقام وترتيبها القديم:** في صفحة بلا حرف عربي، وفي صفحة
  أعادها فحص الأمان، وفي نص مدوّر، وفي قطع لا يُعرف عرضها (خط Type3، وأمرا الرسم ``'`` و ``"``).
"""

from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass

from pypdf import PageObject

from app.integration.pdf_pieces import CELL_GAP, HAS_RTL, NUMERAL, RTL, WORD_GAP, Collector, Piece

_LETTER = "\u0620-\u064a\u066e-\u06d3\u06fa-\u06ff\ufb50-\ufdff\ufe70-\ufefc"
_ARABIC = re.compile(f"[{_LETTER}]")
_LATIN = re.compile(rf"(?:(?![{RTL}])[^\W_])+%?")
"""كلمة لاتينية أو رقم بالأرقام الغربية. و ``%`` الملاصقة بعد الرقم منه."""
_GLUED_AFTER = re.compile(rf"[{_LETTER}]{{2}}(?![{RTL}])[^\W_]")
_GLUED_BEFORE = re.compile(rf"(?![{RTL}])[^\W_][{_LETTER}]{{2}}")
_NUMBER = re.compile(f"[{NUMERAL}](?:[.,/:\u066b\u066c]?[{NUMERAL}])+")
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
_SURE_GAP = 2.0
_JUSTIFIED = 1.5
_JOIN_GAP = 0.2
"""بحجم الخط `[تقدير]`: فراغ الخلية يقيناً، وأقصى نسبة لفراغ سطر مضبوط، وأصغر فاصل بين رقمين."""
_ROW_REACH = 8.0
"""أبعد صف يُلحق به سطر أرقام بلا حرف عربي، بحجم الخط."""
_CELL = "\ufdd0"
"""حد خلية: رمز غير مخصص لنص، وهو في مدى العربية فيقطع مقطع الأرقام."""
_LINK = re.compile(r"[-–—/:]")
_SIGNED = re.compile(r"([-+−–±<>≤≥])((?:\d[\d.,/\u066b\u066c]*)%?)")
_LATIN_WORD = re.compile("[A-Za-z]{2}")


@dataclass
class _Cell:
    visual: str
    left: float
    right: float


def page_text(page: PageObject) -> str:
    """نص الصفحة بأسطرها العربية في ترتيبها المنطقي، أو نص pypdf كما هو."""
    plain = page.extract_text()
    if _ARABIC.search(plain) is None:
        return plain
    seen = Collector()
    page.extract_text(visitor_operand_before=seen.before, visitor_text=seen.text)
    groups = _lines(seen.pieces)
    lines = [(_logical(g), True) if rtl else (_as_drawn(g), False)
             for g, rtl in zip(groups, _from_the_right(groups), strict=True)]  # fmt: skip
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


def _lines(pieces: list[Piece]) -> list[list[Piece]]:
    found: list[list[Piece]] = []
    for p in pieces:
        first = found[-1][0] if found else None
        if first and first.upright and p.upright and abs(first.y - p.y) <= _SAME_LINE:
            found[-1].append(p)
        else:
            found.append([p])
    return found


def _is_arabic(line: list[Piece]) -> bool:
    return line[0].upright and any(_ARABIC.search(p.text) for p in line)


def _as_drawn(line: list[Piece]) -> str:
    """سطر بلا عربي بترتيب pypdf. رقمان رُسم ثانيهما إلى اليسار بأمر آخر لا يلتصقان."""
    text, last = "", None
    for p in sorted(line, key=lambda p: p.turn):
        if last is not None and text[-1:].isdigit() and p.text[:1].isdigit() and (
            last.left - p.right >= _JOIN_GAP * p.size
        ):  # fmt: skip
            text += " "
        text += p.text
        last = p
    return text


def _from_the_right(lines: list[list[Piece]]) -> list[bool]:
    """أي الأسطر يُقرأ من اليمين: العربي، وسطر أرقام على أعمدة صف منه أو من سطر أُلحق به."""
    rtl = [_is_arabic(line) for line in lines]
    rows = [_numbers(line) if line[0].upright else [] for line in lines]
    for order in (range(len(lines)), range(len(lines) - 1, -1, -1)):
        near: int | None = None
        for n in order:
            if len(rows[n]) < 2:
                continue
            if near is not None and not rtl[n]:
                away = abs(lines[n][0].y - lines[near][0].y)
                shared = sum(any(a.left < b.right and b.left < a.right for b in rows[near])
                             for a in rows[n])  # fmt: skip
                reach = _ROW_REACH * max(p.size for p in lines[n] if p.size == p.size)
                rtl[n] = shared >= 2 and away <= reach and not _reads_from_left(lines[n])
            near = n if rtl[n] else None
    return rtl


def _numbers(line: list[Piece]) -> list[_Cell]:
    return [c for c in _cells(line) if any(ch.isdigit() for ch in c.visual)]


def _reads_from_left(line: list[Piece]) -> bool:
    """أول السطر من اليسار كلمة لاتينية بلا رقم: صف جدول إنجليزي."""
    first = _cells(line)[0].visual
    return _LATIN_WORD.search(first) is not None and not any(c.isdigit() for c in first)


def _word_gap(line: list[Piece]) -> float:
    """أضيق فراغ بين كلمتين عربيتين في السطر المرتب من اليسار، داخل قطعة أو بين قطعتين."""
    shown = [p for p in line if p.text.strip()]
    between = [
        q.left - p.right for p, q in zip(shown, shown[1:], strict=False)
        if q.left - p.right >= WORD_GAP * q.size
        and _ARABIC.match(p.visual.strip()[-1]) and _ARABIC.match(q.visual.strip()[0])
    ]  # fmt: skip
    return min([*between, *(p.word_gap for p in shown)], default=math.inf)


def _cells(line: list[Piece]) -> list[_Cell]:
    """خلايا السطر من اليسار بنصها المرئي؛ سطر الفقرة خلية واحدة."""
    line = sorted(line, key=lambda p: p.x)  # الفرز ثابت: المتساوي بترتيب وروده
    words = _word_gap(line)
    cells = [_Cell("", math.nan, math.nan)]
    last: Piece | None = None
    linked = False
    for p in line:
        cell, token = cells[-1], p.visual.strip()
        gap = p.left - cell.right if token else math.nan
        link = _LINK.fullmatch(token) is not None
        if _is_cell(gap, p.size, words, linked or link):
            cells.append(cell := _Cell("", math.nan, math.nan))
        elif last is not None and last.x != p.x and (
            _glued(cell.visual[-2:], p.visual[:2]) or _apart(cell.visual, p.visual, gap, p.size)
        ):  # fmt: skip
            cell.visual += " "
        cell.visual += p.visual
        last = p
        if token:
            linked = link
            known = cell.right == cell.right and p.right == p.right
            cell.left = min(cell.left, p.left) if known else p.left
            cell.right = max(cell.right, p.right) if known else p.right
    return cells


def _is_cell(gap: float, size: float, words: float, linked: bool) -> bool:
    """``gap`` مجهول (``nan``) ليس حداً. ``words`` ما لا نهاية: لا كلمتين عربيتين في السطر."""
    if gap >= _SURE_GAP * size:
        return True
    if words == math.inf:
        return gap >= CELL_GAP * size and not linked
    return gap >= CELL_GAP * size and gap > _JUSTIFIED * words


def _apart(left: str, right: str, gap: float, size: float) -> bool:
    """قطعتان بينهما فراغ ظاهر وليس طرفاهما حرفين عربيين: ``84`` و ``71`` لا ``8471``."""
    edge = left[-1:] + right[:1]
    return gap >= _JOIN_GAP * size and len(edge) == 2 and " " not in edge \
        and _ARABIC.search(edge) is None  # fmt: skip


def _logical(line: list[Piece]) -> str:
    """السطر المرئي من اليسار، ثم معكوساً، مع بقاء مقاطع اللاتيني والأرقام بترتيبها."""
    cells = [c.visual for c in _cells(line)]
    for n, cell in enumerate(cells[:-1]):  # الإشارة تعود قبل رقمها بعد العكس
        signed = _SIGNED.fullmatch(cell.strip())
        cells[n] = signed[2] + signed[1] if signed else cell
    visual = f" {_CELL} ".join(cells)
    out, at = [], 0
    for start, end in _forward_runs(visual):
        out += [visual[at:start][::-1], visual[start:end]]
        at = end
    out.append(visual[at:][::-1])
    text = "".join(reversed(out)).replace(_CELL, " ")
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
        if groups and not HAS_RTL.search(visual, groups[-1][-1][1], word.start()):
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
