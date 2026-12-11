"""مسطرة التقييم كبيانات (C3 «مسطرة تقييم: مستويات وأوصاف»؛ DS-06.R002، DS-06.R004، DS-06.R007).

للإطار كله أو لعقدة بعينها، وكل أجزائها اختيارية:
- **الخصائص** (``attributes``): مثل خصائص بطاقة أبوظبي التسع A..I.
- **نطاقات التغطية** (``bands``): عتبات من 0 إلى 100، كل نطاق يبدأ من ``low``؛ القيمة تقع في آخر
  نطاق بلغت بدايته (``band_for``).
- **السقوف** (``caps``): خاصية تحدّ أخرى، مثل «A تحدّ B و C» و «D تحدّ E..I» (``apply_caps``).
- **النجوم** (``stars``): مستوى نجوم بأدنى درجة موزونة، والسقف ``max_stars`` (عقد
  ``framework-criterion.star_scale``)؛ إلزامية لإطار ``star_rating``.
- **المستويات** (``levels``): مستويات نضج بدرجة ووصف.

الحساب هنا تعريف المسطرة لا تشغيل التقييم (محرك ``maturity.rubric`` في T-107).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from app.framework.issues import Issue

PART_AR = {"attributes": "الخصائص", "bands": "نطاقات التغطية", "caps": "السقوف",
           "stars": "النجوم", "levels": "المستويات"}  # fmt: skip
MAX_STARS = 7  # سقف صلب في framework-criterion.star_scale.max_stars
ZERO, HUNDRED = Decimal(0), Decimal(100)


@dataclass(frozen=True)
class Attribute:
    code: str
    label_ar: str


@dataclass(frozen=True)
class Band:
    code: str
    label_ar: str
    low: Decimal
    high: Decimal


@dataclass(frozen=True)
class Cap:
    by: str
    capped: str


@dataclass(frozen=True)
class Star:
    stars: int
    min_score: Decimal
    label_ar: str | None = None


@dataclass(frozen=True)
class Level:
    code: str
    label_ar: str
    score: Decimal
    description_ar: str | None = None


@dataclass(frozen=True)
class Rubric:
    attributes: tuple[Attribute, ...] = ()
    bands: tuple[Band, ...] = ()
    caps: tuple[Cap, ...] = ()
    stars: tuple[Star, ...] = ()
    levels: tuple[Level, ...] = ()

    @property
    def empty(self) -> bool:
        return not (self.attributes or self.bands or self.caps or self.stars or self.levels)

    @property
    def max_stars(self) -> int | None:
        return max((s.stars for s in self.stars), default=None)

    def as_dict(self) -> dict[str, Any]:
        return {
            "attributes": [{"code": a.code, "label_ar": a.label_ar} for a in self.attributes],
            "bands": [{"code": b.code, "label_ar": b.label_ar, "low": _d(b.low),
                       "high": _d(b.high)} for b in self.bands],
            "caps": [{"by": c.by, "capped": c.capped} for c in self.caps],
            "stars": [{"stars": s.stars, "min_score": _d(s.min_score), "label_ar": s.label_ar}
                      for s in self.stars],
            "levels": [{"code": lv.code, "label_ar": lv.label_ar, "score": _d(lv.score),
                        "description_ar": lv.description_ar} for lv in self.levels],
        }  # fmt: skip

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Rubric:
        return cls(
            tuple(Attribute(a["code"], a["label_ar"]) for a in data.get("attributes", ())),
            tuple(Band(b["code"], b["label_ar"], Decimal(b["low"]), Decimal(b["high"]))
                  for b in data.get("bands", ())),
            tuple(Cap(c["by"], c["capped"]) for c in data.get("caps", ())),
            tuple(Star(int(s["stars"]), Decimal(s["min_score"]), s.get("label_ar"))
                  for s in data.get("stars", ())),
            tuple(Level(lv["code"], lv["label_ar"], Decimal(lv["score"]), lv.get("description_ar"))
                  for lv in data.get("levels", ())),
        )  # fmt: skip

    def star_scale(self) -> dict[str, Any] | None:
        """صيغة ``framework-criterion.star_scale``."""
        if not self.stars:
            return None
        levels = [{"stars": s.stars, "min_score": _d(s.min_score), "label_ar": s.label_ar}
                  for s in self.stars]  # fmt: skip
        return {"max_stars": self.max_stars, "levels": levels}


def _d(value: Decimal) -> str:
    return format(value.normalize(), "f")


Where = Callable[[str, int], tuple[str, int]]
"""(الجزء، فهرس العنصر) ← (الورقة، السطر) لرسالة الخطأ."""


def check_rubric(rubric: Rubric, framework_type: str | None, where: Where) -> list[Issue]:
    """أخطاء المسطرة؛ ``framework_type`` للمسطرة العامة وحدها (``None`` لمسطرة عقدة)."""
    issues: list[Issue] = []

    def add(part: str, index: int, code: str, message: str) -> None:
        sheet, line = where(part, index)
        issues.append(Issue(sheet, line, code, message))

    _unique(add, "attributes", [a.code for a in rubric.attributes])
    _unique(add, "bands", [b.code for b in rubric.bands])
    _unique(add, "levels", [lv.code for lv in rubric.levels])
    for i, band in enumerate(rubric.bands):
        if not ZERO <= band.low <= band.high <= HUNDRED:
            add(
                "bands",
                i,
                "band_range",
                f"النطاق {band.code}: «من» و «إلى» بين 0 و 100 و «من» ≤ «إلى»",
            )
        elif i and band.low <= rubric.bands[i - 1].high:
            add(
                "bands",
                i,
                "band_overlap",
                f"النطاق {band.code} يتداخل مع ما قبله أو لا يليه تصاعدياً",
            )
    if rubric.bands and (rubric.bands[0].low != ZERO or rubric.bands[-1].high != HUNDRED):
        add("bands", 0, "band_coverage", "نطاقات التغطية تبدأ من 0 وتنتهي عند 100")
    known = {a.code for a in rubric.attributes}
    for i, cap in enumerate(rubric.caps):
        if cap.by not in known or cap.capped not in known:
            add(
                "caps",
                i,
                "unknown_attribute",
                f"السقف {cap.by} ← {cap.capped} يشير إلى خاصية غير معرّفة",
            )
        elif cap.by == cap.capped:
            add("caps", i, "cap_self", f"الخاصية {cap.by} لا تحدّ نفسها")
    if not issues and _cyclic(rubric.caps):
        add("caps", 0, "cap_cycle", "السقوف تكوّن دورة")
    _check_stars(rubric, add)
    if framework_type == "star_rating" and not rubric.stars:
        add(
            "stars",
            0,
            "star_scale_required",
            "إطار تصنيف النجوم يتطلب مسطرة نجوم (النجوم وأدنى درجة لكل مستوى)",
        )
    return issues


def _unique(add: Callable[[str, int, str, str], None], part: str, codes: list[str]) -> None:
    seen: set[str] = set()
    for i, code in enumerate(codes):
        if code in seen:
            add(part, i, "duplicate_code", f"الرمز {code} مكرر في {PART_AR[part]}")
        seen.add(code)


def _check_stars(rubric: Rubric, add: Callable[[str, int, str, str], None]) -> None:
    previous: Star | None = None
    for i, star in enumerate(rubric.stars):
        if not 0 <= star.stars <= MAX_STARS:
            add("stars", i, "stars_range", f"عدد النجوم من 0 إلى {MAX_STARS}")
        elif not ZERO <= star.min_score <= HUNDRED:
            add("stars", i, "score_range", "أدنى درجة بين 0 و 100")
        elif previous is not None and (star.stars <= previous.stars
                                       or star.min_score <= previous.min_score):  # fmt: skip
            add("stars", i, "stars_order", "مستويات النجوم تصاعدية في العدد وأدنى الدرجة معاً")
        previous = star


def _cyclic(caps: tuple[Cap, ...]) -> bool:
    edges: dict[str, set[str]] = {}
    for cap in caps:
        edges.setdefault(cap.by, set()).add(cap.capped)
    state: dict[str, int] = {}

    def visit(node: str) -> bool:
        if state.get(node) == 1:
            return True
        if state.get(node) == 2:
            return False
        state[node] = 1
        found = any(visit(n) for n in sorted(edges.get(node, ())))
        state[node] = 2
        return found

    return any(visit(n) for n in sorted(edges))


def band_for(rubric: Rubric, value: Decimal) -> Band | None:
    """النطاق الذي تقع فيه قيمة التغطية: آخر نطاق بلغت بدايته."""
    found = None
    for band in rubric.bands:
        if band.low <= value:
            found = band
    return found


def apply_caps(rubric: Rubric, scores: Mapping[str, Decimal]) -> dict[str, Decimal]:
    """درجات الخصائص بعد السقوف: الخاصية المحدودة لا تتجاوز درجة ما يحدّها (بعد سقفه هو)."""
    result = dict(scores)
    for _ in range(len(rubric.caps) + 1):  # السقوف بلا دورة (check_rubric)، فتستقر
        for cap in rubric.caps:
            if cap.by in result and cap.capped in result:
                result[cap.capped] = min(result[cap.capped], result[cap.by])
    return result
