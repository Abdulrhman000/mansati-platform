"""السياق 2: Policy & Capability (docs/architecture/01-bounded-contexts.md §1).

هيكل فقط في T-001؛ المكونات تُبنى في مهامها من 05-builder-handoff.md.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=2,
    slug="policy",
    name="Policy & Capability",
    pillar="kernel",
    components=("C21", "C15"),
)
