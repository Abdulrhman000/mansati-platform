"""تقدير الإعداد لنظام النجوم (T-105-cont3، Q-311؛ DS-06.R002، DS-06.R004): صافٍ وحتمي.

الدليل يستعمل أوزاناً في معادلته (ص 8) ولا ينشر قيمها. قرار المالك: نقدّر حصة كل محور ومحور فرعي
بعدد أسئلته المنطبقة على نوع القناة من مجموع المنطبق عليها، لأننا نعدّ الجهة ولا نقيّمها.

**ليس وزناً.** المصدر ملف مستقل في حزمة الإطار (``questions.json``: رقم كل سؤال وصفحته وقنواته كما
في الدليل)، والناتج باسمه وحده ولا يُحفظ في نسخة إطار: لا يصل إلى ``weight`` ولا إلى
``published_weight`` ولا إلى التغطية ولا ترتيب الفجوات. ولا درجة ولا نجوم متوقعة. ولا يخص إلا إطار
حزمته نوعاً ورمزاً وبنية.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

from app.framework.issues import Issue

QUESTIONS_FILE = "questions.json"
FORMULA_PAGE = 8
LABEL_AR = "تقدير للإعداد، ليس وزناً رسمياً"
CHANNEL_TYPES: Mapping[str, str] = {
    "customer_happiness_centre": "مراكز سعادة المتعاملين",
    "call_centre": "مراكز الاتصال",
    "website": "المواقع الإلكترونية",
    "mobile_app": "التطبيقات الذكية",
    "smart_centre": "المراكز الذكية",
    "shared_centre": "المراكز المشتركة",
    "outsourced_centre": "المراكز المعهدة",
}
"""بأسماء مفتاح الدليل (ص 11) وترتيبه."""
RULE_AR = (
    "الحصة هي عدد أسئلة المحور المنطبقة على نوع القناة مقسوماً على مجموع الأسئلة المنطبقة عليها، "
    "مقربةً إلى منزلتين. لم ينشر الدليل أوزانه، فلا تُستعمل الحصة في درجة ولا في توقع عدد النجوم."
)
CHANGED_AR = "محاور هذه النسخة تختلف عن محاور الدليل، فلا يُعرض لها تقدير الإعداد."
_CENT = Decimal("0.01")


def share(part: int, whole: int) -> str:
    return format((Decimal(part) * 100 / whole).quantize(_CENT, ROUND_HALF_UP), "f")


@dataclass(frozen=True)
class Preparation:
    """أسئلة الدليل لإطار حزمة واحدة."""

    framework_code: str
    framework_type: str
    document: Mapping[str, Any]
    reference_id: str
    edition: str
    pack: Mapping[str, str]

    def owns(self, code: str, framework_type: str) -> bool:
        return (code, framework_type) == (self.framework_code, self.framework_type)

    def parents(self) -> dict[str, str | None]:
        found: dict[str, str | None] = {}
        for axis in self.document["axes"]:
            found[axis["code"]] = None
            found.update({sub["code"]: axis["code"] for sub in axis["sub_axes"]})
        return found

    def fits(self, nodes: Iterable[tuple[str, str | None]]) -> bool:
        """المحاور ومحاورها الفرعية كما في الدليل بلا زيادة ولا نقص. وما أضافه المستأجر تحتها لا
        يغير التقدير."""
        mine = self.parents()
        axes = {code for code, parent in mine.items() if parent is None}
        upper = {code: parent for code, parent in nodes if parent is None or parent in axes}
        return upper == mine

    def estimate(self, channel_type: str) -> dict[str, Any]:
        """حصص نوع قناة وأساسها. ``KeyError`` لنوع ليس في الدليل."""
        title = CHANNEL_TYPES[channel_type]
        axes = []
        for axis in self.document["axes"]:
            subs = []
            for sub in axis["sub_axes"]:
                mine = [q for q in sub["questions"] if channel_type in q["channels"]]
                subs.append({"code": sub["code"], "title_ar": sub["title_ar"], "page": sub["page"],
                             "questions_applicable": len(mine),
                             "questions_total": len(sub["questions"]),
                             "questions": [q["number"] for q in mine],
                             "pages": sorted({q["page"] for q in mine})})  # fmt: skip
            axes.append({"code": axis["code"], "title_ar": axis["title_ar"], "page": axis["page"],
                         "questions_applicable": sum(s["questions_applicable"] for s in subs),
                         "questions_total": sum(s["questions_total"] for s in subs),
                         "sub_axes": subs})  # fmt: skip
        whole = sum(a["questions_applicable"] for a in axes)
        for row in (*axes, *(s for a in axes for s in a["sub_axes"])):
            row["estimated_share_percent"] = share(row["questions_applicable"], whole)
        basis = {"rule_ar": RULE_AR, "questions_applicable": whole,
                 "questions_total": sum(a["questions_total"] for a in axes),
                 "legend_page": self.document["legend_page"], "formula_page": FORMULA_PAGE,
                 **self.pack}  # fmt: skip
        return {"label_ar": LABEL_AR, "channel_type": {"id": channel_type, "title_ar": title},
                "basis": basis, "axes": axes}  # fmt: skip


def read(folder: Path) -> Mapping[str, Any] | None:
    """ملف الأسئلة إن كان في الحزمة. ``ValueError``: لا يُقرأ."""
    path = folder / QUESTIONS_FILE
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def source_issues(
    where: str, document: Mapping[str, Any], sources: Iterable[str],
    nodes: Iterable[tuple[str, str | None, str]],
) -> list[Issue]:  # fmt: skip
    """الملف أمام بيان الحزمة وإطارها: المصدر نفسه، والمحاور نفسها بعناوينها، والأسئلة متصلة من 1
    بلا تكرار، وكل سؤال ينطبق على نوع قناة معروف."""

    def problem(message: str) -> Issue:
        return Issue(where, 0, "preparation_source", message)

    try:
        listed = [(a["code"], None, a["title_ar"]) for a in document["axes"]]
        listed += [(s["code"], a["code"], s["title_ar"]) for a in document["axes"]
                   for s in a["sub_axes"]]  # fmt: skip
        questions = [q for a in document["axes"] for s in a["sub_axes"] for q in s["questions"]]
        numbers = [q["number"] for q in questions]
        known = all(q["channels"] and set(q["channels"]) <= set(CHANNEL_TYPES) and q["page"] > 0
                    for q in questions)  # fmt: skip
        stated = document["source_sha256"], document["legend_page"]
    except (KeyError, TypeError) as exc:
        return [problem(f"ملف الأسئلة لا يطابق الصيغة: {exc}")]
    issues = []
    if stated[0] not in set(sources):
        issues.append(problem("بصمة دليل الأسئلة ليست من مصادر البيان"))
    if sorted(listed, key=str) != sorted(nodes, key=str):
        issues.append(problem("محاور ملف الأسئلة تخالف بنود الإطار أو عناوينها"))
    if numbers != list(range(1, len(numbers) + 1)) or not numbers:
        issues.append(problem("أرقام الأسئلة ليست متصلة من 1"))
    if not known:
        issues.append(problem("سؤال بلا قناة، أو بقناة غير معروفة، أو بلا صفحة"))
    return issues
