"""السياق 16: Zero-Bureaucracy Engine (docs/architecture/01-bounded-contexts.md §1).

هيكل فقط في T-001؛ المكونات تُبنى في مهامها من 05-builder-handoff.md.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=16,
    slug="zero_bureaucracy",
    name="Zero-Bureaucracy Engine",
    pillar="pillar_3",
    components=("C25",),
)
