"""السياق 15: Advisor Runtime (docs/architecture/01-bounded-contexts.md §1).

هيكل فقط في T-001؛ المكونات تُبنى في مهامها من 05-builder-handoff.md.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=15,
    slug="advisor",
    name="Advisor Runtime",
    pillar="pillar_2",
    components=("C23",),
)
