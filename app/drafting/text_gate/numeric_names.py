"""أسماء فيها أرقام يتخطاها المدقق الرقمي (Q-231، T-109-cont؛ DS-01.R004).

القائمة بيانات في ``config/text_gate/numeric-names.yaml`` تُقرأ ولا تُكتب وقت التشغيل
(CLAUDE.md §3.3). الرقم يُستثنى **فقط** إن وقع كله داخل اسم من القائمة بنصه: «رؤية 2030» تُتخطى،
و «2031» بجوارها رقم يطلب إسناداً، و «رؤية 20301» ليست الاسم.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.drafting.text_gate.ruleset import CONFIG_DIR, RulesetError, _UniqueKeyLoader

NAMES_PATH = CONFIG_DIR / "numeric-names.yaml"
FORMAT_VERSION = 1
_DIGIT = re.compile(r"[0-9٠-٩۰-۹]")
_PREFIX = r"(?<!\w)(?:[وف]?[بلك]?)"  # سوابق الكلمة العربية المتصلة قبل الاسم
_SPACE = r"[^\S\n]+"


@dataclass(frozen=True)
class NumericNames:
    version: int
    names: tuple[str, ...]
    _regex: re.Pattern[str] | None

    def spans(self, text: str) -> list[tuple[int, int]]:
        """مديات الأسماء المستثناة في النص الأصلي (بلا السابقة المتصلة)."""
        if self._regex is None:
            return []
        return [m.span("name") for m in self._regex.finditer(text)]


def compile_names(version: int, names: tuple[str, ...]) -> NumericNames:
    if not names:
        return NumericNames(version, names, None)
    body = "|".join(
        _SPACE.join(re.escape(part) for part in name.split())
        for name in sorted(names, key=len, reverse=True)
    )
    return NumericNames(version, names, re.compile(rf"{_PREFIX}(?P<name>{body})(?!\w)"))


def parse_names(document: Any) -> NumericNames:
    if not isinstance(document, dict) or document.get("format_version") != FORMAT_VERSION:
        raise RulesetError("صيغة ملف الأسماء ذات الأرقام غير مدعومة")
    entries = document.get("names")
    version = document.get("version")
    if not isinstance(entries, list) or not isinstance(version, int):
        raise RulesetError("ملف الأسماء ذات الأرقام ناقص")
    names: list[str] = []
    for entry in entries:
        name = entry.get("name") if isinstance(entry, dict) else None
        source = entry.get("source") if isinstance(entry, dict) else None
        if not (isinstance(name, str) and isinstance(source, str) and source.strip()):
            raise RulesetError(f"اسم غير صالح في قائمة الاستثناء: {name!r}")
        if name != name.strip() or not _DIGIT.search(name) or name in names:
            raise RulesetError(f"اسم غير صالح في قائمة الاستثناء: {name!r}")
        names.append(name)
    return compile_names(version, tuple(names))


@lru_cache(maxsize=1)
def load_names(path: Path = NAMES_PATH) -> NumericNames:
    document = yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)  # noqa: S506 - SafeLoader
    return parse_names(document)
