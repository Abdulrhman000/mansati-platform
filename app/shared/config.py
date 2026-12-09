"""تحميل الإعدادات الافتراضية من ``config/`` (دستور الأرقام P-01).

كل رقم في الرؤية إعداد قابل للضبط بقيمة افتراضية موثقة المصدر، لا ثابت في الكود.
كل إعداد ورقي في الملف جدول TOML بالحقول: ``value`` و ``unit`` و ``status`` و ``source``.
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULTS_PATH = Path(__file__).resolve().parents[2] / "config" / "defaults.toml"

# وسوم الثقة المعتمدة في الوثائق: تقدير، وهدف، وقرار موقّع.
STATUSES = frozenset({"تقدير", "هدف", "قرار"})
_REQUIRED = ("value", "unit", "status", "source")


class ConfigError(ValueError):
    """ملف إعدادات غير صالح."""


@dataclass(frozen=True)
class Setting:
    key: str
    value: int | float
    unit: str
    status: str
    source: str


def _is_leaf(table: dict[str, Any]) -> bool:
    return "value" in table


def _parse_leaf(key: str, table: dict[str, Any]) -> Setting:
    missing = [field for field in _REQUIRED if field not in table]
    if missing:
        raise ConfigError(f"الإعداد {key} ينقصه: {', '.join(missing)}")
    extra = sorted(set(table) - set(_REQUIRED))
    if extra:
        raise ConfigError(f"الإعداد {key} يحمل حقولاً غير معروفة: {', '.join(extra)}")
    value = table["value"]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ConfigError(f"قيمة الإعداد {key} يجب أن تكون رقماً")
    if table["status"] not in STATUSES:
        raise ConfigError(f"وسم الثقة للإعداد {key} غير معروف: {table['status']!r}")
    for field in ("unit", "source"):
        if not isinstance(table[field], str) or not table[field].strip():
            raise ConfigError(f"الحقل {field} للإعداد {key} فارغ")
    return Setting(key, value, table["unit"], table["status"], table["source"])


def _walk(prefix: str, table: dict[str, Any], out: dict[str, Setting]) -> None:
    for name, node in table.items():
        key = f"{prefix}.{name}" if prefix else name
        if not isinstance(node, dict):
            raise ConfigError(f"رقم أو قيمة خارج جدول إعداد موثق: {key}")
        if _is_leaf(node):
            out[key] = _parse_leaf(key, node)
        else:
            _walk(key, node, out)


def parse_settings(document: dict[str, Any]) -> dict[str, Setting]:
    """يتحقق من وثيقة TOML محللة ويعيد الإعدادات بمفاتيحها المنقوطة."""
    settings: dict[str, Setting] = {}
    _walk("", document, settings)
    return settings


def load_defaults(path: Path = DEFAULTS_PATH) -> dict[str, Setting]:
    """يقرأ ملف الإعدادات الافتراضية ويتحقق منه."""
    with path.open("rb") as handle:
        return parse_settings(tomllib.load(handle))
