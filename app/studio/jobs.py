"""مهمة مقترح الميثاق على طابور المهام (C22، C13، C9؛ T-114، على نمط Q-263): الطلب يُدرجها ولا
يستدعي نموذجاً، والعامل ينفذها. «معلق» ينتظر النموذج بمهمة لاحقة بلا حد محاولات (A8، Q-352)، وما
سواه نتيجة نهائية.
وموت المهمة لأي سبب يغلق المقترح ``failed`` بالرمز ``job_failed`` (T-118)."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.audit.api import DeadJob, enqueue_job, register_job
from app.shared.tenancy import Connection

if TYPE_CHECKING:
    from app.studio.service import StudioService

JOB_TYPE = "studio.propose_charter"
MAX_ATTEMPTS = 5


class ProposePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    build_id: UUID
    proposal_id: UUID
    requested_by: UUID
    ip: str | None = Field(default=None, max_length=45)


class StudioNotConfigured(RuntimeError):
    """العامل لم يحقن خدمة المصنع بعد؛ المهمة تُعاد ولا تضيع."""


_provider: Callable[[], StudioService] | None = None


def configure(provider: Callable[[], StudioService] | None) -> None:
    global _provider
    _provider = provider


def handle(ctx: Any, payload: ProposePayload) -> None:
    if _provider is None:
        raise StudioNotConfigured("خدمة المصنع غير مهيأة في العامل")
    _provider().run_proposal(ctx.conn, ctx.tenant_id, payload, heartbeat=ctx.extend_lease)


def enqueue(
    conn: Connection, tenant_id: UUID, payload: ProposePayload, now: datetime,
    run_at: datetime | None = None,
) -> UUID:  # fmt: skip
    return enqueue_job(conn, tenant_id, JOB_TYPE, payload, now=now, run_at=run_at)


def dead_proposal(dead: DeadJob) -> None:
    from app.studio.service import close_proposal

    raw = dead.payload
    close_proposal(dead.conn, dead.tenant_id, UUID(raw["build_id"]), UUID(raw["proposal_id"]),
                   raw["requested_by"], dead.now, code="job_failed")  # fmt: skip


register_job(JOB_TYPE, ProposePayload, handle, max_attempts=MAX_ATTEMPTS, on_dead=dead_proposal)
