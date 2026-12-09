"""السياق 5: Agent Registry & Skill Runtime (docs/architecture/01-bounded-contexts.md §1).

هيكل فقط في T-001؛ المكونات تُبنى في مهامها من 05-builder-handoff.md.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=5,
    slug="agents",
    name="Agent Registry & Skill Runtime",
    pillar="kernel",
    components=("C16",),
)
