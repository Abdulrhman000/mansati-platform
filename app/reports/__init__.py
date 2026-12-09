"""السياق 19: Signature Reports & Export (docs/architecture/01-bounded-contexts.md §1).

هيكل فقط في T-001؛ المكونات تُبنى في مهامها من 05-builder-handoff.md.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=19,
    slug="reports",
    name="Signature Reports & Export",
    pillar="pillar_4",
    components=("C27", "C8"),
)
