"""مهمتا الصياغة والناقد التحريري على الطابور (C6 و C7 في C13، T-111 و T-112؛ A3، A8).

الحمولة معرّف المسودة وحده: اللقطة محفوظة مشفرة في صفها. الخدمة يحقنها العامل بـ ``configure``.
خطأ غير متوقع يُعاد بتراجع الطابور، وفي آخر محاولة تُنقل المسودة إلى ``gate_failed`` قبل موت المهمة.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.audit.api import register_job
from app.drafting.base import DraftingUnavailable
from app.drafting.generate import Generation

JOB_TYPE, CRITIQUE_JOB = "drafting.generate", "drafting.critique"
MAX_ATTEMPTS = 5
"""ثابت تشغيل لخطأ غير متوقع؛ تعليق خدمة النماذج لا يُحسب منه."""


class DraftPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    draft_id: UUID


class CritiquePayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    critique_id: UUID


_provider: Callable[[], Generation] | None = None


def configure(provider: Callable[[], Generation] | None) -> None:
    global _provider
    _provider = provider


def handle(ctx: Any, payload: DraftPayload) -> None:
    if _provider is None:
        raise DraftingUnavailable("خدمة الصياغة غير مهيأة في العامل")
    service = _provider()
    try:
        service.generate(ctx.conn, ctx.tenant_id, payload.draft_id, heartbeat=ctx.extend_lease)
    except DraftingUnavailable:
        raise
    except Exception:
        if ctx.attempt >= MAX_ATTEMPTS:
            service.abandon(ctx.tenant_id, payload.draft_id)
        raise


def handle_critique(ctx: Any, payload: CritiquePayload) -> None:
    if _provider is None:
        raise DraftingUnavailable("خدمة الصياغة غير مهيأة في العامل")
    service = _provider()
    try:
        service.critique(ctx.conn, ctx.tenant_id, payload.critique_id, heartbeat=ctx.extend_lease)
    except DraftingUnavailable:
        raise
    except Exception:
        if ctx.attempt >= MAX_ATTEMPTS:
            service.abandon_critique(ctx.tenant_id, payload.critique_id)
        raise


register_job(CRITIQUE_JOB, CritiquePayload, handle_critique, max_attempts=MAX_ATTEMPTS)
register_job(JOB_TYPE, DraftPayload, handle, max_attempts=MAX_ATTEMPTS)
