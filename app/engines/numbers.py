"""قواعد الأرقام المشتركة لمحركات V1.0 (C17، T-107؛ DS-10.R004، DS-01.R005).

- **الحساب** في سياق ``Decimal`` معزول بدقة 28 رقماً معنوياً، فلا يتأثر بالسياق العام للعملية.
- **التقريب** عند الإخراج وحده، نصف للأعلى (02 C5 §خوارزمية التغطية، الخطوة 4): النسب بأربع خانات
  (``ratio``)، والدرجات من 0 إلى 100 بخانتين (``score``). الحساب الوسيط بلا تقريب.
- **الأنماط** المشتركة لمدخلات المحركات: مفتاح عام، ومعرّف دليل، وقائمة معرّفات أدلة مرتبة فريدة.

الدقة والتقريب جزء من تعريف كل محرك يستخدمها: تغييرهما إصدار جديد له.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from decimal import ROUND_HALF_UP, Context, Decimal, localcontext
from typing import Annotated, Any
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

CONTEXT = Context(prec=28, rounding=ROUND_HALF_UP)
RATIO_PLACES = Decimal("0.0001")
SCORE_PLACES = Decimal("0.01")
ZERO, ONE, HUNDRED = Decimal(0), Decimal(1), Decimal(100)

Key = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.:#-]{1,100}$")]
Amount = Annotated[Decimal, Field(allow_inf_nan=False)]
Weight = Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]
Score = Annotated[Decimal, Field(ge=0, le=100, allow_inf_nan=False)]
Ratio = Annotated[str, StringConstraints(pattern=r"^(0\.\d{4}|1\.0000)$")]
SignedRatio = Annotated[str, StringConstraints(pattern=r"^-?\d+\.\d{4}$")]
Fixed = Annotated[str, StringConstraints(pattern=r"^-?\d+\.\d{2,4}$")]


def _sorted_unique(ids: list[UUID]) -> list[UUID]:
    if len(set(ids)) != len(ids):
        raise ValueError("معرّفات الأدلة يجب أن تكون فريدة")
    return sorted(ids, key=str)


EvidenceIds = Annotated[list[UUID], AfterValidator(_sorted_unique)]
"""معرّفات أدلة معتمدة: فريدة، وتُرتَّب عند التحقق فلا يغيّر ترتيبها البصمة."""


class Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


def sorted_by(field: str) -> AfterValidator:
    """قائمة نماذج فريدة بالحقل ``field``، تُرتَّب به عند التحقق فلا يغيّر ترتيبها البصمة."""

    def check(items: list[Any]) -> list[Any]:
        keys = [str(getattr(i, field)) for i in items]
        if len(set(keys)) != len(keys):
            raise ValueError(f"{field} مكرر")
        return sorted(items, key=lambda i: str(getattr(i, field)))

    return AfterValidator(check)


def natural_key(code: str) -> tuple[Any, ...]:
    """ترتيب الرموز طبيعياً: مقاطع الأرقام بقيمتها، فـ ``1.2`` قبل ``1.10`` (Q-284 البند 10). الرمز
    نفسه آخر المفتاح، فالترتيب تام ولو تساوت القيم (``01`` و ``1``)."""
    parts = [p for p in re.split(r"([0-9]+)", code) if p]
    return tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in parts), code


def ratio(value: Decimal) -> str:
    """نسبة بين 0 و 1 بأربع خانات، نصف للأعلى (``coverage-result.$defs.ratio``)."""
    with localcontext(CONTEXT):
        return str(value.quantize(RATIO_PLACES))


def signed_ratio(value: Decimal) -> str:
    with localcontext(CONTEXT):
        return str(value.quantize(RATIO_PLACES))


def score(value: Decimal) -> str:
    """درجة بخانتين، نصف للأعلى."""
    with localcontext(CONTEXT):
        return str(value.quantize(SCORE_PLACES))


def weighted_mean(parts: Iterable[tuple[Decimal, Decimal]]) -> Decimal | None:
    """Σ(وزن × قيمة) ÷ Σ(أوزان)؛ ``None`` إن كان مجموع الأوزان صفراً (لا شيء يُقاس)."""
    with localcontext(CONTEXT):
        total = weights = ZERO
        for weight, value in parts:
            total += weight * value
            weights += weight
        return None if weights == ZERO else total / weights


def union(groups: Iterable[Iterable[UUID]]) -> list[UUID]:
    """اتحاد معرّفات الأدلة مرتباً: إسناد كل رقم إلى أدلته (CLAUDE.md §3.1)."""
    found: set[UUID] = set()
    for group in groups:
        found.update(group)
    return sorted(found, key=str)
