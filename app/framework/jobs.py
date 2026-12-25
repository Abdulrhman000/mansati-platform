"""مهمة استخراج الإطار من وثيقة على طابور المهام (C3، C13، C9؛ Q-263؛ DS-03.R027، DS-10.R004).

الطلب (``FrameworkService.extract_document``) يقرأ نص الوثيقة ويحفظها ويُدرج هذه المهمة في معاملته،
ولا يستدعي نموذجاً. العامل (``app/worker.py``) ينفذها: ``FrameworkService.run_extraction`` يستدعي
بوابة النماذج بنوع ``framework_extraction`` ويكتب مسودة عقدها ``llm_assisted`` بحالة ``pending``.

- **الحمولة** مشفرة بمفتاح المستأجر في الطابور (DS-10.R031): نص الوثيقة المستخرج (لا البايتات)،
  وتصنيفه الذي صرّح به الطالب، ومعرّف الملف المحفوظ، ومن طلب. التصنيف يصل إلى البوابة كما هو،
  فـ ``confidential`` فما فوق لا يُوجَّه إلى محول مستضاف (CLAUDE.md §3.7).
- **«معلق» ينتظر النموذج بلا حد محاولات** (A8، Q-352): المهمة تنتهي ومهمة جديدة تُدرج لموعد لاحق
  بلا نص، والنص مشفر مرة واحدة في ``framework.extractions``.
- الرفض بالسياسة أو المقترح غير الصالح أو المسودة
  المحررة نتيجة نهائية تُدقَّق ``framework.extraction_failed``، والمهمة تنتهي بلا إعادة.
- **موت المهمة** لأي سبب يُدقَّق ``framework.extraction_failed`` بالرمز ``job_failed`` (T-118): وصف
  الاستخراج يصير ``failed``.
- **الخدمة** يحقنها العامل بـ ``configure``؛ قبل ذلك تُعاد المهمة لاحقاً ولا تضيع.
"""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime
from typing import TYPE_CHECKING, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.audit.api import Actor, DeadJob, append, enqueue_job, register_job
from app.shared.tenancy import Connection

if TYPE_CHECKING:
    from app.framework.service import FrameworkService

JOB_TYPE = "framework.extract_document"
MAX_ATTEMPTS = 5
"""ثابت تشغيل: محاولات الخطأ غير المتوقع بتراجع الطابور الأسي، ثم dead. توقف النموذج لا يُحسب."""
TEXT_CEILING = 1_000_000
"""سقف صلب للحمولة؛ الحد الفعلي ``framework.document.max_chars`` يُفحص عند الطلب."""


class ExtractPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    framework_id: UUID
    file_id: UUID
    classification: Literal["public", "internal", "confidential", "secret"]
    text: str | None = Field(default=None, min_length=1, max_length=TEXT_CEILING)
    """نص الوثيقة في المهمة الأولى؛ المهمة التي تلي انتظاراً تقرؤه من صف الاستخراج."""
    extraction_id: UUID | None = None
    """معرّف المهمة الأولى في كل مهمة بعدها."""
    requested_by: UUID
    ip: str | None = Field(default=None, max_length=45)


class ExtractionNotConfigured(RuntimeError):
    """العامل لم يحقن خدمة الأطر بعد؛ المهمة تُعاد لاحقاً."""


_provider: Callable[[], FrameworkService] | None = None


def configure(provider: Callable[[], FrameworkService] | None) -> None:
    """يحقن مصدر الخدمة بمستخرجها (العامل عند الإقلاع، والاختبار)."""
    global _provider
    _provider = provider


def handle(ctx: Any, payload: ExtractPayload) -> None:
    """معالج المهمة داخل معاملة المستأجر؛ ``ctx.extend_lease`` نبض قبل استدعاء النموذج (Q-70)."""
    if _provider is None:
        raise ExtractionNotConfigured("خدمة استخراج الأطر غير مهيأة في العامل")
    _provider().run_extraction(ctx.conn, ctx.tenant_id, payload, job_id=ctx.job_id,
                               heartbeat=ctx.extend_lease)  # fmt: skip


def enqueue(
    conn: Connection, tenant_id: UUID, payload: ExtractPayload, now: datetime,
    run_at: datetime | None = None,
) -> UUID:  # fmt: skip
    return enqueue_job(conn, tenant_id, JOB_TYPE, payload, now=now, run_at=run_at)


def dead_extraction(dead: DeadJob) -> None:
    from app.framework import extraction_record
    from app.framework.service import EXTRACTION_FAILED, RESOURCE, audit_wired

    payload = dead.payload
    first = UUID(payload.get("extraction_id") or str(dead.job_id))
    extraction_record.close(dead.conn, first, dead.now, "failed", "job_failed")
    if audit_wired(EXTRACTION_FAILED):
        append(dead.conn, tenant_id=dead.tenant_id,
               actor=Actor(type="user", id=payload["requested_by"], ip=payload.get("ip")),
               action=EXTRACTION_FAILED, resource_type=RESOURCE,
               resource_id=payload["framework_id"], outcome="failure", now=dead.now,
               details={"code": "job_failed", "errors": 0, "job_id": str(first),
                        "file_id": payload["file_id"]})  # fmt: skip


register_job(JOB_TYPE, ExtractPayload, handle, max_attempts=MAX_ATTEMPTS, on_dead=dead_extraction)
