"""سجل المراجع (C3، T-119؛ DS-06.R002، DS-06.R004، DS-03.R007): أي مرجع، لأي غرض، وبأي حدود.

البيانات في ``config/references/registry.json`` تُراجَع بـ PR، ومعرّفاتها معرّفات
``docs/inputs/reference-map.md`` نفسها (فحص CI). صافٍ بلا قاعدة ولا شبكة: لا كود يجلب دليلاً ولا
طبعة، ولا نص دليل هنا. يُذكر المرجع بمعرّفه وطبعته وصفحته ورابط ناشره، وينزّله كل أحد من ناشره.

القواعد، وكلها بفشل مغلق:

- **لا خلط** (``registry_rules``): لكل دليل مسطرته. وزن أو سقف أو مقياس من مرجع لا يُقبل إلا في إطار
  ذلك المرجع، وما لم ينشره الدليل يبقى فارغاً.
- **مرجع لغرض** (``resolve``): المنحة (مرجع، أغراض) في ميثاق الوكيل، ولا يُعطى مرجع خارجها ولا لغرض
  لم يُربط به.
- **الطبعة:** بلا طبعة مطلوبة تُعطى الأحدث. والأقدم لا يُعطى إلا إن طُلب بعينه، ومعه تحذير.
- **الاختصاص** (``applicability``): مرجع لنطاق آخر ممارسة للاستئناس. وما دام اختصاص الجهة
  غير محدد فلا مخالفة من دليل اتحادي، ودليل أبوظبي أو دبي على إلزامه المسجل [افتراض].
- **شرح التأثير** (``influence_explanation``): للفهم وحده. لا وزن ولا نسبة ولا اقتراح (Q-308).
"""

from __future__ import annotations

import calendar
import json
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    model_validator,
)

REGISTRY_FILE = Path(__file__).resolve().parents[2] / "config" / "references" / "registry.json"
SKILLS_FILE = REGISTRY_FILE.with_name("skills.json")
REVIEW_MONTHS = 6
"""دورة المراجعة البشرية (قرار المالك 2026-12-22)."""

Purpose = Literal[
    "award_assessment", "benchmarking", "channel_rating", "context", "data_governance",
    "influence_explanation", "innovation", "internal_award_design", "kpi_quality",
    "quality_management", "service_improvement", "zero_bureaucracy",
]  # fmt: skip
PURPOSES: Mapping[str, str] = {
    "award_assessment": "تقييم الجائزة",
    "benchmarking": "المقارنة المعيارية",
    "channel_rating": "تصنيف قنوات الخدمة",
    "context": "السياق",
    "data_governance": "حوكمة البيانات",
    "influence_explanation": "شرح التأثير",
    "innovation": "الابتكار",
    "internal_award_design": "تصميم جائزة داخلية",
    "kpi_quality": "جودة المؤشر",
    "quality_management": "إدارة الجودة",
    "service_improvement": "تطوير الخدمات",
    "zero_bureaucracy": "تصفير البيروقراطية",
}
Rule = Literal["weight", "caps", "bands", "stars", "levels", "formula"]
Jurisdiction = Literal["global", "uae_federal", "abu_dhabi", "dubai", "tenant"]
JURISDICTION_AR: Mapping[str, str] = {"uae_federal": "الجهات الاتحادية",
                                      "abu_dhabi": "جهات أبوظبي", "dubai": "جهات دبي"}  # fmt: skip
Strength = Literal["law_or_policy", "standard", "award_guide", "guidance", "research"]
EXPLAIN = "influence_explanation"
AWARD = "award_assessment"
EXPLAIN_NOTE_AR = ("للفهم وحده: وزن هذا الدليل يشرح أهمية المعيار فيه، ولا يُنسب إلى إطار آخر ولا "
                   "يُقترح له")  # fmt: skip
NON_BINDING = frozenset({"guidance", "research"})
ReferenceId = Annotated[str, StringConstraints(pattern=r"^[a-z0-9][a-z0-9.-]{0,59}$")]
Edition = Annotated[str, StringConstraints(min_length=1, max_length=60, strip_whitespace=True)]
Text = Annotated[str, StringConstraints(min_length=2, max_length=300, strip_whitespace=True)]
Https = Annotated[str, StringConstraints(pattern=r"^https://[^\s<>\"']+$", max_length=500)]


class RegistryInvalid(ValueError):
    """سجل مراجع مخالف أو غير مقروء: لا يُحمَّل منه شيء."""


class ReferenceRefused(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    """المرجع لا يُعطى: خارج السجل، أو خارج قائمة الطالب، أو لغرض لم يُربط به."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


class Reference(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    reference_id: ReferenceId
    title_ar: Text
    edition: Edition | None
    """``None``: لم تُثبَّت طبعته بعد، فلا يُستشهد بصفحة منه."""
    publisher_ar: Text
    source_url: Https | None
    source_kind: Literal["document", "official_page"] | None
    last_verified_on: date | None
    """آخر تحقق بشري من أن الطبعة هي الأحدث؛ ``None``: لم يُسجَّل تحقق، فالمراجعة مستحقة."""
    status: Literal["current", "transitional", "superseded"]
    superseded_by: ReferenceId | None
    superseded_editions: tuple[Edition, ...]
    scope: Literal["general", "specialised"]
    domains: Annotated[tuple[str, ...], Field(min_length=1)]
    jurisdiction: Jurisdiction
    strength: Strength
    publishability: Literal["public", "restricted", "internal", "copyright"]
    purposes: Annotated[tuple[Purpose, ...], Field(min_length=1)]
    used_for_ar: Text
    not_for_ar: Text
    provides: tuple[Rule, ...]
    """قواعد الحساب التي ينشرها الدليل؛ ما ليس هنا لم يُنشر."""
    frameworks: tuple[str, ...]
    """رموز الأطر التي يحكمها المرجع؛ فارغة لقالب يحكم نوعاً (``framework_types``)."""
    framework_types: tuple[str, ...]
    read_with: tuple[str, ...] = ()
    """أطر يُقرأ معها لتقييم الجائزة ولا يحكمها: لا وزن ولا قاعدة منه لها (T-120)."""

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if (self.status == "current") != (self.superseded_by is None):
            raise ValueError("superseded_by لازم للانتقالي والملغى، ولا يُذكر للساري")
        if (self.source_url is None) != (self.source_kind is None):
            raise ValueError("source_kind يصف source_url، فيُذكران معاً")
        if self.edition in self.superseded_editions:
            raise ValueError("الطبعة السارية ليست من الملغاة")
        if self.provides and self.publishability in ("restricted", "copyright"):
            raise ValueError("دليل مقيد أو محفوظ الحقوق لا تُعلن له قواعد حساب")
        if (self.provides or self.frameworks) and not self.framework_types:
            raise ValueError("مرجع يحكم إطاراً أو ينشر قاعدة يتطلب نوع الإطار")
        return self

    @property
    def next_review_on(self) -> date | None:
        return None if self.last_verified_on is None else add_months(self.last_verified_on)

    def review_due(self, today: date) -> bool:
        due = self.next_review_on
        return due is None or due <= today

    def knows(self, edition: str) -> bool:
        """طبعة دليل المستأجر الداخلي يسميها المستأجر؛ وما سواه طبعاته في السجل وحدها."""
        return self.jurisdiction == "tenant" or edition in (self.edition, *self.superseded_editions)

    def governs(self, code: str, framework_type: str) -> bool:
        if framework_type not in self.framework_types:
            return False
        return code in self.frameworks if self.frameworks else True

    def document(self, today: date) -> dict[str, Any]:
        """ما يراه المستخدم: وصف ورابط، بلا محتوى الدليل."""
        next_on = self.next_review_on
        return {
            **self.model_dump(mode="json", exclude={"read_with"}),  # قاعدة وصول داخلية
            "next_review_on": None if next_on is None else next_on.isoformat(),
            "review_due": self.review_due(today),
            "warnings": [] if self.edition is None else warnings(self, self.edition),
        }


def add_months(day: date, months: int = REVIEW_MONTHS) -> date:
    """اليوم نفسه بعد ``months`` شهراً، أو آخر الشهر إن لم يوجد (31 أغسطس ← 28 فبراير)."""
    index = day.year * 12 + day.month - 1 + months
    year, month = index // 12, index % 12 + 1
    return date(year, month, min(day.day, calendar.monthrange(year, month)[1]))


@dataclass(frozen=True)
class Verified:
    """نتيجة تحقق بشرية معتمدة لمستأجر: طبعة جديدة (``edition``)، أو لا تغيير (``None``)."""

    reference_id: str
    verified_on: date
    base_edition: str | None = None
    """الطبعة التي قارن بها المتحقق."""
    edition: str | None = None
    source_url: str | None = None


@dataclass(frozen=True)
class Registry:
    version: str
    rows: Mapping[str, Reference]

    def get(self, reference_id: str) -> Reference:
        found = self.rows.get(reference_id)
        if found is None:
            raise ReferenceRefused("reference_unknown", f"المرجع {reference_id} ليس في السجل")
        return found

    def owner(self, code: str) -> Reference | None:
        """الدليل الرسمي للإطار برمزه، أياً كان النوع الذي أُنشئ به: تغيير النوع لا يفك الربط."""
        return next((r for r in self.rows.values() if code in r.frameworks), None)

    def with_verified(self, records: Iterable[Verified]) -> Registry:
        """السجل بما اعتمده إنسان بعد نشره، بترتيب الاعتماد: الطبعة السابقة تصير ملغاة."""
        rows = dict(self.rows)
        for record in records:
            row = rows.get(record.reference_id)
            if row is None:
                continue
            known = row.last_verified_on or record.verified_on
            change: dict[str, Any] = {}
            if record.base_edition == row.edition:
                change["last_verified_on"] = max(record.verified_on, known)
            new = record.edition
            if new is not None and new not in (row.edition, *row.superseded_editions):
                if record.base_edition != row.edition:  # السجل المنشور تجاوزها: لا رجوع إليها
                    change["superseded_editions"] = (*row.superseded_editions, new)
                    rows[record.reference_id] = Reference.model_validate(row.model_dump() | change)
                    continue
                old = [] if row.edition is None else [row.edition]
                change["superseded_editions"] = (*row.superseded_editions, *old)
                change["edition"] = new
                change["source_url"] = record.source_url
                change["source_kind"] = None if record.source_url is None else "document"
            rows[record.reference_id] = Reference.model_validate(row.model_dump() | change)
        return Registry(self.version, rows)


def parse(doc: Any) -> Registry:
    try:
        if set(doc) != {"format_version", "registry_version", "references"}:
            raise RegistryInvalid("حقول سجل المراجع لا تطابق الصيغة")
        if doc["format_version"] != 1:
            raise RegistryInvalid("إصدار صيغة سجل المراجع غير معروف")
        found = [Reference.model_validate(r) for r in doc["references"]]
    except (ValidationError, TypeError) as exc:
        raise RegistryInvalid(f"سجل المراجع مخالف: {exc}") from exc
    rows = {r.reference_id: r for r in found}
    if len(rows) != len(found):
        raise RegistryInvalid("معرّف مكرر في سجل المراجع")
    claimed: set[str] = set()
    for row in found:
        by = row.superseded_by
        if by is not None and (by not in rows or rows[by].status != "current"):
            raise RegistryInvalid(f"بديل {row.reference_id} ليس مرجعاً سارياً في السجل")
        if claimed & set(row.frameworks):
            raise RegistryInvalid(f"إطار {row.reference_id} يحكمه مرجع آخر أيضاً")
        claimed |= set(row.frameworks)
    for row in found:
        if not set(row.read_with) <= claimed:
            raise RegistryInvalid(f"read_with في {row.reference_id} يذكر إطاراً بلا دليل في السجل")
    return Registry(str(doc["registry_version"]), rows)


def read(path: Path) -> Registry:
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise RegistryInvalid(f"تعذرت قراءة سجل المراجع {path.name}") from exc
    return parse(doc)


@lru_cache(maxsize=1)
def default_registry() -> Registry:
    return read(REGISTRY_FILE)


# --- الاستشهاد ---


def warnings(row: Reference, edition: str) -> list[dict[str, str]]:
    found = []
    if row.status != "current":
        word = "ملغى" if row.status == "superseded" else "في مرحلة انتقالية"
        found.append({"code": f"reference_{row.status}",
                      "message_ar": f"المرجع {row.reference_id} {word}، وحل محله "
                                    f"{row.superseded_by}"})  # fmt: skip
    if edition in row.superseded_editions:
        now = "" if row.edition is None else f"، والسارية {row.edition}"
        found.append({"code": "edition_superseded",
                      "message_ar": f"الطبعة {edition} من {row.reference_id} ملغاة{now}"
                      })  # fmt: skip
    return found


def cite(
    reference_id: str, page: int | str | None = None, edition: str | None = None, *,
    registry: Registry | None = None,
) -> dict[str, Any]:  # fmt: skip
    """ذكر مرجع لمستخدم: معرّفه وطبعته وصفحته ورابط ناشره وتحذيراته. بلا ``edition`` تُؤخذ
    السارية؛ وطبعة أقدم مذكورة تبقى كما هي بتحذير، ولا تُبدَّل بصمت (صفحتها صفحة تلك الطبعة).
    ``page`` رقم، أو مدى كما طُبع (``368-369``)."""
    row = (registry or default_registry()).get(reference_id)
    used = row.edition if edition is None else edition
    if used is None:
        if page is not None:
            raise ReferenceRefused(
                "edition_not_established",
                f"طبعة المرجع {reference_id} غير مثبتة، فلا يُستشهد بصفحة منه",
            )
    elif not row.knows(used):
        raise ReferenceRefused("edition_unknown", f"الطبعة {used} من {reference_id} ليست في السجل")
    if page is not None and not _page(page):
        raise ReferenceRefused("page_invalid", "الصفحة رقم موجب أو مدى مثل 368-369")
    return {"reference_id": reference_id, "edition": used, "page": page, "title_ar": row.title_ar,
            "publisher_ar": row.publisher_ar, "source_url": row.source_url, "status": row.status,
            "warnings": [] if used is None else warnings(row, used)}  # fmt: skip


def _page(page: int | str) -> bool:
    if isinstance(page, bool):
        return False
    parts = str(page).split("-")
    if len(parts) > 2 or not all(p.isascii() and p.isdigit() and len(p) <= 4 for p in parts):
        return False
    numbers = [int(p) for p in parts]
    return numbers[0] >= 1 and numbers == sorted(numbers)


@dataclass(frozen=True)
class Grant:
    """مرجع مسموح لوكيل أو مهارة، بأغراضه."""

    reference_id: str
    purposes: frozenset[str]


def grant_issues(grants: Sequence[Grant], registry: Registry | None = None) -> list[str]:
    """منحة لمرجع غير موجود، أو لغرض لم يُربط به المرجع، أو مكررة."""
    rows = (registry or default_registry()).rows
    issues = []
    if len({g.reference_id for g in grants}) != len(grants):
        issues.append("مرجع مكرر في القائمة")
    for grant in grants:
        row = rows.get(grant.reference_id)
        if row is None:
            issues.append(f"المرجع {grant.reference_id} ليس في السجل")
        elif not grant.purposes or not grant.purposes <= set(row.purposes):
            issues.append(f"أغراض المرجع {grant.reference_id} خارج ما رُبط به في السجل")
    return issues


def read_skills(path: Path, registry: Registry) -> dict[str, tuple[Grant, ...]]:
    """مراجع كل مهارة استشارية من ``config/references/skills.json``؛ وملف مخالف لا يُحمَّل."""
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        found = {str(skill): tuple(Grant(g["reference_id"], frozenset(g["purposes"])) for g in rows)
                 for skill, rows in doc["skills"].items()}  # fmt: skip
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        raise RegistryInvalid(f"تعذرت قراءة مراجع المهارات {path.name}") from exc
    issues = [f"{s}: {i}" for s, grants in found.items() for i in grant_issues(grants, registry)]
    if issues:
        raise RegistryInvalid("مراجع المهارات مخالفة: " + "؛ ".join(issues))
    return found


@lru_cache(maxsize=1)
def _default_skills() -> dict[str, tuple[Grant, ...]]:
    return read_skills(SKILLS_FILE, default_registry())


def skill_grants(skill_id: str) -> tuple[Grant, ...]:
    """مراجع المهارة؛ مهارة بلا سطر لا مرجع لها."""
    return _default_skills().get(skill_id, ())


def common(a: Iterable[Grant], b: Iterable[Grant]) -> tuple[Grant, ...]:
    """المشترك بين قائمتين بأغراضه: القائمة الثانية تقصر الأولى ولا تزيدها."""
    other = {g.reference_id: g.purposes for g in b}
    pairs = ((g.reference_id, g.purposes & other.get(g.reference_id, frozenset())) for g in a)
    return tuple(Grant(i, p) for i, p in pairs if p)


def fitting(
    grants: Iterable[Grant], governing: Collection[str] | None, registry: Registry | None = None
) -> list[Grant]:
    """ما يناسب الإطار من قائمة: العامة، والمتخصصة التي تحكمه (``governing``). ودليل إطار آخر لغرض
    ``influence_explanation`` وحده إن رُبط به: للفهم، بلا وزن ولا تقييم ولا اقتراح (Q-308، Q-310).
    ``None``: بلا إطار، فالعامة وحدها."""
    rows, found = (registry or default_registry()).rows, []
    for grant in grants:
        if rows[grant.reference_id].scope == "general" or grant.reference_id in (governing or ()):
            found.append(grant)
        elif governing is not None and EXPLAIN in grant.purposes:
            found.append(Grant(grant.reference_id, frozenset({EXPLAIN})))
    return found


def readable(
    registry: Registry, governing: Collection[str], code: str | None, named: str | None = None
) -> list[Grant]:
    """ما يبحث فيه إنسان، بإطار أو بلا إطار (T-120، قرار المالك): العام ودليل الإطار كاملان، ودليل
    إطار آخر للشرح وحده كما في ``fitting``. والمتخصص الذي لا إطار له يُقرأ لأغراضه، إلا تقييم
    الجائزة: لا يظهر إلا مع إطار من ``read_with``. و ``named`` دليل سمّاه السائل بلا إطار:
    يُقرأ لأغراضه كلها ومنها تقييم الجائزة، إلا المقيد بـ ``read_with`` ودليل المستأجر.
    القوائم هنا للإنسان؛ الوكيل بخطته المختومة."""
    every = [Grant(i, frozenset(r.purposes)) for i, r in registry.rows.items()]
    found = {
        g.reference_id: g for g in fitting(every, None if code is None else governing, registry)
    }
    for i, row in registry.rows.items():
        if row.scope == "general" or i in governing or row.jurisdiction == "tenant":
            continue
        asked = code is None and i == named
        if row.frameworks and not asked:
            continue
        own = set(row.purposes)
        if code not in row.read_with and (row.read_with or not asked):
            own.discard(AWARD)
        if own:
            found[i] = Grant(i, frozenset(own))
    return list(found.values())


def resolve(
    grants: Collection[Grant] | None, reference_id: str, purpose: str, *,
    page: int | str | None = None, edition: str | None = None, registry: Registry | None = None,
) -> dict[str, Any]:  # fmt: skip
    """المرجع لطالبه إن كان في قائمته ولهذا الغرض، وإلا ``ReferenceRefused`` بسببه.

    ``grants=None``: لا قائمة للطالب ← رفض، لا «الكل مسموح»."""
    source = registry or default_registry()
    label = PURPOSES.get(purpose)
    if label is None:
        raise ReferenceRefused("purpose_unknown", "الغرض ليس من أغراض سجل المراجع")
    row = source.get(reference_id)
    grant = next((g for g in grants or () if g.reference_id == reference_id), None)
    if grant is None:
        raise ReferenceRefused(
            "reference_not_allowed", f"المرجع {reference_id} ليس ضمن مراجع هذا الوكيل المعتمدة"
        )
    if purpose not in row.purposes or purpose not in grant.purposes:
        raise ReferenceRefused(
            "purpose_not_allowed", f"المرجع {reference_id} غير مرتبط بغرض «{label}»"
        )
    note = {"note_ar": EXPLAIN_NOTE_AR} if purpose == EXPLAIN else {}
    return cite(reference_id, page, edition, registry=source) | {"purpose": purpose} | note


@dataclass(frozen=True)
class DesignDraft:
    """مقترح وزن لجائزة داخلية: مسودة حتى يعتمدها إنسان. مصمم الجوائز نفسه ليس هنا."""

    citation: Mapping[str, Any]
    rationale_ar: str
    status: Literal["draft"] = "draft"


MIN_RATIONALE = 20


def design_draft(
    grants: Collection[Grant] | None, reference_id: str, page: int | str | None,
    rationale_ar: str, registry: Registry | None = None,
) -> DesignDraft:  # fmt: skip
    """الاستثناء الوحيد لاقتراح وزن من دليل آخر (``internal_award_design``): مصدر بصفحته وتعليل."""
    citation = resolve(grants, reference_id, "internal_award_design", page=page, registry=registry)
    if page is None:
        raise ReferenceRefused("source_page_required", "المقترح يتطلب صفحة المصدر")
    if len(rationale_ar.strip()) < MIN_RATIONALE:
        raise ReferenceRefused("rationale_required", "المقترح يتطلب تعليلاً مكتوباً")
    return DesignDraft(citation, rationale_ar.strip())


# --- الاختصاص ---


@dataclass(frozen=True)
class Applicability:
    status: Literal["applies", "practice_only", "not_determined"]
    violation: bool
    """هل يصح أن ينتج عن المرجع مخالفة لهذه الجهة؟"""
    message_ar: str


UNBOUND = ("global", "tenant")


def entity_document(entity: str | None) -> dict[str, Any]:
    """اختصاص الجهة كما يُعرض لمن يقرأ الإطار أو الفجوات."""
    return {"code": entity, "label_ar": "غير محدد" if entity is None else JURISDICTION_AR[entity]}


def enforceable(framework_code: str, entity: str | None, registry: Registry) -> bool:
    """هل يصح أن تصير فجوة في هذا الإطار مخالفة؟ دليل اتحادي أو لأبوظبي أو لدبي لا يُلزم إلا جهة من
    نطاقه (Q-302، Q-310). إطار بلا دليل مسجل، أو دليله عالمي أو للمستأجر، على إلزامه المسجل."""
    row = registry.owner(framework_code)
    if row is None or row.jurisdiction in UNBOUND:
        return True
    return applicability(row, entity).violation


def applicability(row: Reference, entity: str | None) -> Applicability:
    """``entity``: اختصاص الجهة (``uae_federal`` أو ``abu_dhabi`` أو ``dubai``)، أو ``None`` إن لم
    يكن مسجلاً في النظام."""
    if entity is not None and entity not in JURISDICTION_AR:
        raise ValueError(f"اختصاص غير معروف: {entity}")
    if row.strength in NON_BINDING:
        return Applicability("practice_only", False, "مرجع إرشادي للاستئناس، ولا ينتج مخالفة")
    if row.jurisdiction in UNBOUND or row.jurisdiction == entity:
        return Applicability("applies", True, "المرجع يسري على الجهة")
    target = JURISDICTION_AR[row.jurisdiction]
    if entity is None:
        kept = row.jurisdiction != "uae_federal"  # [افتراض] المستأجر هو من اختار الإطار
        effect = "يبقى الإلزام المسجل في الإطار حتى يُحدد" if kept else "لا تُسجل مخالفة"
        return Applicability("not_determined", kept, f"المرجع يخص {target}، واختصاص الجهة غير "
                             f"محدد في النظام؛ {effect}")  # fmt: skip
    return Applicability(
        "practice_only", False, f"المرجع يخص {target}؛ يُعرض ممارسة للاستئناس لا متطلباً"
    )
