"""الواجهة العامة لسياق gap_engine (C5): الفجوات للصياغة (T-111) والمصنع (T-114) والسجلات."""

from app.gap_engine.engine import GapDetect, GapType, Severity, improved, period_key, reached
from app.gap_engine.facts import KpiValue
from app.gap_engine.service import (
    ClaimSource,
    GapConflict,
    GapNotFound,
    GapService,
    GapSettings,
    audit_wired,
    gap_hub,
)

__all__ = [
    "ClaimSource",
    "GapConflict",
    "GapDetect",
    "GapNotFound",
    "GapService",
    "GapSettings",
    "GapType",
    "KpiValue",
    "Severity",
    "audit_wired",
    "gap_hub",
    "improved",
    "period_key",
    "reached",
]
