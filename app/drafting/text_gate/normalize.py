"""تطبيع عربي للمطابقة مع خريطة إزاحات إلى النص الأصلي (C7، T-109؛ DS-05.R003).

التطبيع للمطابقة فقط، ولا يُعاد النص المطبع إلى أحد: البوابة لا تعيد الكتابة أبداً.

- **دائماً:** حذف التشكيل والتطويل والمحارف الخفية (علامات الاتجاه، وفواصل العرض الصفري)،
  وطي حالة الحروف اللاتينية، وضم المسافات المتتالية إلى مسافة واحدة.
- **الوضع المرن (``loose``):** توحيد صور الألف المهموزة (أ إ آ ٱ ← ا) والتاء المربوطة (ة ← ه).
  لا يُستعمل مع فئة الكتابة الرسمية (N) لأن الحزمة نفسها تعد الهمزة والتاء هناك خطأً يُرصد
  (``إسم``، ``مبادره``)، فتطبيعها يمحو ما تريد القاعدة رصده.

- **صور العرض العربية** (U+FB50–U+FDFF، U+FE70–U+FEFF؛ T-214-cont، Q-352): كل حرف منها يُقرأ حرفه
  الأصلي (``ﻣﺆﻛﺪ`` = «مؤكد») والإزاحات على الأصل. علامات مثل ``ﷺ`` و ``﷽`` و ``﷼`` تبقى كما هي.

الهمزة على الواو والياء (ؤ ئ) والألف المقصورة (ى) لا تُطبَّع في أي وضع: الحزمة تميّز بها
(``الشئون`` خطأ، و ``رؤى`` غير ``رؤية``).
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass

_TASHKEEL = frozenset(
    [*range(0x0610, 0x061B), *range(0x064B, 0x0660), 0x0670, *range(0x06D6, 0x06EE)]
)
_TATWEEL = 0x0640
# علامات الاتجاه وعزله والمحارف الصفرية العرض: لا تغيّر القراءة، فلا تكسر المطابقة
_INVISIBLE = frozenset([0x200B, 0x200C, 0x200D, 0x200E, 0x200F, 0xFEFF,
                        *range(0x202A, 0x202F), *range(0x2066, 0x206A)])  # fmt: skip
# حركات مرسومة وحدها في صور العرض (``ﹶ`` و ``ﱠ``): تشكيل كغيره
_SHAPED_MARKS = frozenset([*range(0xFC5E, 0xFC64), *range(0xFCF2, 0xFCF5), *range(0xFE70, 0xFE75),
                           *range(0xFE76, 0xFE80)])  # fmt: skip
_SIGNS = frozenset([0xFDF0, 0xFDF1, *range(0xFDFA, 0xFE00)])  # علامات لا كلمات تُطابَق
_LOOSE = {"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ة": "ه"}


@dataclass(frozen=True)
class Normalized:
    """النص المطبع، و ``origin[i]`` إزاحة المحرف ``i`` منه في النص الأصلي."""

    text: str
    origin: tuple[int, ...]
    source: str

    def span(self, start: int, end: int) -> tuple[int, int]:
        """يحوّل مدى ``[start, end)`` في النص المطبع إلى مداه في الأصل."""
        if start >= end:
            raise ValueError("مدى فارغ")
        stop = self.origin[end - 1] + 1
        while stop < len(self.source) and is_dropped(self.source[stop]):
            stop += 1  # التشكيل بعد آخر حرف من المطابقة جزء منه
        return self.origin[start], stop


def is_dropped(char: str) -> bool:
    code = ord(char)
    return code in _TASHKEEL or code == _TATWEEL or code in _INVISIBLE or code in _SHAPED_MARKS


def letters(char: str) -> str:
    """حروف صورة العرض الأصلية بلا تشكيل؛ وغيرها كما هو."""
    code = ord(char)
    if not (0xFB50 <= code <= 0xFDFF or 0xFE70 <= code <= 0xFEFC) or code in _SIGNS:
        return char
    return "".join(c for c in unicodedata.normalize("NFKC", char) if not is_dropped(c))


def plain_letters(text: str, *, loose: bool = False) -> Normalized:
    """عرض لرصد الأعداد: صور العرض حروف، ولا تشكيل ولا محرف خفي بعد حرف. لا يضم مسافة ولا سطراً، ولا
    يحذف ما بعد رقم، فلا يلتصق رقمان. ``loose`` يوحد الألف والتاء المربوطة وحالة اللاتينية."""
    chars: list[str] = []
    origin: list[int] = []
    for index, char in enumerate(text):
        if is_dropped(char) and chars and chars[-1].isalpha():
            continue
        for out in letters(char):
            mapped = _LOOSE.get(out, out) if loose else out
            chars.append(mapped.lower() if loose and mapped.isascii() else mapped)
            origin.append(index)
    return Normalized("".join(chars), tuple(origin), text)


def normalize(text: str, *, loose: bool) -> Normalized:
    chars: list[str] = []
    origin: list[int] = []
    for index, char in enumerate(text):
        if is_dropped(char):
            continue
        if char.isspace():
            if chars and chars[-1] == " ":
                continue
            chars.append(" ")
            origin.append(index)
            continue
        for plain in letters(char):
            mapped = _LOOSE.get(plain, plain) if loose else plain
            for out in mapped.lower():
                chars.append(out)
                origin.append(index)
    return Normalized("".join(chars), tuple(origin), text)


def normalize_key(key: str, *, loose: bool) -> str:
    """المفتاح بالتطبيع نفسه، مع حفظ المسافة في طرفيه (جزء من المفتاح في أداة الحزمة)."""
    return normalize(key, loose=loose).text
