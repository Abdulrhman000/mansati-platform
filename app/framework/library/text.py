"""تطبيع نص المكتبة وكلماته ومقاطعه (T-120، CR-005 البند 3): حتمي بلا نموذج ولا قاعدة.

الكلمة نفسها تُطبَّع بالدالة نفسها عند الفهرسة والسؤال (``words``)، ثم يجذّرها PostgreSQL بإعداديه
``arabic`` و ``english``. ما يضاف هنا لأن إعداد ``arabic`` لا يفعله كله:

- NFKC (أشكال العرض القديمة في ملفات عربية)، وحذف التشكيل والتطويل والمحارف الخفية؛
- توحيد أشكال الألف، والتاء المربوطة مع الهاء، والألف المقصورة مع الياء، والأرقام العربية والفارسية؛
- نزع أل التعريف وما يتصل بها (``وال`` و ``بال`` و ``كال`` و ``فال`` و ``لل``) ما بقيت ثلاثة أحرف؛
- نزع ``ات`` جمع المؤنث (يبقيها إعداد ``arabic`` ألفاً، فتفترق «متطلبات» عن «متطلب»)؛
- **رقم البند** (``8.5.6``) كلمة واحدة لا تتجزأ (``sec8x5x6``)، بنقطة أو بفاصلة عربية.

جمع التكسير (عميل، عملاء) لا يوحّده الجذر، ولا ترجمة بين العربية والإنجليزية: حدّ معروف
للبحث بالكلمات.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection, Iterator
from dataclasses import dataclass

_MARKS = "\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06dc\u06df-\u06e8\u06ea-\u06ed"
_DROP = re.compile(f"[{_MARKS}\u0640]")
_WORD = re.compile(rf"\d+(?:[.\u066b]\d+)+|\d+|(?:[^\W\d_]|[{_MARKS}\u0640])+")
_ARABIC = re.compile("[\u0621-\u064a\u066e-\u06d3]")
_ARTICLE = re.compile(r"^(?:[وف]?[بك]?ال|[وف]?لل)(?=.{3})")
_PLURAL = re.compile(r"(?<=.{3})ات$")
_HEADING_MAX = 120
_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ة": "ه", "ى": "ي", "ی": "ي",
                       "ک": "ك", "\u066b": "."})  # fmt: skip

_STOP = """
في من على إلى عن مع بين عند قبل بعد حول ضمن خلال حتى منذ لدى أو أم ثم أن إن لأن إذا كما لكن بل قد
لا لم لن ما ماذا هل كيف متى أين لماذا كم أي أية من هو هي هم هذا هذه ذلك تلك هناك الذي
التي الذين اللاتي كل بعض غير كان كانت يكون تكون
ليس به بها له لها فيه فيها منه منها عليه عليها عنه عنها إليه إليها
وما ومن وهو وهي يقول تقول قال ينص تنص يذكر تذكر ورد جاء بند clause section
"""


def clean(text: str) -> str:
    """النص كما يُعرض ويُخزن: NFKC بلا محارف خفية ولا تحكم ولا تطويل، ومسافة واحدة، وسطور باقية."""
    text = unicodedata.normalize("NFKC", text).replace("\u0640", "")
    text = "".join(c if c == "\n" or unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Co")
                   else " " if c in "\t\r\f\v" else "" for c in text)  # fmt: skip
    lines = (" ".join(line.split()) for line in text.split("\n"))
    return "\n".join(line for line in lines if line)


@dataclass(frozen=True)
class Word:
    key: str
    arabic: bool
    clause: bool
    start: int
    end: int


def _key(raw: str) -> tuple[str, bool, bool]:
    text = _DROP.sub("", unicodedata.normalize("NFKC", raw)).translate(_FOLD).casefold()
    if text[:1].isdigit():
        digits = "".join(c if c == "." else str(unicodedata.digit(c, 0)) for c in text)
        return (f"sec{digits.replace('.', 'x')}", False, True) if "." in digits else (
            digits, False, False)  # fmt: skip
    if _ARABIC.search(text) is None:
        return text, False, False
    while (short := _ARTICLE.sub("", text)) != text:
        text = short
    return _PLURAL.sub("", text), True, False


def words(text: str) -> Iterator[Word]:
    """كلمات النص بمواضعها؛ المفتاح للفهرس والسؤال معاً."""
    for match in _WORD.finditer(text):
        key, arabic, clause = _key(match[0])
        if key:
            yield Word(key, arabic, clause, match.start(), match.end())


STOP_WORDS = frozenset(w.key for w in words(_STOP))


def _stop(key: str) -> bool:
    return key in STOP_WORDS or (key[:1] in ("و", "ف") and key[1:] in STOP_WORDS)


def reversed_arabic(text: str) -> bool:
    """هل حروف النص العربي معكوسة؟ «ال» في أول كلماته تصير «لا» في آخرها؛ يحدث مع ملفات PDF تخالف
    ترتيبها المعتاد. نص كهذا لا يُفهرس، ولا يُصلح بالتخمين."""
    found = [w for m in _WORD.finditer(text) if len(w := _DROP.sub("", m[0])) > 3]
    ends = sum(w.endswith("لا") for w in found)
    return ends >= 5 and ends > 3 * sum(w.startswith("ال") for w in found)


def language(text: str) -> str:
    """لغة ملف لم تُذكر لغته: الأغلب من حروفه."""
    arabic = len(_ARABIC.findall(text))
    return "ar" if arabic * 2 >= sum(c.isalpha() for c in text) else "en"


@dataclass(frozen=True)
class Vectors:
    """كلمات الصفحة لإعدادي ``arabic`` و ``english``، وكلمات سطور عناوين البنود وحدها بوزن أعلى."""

    heading_ar: str
    heading_en: str
    body_ar: str
    body_en: str


_UNREADABLE = re.compile(r"\[\s*غير\s+مقروء[ةه]?\s*\]")


def unfinished(text: str) -> bool:
    """في النص علامة ``[غير مقروء]``: ما نُسخ من الصورة لم يكتمل."""
    return _UNREADABLE.search(clean(text)) is not None


_GLYPH_NAME = re.compile(
    r"/(?:gid|cid|glyph|index)\d{2,}|/uni[0-9A-F]{4}|/afii\d{4,}|\(cid:\d+\)"
    r"|/[A-Za-z][A-Za-z0-9_]*\.(?:init|medi|fina|isol|liga|rlig|calt|alt\d*|ss\d\d)\b"
    r"|(?<![A-Za-z0-9./:-])/a(?:Alef|Beh|Teh|Theh|Jeem|Hah|Khah|Dal|Thal|Reh|Zain|Seen|Sheen|Sad|Dad"
    r"|Tah|Zah|Ain|Ghain|Feh|Qaf|Kaf|Keheh|Lam|Meem|Noon|Heh|Waw|Yeh|Hamza)[A-Za-z]*\b"
)
"""أسماء رسوم خط تظهر حين لا يعرف الملف حروفها: ``/gid00029`` و ``/aTeh.fina``."""


def damaged(text: str, max_single_share: float, min_words: int) -> bool:
    """هل طبقة نص الصفحة تالفة: محرف بديل، أو اسم رسم خط، أو كلمات عربية مفككة إلى حروف؟"""
    text = clean(text)
    if "\ufffd" in text or _GLYPH_NAME.search(text) is not None:
        return True
    found = [w for m in _WORD.finditer(text) if _ARABIC.search(w := _DROP.sub("", m[0]))]
    single = sum(len(w) == 1 and w != "و" for w in found)
    return len(found) >= min_words and single > max_single_share * len(found)


def useful_chars(text: str) -> int:
    return sum(c.isalnum() for c in text)


def _is_heading(line: str) -> bool:
    """سطر قصير في طرفه رقم بند ولا رقم غيره. سطر فهرس المحتويات فيه رقم الصفحة أيضاً فليس عنواناً.
    والطرف الأخير لصفحة عاد نصها كما استخرجه pypdf (``pdf_lines``)، وفيه رقم السطر العربي في آخره."""
    if len(line) > _HEADING_MAX:
        return False
    found = list(words(line))
    numbers = [w for w in found if w.clause or w.key.isdigit()]
    if len(numbers) != 1 or not numbers[0].clause or len(found) < 2:
        return False
    return numbers[0] in found[:2] or (found[-1] is numbers[0] and found[0].arabic)


def vectors(text: str) -> Vectors:
    heading = [w for line in text.split("\n") if _is_heading(line) for w in words(line)]
    body = list(words(text))

    def join(found: list[Word], arabic: bool) -> str:
        return " ".join(w.key for w in found if w.arabic is arabic)

    return Vectors(join(heading, True), join(heading, False), join(body, True), join(body, False))


@dataclass(frozen=True)
class Term:
    key: str
    arabic: bool
    clause: bool


MAX_TERMS = 20


def terms(query: str) -> list[Term]:
    """كلمات السؤال بلا تكرار ولا أدوات استفهام وربط عربية؛ الإنجليزية يسقطها إعداد ``english``."""
    found = {w.key: Term(w.key, w.arabic, w.clause) for w in words(clean(query))
             if not _stop(w.key) and (len(w.key) > 1 or w.key.isdigit())}  # fmt: skip
    return list(found.values())[:MAX_TERMS]


def passage(text: str, stems: Collection[str], limit: int) -> str:
    """مقطع من ``limit`` حرفاً على الأكثر حول أكثر كلمات السؤال اجتماعاً، على حدود الكلمات.

    ``stems`` جذور كلمات السؤال كما جذّرها PostgreSQL؛ المطابقة هنا لاختيار الموضع وحده."""
    text = " ".join(text.split())
    if limit < 1:
        return ""
    if len(text) <= limit:
        return text
    found = list(words(text))
    hits = [(w, next((s for s in stems if _hit(w.key, s)), None)) for w in found]
    marks = [(w, s) for w, s in hits if s is not None]
    start = 0
    if marks:

        def score(first: int) -> tuple[int, int]:
            inside = [s for w, s in marks if first <= w.start and w.end <= first + limit]
            return len(set(inside)), len(inside)

        anchor = max((w.start for w, _ in marks), key=lambda s: (*score(s), -s))
        inside = [w.end for w, _ in marks if anchor <= w.start and w.end <= anchor + limit]
        spare = limit - (max(inside, default=anchor) - anchor)
        start = max(0, min(anchor - spare // 3, len(text) - limit))
    piece = text[start : start + limit]
    if start + limit < len(text) and " " in piece and not text[start + limit].isspace():
        piece = piece.rsplit(" ", 1)[0]
    if start > 0 and not text[start - 1].isspace() and " " in piece:
        piece = piece.split(" ", 1)[1]
    return piece.strip()


def _hit(key: str, stem: str) -> bool:
    if stem[:1].isdigit() or stem.startswith("sec"):
        return key == stem
    root = stem[: max(3, len(stem) - 1)]
    return root in key if _ARABIC.search(stem) else key.startswith(root)
