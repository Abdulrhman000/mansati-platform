"""عينات T-202: إجراء يغطي خطواته المسارات الثمانية، وحقائق المحلل عن كل خطوة."""

from __future__ import annotations

import copy
import json
from typing import Any

from app.engines.api import PATHS
from app.zero_bureaucracy.triage import PLATFORM_RULES
from tests import zb_samples as z

REFERENCE = "قرار إداري رقم 12 لسنة 2025"  # أطول من الحد الأدنى للمرجع


def rules() -> dict[str, Any]:
    content: dict[str, Any] = json.loads(PLATFORM_RULES.read_text(encoding="utf-8"))
    return content


def facts(**changes: Any) -> dict[str, Any]:
    """خطوة حُسم كل ما يلزمها، ولا ينطبق عليها مسار."""
    base: dict[str, Any] = {
        "touchpoints": 1, "entities": 1, "reentries": 0, "exception_rate": 0, "maturity": 5,
        "pattern": "none", "digital": {"digitised": False},
        "readiness": {"data": 3, "integration": 3, "systems": 3, "approvals": 3},
        "human_act": {"kind": "none"}, "replacement": {"available": False},
        "life_event": {"applies": False}, "fixed_pattern": False, "clear_rules": True,
        "acceptable_risk": True, "reversibility": "reversible",
    }  # fmt: skip
    return copy.deepcopy({**base, **changes})


READY = {"data": 5, "integration": 4, "systems": 4, "approvals": 4}
REPLACED = {"available": True, "alternative_ar": "تحقق آلي من السجل", "reference_ar": REFERENCE}
EVENT = {"applies": True, "event_ar": "بلوغ سن التقاعد", "legal_basis_ar": REFERENCE,
         "owner_ar": "مدير الخدمة"}  # fmt: skip
BY_PATH: dict[str, dict[str, Any]] = {
    "eliminate": facts(pattern="WP-11"),
    "merge": facts(touchpoints=2),
    "simplify": facts(pattern="WP-14"),
    "replace": facts(replacement=REPLACED),
    "zero_input": facts(reentries=1),
    "proactive": facts(life_event=EVENT),
    "automate_deterministic": facts(readiness=READY, maturity=2),
    "agentic_handoff": facts(readiness={**READY, "integration": 1, "systems": 1}, maturity=2,
                             fixed_pattern=True),
}  # fmt: skip


def counted(no: int, **fields: Any) -> dict[str, Any]:
    """خطوة محصورة كاملة بلا هدر ظاهر."""
    return z.step(no, **{
        "documents": [], "approvals": [], "data_fields": [], "performer": "employee",
        "processing_minutes": z.measured(10), "waiting_minutes": z.measured(0),
        "repetitions": z.measured(1), **fields})  # fmt: skip


def eight_paths(code: str = "PR-8") -> dict[str, Any]:
    steps = [counted(n) for n in range(1, len(PATHS) + 1)]
    return z.form(code, steps=steps, annual_volume=z.measured(6000))


def assessment(version: int = 1) -> dict[str, Any]:
    steps = [{"step_no": n, **BY_PATH[p]} for n, p in enumerate(PATHS, 1)]
    return {"version": version, "steps": steps}
