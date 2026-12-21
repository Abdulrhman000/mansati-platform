"""أدوات اختبار المصنع (T-114): لقطة فجوات صغيرة، ومقترح نموذج صالح، ومقترِح بديل."""

from __future__ import annotations

import json
import uuid
from typing import Any

from app.studio.plan import GapSnapshot, UnitRef
from app.studio.proposal import Reply

UNIT_A = UnitRef(str(uuid.uuid4()), "S1.D2", "إدارة الجودة")
UNIT_B = UnitRef(str(uuid.uuid4()), "S1.D10", "إدارة العمليات")
GOAL = "أريد من يتابع فجوات معايير الجائزة"


def gap(criterion: str | None, severity: str = "medium") -> dict[str, Any]:
    return {"id": str(uuid.uuid4()), "severity": severity,
            "criterion_key": None if criterion is None else f"FW:{criterion}"}  # fmt: skip


def snapshot(gaps: list[dict[str, Any]], **links: list[tuple[str, UnitRef]]) -> GapSnapshot:
    """``links``: ``c1_2=[("sop:X", UNIT_A)]`` = ممارسة الوحدة مربوطة بالمعيار 1.2."""
    rows, units = [], {}
    for name, practices in links.items():
        for practice, unit in practices:
            rows.append({"practice": practice, "node_code": name[1:].replace("_", ".")})
            units[practice] = unit
    codes = {g["criterion_key"].split(":")[1] for g in gaps if g["criterion_key"]}
    codes |= {r["node_code"] for r in rows}
    return GapSnapshot(gaps, {c: c for c in codes}, rows, units)


def charter_json(**over: Any) -> str:
    value = {
        "persona_ar": "مستشار يتابع معايير الجائزة وأدلتها المعتمدة",
        "steps_ar": ["يقرأ متطلبات المعيار", "يرصد الفجوات ويعرضها على المراجع"],
        "constraints_ar": ["لا يذكر جهة خارج نطاق المعيار"],
        "failure_criteria_ar": ["استشهاد بدليل غير معتمد"],
        "subtasks": ["gaps"],
    }  # fmt: skip
    return json.dumps(value | over, ensure_ascii=False)


class FakeProposer:
    def __init__(self, text: str | None = None, status: str = "generated", code=None) -> None:
        self.reply = Reply(status, text if text is not None else charter_json(),  # type: ignore[arg-type]
                           uuid.uuid4(), code=code)  # fmt: skip
        self.goals: list[str] = []

    def propose(self, tenant_id, blueprint, goal, *, heartbeat=None) -> Reply:
        self.goals.append(goal)
        return self.reply
