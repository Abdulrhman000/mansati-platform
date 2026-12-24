"""الواجهة العامة لسياق evidence (C4): ما يستورده غيره من السياقات (الصياغة T-111 بمنفذ
``EvidenceLookup``، والفجوات T-108 بالفهرس والجاهزية، والإقلاع)."""

from app.evidence.base import EvidenceSettings, audit_wired
from app.evidence.carry import install_carry, match_requirement
from app.evidence.conflict_record import OPENED as CONFLICT_OPENED
from app.evidence.conflict_record import RESOLVED as CONFLICT_RESOLVED
from app.evidence.conflict_record import agreed_definitions
from app.evidence.index import EvidenceIndex, IndexSettings, IndexTooLarge, context_messages
from app.evidence.kpi import Kpi
from app.evidence.links import Links
from app.evidence.lookup import LedgerLookup
from app.evidence.measured import (
    CountedItem,
    KpiPoint,
    counted_items,
    kpi_point,
    kpi_series,
    require_readable,
)
from app.evidence.model import (
    EvidenceConflict,
    EvidenceInvalid,
    EvidenceNotFound,
    mask_personal,
    period_bounds,
)
from app.evidence.reads import Reads
from app.evidence.record import counting, holds_frequency, methodologies


class EvidenceService(Kpi, Links, Reads):
    """الرفع (``Lifecycle``)، والدورة والقفل (``Decisions``)، والربط والمراجعة (``Links``)،
    والمؤشرات (``Kpi``)، والقراءات والفهرس وتعارض الأرقام وحسمه (``Reads`` و ``Conflicts``)."""


__all__ = [
    "CONFLICT_OPENED",
    "CONFLICT_RESOLVED",
    "CountedItem",
    "EvidenceConflict",
    "EvidenceIndex",
    "EvidenceInvalid",
    "EvidenceNotFound",
    "EvidenceService",
    "EvidenceSettings",
    "IndexSettings",
    "IndexTooLarge",
    "KpiPoint",
    "LedgerLookup",
    "agreed_definitions",
    "audit_wired",
    "context_messages",
    "counted_items",
    "counting",
    "holds_frequency",
    "install_carry",
    "match_requirement",
    "kpi_point",
    "kpi_series",
    "mask_personal",
    "methodologies",
    "period_bounds",
    "require_readable",
]
