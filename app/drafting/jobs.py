"""مهمتا الصياغة والناقد التحريري على الطابور (C6 و C7 في C13، T-111 و T-112؛ A3، A8).

الحمولة معرّف المسودة وحده: اللقطة محفوظة مشفرة في صفها. الخدمة يحقنها العامل بـ ``configure``.
خطأ غير متوقع يُعاد بتراجع الطابور. وإن ماتت المهمة لأي سبب، ومنه تعذّر بناء الخدمة، نقل ``on_dead``
المسودة إلى ``gate_failed`` والتمريرة إلى ``failed`` في معاملة الموت (``closing.py``).
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from app.audit.api import register_job
from app.drafting.base import DraftingUnavailable
from app.drafting.closing import dead_critique, dead_draft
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
    _service().generate(ctx.conn, ctx.tenant_id, payload.draft_id, heartbeat=ctx.extend_lease)


def handle_critique(ctx: Any, payload: CritiquePayload) -> None:
    _service().critique(ctx.conn, ctx.tenant_id, payload.critique_id, heartbeat=ctx.extend_lease)


def _service() -> Generation:
    if _provider is None:
        raise DraftingUnavailable("خدمة الصياغة غير مهيأة في العامل")
    return _provider()


register_job(CRITIQUE_JOB, CritiquePayload, handle_critique, max_attempts=MAX_ATTEMPTS,
             on_dead=dead_critique)  # fmt: skip
register_job(JOB_TYPE, DraftPayload, handle, max_attempts=MAX_ATTEMPTS, on_dead=dead_draft)
