"""الواجهة العامة لسياق zero_bureaucracy (C25): ``frozen_baseline`` يقرأ خط الأساس المجمّد ولا يعيد
مسودة، و ``effective_paths`` منفذ مواصفة الوكيل (T-204) والوفر (T-205): المسارات المعتمدة وحدها، و
``handoff`` مسار تحويل واحد سارٍ بخطوته وحقائقه، أو رفض بسببه (T-204)."""

from app.zero_bureaucracy.base import ProcedureNotFound, ZbConflict, ZbInvalid
from app.zero_bureaucracy.handoff import Handoff, handoff, read_handoff
from app.zero_bureaucracy.hooks import on_path_change
from app.zero_bureaucracy.service import BaselineService, ZbSettings
from app.zero_bureaucracy.triage import TriageService, effective_paths
from app.zero_bureaucracy.view import frozen_baseline

__all__ = [
    "BaselineService",
    "Handoff",
    "ProcedureNotFound",
    "TriageService",
    "ZbConflict",
    "ZbInvalid",
    "ZbSettings",
    "effective_paths",
    "frozen_baseline",
    "handoff",
    "on_path_change",
    "read_handoff",
]
