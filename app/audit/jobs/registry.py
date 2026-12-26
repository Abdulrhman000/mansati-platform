"""سجل أنواع المهام: لكل نوع حمولة بنموذج pydantic ومعالج (C13، DS-10.R004؛ T-008c).

الحمولة يُتحقق منها **قبل الإدراج** (لا تدخل الطابور حمولة لا يفهمها معالجها)، ثم مرة أخرى قبل
التنفيذ لأن النموذج قد يتغير بين الإدراج والتنفيذ؛ الحمولة غير الصالحة عندها فشل نهائي (dead).

المعالج يعمل داخل معاملة المستأجر (``tenant_scope``، RLS على ``app.tenant_id``) مع صف المهمة مقفلاً؛
آثاره في القاعدة وإتمام المهمة يُثبَّتان معاً أو يتراجعان معاً. الأثر الخارجي (نظام مرتبط) لا تحميه
المعاملة، فعلى المعالج أن يكون idempotent بمعرّف المهمة
(DS-10.R004: "إعادة التنفيذ دون تكرار الأثر").

**فئة النوع (Q-71):** ``read`` أو ``export`` أو ``retention`` أو ``other`` (الافتراضي، أضيقها). عند
انتهاء الرخصة لا يُدرج موعد ولا تُنفذ مهمة إلا من الفئات الثلاث الأولى (``licence.py``).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, get_args
from uuid import UUID

import psycopg
from pydantic import BaseModel, ValidationError

from app.audit.api import DeadJob

_TYPE = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)+$")
JobClass = Literal["read", "export", "retention", "other"]
MAIN_QUEUE = "main"
_QUEUE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
JOB_CLASSES: tuple[JobClass, ...] = get_args(JobClass)


class JobError(Exception):
    """خطأ مهمة عام."""


class UnknownJobType(JobError):
    """نوع مهمة غير مسجل."""


class InvalidPayload(JobError):
    """حمولة لا يقبلها نموذج النوع."""


class PermanentJobError(JobError):
    """يرفعه المعالج لفشل لا تصلحه إعادة المحاولة: المهمة تنتقل إلى dead فوراً."""


class LeaseLost(Exception):  # noqa: N818 - اسم الحالة في النتيجة (lease_lost)
    """الحجز لم يعد صالحاً: الإيجار انتهى أو بلغ سقفه، أو حجزها عامل آخر. ليس فشلاً للمهمة؛
    آثار المعالج تتراجع، ويعيد حجزها عامل بعد انتهاء الإيجار."""


@dataclass(frozen=True)
class JobContext:
    """ما يتلقاه المعالج. ``conn`` في معاملة المستأجر؛ لا ``commit`` ولا ``rollback`` يدوياً."""

    conn: psycopg.Connection[tuple[Any, ...]]
    tenant_id: UUID
    job_id: UUID
    job_type: str
    attempt: int
    now: datetime
    _extend: Callable[[], datetime] | None = field(default=None, repr=False, compare=False)

    def extend_lease(self) -> datetime:
        """نبض المعالج الطويل (Q-70): يمد الإيجار ويعيد نهايته الجديدة.

        يرفع ``LeaseLost`` إن انتهى الإيجار قبله أو بلغ سقفه ``jobs.max_lease_seconds``؛ على المعالج
        ألا يكتم هذا الاستثناء، وإلا رُفض الإتمام نفسه بانتهاء الإيجار.
        """
        if self._extend is None:
            raise LeaseLost("سياق بلا حجز")
        return self._extend()


Handler = Callable[[JobContext, Any], None]


OnDead = Callable[[DeadJob], None]


@dataclass(frozen=True)
class JobType:
    name: str
    payload_model: type[BaseModel]
    handler: Handler
    max_attempts: int | None = None
    job_class: JobClass = "other"
    on_dead: OnDead | None = None
    """يغلق حالة «جارٍ» لصاحب المهمة حين تموت. قاعدة بيانات وحدها: لا يحتاج خدمة قد يكون تعذّر
    بنائها سبب الموت."""
    queue: str = MAIN_QUEUE
    """لا يحجز عامل إلا من طابوره (T-410): ما لا يجوز لعامل النموذج تنفيذه في طابور آخر."""

    def validate(self, payload: Mapping[str, Any] | BaseModel) -> BaseModel:
        try:
            if isinstance(payload, BaseModel):
                payload = payload.model_dump(mode="json")
            return self.payload_model.model_validate(payload)
        except ValidationError as exc:
            fields = sorted({".".join(map(str, e["loc"])) or "." for e in exc.errors()})
            raise InvalidPayload(f"حمولة {self.name} غير صالحة: {', '.join(fields)}") from exc


class Registry:
    def __init__(self) -> None:
        self._types: dict[str, JobType] = {}

    def register(
        self,
        name: str,
        payload_model: type[BaseModel],
        handler: Handler,
        *,
        max_attempts: int | None = None,
        job_class: JobClass = "other",
        on_dead: OnDead | None = None,
        queue: str = MAIN_QUEUE,
    ) -> JobType:
        if not _TYPE.match(name):
            raise ValueError(f"اسم نوع المهمة يجب أن يكون <سياق>.<اسم>: {name!r}")
        if name in self._types:
            raise ValueError(f"نوع المهمة مسجل مسبقاً: {name}")
        if max_attempts is not None and max_attempts < 1:
            raise ValueError("max_attempts يجب أن يكون موجباً")
        if job_class not in JOB_CLASSES:
            raise ValueError(f"فئة نوع المهمة غير معروفة: {job_class!r}")
        if not _QUEUE.match(queue):
            raise ValueError(f"اسم طابور غير صالح: {queue!r}")
        job_type = JobType(name, payload_model, handler, max_attempts, job_class, on_dead, queue)
        self._types[name] = job_type
        return job_type

    def get(self, name: str) -> JobType:
        try:
            return self._types[name]
        except KeyError:
            raise UnknownJobType(f"نوع مهمة غير مسجل: {name}") from None

    def names(self) -> list[str]:
        return sorted(self._types)

    def payload_json(self, name: str, payload: Mapping[str, Any] | BaseModel) -> dict[str, Any]:
        """الحمولة بعد التحقق بصيغة JSON للتخزين."""
        return self.get(name).validate(payload).model_dump(mode="json")
