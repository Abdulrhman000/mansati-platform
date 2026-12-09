"""السياق 1: Identity & Tenancy (docs/architecture/01-bounded-contexts.md §1).

هيكل فقط في T-001؛ المكونات تُبنى في مهامها من 05-builder-handoff.md.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=1,
    slug="identity",
    name="Identity & Tenancy",
    pillar="kernel",
    components=("C1", "C37"),
)
