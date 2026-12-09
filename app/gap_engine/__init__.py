"""السياق 13: Readiness & Gap Engine (docs/architecture/01-bounded-contexts.md §1).

هيكل فقط في T-001؛ المكونات تُبنى في مهامها من 05-builder-handoff.md.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=13,
    slug="gap_engine",
    name="Readiness & Gap Engine",
    pillar="pillar_2",
    components=("C5",),
)
