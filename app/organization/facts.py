"""تطبيع الحقائق ومقارنتها الحتمية (C35، T-116؛ DS-02.R003). دوال صافية: لا قاعدة ولا نموذج.

**الحقيقة** اسم وموضوع وفترة، و **الادعاء** قيمة لها من مصدر واحد. الادعاءات بالمفتاح نفسه تُقارن
بقيمها المطبَّعة، وأي اختلاف تعارض يُعرض بكل قيمه ومصادره. لا قيمة تُختار ولا تُصحح هنا.

**ليس تعارضاً** (كتابة لا معنى): الأرقام العربية والفارسية، وفواصل الآلاف، والأصفار الزائدة،
و ``٪``، والنسبة ``0.85`` مقابل ``85%``، وصيغ الفترة والتاريخ، والتطويل والتشكيل والمسافات.

**يُعرض ولا يُخمَّن:** لا هامش تقريب (``85`` و ``85.4`` تعارض)؛ ووحدتان لا تُقارنان
(``not_comparable``)؛ ونصان يختلفان بالهمزة أو التاء المربوطة أو الألف المقصورة وحدها
(``spelling_differs``). والاسم الآخر للحقيقة لا يُعد مرادفاً إلا من القاموس المؤسسي المعتمد
(``synonyms``، T-103). والصيغة الملتبسة (``1,5``) والتاريخ الهجري يُرفضان برسالة.
"""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass
from datetime import date
from decimal import Context, Decimal
from typing import Any

import polars as pl

UNITS = ("percent", "count", "days", "hours", "currency", "score", "ratio")
MIN_YEAR = 1900  # ما دونه هجري أو خطأ: يُرفض ولا يُحوَّل

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_INVISIBLE = re.compile("[\u061c\u200b-\u200f\u202a-\u202e\u2060\u2066-\u2069\ufeff]")
_MARKS = re.compile("[\u0640\u064b-\u0652\u0670]")  # التطويل والتشكيل
_FOLD = str.maketrans("أإآٱىة", "اااايه")
_NUMBER = re.compile(
    r"(-?)(\d{1,3}(?:([,٬ ])\d{3})(?:\3\d{3})*|\d+)(?:[.٫](\d+))?(?: ?([%٪]))?", re.ASCII
)
_MONTHS = {
    name: i
    for i, names in enumerate(
        (
            "يناير january jan",
            "فبراير february feb",
            "مارس march mar",
            "ابريل april apr",
            "مايو may",
            "يونيو june jun",
            "يوليو july jul",
            "اغسطس august aug",
            "سبتمبر september sep",
            "اكتوبر october oct",
            "نوفمبر november nov",
            "ديسمبر december dec",
        ),
        start=1,
    )
    for name in names.split()
}
_ORDINALS = {"الاول": 1, "الثاني": 2, "الثالث": 3, "الرابع": 4}


class FactInvalid(ValueError):
    """قيمة أو فترة لا تُقرأ بلا تخمين: ``code`` ثابت ورسالة عربية."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


@dataclass(frozen=True, order=True)
class Canonical:
    """القيمة بعد التطبيع، و ``family`` ما تُقارن به: وحدة الرقم، أو ``date``، أو ``text``."""

    family: str
    text: str


@dataclass(frozen=True)
class Source:
    evidence_item_id: str
    origin: str  # kpi_value | kpi_baseline | claim
    status: str
    counted: bool
    evidence_date: str | None
    criterion_key: str
    unit_id: str | None
    kpi_series_id: str | None = None
    cited_evidence_id: str | None = None


@dataclass(frozen=True)
class Claim:
    fact: str
    subject: str | None
    period: str | None
    value: Canonical
    raw: str
    source: Source


def _clean(raw: str) -> str:
    """بلا محارف خفية، وبأرقام غربية، ومسافة عادية واحدة."""
    return " ".join(_INVISIBLE.sub("", raw).translate(_DIGITS).split())


def text_key(raw: str) -> str:
    """النص بلا فروق كتابة (ويبقى فرق الهمزة والتاء المربوطة والألف المقصورة)."""
    return _clean(_MARKS.sub("", unicodedata.normalize("NFKC", raw))).casefold()


def fold(raw: str) -> str:
    """مفتاح الاسم: ``text_key`` مع توحيد الهمزة والتاء المربوطة والألف المقصورة."""
    return text_key(raw).translate(_FOLD)


def number(raw: str, unit: str | None) -> Canonical:
    """الرقم بدقته كاملة. ``%`` في النص تعني ``percent``، والنسبة ``ratio`` تُحوَّل إليها."""
    clean = _clean(raw).replace("\u2212", "-")
    if clean[:1] in ("%", "٪"):  # العلامة قبل الرقم في بعض الملفات العربية
        clean = f"{clean[1:].strip()}%"
    match = _NUMBER.fullmatch(clean)
    if match is None:
        raise FactInvalid("invalid_value", "القيمة ليست رقماً واضحاً (مثل 1,250 أو 85.5%)")
    sign, whole, separator, fraction, percent = match.groups()
    if percent:
        if unit not in (None, "percent", "ratio"):
            raise FactInvalid("unit_mismatch", "علامة النسبة لا توافق الوحدة المذكورة")
        unit = "percent"
    if unit is None:
        raise FactInvalid("invalid_unit", "وحدة الرقم إلزامية ولا تُخمَّن")
    if separator:
        whole = whole.replace(separator, "")
    value = Decimal(f"{sign}{whole}.{fraction or 0}")
    exact = Context(prec=len(raw) + 5)  # السياق الافتراضي يقرّب بعد 28 خانة فيخفي فرقاً
    if unit == "ratio":
        unit, value = "percent", value.scaleb(2, exact)
    value = value.normalize(exact)
    return Canonical(unit, format(abs(value) if value.is_zero() else value, "f"))


def date_value(raw: str) -> Canonical:
    """التاريخ الميلادي: ``2025-03-01`` أو ``1/3/2025`` (اليوم أولاً) أو ``1 مارس 2025``."""
    clean = fold(raw).removesuffix("م").strip()
    if m := re.fullmatch(r"(\d{4})([-/.])(\d{1,2})\2(\d{1,2})", clean, re.ASCII):
        parts = (int(m[1]), int(m[3]), int(m[4]))
    elif m := re.fullmatch(r"(\d{1,2})([-/.])(\d{1,2})\2(\d{4})", clean, re.ASCII):
        parts = (int(m[4]), int(m[3]), int(m[1]))
    elif (m := re.fullmatch(r"(\d{1,2}) (\w+) (\d{4})", clean)) and m[2] in _MONTHS:
        parts = (int(m[3]), _MONTHS[m[2]], int(m[1]))
    else:
        parts = (0, 0, 0)
    try:
        if parts[0] < MIN_YEAR:
            raise ValueError
        return Canonical("date", date(*parts).isoformat())
    except ValueError:
        raise FactInvalid(
            "invalid_date", "التاريخ ميلادي كامل: 2025-03-01 أو 1/3/2025 أو 1 مارس 2025"
        ) from None


def text_value(raw: str) -> Canonical:
    key = text_key(raw)
    if not key:
        raise FactInvalid("invalid_value", "القيمة نص غير فارغ")
    return Canonical("text", key)


def period_key(raw: str) -> str:
    """الفترة بصيغة العقد (``2025`` و ``2025-Q1`` و ``2025-H1`` و ``2025-03``)."""
    clean = fold(raw)
    year, part = 0, ""
    if m := re.fullmatch(r"(\d{4})(?:[-/ ]?([qh]\d))?", clean, re.ASCII):
        year, part = int(m[1]), m[2] or ""
    elif m := re.fullmatch(r"([qh]\d)[-/ ]?(\d{4})", clean, re.ASCII):
        year, part = int(m[2]), m[1]
    elif m := re.fullmatch(r"(\d{4})[-/](\d{1,2})", clean, re.ASCII):
        year, part = int(m[1]), f"{int(m[2]):02d}"
    elif m := re.fullmatch(r"(\d{1,2})[-/](\d{4})", clean, re.ASCII):
        year, part = int(m[2]), f"{int(m[1]):02d}"
    elif m := re.fullmatch(r"(الربع|النصف) (\w+) (?:من |عام |لعام |من عام )?(\d{4})", clean):
        letter = "q" if m[1] == "الربع" else "h"
        year, part = int(m[3]), f"{letter}{_ORDINALS.get(m[2], 0)}"
    if year < MIN_YEAR or not re.fullmatch(r"|q[1-4]|h[12]|0[1-9]|1[0-2]", part):
        raise FactInvalid("invalid_period", "الفترة ميلادية: 2025 أو 2025-Q1 أو 2025-H1 أو 2025-03")
    return f"{year}-{part.upper()}" if part else str(year)


# --- المقارنة ---


def _reason(values: Sequence[Canonical]) -> str:
    if len({v.family for v in values}) > 1:
        return "not_comparable"
    if values[0].family == "text" and len({fold(v.text) for v in values}) == 1:
        return "spelling_differs"
    return "values_differ"


def _latest_approved(claims: Sequence[Claim]) -> dict[str, Any] | None:
    """أحدث قيمة معتمدة **للعلم لا للحسم**؛ ``None`` بلا تاريخ، أو إن تعارضت قيم أحدث تاريخ."""
    dated = [(c.source.evidence_date, c) for c in claims if c.source.counted]
    latest = max((d for d, _ in dated if d is not None), default=None)
    newest = [c for d, c in dated if d == latest]
    if latest is None or len({c.value for c in newest}) != 1:
        return None
    return {
        "value": newest[0].value.text,
        "unit": newest[0].value.family,
        "evidence_date": latest,
        "evidence_item_ids": sorted({c.source.evidence_item_id for c in newest}),
    }


def _conflict(key: str, claims: Sequence[Claim], synonyms: Mapping[str, str]) -> dict[str, Any]:
    values = sorted({c.value for c in claims})
    names = sorted({c.fact for c in claims})
    name = synonyms.get(fold(names[0]), names[0])
    sources = {
        v: sorted(
            ({"raw": c.raw, **asdict(c.source)} for c in claims if c.value == v),
            key=lambda s: json.dumps(s, ensure_ascii=False, sort_keys=True),
        )
        for v in values
    }
    return {
        "id": hashlib.sha256(key.encode()).hexdigest(),
        "fact_ar": name,
        "names_ar": names,
        "subject_ar": min((c.subject for c in claims if c.subject), default=None),
        "period": claims[0].period,
        "reason": _reason(values),
        "message_ar": f"يوجد تعارض في «{name}» بين المصادر؛ يرجى الاعتماد الرسمي لإحدى القيم "
        "قبل استخدامها",
        "values": [{"value": v.text, "unit": v.family, "sources": sources[v]} for v in values],
        "latest_approved": _latest_approved(claims),
        "decision_required": True,
    }


def term_key(name: str, synonyms: Mapping[str, str]) -> str:
    """مفتاح الاسم بعد رد مرادفه المعتمد، كاملاً لا جزءاً منه، إلى مصطلحه."""
    return fold(synonyms.get(fold(name), name))


def reconcile(claims: Iterable[Claim], synonyms: Mapping[str, str] | None = None) -> dict[str, Any]:
    """التعارضات كلها، مرتبة ترتيباً ثابتاً لا يتأثر بترتيب المدخل، وعدد ما قورن وما لم يُقارن.
    ``synonyms`` مفتاح الاسم (``fold``) ← المصطلح المعتمد: أسماء المصطلح الواحد حقيقة واحدة،
    و ``names_ar`` يعرض الأسماء كما وردت."""
    known = synonyms or {}
    unique = list(dict.fromkeys(claims))
    groups: dict[str, list[Claim]] = {}
    keys: list[str] = []
    for c in unique:
        key = json.dumps(
            [term_key(c.fact, known), fold(c.subject or ""), c.period], ensure_ascii=False
        )
        keys.append(key)
        groups.setdefault(key, []).append(c)
    frame = pl.DataFrame(
        {
            "key": keys,
            "value": [f"{c.value.family}:{c.value.text}" for c in unique],
            "evidence": [c.source.evidence_item_id for c in unique],
        },
        schema={"key": pl.String, "value": pl.String, "evidence": pl.String},
    )
    facts = (
        frame.group_by("key")
        .agg(pl.col("value").n_unique(), pl.col("evidence").n_unique())
        .sort("key")
    )
    conflicting = facts.filter(pl.col("value") > 1)["key"].to_list()
    single = facts.filter((pl.col("value") == 1) & (pl.col("evidence") == 1)).height
    return {
        "facts": facts.height,
        "agreeing": facts.height - len(conflicting) - single,
        "single_source": single,
        "conflicts": [_conflict(k, groups[k], known) for k in conflicting],
    }
