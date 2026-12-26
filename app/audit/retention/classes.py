"""فئات الاحتفاظ وما تقوله الوثائق في مدة كل منها (C12؛ ADR-005، D04).

**لا مدة افتراضية هنا.** جدول ADR-005 موسوم ``[افتراض]``، و D04 يذكر 365 يوماً للجهة بلا فئات،
وفي سجل التدقيق يخالفه الجدول (5 سنوات). فالمدة بيان للجهة تعتمده بشخصين، وفئة بلا مدة لا يُحذف
منها شيء. ``document`` مرجع يُعرض لمن يقرر، ولا يُطبَّق.
"""

from __future__ import annotations

from dataclasses import dataclass

MIN_DAYS, MAX_DAYS = 31, 36500
"""أرضية القاعدة نفسها (0073) [افتراض]."""


@dataclass(frozen=True)
class DataClass:
    label: str
    document: str
    own: frozenset[str]
    """جداول العنصر نفسه: ذكره فيها ليس استشهاداً به."""
    table: str


ASSUMED = "مفترضة في ADR-005، لم تُعتمد"
CLASSES = {
    "evidence_unapproved": DataClass(
        "أدلة مسودة أو مرفوضة", f"180 يوماً، {ASSUMED}",
        frozenset({"evidence.items", "evidence.kpi_series", "evidence.kpi_values"}),
        "evidence.items"),
    "drafts_unapproved": DataClass(
        "مسودات نصوص لم تُعتمد", f"90 يوماً، {ASSUMED}",
        frozenset({"drafting.drafts", "drafting.claims", "drafting.critiques"}),
        "drafting.drafts"),
    "model_invocations": DataClass(
        "سجل استدعاء النماذج", f"سنة، {ASSUMED}", frozenset({"model_gateway.invocations"}),
        "model_gateway.invocations"),
    "finished_jobs": DataClass(
        "مهام منتهية", "لا مدة في الوثائق (Q-72)", frozenset({"audit.jobs"}), "audit.jobs"),
    "domain_events": DataClass(
        "أحداث داخلية وصلت كل مستلميها", "لا مدة في الوثائق (Q-124)",
        frozenset({"audit.domain_events", "audit.event_inbox"}), "audit.domain_events"),
    "persona_versions": DataClass(
        "نسخ قديمة من الملفات القيادية", "لا مدة في الوثائق (Q-294)",
        frozenset({"organization.knowledge_versions"}), "organization.knowledge_versions"),
    "projects_archived": DataClass(
        "مشاريع مؤرشفة بمهامها وتشغيلاتها ومخرجاتها", "لا مدة في الوثائق (Q-358)",
        frozenset({"work.projects", "work.project_members", "work.project_sources", "work.tasks",
                   "work.task_dependencies", "work.runs", "work.steps", "work.run_waits",
                   "work.agent_snapshots", "work.artifacts", "work.artifact_blocks",
                   "work.artifact_versions"}),
        "work.projects"),
    "source_files": DataClass(
        "ملفات زالت من مصدرها أو حلّت محلها نسخة أحدث", "لا مدة في الوثائق (Q-359)",
        frozenset({"integration.source_items", "integration.file_processing",
                   "integration.imported_files"}),
        "integration.source_items"),
}  # fmt: skip
NOT_DELETED = {
    "سجل التدقيق": "ADR-005 يفترض 5 سنوات بعد أرشفة تُسلَّم للجهة، و D04 يذكر 365 يوماً. لا حذف"
                   " قبل حسم الخلاف.",
    "الأدلة المعتمدة": "مدة العقد وسنة: لا تاريخ لنهاية العقد في المنصة.",
    "النصوص المعتمدة": "مدة العقد وسنة: لا تاريخ لنهاية العقد في المنصة.",
    "ملفات موجودة في مصدرها": "تُحذف بعد أن تزول من المجلد ويثبت ذلك جرد جديد.",
    "تعريف المصدر": "يحمل إقرار أن ملفاته ليست من مشاريع عملاء سابقين، ويزول مع الجهة.",
    "حسابات المستخدمين": "ADR-005 يخفي الهوية ولا يحذف، وهذا لم يُبن.",
    "سجل قرارات السياسة": "يُحذف بمدته القائمة (365 يوماً على الأقل، Q-185) لا من هنا."
                          " الحجز يوقفه.",
    "سجلات التشغيل التقنية": "خارج القاعدة: يحذفها مشغّل الخادم.",
}  # fmt: skip
KEPT = {
    "awaiting_decision": "ينتظر قراراً", "held": "تحت حجز قانوني",
    "period_locked": "فترته مقفلة", "family_kept": "أصله أو أحد مرفقاته باقٍ",
    "in_progress": "عمل جارٍ", "used_in_savings": "يدخل في حساب الوفر",
    "failed_job": "مهمة فشلت وتحتاج مراجعة", "latest_version": "آخر نسخة",
    "cited": "يذكره سجل آخر", "undelivered": "لم يصل كل مستلميه", "last_event": "آخر حدث",
}  # fmt: skip
