"""محتوى المعرفة المؤسسية وفحصه (C2، T-103؛ DS-02.R007، DS-05.R005). دوال صافية بلا قاعدة ولا نموذج.

لكل نوع حقوله، وكل خطأ يُعاد مع غيره برسالة عربية باسم الحقل. **لا قيمة تُستنتج ولا تُفترض:** ما لم
يذكره إنسان في الملف القيادي يُحفظ ``null`` («لم يُذكر»)، والمرادف لا يكون إلا مكتوباً صراحة.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID

from app.organization.facts import FactInvalid, fold, period_key

LESSON_KINDS = ("initiative", "assessor_note", "iso_nonconformity")
OUTCOMES = ("succeeded", "stalled")
DEPTHS = ("brief", "detailed")
PREFERENCES = (
    "depth",
    "max_lines",
    "red_green_figures",
    "comparisons",
    "legal_risks",
    "delivery_ar",
    "preferred_phrases_ar",
    "avoided_phrases_ar",
)

# سقوف العقود المقترحة (.pr/phase-a-leadership-dictionary-lessons-contracts.md)
NAME, LONG, MAX_ITEMS, MAX_LINES = 200, 2000, 50, 200


class KnowledgeInvalid(ValueError):
    """طلب مرفوض كله: ``code`` ثابت، ورسالة عربية، و ``errors`` بالحقل."""

    def __init__(self, code: str, message: str, errors: list[dict[str, str]] | None = None) -> None:
        super().__init__(message)
        self.code, self.message, self.errors = code, message, errors or []


@dataclass
class Reader:
    """يقرأ الحقول ويجمع الأخطاء كلها، فلا يصحح المستخدم خطأ ليكتشف ما بعده."""

    body: Mapping[str, Any]
    errors: list[dict[str, str]] = field(default_factory=list)

    def fail(self, name: str, message: str) -> None:
        self.errors.append({"field": name, "message": f"الحقل {name}: {message}"})

    def only(self, names: Iterable[str]) -> None:
        for name in sorted(set(self.body) - set(names)):
            self.fail(name, "غير معروف")

    def text(self, name: str, limit: int, required: bool = True) -> str | None:
        value = self.body.get(name)
        if value is None and not required:
            return None
        if not isinstance(value, str) or not fold(value) or len(value.strip()) > limit:
            self.fail(name, f"نص من 1 إلى {limit} حرف")
            return None
        return value.strip()

    def choice(self, name: str, values: tuple[str, ...], required: bool = True) -> str | None:
        value = self.body.get(name)
        if value is None and not required:
            return None
        if value not in values:
            self.fail(name, f"من: {'، '.join(values)}")
            return None
        return str(value)

    def flag(self, name: str) -> bool | None:
        value = self.body.get(name)
        if value is not None and not isinstance(value, bool):
            self.fail(name, "true أو false، أو يُترك إن لم يُذكر")
            return None
        return value

    def count(self, name: str, limit: int) -> int | None:
        value = self.body.get(name)
        if value is None:
            return None
        if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= limit:
            self.fail(name, f"عدد صحيح من 1 إلى {limit}")
            return None
        return value

    def names(self, name: str) -> list[str]:
        """قائمة نصوص غير مكررة (المقارنة بمفتاح الاسم ``fold``)."""
        value = self.body.get(name)
        if value is None:
            return []
        if (
            not isinstance(value, list)
            or len(value) > MAX_ITEMS
            or not all(isinstance(v, str) and fold(v) and len(v.strip()) <= NAME for v in value)
        ):
            self.fail(name, f"قائمة حتى {MAX_ITEMS} نصاً، كل منها من 1 إلى {NAME} حرف")
            return []
        if len({fold(v) for v in value}) != len(value):
            self.fail(name, "فيه نص مكرر")
        return [v.strip() for v in value]

    def uuid(self, name: str) -> str | None:
        value = self.body.get(name)
        if value is None:
            return None
        try:
            return str(UUID(value))
        except (ValueError, TypeError, AttributeError):
            self.fail(name, "معرّف غير صالح")
            return None

    def done(self, content: dict[str, Any]) -> dict[str, Any]:
        if self.errors:
            raise KnowledgeInvalid("invalid_request", "الطلب مرفوض ولم يُحفظ منه شيء", self.errors)
        return content


def lexicon(body: Mapping[str, Any]) -> dict[str, Any]:
    r = Reader(body)
    r.only(("term_ar", "definition_ar", "synonyms_ar"))
    term, synonyms = r.text("term_ar", NAME), r.names("synonyms_ar")
    if term is not None and fold(term) in {fold(s) for s in synonyms}:
        r.fail("synonyms_ar", "المصطلح نفسه ليس مرادفاً له")
    return r.done(
        {"term_ar": term, "definition_ar": r.text("definition_ar", LONG), "synonyms_ar": synonyms}
    )


def lesson(body: Mapping[str, Any]) -> dict[str, Any]:
    r = Reader(body)
    names = ("title_ar", "description_ar", "reasons_ar", "recommendation_ar", "source_ar")
    r.only((*names, "lesson_kind", "outcome", "period", "source_evidence_item_id", "unit_id"))
    kind = r.choice("lesson_kind", LESSON_KINDS)
    outcome = r.choice("outcome", OUTCOMES, required=kind == "initiative")
    if outcome is not None and kind not in (None, "initiative"):
        r.fail("outcome", "للمبادرات وحدها")
    period = r.text("period", 40, required=False)
    if period is not None:
        try:
            period = period_key(period)
        except FactInvalid as exc:
            r.fail("period", exc.message)
    return r.done(
        {
            "lesson_kind": kind,
            "outcome": outcome,
            "title_ar": r.text("title_ar", NAME),
            "description_ar": r.text("description_ar", LONG),
            "reasons_ar": r.text("reasons_ar", LONG),
            "recommendation_ar": r.text("recommendation_ar", LONG, required=False),
            "period": period,
            "source_ar": r.text("source_ar", NAME),
            "source_evidence_item_id": r.uuid("source_evidence_item_id"),
            "unit_id": r.uuid("unit_id"),
        }
    )


def persona(body: Mapping[str, Any]) -> dict[str, Any]:
    r = Reader(body)
    r.only(PREFERENCES)
    preferred, avoided = r.names("preferred_phrases_ar"), r.names("avoided_phrases_ar")
    if {fold(v) for v in preferred} & {fold(v) for v in avoided}:
        r.fail("avoided_phrases_ar", "عبارة واحدة مفضلة ومتجنبة معاً")
    preferences = {
        "depth": r.choice("depth", DEPTHS, required=False),
        "max_lines": r.count("max_lines", MAX_LINES),
        "red_green_figures": r.flag("red_green_figures"),
        "comparisons": r.flag("comparisons"),
        "legal_risks": r.flag("legal_risks"),
        "delivery_ar": r.text("delivery_ar", NAME, required=False),
        "preferred_phrases_ar": preferred,
        "avoided_phrases_ar": avoided,
    }
    if not r.errors and all(v is None or v == [] for v in preferences.values()):
        r.fail("preferences", "تفضيل واحد مذكور على الأقل")
    return r.done({"preferences": preferences})


PARSERS: Mapping[str, Callable[[Mapping[str, Any]], dict[str, Any]]] = {
    "lexicon": lexicon,
    "lesson": lesson,
    "persona": persona,
}


def names_of(content: Mapping[str, Any]) -> dict[str, str]:
    """مفتاح الاسم (``fold``) ← النص، للمصطلح ومرادفاته."""
    return {fold(v): v for v in (*content["synonyms_ar"], content["term_ar"])}
