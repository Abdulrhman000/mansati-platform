"""مهمة التحقق الطويل من سلسلة التدقيق (C10، C13؛ T-020، DS-11.R013).

``POST /audit/verify`` يتحقق داخل الطلب حتى ``audit.api.verify_sync_max_events`` و
``audit.api.verify_sync_max_seconds``؛ وما يتجاوزهما يُدرج مهمة ``audit.verify_chain`` بفئة ``read``
(تستمر في ``expired``، Q-71). المهمة تتحقق من النطاق كاملاً وتسجل ``audit.verified`` باسم من طلبها،
فنتيجتها تُقرأ بـ ``GET /audit?action=audit.verified``. النبض يمد الإيجار كل ``HEARTBEAT_EVERY`` حدث.
"""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.audit.jobs.registry import JobContext, Registry
from app.audit.log import Actor, verify

JOB_TYPE = "audit.verify_chain"
HEARTBEAT_EVERY = 5000
"""ثابت تشغيل لا إعداد: نبض الإيجار أقصر بكثير من ``jobs.lease_seconds`` بأي سرعة فحص معقولة."""


class VerifyPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    from_seq: int = Field(ge=1)
    to_seq: int | None = Field(default=None, ge=1)
    requested_by: UUID
    ip: str | None = Field(default=None, max_length=45)


def handle(ctx: JobContext, payload: VerifyPayload) -> None:
    seen = 0

    def heartbeat() -> bool:
        nonlocal seen
        seen += 1
        if seen % HEARTBEAT_EVERY == 0:
            ctx.extend_lease()
        return False

    actor = Actor(type="user", id=str(payload.requested_by), ip=payload.ip)
    verify(ctx.conn, ctx.tenant_id, actor=actor, from_seq=payload.from_seq,
           to_seq=payload.to_seq, deadline=heartbeat)  # fmt: skip


def install(registry: Registry) -> None:
    registry.register(JOB_TYPE, VerifyPayload, handle, max_attempts=3, job_class="read")
