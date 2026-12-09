"""السياق 12: Measurement & ROI Ledger (docs/architecture/01-bounded-contexts.md §1).

هيكل فقط في T-001؛ المكونات تُبنى في مهامها من 05-builder-handoff.md.
"""

from app.shared.context import ContextInfo

CONTEXT = ContextInfo(
    number=12,
    slug="measurement",
    name="Measurement & ROI Ledger",
    pillar="pillar_2",
    components=("C31",),
)
