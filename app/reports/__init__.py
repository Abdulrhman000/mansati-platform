"""السياق 19: Signature Reports & Export (docs/architecture/01-bounded-contexts.md §1).

``export`` التصدير (C8، T-113)؛ والتقارير الموقّعة (C27) في مهمتها من 05-builder-handoff.md.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=19,
    slug="reports",
    name="Signature Reports & Export",
    pillar="pillar_4",
    components=("C27", "C8"),
)
