"""مصفوفة السجل ``register_matrix`` (C26، T-110؛ DS-05.R001، DS-05.R006).

المصفوفة **بيانات** في ``config/register/register-matrix.json`` تُقرأ ولا تُكتب وقت التشغيل
(CLAUDE.md §3.3): لكل جمهور (``audience_level`` من الرسم المؤسسي) ملف أساسي (الرسمية وطول الجمل
والمصطلحات والمقدمة والختام)، ولكل خلية (جمهور × موقف) الموقف ونبرة الإنذار، ولكل نوع مستند ما
يثبّته من الجمهور أو الموقف.

**السجلات الأربعة والمواقف الأربعة (T-206):** الملف يُرفض إن نقصت خلية أو تكررت، فلا جمهور بلا ملف
لموقف من مواقفه. ومصفوفة الجهة (``tenant.py``) بالبنية نفسها. مدخل C26 ``role`` بلا قيم معرّفة في
المواصفات، فلا يُقرأ ولا يُخترع (Q-288 البند 3).
"""

from __future__ import annotations

import json
from collections.abc import Collection
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

MATRIX_PATH = Path(__file__).resolve().parents[2] / "config" / "register" / "register-matrix.json"
FORMAT_VERSION = 1

# قيم C26 كلها (02-component-specs)، وهي قيم ``skill-manifest.register`` الأربع (Q-99).
AUDIENCE_LEVELS = ("top_leadership", "department_head", "executive_staff", "customer")
SITUATIONS = ("achievement", "early_warning", "request", "escalation")
CUSTOMER = "customer"

AUDIENCE_FIELDS = ("label_ar", "formality_ar", "sentence_length_ar", "terminology_ar",
                   "opening_ar", "closing_ar")  # fmt: skip
_MAX_TEXT = 300


class MatrixError(ValueError):
    """ملف مصفوفة لا يطابق البنية."""


@dataclass(frozen=True)
class Audience:
    level: str
    label_ar: str
    formality_ar: str
    sentence_length_ar: str
    terminology_ar: str
    opening_ar: str
    closing_ar: str


@dataclass(frozen=True)
class Cell:
    stance_ar: str
    alarm_tone_ar: str | None


@dataclass(frozen=True)
class DocumentType:
    code: str
    label_ar: str
    audience: str | None  # None: من موقع القارئ في الرسم
    situation: str | None  # None: من المستدعي
    internal: bool = False
    """مستند داخلي لا يُوجَّه إلى متعامل."""


@dataclass(frozen=True)
class RegisterMatrix:
    version: int
    audiences: dict[str, Audience]
    situations: dict[str, str]  # الموقف ← وسمه العربي
    cells: dict[tuple[str, str], Cell]
    document_types: dict[str, DocumentType]
    source: Literal["platform", "tenant"] = "platform"
    """رقما نسختي المنصة والجهة مستقلان، فالمصدر جزء من هوية النسخة."""


def _required(entry: dict[str, Any], key: str, owner: str) -> str:
    value = entry.get(key)
    if (not isinstance(value, str) or not value.strip() or len(value) > _MAX_TEXT
            or not value.isprintable()):  # fmt: skip
        raise MatrixError(f"{owner}: الحقل {key} سطر مطلوب بطول لا يتجاوز {_MAX_TEXT}")
    return value


def _optional(entry: dict[str, Any], key: str, owner: str) -> str | None:
    return None if entry.get(key) is None else _required(entry, key, owner)


def _mapping(value: Any, owner: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise MatrixError(f"{owner}: يُتوقع كائن")
    return value


def _flag(entry: dict[str, Any], key: str, owner: str) -> bool:
    value = entry.get(key, False)
    if not isinstance(value, bool):
        raise MatrixError(f"{owner}: الحقل {key} قيمته true أو false")
    return value


def _value(value: Any, allowed: Collection[str], owner: str) -> str | None:
    if value is not None and (not isinstance(value, str) or value not in allowed):
        raise MatrixError(f"{owner}: قيمة غير مبنية في المصفوفة «{value}»")
    return value


def parse_matrix(doc: Any) -> RegisterMatrix:
    doc = _mapping(doc, "المصفوفة")
    if doc.get("format_version") != FORMAT_VERSION:
        raise MatrixError(f"صيغة المصفوفة غير مدعومة: يُتوقع {FORMAT_VERSION}")
    version = doc.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise MatrixError("إصدار المصفوفة عدد صحيح موجب")
    audiences: dict[str, Audience] = {}
    for level, entry in _mapping(doc.get("audiences"), "audiences").items():
        _value(level, AUDIENCE_LEVELS, "audiences")
        entry = _mapping(entry, level)
        audiences[level] = Audience(level, *(_required(entry, k, level) for k in AUDIENCE_FIELDS))
    situations: dict[str, str] = {}
    for code, entry in _mapping(doc.get("situations"), "situations").items():
        _value(code, SITUATIONS, "situations")
        situations[code] = _required(_mapping(entry, code), "label_ar", code)
    if not audiences or not situations:
        raise MatrixError("المصفوفة بلا جمهور أو بلا موقف")
    cells: dict[tuple[str, str], Cell] = {}
    raw_cells = doc.get("cells")
    if not isinstance(raw_cells, list):
        raise MatrixError("cells: يُتوقع قائمة")
    for entry in raw_cells:
        entry = _mapping(entry, "cells")
        key = (str(entry.get("audience")), str(entry.get("situation")))
        if key[0] not in audiences or key[1] not in situations or key in cells:
            raise MatrixError(f"خلية لجمهور أو موقف غير معرّف، أو مكررة: {key}")
        owner = f"{key[0]}×{key[1]}"
        cells[key] = Cell(_required(entry, "stance_ar", owner),
                          _optional(entry, "alarm_tone_ar", owner))  # fmt: skip
    missing = [(a, s) for a in audiences for s in situations if (a, s) not in cells]
    if missing:
        raise MatrixError(f"خلايا ناقصة في المصفوفة: {missing}")
    early = [k for k, c in cells.items() if k[1] == "early_warning" and c.alarm_tone_ar is None]
    if early:
        raise MatrixError(f"خلية إنذار مبكر بلا نبرة إنذار: {early}")
    types: dict[str, DocumentType] = {}
    for code, entry in _mapping(doc.get("document_types"), "document_types").items():
        entry = _mapping(entry, code)
        types[code] = DocumentType(
            code, _required(entry, "label_ar", code),
            _value(entry.get("audience"), audiences, code),
            _value(entry.get("situation"), situations, code), _flag(entry, "internal", code),
        )  # fmt: skip
        if types[code].internal and types[code].audience == CUSTOMER:
            raise MatrixError(f"{code}: مستند داخلي لا يُوجَّه إلى متعامل")
    return RegisterMatrix(version, audiences, situations, cells, types)


def document(matrix: RegisterMatrix) -> dict[str, Any]:
    """محتوى المصفوفة بحقولها المعروفة وحدها، بلا رقم نسخة: ما يُحفظ لمصفوفة الجهة وتُحسب بصمته."""

    def plain(item: Any, key: str) -> dict[str, Any]:
        return {k: v for k, v in asdict(item).items() if k != key}

    return {
        "format_version": FORMAT_VERSION,
        "audiences": {k: plain(a, "level") for k, a in matrix.audiences.items()},
        "situations": {k: {"label_ar": v} for k, v in matrix.situations.items()},
        "cells": [{"audience": a, "situation": s, **asdict(c)}
                  for (a, s), c in sorted(matrix.cells.items())],
        "document_types": {k: plain(t, "code") for k, t in matrix.document_types.items()},
    }  # fmt: skip


def _unique_pairs(pairs: list[tuple[Any, Any]]) -> dict[Any, Any]:
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise MatrixError("مفتاح مكرر في ملف المصفوفة")
    return dict(pairs)


@lru_cache(maxsize=1)
def load_matrix(path: Path = MATRIX_PATH) -> RegisterMatrix:
    """المصفوفة الافتراضية للمنصة. مصفوفة المستأجر الخاصة تُمرَّر لـ ``choose`` بدلها."""
    return parse_matrix(json.loads(path.read_text(encoding="utf-8"),
                                   object_pairs_hook=_unique_pairs))  # fmt: skip
