"""ملاحظة البوابة الحتمية (C7، T-109؛ DS-05.R003): ما رُصد وأين والبديل المقترح، دون تعديل النص."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

Severity = Literal["block", "warn"]
MatchKind = Literal["exact", "partial", "quoted", "structural"]


@dataclass(frozen=True)
class Finding:
    code: str  # رمز العقد ``TG-nnn``
    rule_id: str  # رمز قاعدة الحزمة (``Q89``) أو رمز الفحص البنيوي
    category: str
    start: int  # إزاحة في النص الأصلي كما سُلِّم
    end: int
    text: str
    alternative: str  # اقتراح لا يُطبَّق آلياً
    severity: Severity
    needs_review: bool
    match: MatchKind
    term_en: str | None = None  # مصطلح المسرد إن كانت الملاحظة عن مقابل غير معتمد
    reason: str = ""  # سبب القاعدة إن حملته (الأنماط الآلية، T-206)
