"""تشابه الدروس المستفادة (C2، T-103؛ DS-02.R007): حتمي، بلا نموذج لغوي ولا مكتبة.

**المقياس:** كل نص يصير مجموعة جذوع كلمات: ``fold`` (الهمزة والتاء المربوطة والتشكيل والأرقام)، ثم
حذف كلمات الوصل والكلمات العامة (``STOP``) والأرقام، ثم حذف سابقة ولاحقة واحدة شائعة. والدرجة معامل
Dice للمجموعتين ``2 × المشترك ÷ (عدد الأول + عدد الثاني)``، تُحسب للعنوانين ثم للنصين كاملين
(العنوان والوصف)، وتؤخذ أعلاهما. الكسر دقيق (``Fraction``) فلا يتوقف القرار على تقريب.

**التنبيه:** درجة ≥ العتبة **و** عدد كلمات مشتركة ≥ الحد الأدنى (عنوان من كلمة واحدة لا يكفي). السبب
يُعرض دائماً: الدرجة، والعتبة، وما قورن، والكلمات المشتركة كما كُتبت في البند الجديد.

**حدوده:** تطابق كلمات لا معنى: صياغة أخرى بكلمات أخرى لا تُكتشف، فغياب التنبيه ليس «لا درس مشابهاً».
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from fractions import Fraction

from app.organization.facts import fold
from app.shared.config import Setting, load_defaults

_WORD = re.compile(r"[^\W\d_]+")
_PREFIXES = ("وال", "بال", "كال", "فال", "ال", "لل", "و")
_SUFFIXES = ("يات", "ها", "ات", "ان", "ون", "ين", "يه", "ه", "ي")
_MIN_STEM = 3
STOP = frozenset(
    fold(w)
    for w in "في من على عن إلى مع بين قبل بعد عند حتى خلال ضمن أو ثم أن إن ما لا لم هذا هذه ذلك "
    "التي الذي كل بعض غير أي وفق عبر منذ حول بشأن كما قد تم يتم كان كانت هو هي به بها له لها "
    "فيه فيها عليه عليها منه منها إليه إليها مبادرة مبادرات مشروع مشاريع "
    "برنامج برامج خطة خطط الجهة the of and "
    "for in to a an on with project program initiative plan".split()
)


@dataclass(frozen=True)
class SimilaritySettings:
    threshold: Fraction
    min_shared_words: int

    def __post_init__(self) -> None:
        if not 0 < self.threshold <= 1 or self.min_shared_words < 1:
            raise ValueError("إعدادات organization.lessons.* خارج النطاق")

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> SimilaritySettings:
        s = load_defaults() if settings is None else settings
        return cls(
            Fraction(str(s["organization.lessons.similarity_threshold"].value)),
            int(s["organization.lessons.min_shared_words"].value),
        )


@dataclass(frozen=True)
class Text:
    title: str
    description: str = ""


@dataclass(frozen=True)
class Match:
    score: Fraction
    compared: str  # title | full_text
    shared_words: tuple[str, ...]


def _stem(word: str) -> str:
    for prefix in _PREFIXES:
        if word.startswith(prefix) and len(word) - len(prefix) >= _MIN_STEM:
            word = word[len(prefix) :]
            break
    for suffix in _SUFFIXES:
        if word.endswith(suffix) and len(word) - len(suffix) >= _MIN_STEM:
            return word[: -len(suffix)]
    return word


def stems(raw: str) -> dict[str, str]:
    """جذع الكلمة ← أول صورة لها في النص، بترتيب ظهورها."""
    found: dict[str, str] = {}
    for word in _WORD.findall(fold(raw)):
        if word not in STOP:
            found.setdefault(_stem(word), word)
    return found


def compare(new: Text, known: Text, settings: SimilaritySettings) -> Match | None:
    """التشابه إن بلغ العتبة، وإلا ``None``. عند تساوي الدرجتين يُذكر العنوان."""
    best: Match | None = None
    for compared, a, b in (
        ("title", stems(new.title), stems(known.title)),
        (
            "full_text",
            stems(f"{new.title} {new.description}"),
            stems(f"{known.title} {known.description}"),
        ),
    ):
        shared = tuple(a[s] for s in a if s in b)
        if len(shared) < settings.min_shared_words:
            continue
        score = Fraction(2 * len(shared), len(a) + len(b))
        if score >= settings.threshold and (best is None or score > best.score):
            best = Match(score, compared, shared)
    return best


def comparable(new: Text, settings: SimilaritySettings) -> bool:
    """هل في النص ما يكفي من الكلمات ليكون التنبيه ممكناً أصلاً؟"""
    return len(stems(f"{new.title} {new.description}")) >= settings.min_shared_words
