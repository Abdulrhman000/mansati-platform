"""رصد الأرقام في النص وتطبيع قيمها (C7 المدقق الرقمي، T-109؛ DS-01.R004، DS-10.R018).

يرصد الأرقام الغربية (0–9) والعربية الهندية (٠–٩ و ۰–۹)، بفواصل الآلاف (``,`` و ``٬``)
والكسر (``.`` و ``٫``)، والنسبة (``%`` و ``٪`` قبل الرقم أو بعده)، والتاريخ رمزاً واحداً
(``2026/12/11`` و ``11-12-2026`` و ``30 ديسمبر 2015``) فلا يُعد ثلاثة أرقام.

الاستثناء الوحيد رقم بند القائمة في أول السطر (``1. ``، ``2) ``)، ويُعاد مع نوعه ليراه المراجع.
كل رقم بصورة أخرى (``９９`` و ``⁹⁹`` و ``⑨`` و ``½`` و ``Ⅸ`` وأرقام اللغات الأخرى) رقم أيضاً بقيمة
فارغة لا تطابق دليلاً (T-214)؛ وأس المساحة والحجم (``م²`` و ``م³``) ليس رقماً.

**العدد المكتوب بالحروف** (T-214-cont، ``number_words.py``): النسبة منه («تسعون في المئة») رقم
كغيرها، وبقيته في ``find_number_words`` تنبيهاً للمراجع. واسم الشهر يُقرأ بصور العرض العربية أيضاً.

وسوم الإسناد ``[[EV:…]]`` و ``[[DR:…]]`` و ``[[CL:…]]`` تُحجب قبل الرصد فلا تُعد أرقامها أرقاماً.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Literal

from app.drafting.text_gate.normalize import plain_letters
from app.drafting.text_gate.number_words import scan

NumberKind = Literal["number", "percent", "date", "list_marker"]
MARKER = re.compile(r"\[\[(EV|DR|CL):([^\]\n]{0,64})\]\]")
_D = r"[0-9٠-٩۰-۹]"
_MONTHS = {
    "يناير": 1, "فبراير": 2, "مارس": 3, "أبريل": 4, "ابريل": 4, "إبريل": 4, "مايو": 5,
    "يونيو": 6, "يوليو": 7, "أغسطس": 8, "اغسطس": 8, "سبتمبر": 9, "أكتوبر": 10,
    "اكتوبر": 10, "نوفمبر": 11, "ديسمبر": 12,
}  # fmt: skip
_MONTH = "|".join(sorted(_MONTHS, key=len, reverse=True))
_TOKEN = re.compile(
    rf"(?P<list>(?m:^)[ \t]*{_D}{{1,2}}[.)](?=[ \t]))"
    rf"|(?P<tdate>{_D}{{1,2}}\s+(?:{_MONTH})\s+{_D}{{4}})"
    rf"|(?P<ndate>{_D}{{1,4}}(?P<sep>[/\-.]){_D}{{1,2}}(?P=sep){_D}{{1,4}})"
    rf"|(?P<num>(?P<pre>[%٪]\s?)?{_D}+(?:[,٬]{_D}{{3}})*(?:[.٫]{_D}+)?(?P<post>\s?[%٪])?)"
)
_TRANSLATE = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫", "01234567890123456789.", ",٬%٪ \t")


_KNOWN = re.compile(_D)
_EXPONENT = re.compile(r"(?<=[مm])[²³]")


@dataclass(frozen=True)
class NumberToken:
    start: int
    end: int
    text: str
    kind: NumberKind
    value: str  # القيمة المطبعة للمطابقة مع قيم الدليل (``canonical``)


def mask_markers(text: str) -> str:
    """يستبدل وسوم الإسناد بمحرف لا رقم فيه وبالطول نفسه، فتبقى الإزاحات كما هي."""
    return MARKER.sub(lambda m: "￼" * len(m.group(0)), text)


def canonical(number_text: str) -> str:
    """قيمة الرقم مطبعة: أرقام غربية، بلا فواصل آلاف ولا نسبة، وبلا أصفار زائدة."""
    return format(Decimal(number_text.translate(_TRANSLATE)).normalize(), "f")


def _date_value(match: re.Match[str]) -> str:
    if match["tdate"]:
        day, month_name, year = match["tdate"].split()
        parts = (year, str(_MONTHS[month_name]), day)
    else:
        first, second, third = match["ndate"].split(match["sep"])
        # يوم/شهر/سنة في السوقين (الحزمة N05 و N24)، والسنة أولاً إن كانت أربع خانات
        parts = (first, second, third) if len(first) == 4 else (third, second, first)
    year, month, day = (p.translate(_TRANSLATE) for p in parts)
    return f"{int(year):04d}-{int(month):02d}-{int(day):02d}"


def _other_forms(masked: str) -> list[NumberToken]:
    """أرقام خارج الصور المقروءة: ``str.isnumeric`` يعرفها كلها، ولا قيمة تُطابَق لها."""
    units = {m.start() for m in _EXPONENT.finditer(masked)}
    spots = [i for i, c in enumerate(masked)
             if c.isnumeric() and not _KNOWN.match(c) and i not in units]  # fmt: skip
    runs: list[list[int]] = []
    for i in spots:
        if runs and runs[-1][1] == i:
            runs[-1][1] = i + 1
        else:
            runs.append([i, i + 1])
    return [NumberToken(a, b, masked[a:b], "number", "") for a, b in runs]


def find_numbers(text: str) -> list[NumberToken]:
    """كل رقم في النص بإزاحته في النص الأصلي، بعد حجب وسوم الإسناد."""
    masked = mask_markers(text)
    tokens = _other_forms(masked)
    view = plain_letters(masked)
    for match in _TOKEN.finditer(view.text):
        start, end = view.origin[match.start()], view.origin[match.end() - 1] + 1
        if match["list"]:
            start = view.origin[match.end() - len(match["list"].lstrip(" \t"))]
            tokens.append(NumberToken(start, end, text[start:end], "list_marker", ""))
        elif match["tdate"] or match["ndate"]:
            tokens.append(NumberToken(start, end, text[start:end], "date", _date_value(match)))
        else:
            kind: NumberKind = "percent" if match["pre"] or match["post"] else "number"
            body = match["num"].strip("%٪ \t")
            tokens.append(NumberToken(start, end, text[start:end], kind, canonical(body)))
    tokens += [NumberToken(w.start, w.end, text[w.start : w.end], "percent", w.value)
               for w in scan(masked)[0]]  # fmt: skip
    return sorted(tokens, key=lambda t: t.start)


def find_number_words(text: str) -> list[NumberToken]:
    """الأعداد المكتوبة بالحروف التي ليست نسبة: تنبيه للمراجع لا رقم يُحجب."""
    return [NumberToken(w.start, w.end, text[w.start : w.end], "number", w.value)
            for w in scan(mask_markers(text))[1]]  # fmt: skip
