"""تطبيع عربي للمطابقة مع خريطة إزاحات إلى النص الأصلي (C7، T-109؛ DS-05.R003).

التطبيع للمطابقة فقط، ولا يُعاد النص المطبع إلى أحد: البوابة لا تعيد الكتابة أبداً.

- **دائماً:** حذف التشكيل والتطويل والمحارف الخفية (علامات الاتجاه، وفواصل العرض الصفري)،
  وطي حالة الحروف اللاتينية، وضم المسافات المتتالية إلى مسافة واحدة.
- **الوضع المرن (``loose``):** توحيد صور الألف المهموزة (أ إ آ ٱ ← ا) والتاء المربوطة (ة ← ه).
  لا يُستعمل مع فئة الكتابة الرسمية (N) لأن الحزمة نفسها تعد الهمزة والتاء هناك خطأً يُرصد
  (``إسم``، ``مبادره``)، فتطبيعها يمحو ما تريد القاعدة رصده.

الهمزة على الواو والياء (ؤ ئ) والألف المقصورة (ى) لا تُطبَّع في أي وضع: الحزمة تميّز بها
(``الشئون`` خطأ، و ``رؤى`` غير ``رؤية``).
"""

from __future__ import annotations

from dataclasses import dataclass

_TASHKEEL = frozenset(
    [*range(0x0610, 0x061B), *range(0x064B, 0x0660), 0x0670, *range(0x06D6, 0x06EE)]
)
_TATWEEL = 0x0640
# علامات الاتجاه وعزله والمحارف الصفرية العرض: لا تغيّر القراءة، فلا تكسر المطابقة
_INVISIBLE = frozenset([0x200B, 0x200C, 0x200D, 0x200E, 0x200F, 0xFEFF,
                        *range(0x202A, 0x202F), *range(0x2066, 0x206A)])  # fmt: skip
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
    return code in _TASHKEEL or code == _TATWEEL or code in _INVISIBLE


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
        mapped = _LOOSE.get(char, char) if loose else char
        for out in mapped.lower():
            chars.append(out)
            origin.append(index)
    return Normalized("".join(chars), tuple(origin), text)


def normalize_key(key: str, *, loose: bool) -> str:
    """المفتاح بالتطبيع نفسه، مع حفظ المسافة في طرفيه (جزء من المفتاح في أداة الحزمة)."""
    return normalize(key, loose=loose).text
