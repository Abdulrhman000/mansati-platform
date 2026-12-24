"""قواعد سجل الأدلة الصافية (C4، T-106؛ DS-07.R011، DS-06.R007): الأخطاء، والفترات، والتحقق من
المدخلات، وحجب الحقول الشخصية. لا قاعدة ولا شبكة هنا.

**الفترة** بصيغة العقد (``kpi-series`` و ``framework-criterion``): ``2025`` أو ``2025-Q2`` أو
``2025-H1`` أو ``2025-03``، وحدودها أول يوم وآخر يوم فيها (شاملان).

**الحجب** (نمط ``org.personal.read``): كل حقل موسوم ``personal`` في عقد ``evidence-item``، في
المستوى الأعلى (``submitted_by`` و ``decided_by``) وفي كل صيغة من ``extracted_metadata`` (المرسل
والمستلمون، ومنشئ المستند ومعدّله)، يُعاد ``***`` لمن لا يملك ``evidence.personal.read``. الأسماء من
العقد نفسه لا من قائمة في الكود.
"""

from __future__ import annotations

import calendar
import re
from collections.abc import Mapping
from datetime import date
from functools import cache
from typing import Any
from uuid import UUID

from app.shared.contracts import load_schema

CONTRACT = "evidence-item"
MASK = "***"
PERIOD = re.compile(r"^(\d{4})(?:-(Q[1-4]|H[12]|\d{2}))?$", re.ASCII)  # أرقام غربية فقط
DECIMAL = re.compile(r"^-?\d+(\.\d+)?$", re.ASCII)
MAX_TITLE, MAX_DESCRIPTION, MAX_REASON = 300, 2000, 1000


class EvidenceNotFound(LookupError):
    """لا دليل أو سلسلة أو بند بهذا المعرّف في مستأجر الفاعل."""


class EvidenceInvalid(ValueError):
    """مدخل مرفوض: ``code`` ثابت ورسالة عربية، و ``errors`` لأخطاء الأسطر إن وُجدت."""

    def __init__(
        self, code: str, message: str, errors: list[dict[str, Any]] | None = None, total: int = 0
    ) -> None:
        super().__init__(message)
        self.code, self.message, self.errors, self.total = code, message, errors or [], total


class EvidenceConflict(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    """الحالة لا تسمح: ليس مسودة، أو ليس مرسلاً، أو فترة مقفلة، أو بديل بلا تدقيق."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


FREQUENCIES = {
    "monthly": "شهري", "quarterly": "ربعي", "semiannual": "نصف سنوي", "annual": "سنوي",
}  # fmt: skip
"""دورية القياس: في منهجية المؤشر وفي قرار التعارض، بالفترات التي تقبلها القيم."""
LOCKED = EvidenceConflict(
    "period_locked", "أدلة هذه الفترة مقفلة؛ الاستبدال بطلب بديل مُدقَّق من مالك المعيار"
)


def period_bounds(period: str) -> tuple[date, date]:
    """أول يوم وآخر يوم في الفترة. صيغة غير صالحة ← ``EvidenceInvalid``."""
    match = PERIOD.match(period)
    if match is None:
        raise EvidenceInvalid(
            "invalid_period", "الفترة بصيغة 2025 أو 2025-Q2 أو 2025-H1 أو 2025-03"
        )
    year, part = int(match[1]), match[2]
    if year == 0:
        raise EvidenceInvalid("invalid_period", "السنة في الفترة تبدأ من 0001")
    if part is None:
        first, last = 1, 12
    elif part[0] == "Q":
        first = 3 * int(part[1]) - 2
        last = first + 2
    elif part[0] == "H":
        first = 6 * int(part[1]) - 5
        last = first + 5
    else:
        first = last = int(part)
        if not 1 <= first <= 12:
            raise EvidenceInvalid("invalid_period", "الشهر في الفترة من 01 إلى 12")
    return date(year, first, 1), date(year, last, calendar.monthrange(year, last)[1])


def text(value: object, field: str, limit: int, required: bool = True) -> str | None:
    """نص المستخدم بعد التشذيب، أو ``None`` إن لم يُطلب. الطول خارج الحدود ← ``EvidenceInvalid``."""
    if value is None and not required:
        return None
    clean = value.strip() if isinstance(value, str) else ""
    if not clean and not required:
        return None
    if not 1 <= len(clean) <= limit:
        raise EvidenceInvalid(f"invalid_{field}", f"الحقل {field} نص من 1 إلى {limit} حرف")
    return clean


def day(value: object) -> date | None:
    if value is None or value == "":
        return None
    try:
        return date.fromisoformat(str(value))
    except ValueError:
        raise EvidenceInvalid("invalid_date", "تاريخ الدليل بصيغة YYYY-MM-DD") from None


def uuid_of(value: object, field: str, required: bool = False) -> UUID | None:
    if value is None or value == "":
        if required:
            raise EvidenceInvalid(f"invalid_{field}", f"الحقل {field} معرّف إلزامي")
        return None
    try:
        return UUID(str(value))
    except ValueError:
        raise EvidenceInvalid(f"invalid_{field}", f"الحقل {field} معرّف غير صالح") from None


def decimal_text(value: object, field: str) -> str:
    raw = (
        str(value).strip() if isinstance(value, (str, int)) and not isinstance(value, bool) else ""
    )
    if not DECIMAL.match(raw):
        raise EvidenceInvalid(f"invalid_{field}", f"الحقل {field} رقم عشري بأرقام غربية كنص")
    return raw


@cache
def _personal() -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(الحقول الشخصية في المستوى الأعلى، والحقول الشخصية في صيغ ``extracted_metadata``)."""
    props = load_schema(CONTRACT)["properties"]
    top = tuple(n for n, p in props.items() if p.get("x-sensitivity") == "personal")
    nested: set[str] = set()
    for variant in props["extracted_metadata"].get("oneOf", []):
        for name, prop in variant.get("properties", {}).items():
            if prop.get("x-sensitivity") == "personal":
                nested.add(name)
    return top, tuple(sorted(nested))


def _masked(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, list):
        return [MASK for _ in value]
    return MASK


def mask_personal(doc: Mapping[str, Any]) -> dict[str, Any]:
    """نسخة من وثيقة ``evidence-item`` بحقولها الشخصية ``***`` (``null`` يبقى)."""
    top, nested = _personal()
    out = {k: (_masked(v) if k in top else v) for k, v in doc.items()}
    meta = out.get("extracted_metadata")
    if isinstance(meta, Mapping):
        out["extracted_metadata"] = {k: (_masked(v) if k in nested else v) for k, v in meta.items()}
    return out
