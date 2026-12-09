"""السياق 4: Audit & Event Spine (docs/architecture/01-bounded-contexts.md §1).

هيكل فقط في T-001؛ المكونات تُبنى في مهامها من 05-builder-handoff.md.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=4,
    slug="audit",
    name="Audit & Event Spine",
    pillar="kernel",
    components=("C10", "C18", "C12", "C13"),
)
