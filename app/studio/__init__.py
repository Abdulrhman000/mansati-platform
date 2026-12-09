"""السياق 14: Agent Studio (docs/architecture/01-bounded-contexts.md §1).

هيكل فقط في T-001؛ المكونات تُبنى في مهامها من 05-builder-handoff.md.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=14,
    slug="studio",
    name="Agent Studio",
    pillar="pillar_2",
    components=("C22",),
)
