"""مهمة ``engines.run`` على الطابور (C17، C13؛ Q-150، Q-284 البند 9؛ DS-10.R004؛ T-108).

تشغيل محرك خارج طلب الواجهة. **الحمولة** مرجع لا لقطة: المحرك، واسم مصدر المدخلات، ومعرّف ما يُبنى
عنه (``ref``)؛ فلا تمر لقطة سرية في الطابور، وتُبنى من البيانات الحالية عند التنفيذ.

**المصادر** (``register_source``): السياق المالك يسجل دالة تبني مدخلات المحرك من قاعدته داخل معاملة
المستأجر، باسم ``<سياق>.<اسم>``.

**الإيقاف أثناء التنفيذ (Q-150):** إيجار المهمة هو الحد. يُمدَّد مرة قبل الحساب، وما تجاوزه يفقد الحجز
فيتراجع سجله ولا يُثبَّت؛ وحد المحرك ``engines.*.max_seconds`` يرفض الأقصر منه. مدخل غير صالح أو محرك
أو مصدر غير معروف أو تجاوز الحد فشل نهائي (``dead`` بحدث ``job.dead_lettered``)، والباقي يُعاد.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.audit.api import permanent_failure, register_job
from app.engines.hub import EngineHub
from app.engines.port import EngineError, TriggeredBy
from app.policy.api import Subject
from app.shared.tenancy import Connection

JOB_TYPE = "engines.run"
MAX_ATTEMPTS = 3
Builder = Callable[[Connection, UUID, UUID], dict[str, Any]]
"""(اتصال داخل معاملة المستأجر، المستأجر، المرجع) ← مدخلات المحرك."""


class RunPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    engine_id: str = Field(pattern=r"^[a-z][a-z0-9_.]{2,60}$")
    source: str = Field(pattern=r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$", max_length=100)
    ref: UUID
    triggered_by: TriggeredBy


class EnginesNotConfigured(RuntimeError):
    """العامل لم يحقن المركز وحالة الرخصة بعد؛ المهمة تُعاد لاحقاً."""


_sources: dict[str, Builder] = {}
_runtime: tuple[EngineHub, Any] | None = None


def register_source(name: str, builder: Builder) -> None:
    if name in _sources:
        raise ValueError(f"مصدر مدخلات مسجل مسبقاً: {name}")
    _sources[name] = builder


def configure(hub: EngineHub | None, licensing: Any = None) -> None:
    """يحقن المركز و ``LicenseStates`` (العامل عند الإقلاع، والاختبار)."""
    global _runtime
    _runtime = None if hub is None else (hub, licensing)


def handle(ctx: Any, payload: RunPayload) -> None:
    if _runtime is None:
        raise EnginesNotConfigured("مركز المحركات غير مهيأ في العامل")
    hub, licensing = _runtime
    builder = _sources.get(payload.source)
    if builder is None:
        raise permanent_failure(f"مصدر مدخلات غير مسجل: {payload.source}")
    subject = Subject.for_system(ctx.tenant_id, licensing.state_for(ctx.tenant_id))
    inputs = builder(ctx.conn, ctx.tenant_id, payload.ref)
    ctx.extend_lease()
    try:
        hub.run(ctx.conn, subject, payload.engine_id, inputs, triggered_by=payload.triggered_by)
    except EngineError as exc:
        raise permanent_failure(str(exc)) from exc


register_job(JOB_TYPE, RunPayload, handle, max_attempts=MAX_ATTEMPTS)
