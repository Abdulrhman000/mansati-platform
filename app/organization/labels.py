"""الوسوم العربية لقيم الهيكل (C2، T-101-cont؛ Q-238؛ DS-02.R008، DS-05.R002).

لكل قيمة مخزنة وسم عربي واحد هو ما يُعرض في الرسائل وما يُقبل في الملف أولاً. الوسم من **مسرد حزمة
الأسلوب** (``config/text_gate/style-pack-v3.json``) حيث يوجد للقيمة مصطلح فيه (``GLOSSARY``)، وإلا
فصياغة الباني [افتراض] إلى أن يعتمد المالك مصطلحاً. الاختبار يتحقق من الأمرين: الوسم يساوي المفضَّل في
المسرد لسوقي ``ae`` و ``sa``، وكل وسم يمر ببوابة النص لسوق ``ae`` بلا ملاحظة.

``ALIASES`` صيغ قديمة أو مرادفة تُقبل في الملف ولا تُعرض: ``قيادة عليا`` كانت الوسم قبل Q-238، فيبقى
الملف القديم مقبولاً.
"""

from __future__ import annotations

from collections.abc import Mapping

LEVEL_AR: Mapping[str, str] = {"sector": "قطاع", "department": "إدارة", "section": "قسم"}
LEADERSHIP_AR: Mapping[str, str] = {"top_leadership": "الإدارة العليا",
                                    "department_head": "مدير إدارة",
                                    "executive_staff": "موظف تنفيذي"}  # fmt: skip
KIND_AR: Mapping[str, str] = {"depends_on": "يعتمد على", "provides_to": "يقدم إلى"}
TASK_CLASS_AR: Mapping[str, str] = {"scheduled": "مجدولة", "approval_gated": "تتطلب اعتماداً"}
ROLE_AR: Mapping[str, str] = {"R": "منفذ", "A": "مساءل", "C": "مستشار", "I": "مبلغ"}
STATUS_AR: Mapping[str, str] = {"active": "نشطة", "inactive": "غير نشطة"}

# القيمة ← المصطلح الإنجليزي في مسرد الحزمة (term_en). "Top management" ← «الإدارة العليا».
GLOSSARY: Mapping[str, str] = {"top_leadership": "Top management"}

ALIASES: Mapping[str, Mapping[str, str]] = {
    "level": {"ادارة": "department"},
    "leadership_level": {"قيادة عليا": "top_leadership"},
    "kind": {"يزود": "provides_to"},
    "task_class": {
        "دورية": "scheduled",
        "تتطلب اعتماد": "approval_gated",
        "بعد الاعتماد": "approval_gated",
    },  # fmt: skip
    "role": {"معتمد": "A", "مُبلَّغ": "I"},
    "status": {"نشط": "active", "غير نشط": "inactive", "منحلة": "inactive"},
}
LABELS: Mapping[str, Mapping[str, str]] = {
    "level": LEVEL_AR, "leadership_level": LEADERSHIP_AR, "kind": KIND_AR,
    "task_class": TASK_CLASS_AR, "role": ROLE_AR, "status": STATUS_AR,
}  # fmt: skip


def accepted(field: str) -> dict[str, str]:
    """ما يُقبل في الملف لحقل (بعد ``casefold``) ← القيمة المخزنة: القيمة ووسمها ومرادفاتها."""
    labels = LABELS[field]
    table = {value.casefold(): value for value in labels}
    table |= {label.casefold(): value for value, label in labels.items()}
    return table | {alias.casefold(): value for alias, value in ALIASES[field].items()}


def hint(field: str) -> str:
    """الوسوم المقبولة للرسالة: «قطاع أو إدارة أو قسم»."""
    return " أو ".join(LABELS[field].values())
