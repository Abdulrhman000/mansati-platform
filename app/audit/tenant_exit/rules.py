"""ما ينتظر قرار المالك قبل تصدير جهة أو حذفها على تثبيت حقيقي (C12، T-213-cont؛ ADR-005).

الوثائق تطلب التصدير الكامل والحذف بشهادة "بعد نافذة تصدير قابلة للضبط"، ولا تقول هل يُشفر
التصدير وكيف تفتحه الجهة، ولا كم يوماً النافذة. فلا يعمل أي منهما حتى يُسجَّل القرار في الإعداد
بحالة "قرار"، كما في حذف النسخ الاحتياطية.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.shared import config

PLAIN = 1
"""مجلد مفتوح الصيغة بلا تشفير، يحميه من يستلمه. الخيار الوحيد المبني؛ غيره يُرفض."""


@dataclass(frozen=True)
class Rules:
    export_blocked: str | None
    deletion_blocked: str | None
    window_days: int


def current() -> Rules:
    known = config.load_defaults()
    protection = known["tenant_exit.export_protection"]
    window = known["tenant_exit.export_window_days"]
    export = None
    if protection.status != "قرار":
        export = "حماية ملف التصدير وطريقة فتحه لم يقررهما المالك بعد"
    elif protection.value != PLAIN:
        export = "طريقة حماية التصدير المقررة غير مبنية بعد"
    deletion = None
    if window.status != "قرار":
        deletion = "مدة نافذة التصدير قبل الحذف لم يقررها المالك بعد"
    return Rules(export, deletion, int(window.value))
