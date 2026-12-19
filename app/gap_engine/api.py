"""الواجهة العامة لسياق gap_engine (C5): الفجوات للصياغة (T-111) والمصنع (T-114) والسجلات."""

from app.gap_engine.engine import GapDetect, GapType, Severity
from app.gap_engine.service import (
    GapConflict,
    GapNotFound,
    GapService,
    GapSettings,
    audit_wired,
    gap_hub,
)

__all__ = [
    "GapConflict",
    "GapDetect",
    "GapNotFound",
    "GapService",
    "GapSettings",
    "GapType",
    "Severity",
    "audit_wired",
    "gap_hub",
]
