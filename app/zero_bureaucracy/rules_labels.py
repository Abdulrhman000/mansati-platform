"""أسماء عربية لقيم نسخة القواعد كما يقرؤها من يعتمدها (T-203-cont). النصوص [يراجعه المالك].

موضع لا اسم له يظهر كما هو ولا يُخفى.
"""

from __future__ import annotations

from collections.abc import Mapping
from functools import lru_cache
from typing import Any

from app.zero_bureaucracy.triage import platform_rules

AREAS: Mapping[str, str] = {
    "patterns": "أنماط الهدر", "dictionary": "قاموس العبارات", "human_act": "القيد البشري",
    "settings": "الإعدادات", "formulas": "المعادلات", "lists": "القوائم", "criteria": "المعايير",
}  # fmt: skip
SINGLES: Mapping[str, str] = {
    "path_order": "ترتيب المسارات", "waste_source_ar": "مصدر تصنيف الهدر",
    "dictionary_source_ar": "مصدر قاموس العبارات",
    "ranking_minimum": "أدنى عدد إجراءات للترتيب المئيني", "complexity": "التعقيد الرقمي",
}  # fmt: skip
THRESHOLDS: Mapping[str, str] = {
    "waiting_days": "أيام الانتظار التي تفعّل النمط",
    "hours_per_day": "ساعات يوم العمل",
    "simplify_complexity": "درجة التعقيد التي توجب التبسيط",
    "auto_readiness": "الجاهزية اللازمة للأتمتة",
    "auto_maturity_max": "أعلى نضج تُقترح عنده الأتمتة",
    "readiness_dimensions": "أدنى عدد أبعاد للجاهزية",
    "unused_automation_maturity_max": "أعلى نضج لنمط الأتمتة غير المستغلة",
    "agent_volume": "أدنى حجم سنوي للوكيل",
    "agent_data_readiness": "جاهزية البيانات اللازمة للوكيل",
    "reference_chars": "أدنى طول لمرجع القيد البشري",
    "minutes_per_step": "دقائق المتعامل لكل خطوة",
    "minutes_per_visit": "دقائق المتعامل لكل زيارة",
    "minutes_per_document": "دقائق المتعامل لكل مستند",
}
COMPLEXITY: Mapping[str, str] = {
    "screens": "الشاشات", "fields": "الحقول", "back_approvals": "الموافقات الخلفية",
    "manual_interventions": "التدخلات اليدوية", "data_rerequests": "إعادة طلب البيانات",
    "systems": "الأنظمة",
}  # fmt: skip
MEASURES: Mapping[str, str] = {
    "pattern_share": "حصة الأنماط المفعّلة", "fired_patterns": "عدد الأنماط المفعّلة",
    "annual_volume": "الحجم السنوي", "customer_minutes": "دقائق المتعامل",
    "customer_minutes_yearly": "دقائق المتعاملين في السنة",
    "processing_minutes": "دقائق المعالجة",
}  # fmt: skip
PARTS: Mapping[str, str] = {
    "value": "القيمة", "basis": "أساس القيمة", "threshold": "العتبة", "name_ar": "الاسم",
    "waste": "نوع الهدر", "drives": "المسار الذي يقود إليه", "treatment": "المسار الذي يقود إليه",
    "code": "الرمز", "phrase": "العبارة", "pattern": "النمط", "priority": "الأولوية",
    "field": "البند", "key": "الرمز", "offset": "ما يُطرح", "multiplier": "المضاعف", "cap": "السقف",
    "weight": "الوزن", "measures": "المقاييس", "scale": "طريقة القياس", "direction": "الاتجاه",
}  # fmt: skip
VALUES: Mapping[str, Mapping[str, str]] = {
    "basis": {"sourced": "من مصدر", "estimated": "تقدير", "calibrated": "معايرة الجهة",
              "unset": "لم تُحدد"},
    "waste": {"transport": "نقل", "inventory": "مخزون", "motion": "حركة", "waiting": "انتظار",
              "overproduction": "إنتاج زائد", "overprocessing": "معالجة زائدة", "defects": "عيوب",
              "skills": "مهارات مهدرة"},
    "drives": {"eliminate": "الحذف", "merge": "الدمج", "simplify": "التبسيط",
               "zero_input": "الإدخال الصفري"},
    "scale": {"percentile": "ترتيب مئيني", "direct": "القيمة نفسها"},
    "direction": {"higher_is_better": "الأعلى أولى", "lower_is_better": "الأدنى أولى"},
}  # fmt: skip
DICTIONARY_PARTS = (".phrase", ".pattern", ".priority")


@lru_cache(maxsize=1)
def _names() -> tuple[dict[str, str], dict[str, str]]:
    rules = platform_rules()
    return ({p["code"]: p["name_ar"] for p in rules["patterns"]},
            {c["key"]: c["name_ar"] for c in rules["ranking"]})  # fmt: skip


def label(field: str) -> str:
    """اسم موضع كما تكتبه ``flat`` أو كما يسميه حساب ملف الأداة."""
    section, _, rest = field.partition(".")
    if not rest:
        return SINGLES.get(field, field)
    if section == "dictionary":  # العبارة نص حر وقد تحمل نقطة
        cut = next((len(p) for p in DICTIONARY_PARTS if rest.endswith(p)), 0)
        name = rest[: len(rest) - cut]
        return _joined(f"العبارة «{name}»", rest[len(name) + 1 :])
    first, _, inner = rest.partition(".")
    patterns, criteria = _names()
    if section == "patterns":
        name = f"{first} {patterns[first]}" if first in patterns else first
        return _joined(f"النمط {name}", inner)
    if section == "thresholds":
        return _joined(THRESHOLDS.get(first, first), inner)
    if section == "complexity":
        return _joined(f"التعقيد الرقمي، {COMPLEXITY.get(first, first)}", inner)
    if section == "ranking":
        return _joined(f"معيار الترتيب «{criteria.get(first, first)}»", inner)
    return _joined(SINGLES.get(section, section), rest)


def _joined(name: str, inner: str) -> str:
    parts = [PARTS.get(p) or MEASURES.get(p, p) for p in inner.split(".") if p]
    return "، ".join([name, *parts])


def described(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """صفوف الفروق باسم كل موضع، وبنص قيمتيه."""
    found = []
    for row in rows:
        names = VALUES.get(row["field"].rpartition(".")[2], {})
        before, after = (names.get(v, v) for v in (row["before"], row["after"]))
        found.append({**row, "label_ar": label(row["field"]),
                      "before_ar": before, "after_ar": after})  # fmt: skip
    return found
