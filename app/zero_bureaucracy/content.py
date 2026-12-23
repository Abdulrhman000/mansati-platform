"""محتوى نسخة إجراء وفحصه (C25، T-201؛ DS-04.R003، DS-04.R004): صافٍ بلا قاعدة ولا شبكة.

الطلب كائن JSON واحد، من نموذج أو من ملف XLSX (``sheets.py`` يبني الكائن نفسه)، فالفحص واحد:

- ``code``، و ``title_ar`` و ``unit_code`` لإجراء بلا دليل، و ``annual_volume``، و ``steps``.
- ``base_sha256``: بصمة ما قرأه المحرر، إلزامية لإجراء موجود (Q-328 البند 11).
- الخطوة: ``step_no`` و ``title_ar`` و ``step_type`` و ``performer`` (Q-328 البند 9)،
  والقوائم ``documents`` (الاسم والجهة الحائزة) و ``approvals`` (المعتمِد، وهل يتخذ قراراً فعلياً)
  و ``data_fields`` (البيان ومصدره)، والأرقام ``processing_minutes`` و ``waiting_minutes`` (دقائق
  لكل تنفيذ) و ``repetitions`` (مرات التنفيذ لكل معاملة). قائمة غائبة تعني «لم تُحصر»،
  وقائمة فارغة تعني «لا يوجد».

**الرقم** (``Figure``) لا يُقبل عارياً: أساسه ``measured`` أو ``estimated``، وثقته، ومصدره. التقدير
يلزمه طريقة، ولا يحمل ثقة عالية (B-05). والرقم الغائب «ناقص»، لا صفر.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

VOLUME = "annual_volume"
STEP_METRICS = ("processing_minutes", "waiting_minutes", "repetitions")
METRIC_AR: Mapping[str, str] = {
    "processing_minutes": "زمن المعالجة", "waiting_minutes": "زمن الانتظار",
    "repetitions": "التكرار", VOLUME: "الحجم السنوي",
}  # fmt: skip
UNIT_AR: Mapping[str, str] = {
    "processing_minutes": "دقيقة لكل تنفيذ", "waiting_minutes": "دقيقة لكل تنفيذ",
    "repetitions": "مرة لكل معاملة", VOLUME: "معاملة في السنة",
}  # fmt: skip
BASIS_AR: Mapping[str, str] = {
    "measured": "مقيس", "estimated": "تقدير بالوكالة", "missing": "ناقص",
}  # fmt: skip
CONFIDENCE_AR: Mapping[str, str] = {
    "high": "ثقة عالية", "medium": "ثقة متوسطة", "low": "ثقة منخفضة",
}  # fmt: skip
METHOD_AR: Mapping[str, str] = {
    "stated": "تقدير من يعرف العمل", "observed_count": "عدد سجلات مرتبطة في فترة",
    "peer_median": "وسيط خطوات مقيسة من النوع نفسه",
}  # fmt: skip
RECORD_AR: Mapping[str, str] = {
    "tickets": "سجلات التذاكر", "mail": "البريد", "related_transactions": "معاملات مرتبطة",
}  # fmt: skip
# من أمثلة DS-04.R003 وقائمة أنواع الإجراءات في الأداة (zeroing-tool-extraction §5.1) [افتراض].
STEP_TYPE_AR: Mapping[str, str] = {
    "document_request": "طلب مستند", "data_transfer": "نقل بيانات",
    "verification": "تحقق وتدقيق", "approval": "موافقة واعتماد", "decision": "قرار",
    "document_analysis": "تحليل مستندات", "notification": "إشعار", "payment": "دفع وتحصيل",
    "inspection": "تفتيش ومعاينة", "other": "أخرى",
}  # fmt: skip
UNSPECIFIED = "unspecified"
PERFORMER_AR: Mapping[str, str] = {
    "customer": "المتعامل", "employee": "الموظف", UNSPECIFIED: "غير محدد",
}  # fmt: skip
ITEMS: Mapping[str, tuple[str, str]] = {
    "documents": ("name_ar", "holder_ar"),
    "approvals": ("approver_ar", "decides"),
    "data_fields": ("name_ar", "source_ar"),
}
SHA256 = re.compile(r"^[0-9a-f]{64}$")
CODE = re.compile(r"^[A-Za-z0-9._-]{1,40}$")
MAX_NAME, MAX_SOURCE, MAX_ITEMS, MAX_STEP = 200, 300, 100, 999
MAX_VALUE = Decimal(10) ** 12
MAX_DAYS = 3660
PLACES = Decimal("0.01")


@dataclass(frozen=True)
class Issue:
    """خطأ في الطلب: موضعه (``steps[0].processing_minutes``) ورمزه الثابت ورسالته."""

    path: str
    code: str
    message: str


@dataclass(frozen=True)
class Figure:
    metric: str
    value: Decimal | None
    """``None`` لوسيط الأقران قبل حسابه وحده (``estimates.resolve``)؛ لا يُحفظ."""
    basis: str
    confidence: str | None
    method: str | None
    source_ar: str
    inputs: Mapping[str, Any] | None = None


@dataclass(frozen=True)
class Step:
    step_no: int
    title_ar: str | None = None
    step_type: str | None = None
    documents: tuple[Mapping[str, Any], ...] | None = None
    approvals: tuple[Mapping[str, Any], ...] | None = None
    data_fields: tuple[Mapping[str, Any], ...] | None = None
    figures: Mapping[str, Figure] = field(default_factory=dict)
    performer: str = UNSPECIFIED


@dataclass(frozen=True)
class Draft:
    code: str
    title_ar: str | None
    unit_code: str | None
    volume: Figure | None
    steps: tuple[Step, ...]
    base: str | None = None
    """بصمة ما قرأه المحرر، تُقارن بالمحفوظ قبل الكتابة."""


def rounded(value: Decimal) -> Decimal:
    return value.quantize(PLACES, ROUND_HALF_UP)


def number(value: object) -> Decimal | None:
    """رقم منتهٍ غير سالب بخانتين، أو ``None``."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str, Decimal)):
        return None
    try:
        found = Decimal(str(value).strip())
    except InvalidOperation:
        return None
    return rounded(found) if found.is_finite() and 0 <= found <= MAX_VALUE else None


class Reader:
    """يقرأ الطلب كله ويجمع أخطاءه، فلا يصححها المستخدم واحداً واحداً."""

    def __init__(self) -> None:
        self.issues: list[Issue] = []

    def fail(self, path: str, code: str, message: str) -> None:
        self.issues.append(Issue(path, code, message))

    def only(self, body: Mapping[str, Any], path: str, names: tuple[str, ...]) -> None:
        for name in sorted(set(map(str, body)) - set(names)):
            self.fail(f"{path}{name[:40]}", "unknown_field", "حقل غير معروف")

    def text(self, body: Mapping[str, Any], path: str, name: str, limit: int = MAX_NAME,
             required: bool = False) -> str | None:  # fmt: skip
        value = body.get(name)
        if value is None and not required:
            return None
        if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit or "\0" in value:
            self.fail(path + name, "invalid_text", f"نص من 1 إلى {limit} حرف")
            return None
        return value.strip()

    def choice(self, body: Mapping[str, Any], path: str, name: str, labels: Mapping[str, str],
               required: bool = True) -> str | None:  # fmt: skip
        value = body.get(name)
        if value is None and not required:
            return None
        if not isinstance(value, str) or value not in labels:
            options = "، ".join(f"{k} ({v})" for k, v in labels.items())
            self.fail(path + name, "unknown_value", f"القيمة من: {options}")
            return None
        return value

    def positive(self, body: Mapping[str, Any], path: str, name: str) -> Decimal | None:
        value = number(body.get(name))
        if value is None or value <= 0:
            self.fail(path + name, "invalid_number", "رقم أكبر من صفر")
            return None
        return value

    # --- الرقم ---

    def figure(self, value: object, path: str, metric: str) -> Figure | None:
        if value is None:
            return None
        if not isinstance(value, Mapping):
            message = "الرقم لا يُقبل وحده: أرسل القيمة والأساس والثقة والمصدر"
            self.fail(path, "bare_number", message)
            return None
        at, before = f"{path}.", len(self.issues)
        basis = self.choice(value, at, "basis", {k: BASIS_AR[k] for k in ("measured", "estimated")})
        source = self.text(value, at, "source_ar", MAX_SOURCE, required=True)
        if basis == "measured":
            self.only(value, at, ("value", "basis", "confidence", "source_ar"))
            confidence = self.choice(value, at, "confidence", CONFIDENCE_AR)
            amount, method = self._value(value, at, metric), None
            inputs: Mapping[str, Any] | None = None
        elif basis == "estimated":
            other = "peer_median" if metric == VOLUME else "observed_count"
            allowed = {k: v for k, v in METHOD_AR.items() if k != other}
            method = self.choice(value, at, "method", allowed)
            amount, confidence, inputs = self._estimate(value, at, metric, method)
        else:
            return None
        if len(self.issues) > before:
            return None
        return Figure(metric, amount, basis, confidence, method, str(source), inputs)

    def _value(self, body: Mapping[str, Any], at: str, metric: str) -> Decimal | None:
        amount = number(body.get("value"))
        if amount is None:
            self.fail(at + "value", "invalid_number", "رقم من صفر فأكثر؛ واترك الناقص بلا رقم")
        elif metric == "repetitions" and amount <= 0:
            self.fail(at + "value", "invalid_number", "التكرار أكبر من صفر")
        elif metric == VOLUME and amount != amount.to_integral_value():
            self.fail(at + "value", "invalid_number", "الحجم السنوي عدد صحيح")
        return amount

    def _estimate(
        self, body: Mapping[str, Any], at: str, metric: str, method: str | None
    ) -> tuple[Decimal | None, str | None, Mapping[str, Any] | None]:
        if method == "stated":
            self.only(body, at, ("value", "basis", "method", "confidence", "source_ar"))
            low = {k: v for k, v in CONFIDENCE_AR.items() if k != "high"}
            return self._value(body, at, metric), self.choice(body, at, "confidence", low), None
        common = ("basis", "method", "source_ar")
        for name in ("value", "confidence"):
            if method is not None and body.get(name) is not None:
                self.fail(at + name, "computed_field", "يحسبه النظام في هذه الطريقة؛ لا يُرسل")
        if method == "peer_median":
            self.only(body, at, (*common, "value", "confidence"))
        if method != "observed_count":
            return None, None, None
        self.only(body, at, (*common, "value", "confidence", "records", "count", "days",
                             "per_transaction"))  # fmt: skip
        records = self.choice(body, at, "records", RECORD_AR)
        count, days = self.positive(body, at, "count"), self.positive(body, at, "days")
        for name, amount in (("count", count), ("days", days)):
            if amount is not None and amount != amount.to_integral_value():
                self.fail(at + name, "invalid_number", "عدد صحيح")
        if days is not None and days > MAX_DAYS:
            self.fail(at + "days", "invalid_number", f"الفترة حتى {MAX_DAYS} يوماً")
        per = self.positive(body, at, "per_transaction")
        return None, None, {"records": records, "count": count, "days": days,
                            "per_transaction": per}  # fmt: skip

    # --- الخطوة ---

    def items(
        self, body: Mapping[str, Any], path: str, name: str
    ) -> tuple[Mapping[str, Any], ...] | None:
        value = body.get(name)
        if value is None:
            return None
        if not isinstance(value, list) or len(value) > MAX_ITEMS:
            self.fail(path + name, "invalid_list", f"قائمة حتى {MAX_ITEMS} بند")
            return None
        label, extra = ITEMS[name]
        found = []
        for i, item in enumerate(value):
            at = f"{path}{name}[{i}]"
            if not isinstance(item, Mapping):
                self.fail(at, "invalid_item", f"البند كائن فيه {label}")
                continue
            self.only(item, f"{at}.", (label, extra))
            other: object = item.get(extra)
            if name != "approvals":
                other = self.text(item, f"{at}.", extra)
            elif other is not None and not isinstance(other, bool):
                self.fail(f"{at}.{extra}", "invalid_flag", "true أو false، أو يُترك إن لم يُعرف")
            found.append({label: self.text(item, f"{at}.", label, required=True), extra: other})
        return tuple(found)

    def step(self, value: object, at: str) -> Step | None:
        if not isinstance(value, Mapping):
            self.fail(at, "invalid_item", "الخطوة كائن فيه step_no")
            return None
        path = f"{at}."
        self.only(
            value, path, ("step_no", "title_ar", "step_type", "performer", *ITEMS, *STEP_METRICS)
        )
        figures = {m: f for m in STEP_METRICS
                   if (f := self.figure(value.get(m), path + m, m)) is not None}  # fmt: skip
        step = Step(
            0, self.text(value, path, "title_ar"),
            self.choice(value, path, "step_type", STEP_TYPE_AR, required=False),
            self.items(value, path, "documents"), self.items(value, path, "approvals"),
            self.items(value, path, "data_fields"), figures,
            self.choice(value, path, "performer", PERFORMER_AR, required=False) or UNSPECIFIED,
        )  # fmt: skip
        no = value.get("step_no")
        if isinstance(no, bool) or not isinstance(no, int) or not 1 <= no <= MAX_STEP:
            self.fail(path + "step_no", "invalid_step_no", f"رقم الخطوة عدد من 1 إلى {MAX_STEP}")
            return None
        return replace(step, step_no=no)


def code_of(body: Mapping[str, Any]) -> str | None:
    """رقم الإجراء إن كان صالحاً: يُقرأ قبل بقية الطلب ليسبق التصريحُ رسائلَ الفحص."""
    code = body.get("code")
    return code if isinstance(code, str) and CODE.match(code) else None


def parse(body: Mapping[str, Any]) -> tuple[Draft | None, list[Issue]]:
    """الطلب مفحوصاً، أو ``None`` وأخطاؤه كلها."""
    r = Reader()
    r.only(body, "", ("code", "title_ar", "unit_code", VOLUME, "steps", "base_sha256"))
    code = code_of(body)
    if code is None:
        r.fail("code", "invalid_code", "رقم الإجراء من حروف لاتينية وأرقام و . _ - بطول 1 إلى 40")
    title, unit = r.text(body, "", "title_ar"), r.text(body, "", "unit_code")
    base = body.get("base_sha256")
    if base is not None and not (isinstance(base, str) and SHA256.match(base)):
        r.fail("base_sha256", "invalid_digest", "البصمة كما وردت في content_sha256 عند القراءة")
    volume = r.figure(body.get(VOLUME), VOLUME, VOLUME)
    raw = body.get("steps", [])
    if not isinstance(raw, list) or len(raw) > MAX_STEP:
        r.fail("steps", "invalid_list", f"قائمة حتى {MAX_STEP} خطوة")
        raw = []
    steps: dict[int, Step] = {}
    for i, value in enumerate(raw):
        step = r.step(value, f"steps[{i}]")
        if step is not None and step.step_no in steps:
            r.fail(f"steps[{i}].step_no", "duplicate", "رقم الخطوة مكرر")
        elif step is not None:
            steps[step.step_no] = step
    if r.issues or code is None:
        return None, r.issues
    return Draft(code, title, unit, volume, tuple(steps[n] for n in sorted(steps)), base), []
