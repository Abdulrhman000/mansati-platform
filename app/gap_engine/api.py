"""الواجهة العامة لسياق gap_engine (C5): الفجوات للصياغة (T-111) والمصنع (T-114) والسجلات."""

from app.gap_engine.documents import confirmed_places
from app.gap_engine.effectiveness import KpiEffectiveness
from app.gap_engine.engine import GapDetect, GapType, Severity, improved, period_key, reached
from app.gap_engine.events import RUN_COMPLETED_EVENT, GapRunCompleted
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
from app.gap_engine.watch import ENGINE as EARLY_WARNING

__all__ = [
    "EARLY_WARNING",
    "RUN_COMPLETED_EVENT",
    "ClaimSource",
    "GapConflict",
    "GapDetect",
    "GapNotFound",
    "GapRunCompleted",
    "GapService",
    "GapSettings",
    "GapType",
    "KpiEffectiveness",
    "KpiValue",
    "Severity",
    "audit_wired",
    "confirmed_places",
    "gap_hub",
    "improved",
    "period_key",
    "reached",
]
