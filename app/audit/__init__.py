"""السياق 4: Audit & Event Spine (docs/architecture/01-bounded-contexts.md §1).

C10 (سجل التدقيق الإلحاقي بسلسلة تجزئة) في T-005: ``append`` و ``verify`` في ``app.audit.log``.
C13 (طابور المهام والجدولة الدائمة) في T-008: ``app.audit.jobs``.
C18 (عمود الأحداث: Outbox ومستهلكات بمؤشر فوق C13) في T-013: ``app.audit.events``.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=4,
    slug="audit",
    name="Audit & Event Spine",
    pillar="kernel",
    components=("C10", "C18", "C12", "C13"),
)
