"""سلسلة التجزئة لسجل التدقيق (C10، T-005): دوال حتمية بلا قاعدة بيانات.

``hash = sha256(prev_hash || canonical_json(الحدث دون hash))`` كما في audit-event.schema.json.
التعريف الدقيق في app/audit/README.md، ومطابقه في SQL: ``audit.event_hash`` (migrations/0001).
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping
from datetime import UTC, datetime

GENESIS_HASH = "0" * 64
"""``prev_hash`` لأول حدث في سلسلة كل مستأجر."""

HASHED_FIELDS = frozenset(
    {
        "seq",
        "id",
        "tenant_id",
        "occurred_at",
        "actor",
        "action",
        "resource",
        "outcome",
        "details",
        "prev_hash",
    }
)
"""الحقول التي تدخل التجزئة: الحدث كاملاً دون ``hash``.

``details`` حاضر دائماً (كائن قد يكون فارغاً).
"""


class CanonicalJsonError(ValueError):
    """قيمة لا تقبلها صيغة canonical JSON المعتمدة."""


def _check(value: object, path: str) -> None:
    if value is None or isinstance(value, bool | int | str):
        return
    if isinstance(value, float):
        raise CanonicalJsonError(
            f"{path}: الأعداد العشرية غير مقبولة في canonical JSON؛ استخدم عدداً صحيحاً أو نصاً"
        )
    if isinstance(value, list | tuple):
        for index, item in enumerate(value):
            _check(item, f"{path}[{index}]")
        return
    if isinstance(value, Mapping):
        for key, item in value.items():
            if not isinstance(key, str):
                raise CanonicalJsonError(f"{path}: مفتاح غير نصي {key!r}")
            _check(item, f"{path}.{key}")
        return
    raise CanonicalJsonError(f"{path}: نوع غير مدعوم {type(value).__name__}")


def canonical_json(value: object) -> bytes:
    """ترميز حتمي: مفاتيح مرتبة بنقاط الترميز، بلا مسافات، و UTF-8 دون تهريب غير ASCII.

    الأعداد الصحيحة فقط؛ التعريف الكامل في app/audit/README.md.
    """
    _check(value, "$")
    text = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return text.encode("utf-8")


def format_timestamp(moment: datetime) -> str:
    """UTC بدقة الميكروثانية ولاحقة Z دائماً: ``YYYY-MM-DDTHH:MM:SS.ffffffZ``."""
    if moment.tzinfo is None or moment.utcoffset() is None:
        raise ValueError("الطابع الزمني يجب أن يحمل منطقة زمنية")
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def event_hash(event: Mapping[str, object]) -> str:
    """تجزئة الحدث، بـ ``hash`` أو دونه.

    يرفض أي حقل زائد أو ناقص عن ``HASHED_FIELDS``.
    """
    body = {key: value for key, value in event.items() if key != "hash"}
    if set(body) != HASHED_FIELDS:
        missing = sorted(HASHED_FIELDS - set(body))
        extra = sorted(set(body) - HASHED_FIELDS)
        raise ValueError(f"حقول الحدث لا تطابق HASHED_FIELDS (ناقص: {missing}، زائد: {extra})")
    prev_hash = body["prev_hash"]
    if not isinstance(prev_hash, str):
        raise ValueError("prev_hash يجب أن يكون نصاً")
    return hashlib.sha256(prev_hash.encode("ascii") + canonical_json(body)).hexdigest()
