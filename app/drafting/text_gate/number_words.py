"""الأعداد المكتوبة بالحروف (C7، T-214-cont؛ Q-352، DS-01.R004): النسبة رقم، وغيرها تنبيه.

- **النسبة:** كلمات عدد يليها «في المئة» أو «بالمئة» أو صورهما، أو «نقطة مئوية»، أو ``٪``، أو
  ``percent``. تُعاد بقيمتها («خمسة وتسعون في المئة» = 95) فتُطابق الدليل كالرقم؛ وما تعذرت قراءة
  قيمته يُعاد بقيمة فارغة لا تطابق دليلاً.
- **عدد آخر بالحروف:** تنبيه للمراجع. «أحد» و «واحد» وحدهما ليسا عدداً، ولا الترتيب («الثاني عشر»)
  ولا يوم الاثنين ولا «الربع» و «نصف سنوي» ولا اسم برنامج «صفر
  بيروقراطية».
- «في المئة» بلا عدد معروف قبلها تنبيه، فلا يمر عدد محرَّف الإملاء بصمت.

**ما لا يُرصد:** المثنى بلا عدد («شهرين»)، والعامية إلا أشهر صورها، والعدد المفصول عن «في المئة»
بكلمة (تنبيهان لا حجب)، و «من مئة»، و «الضعف» و «تضاعف»، وأعداد اللغات الأخرى.
"""

from __future__ import annotations

import re
from bisect import bisect_right
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from app.drafting.text_gate.normalize import plain_letters

Part = Literal["unit", "ten", "tens", "hundred", "scale", "fraction", "vague"]


@dataclass(frozen=True)
class NumberWords:
    start: int
    end: int
    text: str
    value: str  # فارغة إن تعذرت قراءتها


@dataclass(frozen=True)
class _Word:
    start: int
    end: int
    part: Part | None
    value: Decimal = Decimal(0)
    joined: bool = False  # «و» قبله
    definite: bool = False
    text: str = ""
    """الكلمة بلا سوابقها."""


_LEXICON: dict[str, tuple[Part, Decimal]] = {}


def _add(part: Part, value: str, words: str) -> None:
    for word in words.split():
        _LEXICON[word] = (part, Decimal(value))


_UNITS = {
    "0": "صفر zero",
    "1": "واحد واحده واحدا احد احدي احدى one",
    "2": "اثنان اثنين اثنا اثني اثنتان اثنتين اثنتا اثنتي اتنان اتنين two",
    "3": "ثلاثه ثلاث ثلاثا تلاته تلات three",
    "4": "اربعه اربع اربعا four",
    "5": "خمسه خمس خمسا five",
    "6": "سته ست ستا six",
    "7": "سبعه سبع سبعا seven",
    "8": "ثمانيه ثماني ثمانى ثمان ثمانيا تمانيه تماني eight",
    "9": "تسعه تسع تسعا nine",
}
_FUSED = {"3": "ثلاث تلات", "4": "اربع", "5": "خمس", "6": "ست", "7": "سبع", "8": "ثمان ثماني تمان",
          "9": "تسع"}  # fmt: skip
_HUNDRED = "مئه مائه ميه مايه ماه"
_TENS = {"20": "عشر", "30": "ثلاث تلات", "40": "اربع", "50": "خمس", "60": "ست", "70": "سبع",
         "80": "ثمان تمان", "90": "تسع"}  # fmt: skip
for _amount, _forms in _UNITS.items():
    _add("unit", _amount, _forms)
for _amount, _forms in _TENS.items():
    _add("tens", _amount, " ".join(stem + end for stem in _forms.split() for end in ("ون", "ين")))
_add("ten", "10", "عشره عشر عشرا")
for _index, _word in enumerate(
    "eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
):
    _add("ten", str(11 + _index), _word)
_add("ten", "10", "ten")
for _index, _word in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split(), start=2
):
    _add("tens", str(10 * _index), _word)
_add("tens", "40", "fourty")
_add("hundred", "100", f"{_HUNDRED} hundred")
_add("hundred", "200", "مئتان مئتين مئتا مئتي مائتان مائتين مائتا مائتي ميتين")
for _amount, _forms in _FUSED.items():
    _add("hundred", f"{_amount}00",
         " ".join(stem + end for stem in _forms.split() for end in _HUNDRED.split()))  # fmt: skip
_add("scale", "1000", "الف الفا الاف thousand")
_add("scale", "2000", "الفان الفين الفي")
_add("scale", "1000000", "مليون مليونا ملايين million")
_add("scale", "2000000", "مليونان مليونين مليوني")
_add("scale", "1000000000", "مليار مليارا مليارات بليون billion")
_add("scale", "2000000000", "ملياران مليارين ملياري")
_add("scale", "1000000000000", "تريليون تريليونات trillion")
_add("fraction", "0.5", "نصف نصفا half")
_add("fraction", "0.25", "ربع ربعا quarter")
_add("fraction", "0.33", "ثلث ثلثا")
_add("vague", "0", "ثلثان ثلثين ثلثي ارباع اخماس سدس عشرات مئات مرتان مرتين ضعفان ضعفين اضعاف"
                   " dozen dozens hundreds thousands millions billions")  # fmt: skip
_UNSURE = frozenset("الفا مليونا مليارا الاف ملايين مليارات تريليونات".split())
"""بلا عدد قبلها: مثنى أو جمع لا تُعرف قيمته."""
_ALONE = frozenset(_UNITS["1"].split())  # «أحد» و «واحد» وحدهما
_NOT_WORDS = frozenset(["لست", "كست"])  # تبدو سابقة وعدداً وليست كذلك
_ORDINALS = frozenset(
    f"{stem}{end}" for stem in ("حادي", "ثاني", "ثالث", "رابع", "خامس", "سادس", "سابع", "ثامن",
                                "تاسع") for end in ("", "ه")
)  # fmt: skip
_PERIOD = re.compile(r"\s+(?:ال)?(?:سنوي|عام|سنه|اول|اولى|ثاني|ثالث|رابع|اخير|يومي|شهري)")
_PROGRAMME = re.compile(r"\s+(?:ال)?(?:بيروقراطيه|bureaucracy)")
_LETTERS = re.compile(r"[^\W\d_]+")
_GAP = re.compile(r"[\s\-‑–]+")
_POINT = frozenset(["فاصله", "نقطه", "point"])
_LINK = r"[\s،,()«»\"“”\-]{1,4}"
_MIA = r"(?:مئه|مائه|ميه|مايه|ماه|مئويه)"
_PERCENT = re.compile(
    rf"\s{{0,3}}[%٪]|(?:{_LINK}|\A)(?:(?:في\s+|ب|من\s+)ال{_MIA}"
    r"|(?:نقط(?:ه|تان|تين)|نقاط)\s+مئوي(?:ه|تان|تين)"
    r"|per\s?cent(?:age\s+points?)?|pct)(?![^\W\d_])"
)
_DIGIT_BEFORE = re.compile(r"[0-9٠-٩۰-۹%٪]\s*$")


def _lookup(word: str) -> tuple[str, bool, bool] | None:
    """(الكلمة بلا سوابق، أقبلها واو، أمعرَّفة)."""
    if word in _LEXICON or word in _ORDINALS:
        return word, False, False
    if word in _NOT_WORDS:
        return None
    for lead in ("", "و", "ف"):
        if not word.startswith(lead):
            continue
        rest = word[len(lead) :]
        for clitic in ("", "ال", "بال", "كال", "لل", "ب", "ل", "ك"):
            base = rest[len(clitic) :]
            if rest.startswith(clitic) and (base in _LEXICON or base in _ORDINALS):
                return base, lead == "و", len(clitic) > 1
    return None


def _words(view: str) -> list[_Word]:
    out = []
    waw = -1  # نهاية واو منفصلة عن عددها
    for match in _LETTERS.finditer(view):
        raw = match[0]
        if raw in ("و", "and"):
            waw = match.end()
            continue
        apart = waw >= 0 and not view[waw : match.start()].strip()
        waw = -1
        if raw in _POINT:
            out.append(_Word(match.start(), match.end(), None, text="."))
            continue
        found = _lookup(raw)
        if found is None:
            continue
        base, joined, definite = found
        part, value = _LEXICON.get(base, (None, Decimal(0)))
        out.append(_Word(match.start(), match.end(), part, value, joined or apart, definite, base))
    return out


def _runs(view: str) -> list[list[_Word]]:
    """سلاسل كلمات العدد المتجاورة؛ والترتيب وما تبعه ليس منها."""
    runs: list[list[_Word]] = []
    ordinal = False
    for word in _words(view):
        near = bool(runs) and _near(view, runs[-1][-1].end, word.start)
        if word.text in _ORDINALS:
            runs.append([word])
            ordinal = True
            continue
        if ordinal and near and (word.part == "ten" or (word.joined and word.part == "tens")):
            runs[-1].append(word)
            continue
        if ordinal or not near:
            runs.append([word])
        else:
            runs[-1].append(word)
        ordinal = False
    out = []
    for run in runs:
        if run[0].text in _ORDINALS:
            continue
        while run and run[0].text == ".":
            run = run[1:]
        while run and run[-1].text == ".":
            run = run[:-1]
        if run:
            out.append(run)
    return out


def _near(view: str, end: int, start: int) -> bool:
    between = view[end:start]
    return bool(_GAP.fullmatch(between)) or re.fullmatch(r"\s+(?:و|and)\s+", between) is not None


def _whole(run: list[_Word]) -> Decimal | None:
    """قيمة سلسلة بلا فاصلة، أو ``None`` إن لم تكن عدداً واحداً صحيح التركيب."""
    total, group = Decimal(0), Decimal(0)
    limit = Decimal(10) ** 15
    used: set[str] = set()
    previous: _Word | None = None
    for word in run:
        latin = word.text.isascii()
        loose = previous is None or word.joined or latin
        match word.part:
            case "unit":
                if "unit" in used or not loose:
                    return None
                group += word.value
                used.add("unit")
            case "ten":
                teen = previous is not None and previous.part == "unit" and not word.joined
                if teen and previous is not None and word.value == 10 and previous.value > 0:
                    pass
                elif "unit" in used or not loose:
                    return None
                if "tens" in used:
                    return None
                group += word.value
                used |= {"unit", "tens"}
            case "tens":
                if "tens" in used or not loose:
                    return None
                group += word.value
                used.add("tens")
                if not latin:
                    used.add("unit")
            case "hundred":
                if "hundred" in used or "tens" in used:
                    return None
                if previous is not None and previous.part == "unit" and not word.joined:
                    if word.value != 100 or not 1 <= previous.value <= 9:
                        return None
                    group += previous.value * 100 - previous.value
                    used.discard("unit")
                elif "unit" in used or not loose:
                    return None
                else:
                    group += word.value
                used.add("hundred")
            case "scale":
                dual = word.value.as_tuple().digits[0] == 2
                if word.value >= limit or (group and (dual or word.joined)):
                    return None
                if not group and (not loose or word.text in _UNSURE):
                    return None
                total += (group or 1) * word.value
                limit, group, used = word.value / (2 if dual else 1), Decimal(0), set()
            case "fraction":
                if word is not run[-1] or word.value not in (Decimal("0.5"), Decimal("0.25")):
                    return None
                if previous is not None and (not word.joined or previous.part == "scale"):
                    return None
                group += word.value
            case _:
                return None
        previous = word
    return total + group


def _value(run: list[_Word]) -> str:
    points = [i for i, w in enumerate(run) if w.text == "."]
    if len(points) > 1:
        return ""
    whole = _whole(run[: points[0]] if points else run)
    if whole is None:
        return ""
    if points:
        tail = run[points[0] + 1 :]
        part = _whole(tail)
        if part is None or part != int(part) or not 0 < part < 100 or whole != int(whole):
            return ""
        whole += part / (10 if part < 10 else 100)
    plain = format(whole, "f")
    return plain.rstrip("0").rstrip(".") if "." in plain else plain


def _meant(view: str, run: list[_Word]) -> list[_Word]:
    """السلسلة بلا كلمة لا يقصد بها عدد في مكانها."""
    weekday = run[0].text in ("اثنين", "اثنان") and run[0].definite
    if weekday and not (len(run) > 1 and run[1].part == "tens"):
        run = run[1:]  # يوم الاثنين
    last = run[-1] if run else None
    if last and last.part == "fraction" and (last.definite or _PERIOD.match(view, last.end)):
        run = run[:-1]  # «في الربع» و «نصف سنوي»
    if len(run) == 1 and run[0].value == 0 and _PROGRAMME.match(view, run[0].end):
        return []
    return [] if len(run) == 1 and run[0].text in _ALONE else run


def _outside(run: list[_Word], starts: list[int], ends: list[int]) -> list[list[_Word]]:
    """السلسلة مقسومة عند عبارات النسبة التي فيها."""
    parts: list[list[_Word]] = [[]]
    for word in run:
        at = bisect_right(starts, word.start) - 1  # المديات مرتبة بلا تداخل
        if at >= 0 and word.start < ends[at]:
            parts.append([])
        else:
            parts[-1].append(word)
    return [p for p in parts if p]


def scan(text: str) -> tuple[list[NumberWords], list[NumberWords]]:
    """(النسب المكتوبة بالحروف، وبقية الأعداد المكتوبة بالحروف) بإزاحات النص المُعطى."""
    view = plain_letters(text, loose=True)
    percents: list[NumberWords] = []
    others: list[NumberWords] = []
    taken: set[int] = set()

    def made(start: int, end: int, value: str) -> NumberWords:
        a, b = view.span(start, end)
        return NumberWords(a, b, text[a:b], value)

    # «المئة» نفسها كلمة عدد: تُستبعد من السلاسل حيث هي جزء من عبارة النسبة
    phrases = {m.start(): m for m in _PERCENT.finditer(view.text)}
    starts, ends = list(phrases), [m.end() for m in phrases.values()]
    for kept in (part for run in _runs(view.text) for part in _outside(run, starts, ends)):
        match = _PERCENT.match(view.text, kept[-1].end)
        if match:
            percents.append(made(kept[0].start, match.end(), _value(kept)))
            taken.add(match.start())
        elif meant := _meant(view.text, kept):
            others.append(made(meant[0].start, meant[-1].end, _value(meant)))
    for start, match in phrases.items():
        body = match[0].lstrip()
        if (
            start in taken
            or body[0] in "%٪"
            or _DIGIT_BEFORE.search(view.text[max(0, start - 8) : start])
        ):
            continue
        others.append(made(match.end() - len(body), match.end(), ""))
    return percents, sorted(others, key=lambda w: w.start)
