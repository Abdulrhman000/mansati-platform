"""اختيار السجل والموقف (C26، T-110؛ DS-05.R001، DS-05.R006): منطق حتمي بلا نموذج ولا تخمين.

``choose`` دالة خالصة: نوع المستند والجمهور والموقف ← ملف السجل. ما يثبّته نوع المستند يحكم، وما
يتركه مفتوحاً يأتي من المستدعي (الجمهور من الرسم المؤسسي بـ ``audience_of``). كل حالة لا جواب لها
في المصفوفة رفض برمز ورسالة عربية (``RegisterUnresolved``)، لا سجل افتراضي.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from app.organization.api import Graph
from app.register.matrix import AUDIENCE_LEVELS, CUSTOMER, SITUATIONS, RegisterMatrix, load_matrix

Reason = Literal[
    "unknown_document_type",
    "unknown_person",
    "audience_missing",
    "audience_unknown",
    "audience_not_built",
    "audience_conflict",
    "situation_missing",
    "situation_unknown",
    "situation_not_built",
    "situation_conflict",
    "built_from_records",
]


class RegisterUnresolved(LookupError):  # noqa: N818 - رفض بقرار لا خطأ
    """لا سجل لهذه المدخلات؛ ``reason`` رمز ثابت، والنص رسالة عربية للمستخدم."""

    def __init__(self, reason: Reason, message_ar: str) -> None:
        super().__init__(message_ar)
        self.reason = reason


@dataclass(frozen=True)
class RegisterChoice:
    """ملف السجل المختار: مخرجات C26، وإصدار المصفوفة التي أعطته."""

    register: str  # من قيم skill-manifest.register (Q-99)
    situation: str
    document_type: str
    matrix_version: int
    formality_ar: str
    sentence_length_ar: str
    terminology_ar: str
    opening_ar: str
    closing_ar: str
    stance_ar: str
    alarm_tone_ar: str | None
    matrix_source: str = "platform"


def audience_of(graph: Graph, person_code: str) -> str:
    """``audience_level`` لشخص من مستواه القيادي في الرسم المؤسسي.

    شخص بلا مستوى قيادي يُرفض: لا يُستنتج المستوى من الوظيفة أو الوحدة [افتراض].
    """
    person = graph.people.get(person_code)
    if person is None:
        raise RegisterUnresolved("unknown_person", "الشخص غير موجود في الهيكل التنظيمي")
    if person.leadership_level is None:
        raise RegisterUnresolved(
            "audience_missing", "حدّد المستوى القيادي للشخص في الهيكل التنظيمي قبل اختيار السجل"
        )
    return person.leadership_level


def _audience(fixed: str | None, given: str | None, matrix: RegisterMatrix) -> str:
    if given is not None and given not in AUDIENCE_LEVELS:
        raise RegisterUnresolved("audience_unknown", f"مستوى جمهور غير معروف: «{given}»")
    if fixed is not None and given is not None and given != fixed:
        raise RegisterUnresolved(
            "audience_conflict", "نوع المستند موجّه إلى جمهور محدد يختلف عن الجمهور المطلوب"
        )
    audience = fixed or given
    if audience is None:
        raise RegisterUnresolved("audience_missing", "حدّد قارئ المستند من الهيكل التنظيمي")
    if audience not in matrix.audiences:
        raise RegisterUnresolved("audience_not_built", f"لا سجل متاح بعد للجمهور «{audience}»")
    return audience


def _situation(fixed: str | None, given: str | None, matrix: RegisterMatrix) -> str:
    if given is not None and given not in SITUATIONS:
        raise RegisterUnresolved("situation_unknown", f"موقف غير معروف: «{given}»")
    if fixed is not None and given is not None and given != fixed:
        raise RegisterUnresolved(
            "situation_conflict", "نوع المستند له موقف محدد يختلف عن الموقف المطلوب"
        )
    situation = fixed or given
    if situation is None:
        raise RegisterUnresolved("situation_missing", "حدّد موقف المستند: إنجاز، أو إنذار مبكر، أو "
                                 "طلب، أو تصعيد")  # fmt: skip
    if situation not in matrix.situations:
        raise RegisterUnresolved("situation_not_built", f"لا سجل متاح بعد للموقف «{situation}»")
    return situation


# نوعا بطاقة التبرير: مسار خطوة، ومقترح مستشار.
STEP, PROPOSAL = "zb-decision", "advisor-proposal"
BUILT_FROM_RECORDS = frozenset(
    {"justification_card", "return_certificate", "quarterly_saving_summary", "zb_portfolio_report"}
)
"""أنواع تُبنى من السجلات بلا نموذج (T-206، T-207): لها سجل في المصفوفة، ولا تُطلب لها مسودة."""


def choose(
    document_type: str,
    *,
    audience_level: str | None = None,
    situation: str | None = None,
    matrix: RegisterMatrix | None = None,
) -> RegisterChoice:
    """السجل والموقف لنوع مستند وجمهور. ``matrix`` مصفوفة المستأجر إن وُجدت، وإلا الافتراضية."""
    matrix = matrix or load_matrix()
    kind = matrix.document_types.get(document_type)
    if kind is None:
        raise RegisterUnresolved(
            "unknown_document_type", f"نوع مستند بلا سجل في المصفوفة: «{document_type}»"
        )
    level = _audience(kind.audience, audience_level, matrix)
    if kind.internal and level == CUSTOMER:
        raise RegisterUnresolved("audience_conflict", "مستند داخلي لا يُوجَّه إلى متعامل")
    state = _situation(kind.situation, situation, matrix)
    audience, cell = matrix.audiences[level], matrix.cells[level, state]
    return RegisterChoice(
        register=level,
        situation=state,
        document_type=document_type,
        matrix_version=matrix.version,
        formality_ar=audience.formality_ar,
        sentence_length_ar=audience.sentence_length_ar,
        terminology_ar=audience.terminology_ar,
        opening_ar=audience.opening_ar,
        closing_ar=audience.closing_ar,
        stance_ar=cell.stance_ar,
        alarm_tone_ar=cell.alarm_tone_ar,
        matrix_source=matrix.source,
    )
