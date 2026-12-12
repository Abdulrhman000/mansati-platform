"""الواجهة العامة لسياق evidence (C4): ما يستورده غيره من السياقات (الصياغة T-111 بمنفذ
``EvidenceLookup``، والفجوات T-108 بالفهرس والجاهزية، والإقلاع)."""

from app.evidence.base import EvidenceSettings, audit_wired
from app.evidence.decisions import Decisions
from app.evidence.index import EvidenceIndex, IndexSettings, IndexTooLarge, context_messages
from app.evidence.kpi import Kpi
from app.evidence.lookup import LedgerLookup
from app.evidence.model import EvidenceConflict, EvidenceInvalid, EvidenceNotFound, mask_personal
from app.evidence.reads import Reads


class EvidenceService(Kpi, Decisions, Reads):
    """الرفع (``Lifecycle``)، والدورة والقفل (``Decisions``)، والمؤشرات (``Kpi``)، والقراءات والفهرس
    (``Reads``)."""


__all__ = [
    "EvidenceConflict",
    "EvidenceIndex",
    "EvidenceInvalid",
    "EvidenceNotFound",
    "EvidenceService",
    "EvidenceSettings",
    "IndexSettings",
    "IndexTooLarge",
    "LedgerLookup",
    "audit_wired",
    "context_messages",
    "mask_personal",
]
