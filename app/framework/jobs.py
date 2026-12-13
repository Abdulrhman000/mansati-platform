"""مهمة استخراج الإطار من وثيقة على طابور المهام (C3، C13، C9؛ Q-263؛ DS-03.R027، DS-10.R004).

الطلب (``FrameworkService.extract_document``) يقرأ نص الوثيقة ويحفظها ويُدرج هذه المهمة في معاملته،
ولا يستدعي نموذجاً. العامل (``app/worker.py``) ينفذها: ``FrameworkService.run_extraction`` يستدعي
بوابة النماذج بنوع ``framework_extraction`` ويكتب مسودة عقدها ``llm_assisted`` بحالة ``pending``.

- **الحمولة** مشفرة بمفتاح المستأجر في الطابور (DS-10.R031): نص الوثيقة المستخرج (لا البايتات)،
  وتصنيفه الذي صرّح به الطالب، ومعرّف الملف المحفوظ، ومن طلب. التصنيف يصل إلى البوابة كما هو،
  فـ ``confidential`` فما فوق لا يُوجَّه إلى محول مستضاف (CLAUDE.md §3.7).
- **«معلق» يعيد المحاولة** بتراجع الطابور (A8)؛ والرفض بالسياسة أو المقترح غير الصالح أو المسودة
  المحررة نتيجة نهائية تُدقَّق ``framework.extraction_failed``، والمهمة تنتهي بلا إعادة.
- **الخدمة** يحقنها العامل بـ ``configure``؛ قبل ذلك تُعاد المهمة لاحقاً ولا تضيع.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.audit.api import register_job

if TYPE_CHECKING:
    from app.framework.service import FrameworkService

JOB_TYPE = "framework.extract_document"
MAX_ATTEMPTS = 5
"""ثابت تشغيل: إعادة «الاستخراج معلق» بتراجع الطابور الأسي، ثم dead بحدث ``job.dead_lettered``."""
TEXT_CEILING = 1_000_000
"""سقف صلب للحمولة؛ الحد الفعلي ``framework.document.max_chars`` يُفحص عند الطلب."""


class ExtractPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    framework_id: UUID
    file_id: UUID
    classification: Literal["public", "internal", "confidential", "secret"]
    text: str = Field(min_length=1, max_length=TEXT_CEILING)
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


register_job(JOB_TYPE, ExtractPayload, handle, max_attempts=MAX_ATTEMPTS)
