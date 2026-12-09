"""السياق 6: Engine Hub (docs/architecture/01-bounded-contexts.md §1).

هيكل فقط في T-001؛ المكونات تُبنى في مهامها من 05-builder-handoff.md.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=6,
    slug="engines",
    name="Engine Hub",
    pillar="kernel",
    components=("C17",),
)
