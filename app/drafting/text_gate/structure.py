"""الفحوص البنيوية في البوابة الحتمية: الأقواس ومحارف التحكم في الاتجاه (C7، T-109؛ DS-05.R003).

- **الأقواس:** كل قوس مفتوح يُغلق بنظيره وبالترتيب: ( ) و [ ] و { } و « ». المخالفة تحجب.
- **محارف تجاوز الاتجاه وعزله** (U+202A–U+202E، U+2066–U+2069) في نص مولّد تُخفي ترتيب
  العرض الحقيقي عن القارئ؛ العزل الصحيح للأرقام واللاتينية مهمة التصدير (C8، CLAUDE.md §5)،
  فوجودها في النص نفسه يحجب. علامتا الاتجاه الخفيفتان (U+200E، U+200F) مقبولتان.
- **المحارف الخفية والتالفة** (T-214): محرف تحكم غير السطر والجدولة، أو بديل UTF-16 منفرد، أو
  محرف خفي لا يزيله التطبيع (الواصلة اللينة و U+2060 ومحددات الشكل): لا يراها المراجع، وقد تقطع
  عبارة ممنوعة فلا تُطابَق. تحجب.
"""

from __future__ import annotations

import unicodedata

from app.drafting.text_gate.findings import Finding
from app.drafting.text_gate.normalize import is_dropped

TG_BRACKET = "TG-020"
TG_BIDI = "TG-021"
TG_HIDDEN = "TG-022"
STRUCTURE_CATEGORY = "STRUCT"
_PAIRS = {"(": ")", "[": "]", "{": "}", "«": "»"}
_CLOSERS = {close: open_ for open_, close in _PAIRS.items()}
_BIDI = frozenset([*range(0x202A, 0x202F), *range(0x2066, 0x206A)])

_HIDDEN = frozenset(["Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"])
_VISIBLE = frozenset([*"\t\n\r", *map(chr, range(0x0600, 0x0606)), "\u06dd"])
_SELECTORS = frozenset([0x034F, 0x115F, 0x1160, 0x3164, 0xFFA0, *range(0xFE00, 0xFE10),
                        *range(0xE0100, 0xE01F0)])  # fmt: skip


def hidden(char: str) -> bool:
    """محرف لا يظهر للمراجع ولا يعرفه التطبيع، أو لا يصلح في نص أصلاً."""
    if char in _VISIBLE or is_dropped(char):
        return False
    return unicodedata.category(char) in _HIDDEN or ord(char) in _SELECTORS


def _finding(code: str, index: int, text: str, alternative: str) -> Finding:
    return Finding(
        code=code,
        rule_id=code,
        category=STRUCTURE_CATEGORY,
        start=index,
        end=index + 1,
        text=text[index],
        alternative=alternative,
        severity="block",
        needs_review=False,
        match="structural",
    )


def structural_findings(text: str) -> list[Finding]:
    findings: list[Finding] = []
    stack: list[tuple[str, int]] = []
    for index, char in enumerate(text):
        if ord(char) in _BIDI:
            findings.append(_finding(TG_BIDI, index, text, "احذف المحرف؛ العزل عند التصدير"))
        elif hidden(char):
            findings.append(_finding(TG_HIDDEN, index, text, "احذف المحرف الخفي"))
        elif char in _PAIRS:
            stack.append((char, index))
        elif char in _CLOSERS:
            if stack and stack[-1][0] == _CLOSERS[char]:
                stack.pop()
            else:
                findings.append(_finding(TG_BRACKET, index, text, "أغلق القوس بنظيره"))
    findings.extend(_finding(TG_BRACKET, i, text, "أغلق القوس بنظيره") for _, i in stack)
    return findings
