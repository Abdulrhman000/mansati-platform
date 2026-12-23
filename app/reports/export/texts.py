"""نصوص ملفات التصدير بالعربية (C8، T-113). كل رقم في الملف من سجل أو دليل، لا من هنا."""

from __future__ import annotations

CLASSIFICATION = "سري (confidential)"
MODEL_NOTICE = "صيغ النص بمساعدة نموذج لغوي (llm_assisted)، وراجعه واعتمده إنسان."
EVIDENCE_NOTICE = "كل رقم في النص يليه مرجع دليله، وتفاصيل الأدلة في ملحق الأدلة."
WHOLE = "الإطار كله"
PARTIAL = "المعايير التي يغطيها نطاق مُصدِّر الملف وحدها"
NO_DRAFT = "بنود بلا مسودة"
NO_DRAFT_NOTE = "هذه البنود لم تُكتب لها مسودة في هذه النسخة من الإطار:"
CLAIM_EVIDENCE = "أدلة ادعاءات هذا البند: "
ANNEX = "ملحق الأدلة"
REFERENCES = "المراجع"
REFERENCES_NOTE = "يُطلب الدليل المرجعي من ناشره؛ لا يرفق النظام ملفه ولا نصه."
NONE = "لا يوجد"

REPORT_NOTE = (
    "هذا التقرير ملاحظات تدقيق كتبها المدقق وصنّفها. لا درجة فيه ولا نسبة ولا وزن، "
    "ولا يستنتج النظام تصنيفاً من حالة تطبيق البند."
)
CATEGORIES = {"A": "ملاحظة رئيسية", "B": "ملاحظة فرعية", "C": "توصية"}
"""معنى الفئات من Q-308 وحده: A رئيسية، و B فرعية، و C توصية."""
UNCLASSIFIED = "بنود حالتها غير مكتملة بلا ملاحظة مصنفة"
UNCLASSIFIED_NOTE = (
    "حكم إنسان على هذه البنود بأنها مطبقة جزئياً أو غير مطبقة، ولم يكتب المدقق لها ملاحظة."
)
OPEN = "مفتوحة"

GAP_TYPES = {
    "missing_evidence": "متطلب بلا دليل معتمد",
    "unapproved_evidence": "دليل قُدِّم ولم يُعتمد",
    "incomplete_results_period": "فترة نتائج ناقصة",
    "kpi_without_baseline": "مؤشر بلا خط أساس",
    "kpi_without_methodology": "مؤشر بلا منهجية قياس موثقة",
    "undocumented_practice": "ممارسة قائمة غير موثقة في الإطار",
    "partial_practice": "ممارسة مطبقة جزئياً",
    "unsupported_claim": "ادعاء بلا دليل معتمد",
    "existence_without_effectiveness": "ممارسة قائمة بلا أثر مثبت",
    "maturity_below_target": "نضج دون المستهدف",
    "capability_missing": "قدرة ناقصة",
    "risk_above_threshold": "خطر فوق الحد",
}
SEVERITIES = {"high": "عالية", "medium": "متوسطة", "low": "منخفضة"}
GAP_REASONS = {
    "requirements": "متطلبات لم تُستوفَ",
    "scope": "وحدات لم يشملها الدليل",
    "no_approved_evidence": "لا دليل معتمداً",
    "rejected_evidence": "الدليل مرفوض",
    "not_improving": "النتائج لا تتحسن",
    "no_results": "لا نتائج مسجلة",
    "moved": "نُقل البند في النسخة الجديدة",
    "removed": "حُذف البند من النسخة الجديدة",
}
YES, NO = "نعم", "لا"
COVERED, UNCOVERED, UNMEASURED = "مغطى", "غير مغطى", "غير مقاس"
FROM_CHILDREN = "محسوب من بنوده"
"""بند بلا متطلبات تخصه، ونتيجته من بنوده الفرعية."""
BASES = {
    "weighted": "أوزان الإطار",
    "count": "حصة عدد المتطلبات",
    "unweighted": "بلا نسبة: لا أوزان في الإطار",
}
NOT_A_RATIO = "لا نسبة"
NO_EVIDENCE = "لا دليل معتمداً"
"""التغطية الصفرية بلا دليل تُكتب نصاً: لا رقم بلا دليل معتمد يسنده."""
KINDS = {"file": "ملف", "kpi_series": "سلسلة مؤشر"}
SHEET_SUMMARY, SHEET_GAPS = "الملخص", "الفجوات"
SHEET_COVERAGE, SHEET_EVIDENCE = "التغطية", "الأدلة"
