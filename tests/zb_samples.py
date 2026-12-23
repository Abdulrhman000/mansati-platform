"""عينات إجراءات لاختبارات T-201 على هيكل ``org_samples.full_rows`` (الدليل SOP-1 في S1.D1.C1)."""

from __future__ import annotations

from typing import Any

from tests import file_samples as s

UNIT, OTHER_UNIT = "S1.D1.C1", "S1.D2.C1"
PROCEDURES = ["رقم الإجراء", "العنوان", "رمز الوحدة"]
STEPS = ["رقم الإجراء", "رقم الخطوة", "الخطوة", "نوع الخطوة"]
REQUIREMENTS = ["رقم الإجراء", "رقم الخطوة", "نوع المتطلب", "الاسم", "المصدر", "قرار فعلي"]
FIGURES = ["رقم الإجراء", "رقم الخطوة", "المقياس", "القيمة", "الأساس", "الثقة", "الطريقة", "المصدر",
           "السجل", "عدد السجلات", "أيام الفترة", "السجلات لكل معاملة"]  # fmt: skip


def measured(value: float, confidence: str = "high") -> dict[str, Any]:
    return {"value": value, "basis": "measured", "confidence": confidence,
            "source_ar": "سجل النظام لشهر"}  # fmt: skip


def stated(value: float, confidence: str = "low") -> dict[str, Any]:
    return {"value": value, "basis": "estimated", "method": "stated", "confidence": confidence,
            "source_ar": "تقدير رئيس القسم"}  # fmt: skip


def observed(count: int = 300, days: int = 100, per: float = 3) -> dict[str, Any]:
    return {"basis": "estimated", "method": "observed_count", "source_ar": "نظام التذاكر",
            "records": "tickets", "count": count, "days": days, "per_transaction": per}  # fmt: skip


def median() -> dict[str, Any]:
    return {"basis": "estimated", "method": "peer_median", "source_ar": "خطوات الوحدة"}


def step(no: int, **fields: Any) -> dict[str, Any]:
    return {"step_no": no, "title_ar": f"خطوة {no}", **fields}


def form(code: str = "PR-1", unit: str = UNIT, **fields: Any) -> dict[str, Any]:
    """إجراء بلا دليل: خطوة مقيسة كاملة، وخطوة بتقدير وأرقام ناقصة."""
    first = step(1, step_type="document_request", processing_minutes=measured(10),
                 waiting_minutes=measured(60, "medium"), repetitions=measured(1),
                 documents=[{"name_ar": "شهادة", "holder_ar": "جهة أخرى"}], approvals=[],
                 data_fields=[{"name_ar": "رقم الهوية", "source_ar": None}])  # fmt: skip
    second = step(2, step_type="approval", processing_minutes=stated(5),
                  approvals=[{"approver_ar": "مدير الإدارة", "decides": False}])  # fmt: skip
    return {"code": code, "title_ar": "إصدار تصريح", "unit_code": unit, "steps": [first, second],
            "annual_volume": observed(), **fields}  # fmt: skip


def rows() -> dict[str, list[list[str]]]:
    """الإجراء نفسه في ملف، ومعه إجراء SOP-1 بأرقام خطوته الأولى وحدها."""
    return {
        "الإجراءات": [PROCEDURES, ["PR-1", "إصدار تصريح", UNIT], ["SOP-1", "", ""]],
        "خطوات الإجراءات": [STEPS, ["PR-1", "1", "خطوة 1", "طلب مستند"],
                             ["PR-1", "2", "خطوة 2", "approval"]],
        "متطلبات الخطوات": [
            REQUIREMENTS, ["PR-1", "1", "مستند", "شهادة", "جهة أخرى", ""],
            ["PR-1", "1", "موافقة", "لا يوجد", "", ""],
            ["PR-1", "1", "بيان", "رقم الهوية", "", ""],
            ["PR-1", "2", "موافقة", "مدير الإدارة", "", "لا"]],
        "القياسات": [
            FIGURES,
            ["PR-1", "1", "زمن المعالجة", "10", "مقيس", "ثقة عالية", "", "سجل النظام لشهر"],
            ["PR-1", "1", "زمن الانتظار", "60", "مقيس", "ثقة متوسطة", "", "سجل النظام لشهر"],
            ["PR-1", "1", "التكرار", "1", "مقيس", "ثقة عالية", "", "سجل النظام لشهر"],
            ["PR-1", "2", "زمن المعالجة", "5", "تقدير بالوكالة", "ثقة منخفضة",
             "تقدير من يعرف العمل", "تقدير رئيس القسم"],
            ["PR-1", "", "الحجم السنوي", "", "تقدير بالوكالة", "", "عدد سجلات مرتبطة في فترة",
             "نظام التذاكر", "سجلات التذاكر", "300", "100", "3"],
            ["SOP-1", "1", "زمن المعالجة", "7", "مقيس", "ثقة عالية", "", "سجل النظام لشهر"]],
        "ملاحظات": [["نص حر"]],
    }  # fmt: skip


def xlsx(sheets: dict[str, list[list[str]]] | None = None) -> bytes:
    return s.xlsx(rows() if sheets is None else sheets, shared=False)
