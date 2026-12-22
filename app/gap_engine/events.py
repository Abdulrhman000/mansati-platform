"""حدث النطاق ``gap.run_completed`` (C5 ← C23؛ DS-03.R018، DS-03.R025؛ T-115).

يُنشر في معاملة ``gap.run`` نفسها (Outbox، DS-10.R003). التشغيل بطلب إنسان وبصلاحيته، فهو من قرأ
الأدلة؛ والمشترك (رادار الفجوات في C23) يقرأ سجلي القرار وحدهما بفاعل النظام، ولا يحتاج
``evidence.read`` (Q-291 البند 8).

الحمولة معرّفات وأعداد فقط.
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.audit.api import define_event

RUN_COMPLETED_EVENT = "gap.run_completed"
_UUID = r"^[0-9a-f-]{36}$"


class GapRunCompleted(BaseModel):
    """حمولة ``gap.run_completed`` (الإصدار 1). ``watch_record_id`` سجل ``kpi.early_warning``، و
    ``None`` حين لا مؤشر معتمداً بمستهدف في الإطار."""

    model_config = ConfigDict(extra="forbid")
    framework_id: str = Field(pattern=_UUID)
    version_id: str = Field(pattern=_UUID)
    run_id: str = Field(pattern=_UUID)
    gap_record_id: str = Field(pattern=_UUID)
    watch_record_id: str | None = Field(pattern=_UUID)
    gaps: int = Field(ge=0)
    warnings: int = Field(ge=0)


define_event(RUN_COMPLETED_EVENT, GapRunCompleted)
