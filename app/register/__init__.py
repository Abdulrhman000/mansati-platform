"""السياق 18: Register & Humanization (docs/architecture/01-bounded-contexts.md §1).

هيكل فقط في T-001؛ المكونات تُبنى في مهامها من 05-builder-handoff.md.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=18,
    slug="register",
    name="Register & Humanization",
    pillar="pillar_4",
    components=("C26",),
)
