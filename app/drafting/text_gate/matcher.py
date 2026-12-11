"""مطابقة مفاتيح الحزمة بوعي عربي (C7، T-109؛ DS-05.R003).

أداة الحزمة نفسها تبحث عن المفتاح نصاً جزئياً. هنا المطابقة أضيق وأصدق:

- **بداية الكلمة:** المفتاح الذي يبدأ بحرف لا يُطابَق من وسط كلمة (``تم`` لا يطابق ``يتم``).
- **السوابق المتصلة بحذر:** واو العطف وفاؤه، ثم أحد حروف الجر ب ل ك، تُقبل قبل المفتاح
  مطابقةً تامة (``وتم``، ``بواسطة``). وأداة التعريف المضافة (``ال`` أو ``لل``) قبل مفتاح لا
  يبدؤها تُعد مطابقة **جزئية**: قد تكون الكلمة نفسها وقد تكون كلمة أخرى (``اليتم``).
- **نهاية الكلمة:** المفتاح المنتهي بسابقة متصلة (``قمت بـ``) يطلب ما بعده ملتصقاً به.
  والمفتاح المنتهي بحرف تتبعه حروف أخرى (``رائد`` في ``رائدة``) مطابقة جزئية؛
  وإن انتهى المفتاح في الحزمة بمسافة (``كيف هو ``) فالحزمة تشترط نهاية الكلمة، فلا مطابقة.
- المسافة في طرف المفتاح بجوار علامة (`` ؟``) جزء منه حرفياً كما في الحزمة.

المطابقة الجزئية لا تُحجب ولا تُمرَّر بصمت: تُرفع ``needs_review``.
"""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Literal

from app.drafting.text_gate.normalize import normalize_key

Kind = Literal["exact", "partial"]
_PREFIX = r"(?P<pre>[وف]?[بلك]?)"
_ARTICLE = r"(?P<art>ال|(?<=ل)ل)?"  # «لل» = لام الجر مع أداة التعريف
_AL_KEY = r"(?:(?P<pre_al>[وف]?[بك]?)ال|(?P<pre_lil>[وف]?)لل)"
# مفتاح آخره سابقة متصلة (``قمت بـ``، ``الخاص بال``) يطلب الكلمة الملتصقة بعده، فلا نهاية كلمة
_TRAILING_CLITICS = frozenset({"ب", "ل", "ك", "ال", "بال", "لل", "كال", "وال", "فال"})


def is_letter(char: str) -> bool:
    return char.isalpha()


def _is_arabic(char: str) -> bool:
    return "؀" <= char <= "ۿ"


@dataclass(frozen=True)
class Pattern:
    regex: re.Pattern[str]
    needs_end: bool  # المفتاح ينتهي بحرف: نهاية الكلمة شرط المطابقة التامة
    strict_end: bool  # الحزمة أنهت المفتاح بمسافة: بلا نهاية كلمة لا مطابقة أصلاً

    def finditer(self, text: str) -> Iterator[tuple[int, int, Kind]]:
        for match in self.regex.finditer(text):
            start, end = match.span()
            kind: Kind = "partial" if match.groupdict().get("art") else "exact"
            if self.needs_end and end < len(text) and is_letter(text[end]):
                if self.strict_end:
                    continue
                kind = "partial"
            yield start, end, kind


def compile_pattern(key: str, *, loose: bool) -> Pattern:
    """يحوّل مفتاح الحزمة إلى نمط على النص المطبع بالوضع نفسه."""
    normalized = normalize_key(key, loose=loose)
    body = normalized.strip()
    if not body:
        raise ValueError("مفتاح فارغ")
    lead, trail = normalized.startswith(" "), normalized.endswith(" ")
    if lead and not is_letter(body[0]):
        body = " " + body
    if trail and not is_letter(body[-1]):
        body += " "
    head = ""
    if is_letter(body[0]):
        head = r"(?<![^\W\d_])"
        if _is_arabic(body[0]) and body.startswith("ال"):
            head += _AL_KEY
            body = body[2:]
        elif _is_arabic(body[0]):
            head += _PREFIX + _ARTICLE
    last_word = body.rsplit(" ", 1)[-1]
    needs_end = bool(body) and is_letter(body[-1]) and last_word not in _TRAILING_CLITICS
    return Pattern(re.compile(head + re.escape(body)), needs_end, needs_end and trail)
