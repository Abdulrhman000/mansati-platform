"""السياق 20: Commercial & Licensing (docs/architecture/01-bounded-contexts.md §1).

هيكل فقط في T-001؛ المكونات تُبنى في مهامها من 05-builder-handoff.md.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=20,
    slug="commercial",
    name="Commercial & Licensing",
    pillar="pillar_5",
    components=("C28", "C11"),
)
