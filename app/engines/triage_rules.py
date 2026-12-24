"""نموذج ``zb_ruleset``: قواعد فرز خطوات الإجراءات بيانات بنسخة (C25، T-202؛ DS-04.R003
و DS-04.R006).

لا حد ولا وزن في الكود: كل قيمة هنا بأساسها ومصدرها. الأساس ``sourced`` (من وثيقة في المستودع)، أو
``estimated`` ([تقدير])، أو ``calibrated`` (عايرته الجهة)، أو ``unset`` بلا قيمة. قاعدة تحتاج قيمة
``unset`` لا تحكم: تعطي حالة ناقصة، لا نتيجة.

``config/zero_bureaucracy/ruleset-v1.json`` من ``zeroing-tool-extraction.md``، و ``ruleset-v2.json``
من ملف الأداة نفسه بالمستورد (T-203). النسخة لا تتغير بعد نشرها: سجل الفرز يُعاد من مدخلاته.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Literal, Self, get_args

from pydantic import AfterValidator, Field, StringConstraints, model_validator

from app.engines.mcda import Criterion
from app.engines.numbers import Frozen, sorted_by

Path = Literal[
    "eliminate", "merge", "simplify", "replace", "zero_input", "proactive",
    "automate_deterministic", "agentic_handoff",
]  # fmt: skip
PATHS: tuple[Path, ...] = get_args(Path)
Waste = Literal[
    "transport", "inventory", "motion", "waiting", "overproduction", "overprocessing", "defects",
    "skills",
]  # fmt: skip
"""TIMWOODS (zeroing-references-brief.md B3)."""
Pattern = Literal[
    "WP-01", "WP-02", "WP-03", "WP-04", "WP-05", "WP-06", "WP-07", "WP-08", "WP-09", "WP-10",
    "WP-11", "WP-12", "WP-13", "WP-14",
]  # fmt: skip
PATTERNS: tuple[Pattern, ...] = get_args(Pattern)
STEP_PATTERNS = PATTERNS[8:]
"""الأنماط الستة التي تأتي من وصف الخطوة: يقترحها القاموس ويؤكدها المحلل."""
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]
Limit = Annotated[Decimal, Field(ge=0, le=10**12, allow_inf_nan=False)]


class Value(Frozen):
    value: Limit | None
    basis: Literal["sourced", "estimated", "calibrated", "unset"]
    source_ar: Text

    @model_validator(mode="after")
    def _agree(self) -> Self:
        if (self.value is None) != (self.basis == "unset"):
            raise ValueError("القيمة الغائبة أساسها unset، وغيرها يلزمه قيمة")
        return self


class Thresholds(Frozen):
    waiting_days: Value
    hours_per_day: Value
    simplify_complexity: Value
    auto_readiness: Value
    auto_maturity_max: Value
    readiness_dimensions: Value
    unused_automation_maturity_max: Value
    agent_volume: Value
    agent_data_readiness: Value
    reference_chars: Value
    minutes_per_step: Value
    minutes_per_visit: Value
    minutes_per_document: Value


class PatternRule(Frozen):
    code: Pattern
    name_ar: Text
    waste: Waste
    threshold: Value
    drives: Literal["eliminate", "merge", "simplify", "zero_input"] | None
    """المسار الذي يقود إليه النمط، أو ``null``: مؤشر فقط (T-200 §2)."""
    source_ar: Text


class Phrase(Frozen):
    phrase: Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)]
    pattern: Pattern
    priority: Annotated[int, Field(ge=1, le=10**6)]


ComplexityField = Literal[
    "screens", "fields", "back_approvals", "manual_interventions", "data_rerequests", "systems"
]


class ComplexityTerm(Frozen):
    """حد من التعقيد الرقمي: ``min(cap, max(0, القيمة − offset) × multiplier)``."""

    field: ComplexityField
    offset: Limit
    multiplier: Limit
    cap: Limit
    source_ar: Text


def _unique_priorities(items: list[Phrase]) -> list[Phrase]:
    if len({p.priority for p in items}) != len(items):
        raise ValueError("أولوية القاموس صريحة: لا عبارتان بأولوية واحدة")
    if any(p.pattern not in STEP_PATTERNS for p in items):
        raise ValueError("القاموس يقترح أنماط وصف الخطوة وحدها")
    return items


class RuleSet(Frozen):
    path_order: list[Path]
    waste_source_ar: Text
    dictionary_source_ar: Text
    thresholds: Thresholds
    patterns: Annotated[list[PatternRule], Field(min_length=1), sorted_by("code")]
    dictionary: Annotated[
        list[Phrase], Field(max_length=500), sorted_by("phrase"), AfterValidator(_unique_priorities)
    ]
    complexity: Annotated[list[ComplexityTerm], Field(min_length=1), sorted_by("field")]
    ranking: Annotated[list[Criterion], Field(min_length=1), sorted_by("key")]
    ranking_minimum: Value

    @model_validator(mode="after")
    def _fixed_order(self) -> Self:
        if tuple(self.path_order) != PATHS:
            raise ValueError("ترتيب المسارات الثمانية ثابت (C25): " + "، ".join(PATHS))
        return self
