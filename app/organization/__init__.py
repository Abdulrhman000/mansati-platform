"""السياق 9: Organization Graph & Mandates (docs/architecture/01-bounded-contexts.md §1).

هيكل فقط في T-001؛ المكونات تُبنى في مهامها من 05-builder-handoff.md.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=9,
    slug="organization",
    name="Organization Graph & Mandates",
    pillar="pillar_1",
    components=("C2", "C35"),
)
