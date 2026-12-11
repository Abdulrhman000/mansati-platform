"""الفحوص البنيوية في البوابة الحتمية: الأقواس ومحارف التحكم في الاتجاه (C7، T-109؛ DS-05.R003).

- **الأقواس:** كل قوس مفتوح يُغلق بنظيره وبالترتيب: ( ) و [ ] و { } و « ». المخالفة تحجب.
- **محارف تجاوز الاتجاه وعزله** (U+202A–U+202E، U+2066–U+2069) في نص مولّد تُخفي ترتيب
  العرض الحقيقي عن القارئ؛ العزل الصحيح للأرقام واللاتينية مهمة التصدير (C8، CLAUDE.md §5)،
  فوجودها في النص نفسه يحجب. علامتا الاتجاه الخفيفتان (U+200E، U+200F) مقبولتان.
"""

from __future__ import annotations

from app.drafting.text_gate.findings import Finding

TG_BRACKET = "TG-020"
TG_BIDI = "TG-021"
STRUCTURE_CATEGORY = "STRUCT"
_PAIRS = {"(": ")", "[": "]", "{": "}", "«": "»"}
_CLOSERS = {close: open_ for open_, close in _PAIRS.items()}
_BIDI = frozenset([*range(0x202A, 0x202F), *range(0x2066, 0x206A)])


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
        elif char in _PAIRS:
            stack.append((char, index))
        elif char in _CLOSERS:
            if stack and stack[-1][0] == _CLOSERS[char]:
                stack.pop()
            else:
                findings.append(_finding(TG_BRACKET, index, text, "أغلق القوس بنظيره"))
    findings.extend(_finding(TG_BRACKET, i, text, "أغلق القوس بنظيره") for _, i in stack)
    return findings
