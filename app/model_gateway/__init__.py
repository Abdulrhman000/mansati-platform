"""السياق 3: Model Gateway (docs/architecture/01-bounded-contexts.md §1).

هيكل فقط في T-001؛ المكونات تُبنى في مهامها من 05-builder-handoff.md.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=3,
    slug="model_gateway",
    name="Model Gateway",
    pillar="kernel",
    components=("C9",),
)
