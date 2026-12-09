"""السياق 21: Tenant Provisioning (docs/architecture/01-bounded-contexts.md §1).

هيكل فقط في T-001؛ المكونات تُبنى في مهامها من 05-builder-handoff.md.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=21,
    slug="provisioning",
    name="Tenant Provisioning",
    pillar="pillar_5",
    components=("C29", "C37"),
)
