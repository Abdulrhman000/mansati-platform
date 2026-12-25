"""أسماء فيها أرقام يتخطاها المدقق الرقمي (Q-231، T-109-cont؛ DS-01.R004).

القائمة بيانات في ``config/text_gate/numeric-names.yaml`` تُقرأ ولا تُكتب وقت التشغيل
(CLAUDE.md §3.3). الرقم يُستثنى **فقط** إن وقع كله داخل اسم من القائمة: «رؤية 2030» تُتخطى،
و «2031» بجوارها رقم يطلب إسناداً، و «رؤية 20301» ليست الاسم.

**المطابقة بعد التطبيع (Q-243، T-109-cont2):** الرقم الغربي يطابق نظيريه العربي الهندي (٠–٩)
والفارسي (۰–۹)، والفاصلة العشرية ``.`` تطابق ``٫``، والحرف اللاتيني يطابق بلا اعتبار للحالة:
«رؤية ٢٠٣٠» و «iso 9001» و «GEM ٢٫١» هي الأسماء نفسها. ما سوى ذلك بنصه، فلا تطبيع للحروف
العربية هنا: الاسم يُكتب في القائمة بالصيغة المعتمدة.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.drafting.text_gate.normalize import plain_letters
from app.drafting.text_gate.ruleset import CONFIG_DIR, RulesetError, _UniqueKeyLoader

NAMES_PATH = CONFIG_DIR / "numeric-names.yaml"
FORMAT_VERSION = 1
_DIGIT = re.compile(r"[0-9٠-٩۰-۹]")
_PREFIX = r"(?<!\w)(?:[وف]?[بلك]?)"  # سوابق الكلمة العربية المتصلة قبل الاسم
_SPACE = r"[^\S\n]+"
_ARABIC_INDIC = "٠١٢٣٤٥٦٧٨٩"
_PERSIAN = "۰۱۲۳۴۵۶۷۸۹"
_FOLD = str.maketrans(_ARABIC_INDIC + _PERSIAN + "٫", "0123456789" * 2 + ".")


@dataclass(frozen=True)
class NumericNames:
    version: int
    names: tuple[str, ...]
    _regex: re.Pattern[str] | None

    def spans(self, text: str) -> list[tuple[int, int]]:
        """مديات الأسماء المستثناة في النص الأصلي (بلا السابقة المتصلة)."""
        if self._regex is None:
            return []
        view = plain_letters(text)
        return [view.span(*m.span("name")) for m in self._regex.finditer(view.text)]


def fold(name: str) -> str:
    """مفتاح المقارنة: أرقام غربية وفاصلة ``.`` وحالة صغيرة (Q-243)."""
    return name.translate(_FOLD).casefold()


def _char(char: str) -> str:
    """نمط المحرف الواحد: الرقم بصوره الثلاث، والفاصلة العشرية بصورتيها، وغيره بنصه."""
    folded = char.translate(_FOLD)
    if folded.isascii() and folded.isdigit():
        digit = int(folded)
        return f"[{folded}{_ARABIC_INDIC[digit]}{_PERSIAN[digit]}]"
    if folded == ".":
        return "[.٫]"
    return re.escape(char)


def _pattern(name: str) -> str:
    return _SPACE.join("".join(_char(c) for c in part) for part in name.split())


def compile_names(version: int, names: tuple[str, ...]) -> NumericNames:
    if not names:
        return NumericNames(version, names, None)
    body = "|".join(_pattern(name) for name in sorted(names, key=len, reverse=True))
    # IGNORECASE يطوي الحالة اللاتينية وحدها؛ الحروف العربية بلا حالة فلا يمسها
    regex = re.compile(rf"{_PREFIX}(?P<name>{body})(?!\w)", re.IGNORECASE)
    return NumericNames(version, names, regex)


def parse_names(document: Any) -> NumericNames:
    if not isinstance(document, dict) or document.get("format_version") != FORMAT_VERSION:
        raise RulesetError("صيغة ملف الأسماء ذات الأرقام غير مدعومة")
    entries = document.get("names")
    version = document.get("version")
    if not isinstance(entries, list) or not isinstance(version, int):
        raise RulesetError("ملف الأسماء ذات الأرقام ناقص")
    names: list[str] = []
    folded: set[str] = set()
    for entry in entries:
        name = entry.get("name") if isinstance(entry, dict) else None
        source = entry.get("source") if isinstance(entry, dict) else None
        if not (isinstance(name, str) and isinstance(source, str) and source.strip()):
            raise RulesetError(f"اسم غير صالح في قائمة الاستثناء: {name!r}")
        if name != name.strip() or not _DIGIT.search(name) or fold(name) in folded:
            raise RulesetError(f"اسم غير صالح في قائمة الاستثناء: {name!r}")
        names.append(name)
        folded.add(fold(name))
    return compile_names(version, tuple(names))


@lru_cache(maxsize=1)
def load_names(path: Path = NAMES_PATH) -> NumericNames:
    document = yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)  # noqa: S506 - SafeLoader
    return parse_names(document)
