"""السياق 23: Executive Cockpit (docs/architecture/01-bounded-contexts.md §1).

هيكل فقط في T-001؛ المكونات تُبنى في مهامها من 05-builder-handoff.md.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=23,
    slug="cockpit",
    name="Executive Cockpit",
    pillar="governance",
    components=("C30", "C14"),
)
