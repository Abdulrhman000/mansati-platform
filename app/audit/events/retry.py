"""إعادة المحاولة الدورية للتيار المتوقف دون انتظار حدث جديد (C18، Q-120، DS-10.R003، DS-10.R007؛
T-027b).

**التيار المتوقف:** (مستأجر، مشترك) له أحداث من أنواعه بعد موضعه، ولا مهمة توصيل ``queued`` أو
``running`` عند هذا الموضع، وآخر مهمة توصيل أُدرجت عنده ``dead``. الموزع لا يعيده لأن مفتاحه
``events:<المشترك>:<الموضع>:<آخر seq>:<تحديث المؤشر>`` هو مفتاح المهمة الميتة نفسها، حتى يصل حدث
جديد.

**الإعادة** خطوة في العامل (``JobWorker.pre_steps``) محدودة المعدل بـ
``events.retry_interval_seconds``: لكل تيار متوقف مضت على آخر جولة فاشلة له
``retry_delay_seconds(الجولات)`` (أسية بسقف) تُدرج مهمة توصيل جديدة بالمفتاح
``events:<المشترك>:<الموضع>:<آخر seq>:retry:<الجولات>``، فعدة عمال متزامنين
يُدرجون مهمة واحدة للجولة. لا تتجاوز الإعادة شيئاً: التوصيل نفسه (``dispatch.py``) يقفل المؤشر ويبدأ
من الموضع بترتيب ``seq``، فلا توصيل خارج الترتيب. كل جولة فاشلة تكتب ``job.dead_lettered`` (C13)،
فلا يبقى تيار متوقفاً بلا تنبيه؛ وتخطي الحدث قرار المشغّل وحده (``streams.py``).

الجولات تُعدّ من مهام التوصيل الميتة عند الموضع نفسه في ``audit.jobs`` (مفتاحها صريح بلا محتوى)،
فلا حالة في الذاكرة غير موعد الفحص التالي.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID

from app.audit.events.dispatch import _PENDING, DELIVER_JOB, DeliverPayload, EventBus
from app.audit.jobs import JobSettings, Registry, enqueue
from app.shared.tenancy import Connection, tenant_scope

log = logging.getLogger(__name__)
_JOBS = (
    "SELECT status, finished_at, attempts, last_error FROM audit.jobs"
    " WHERE tenant_id = %s AND job_type = %s AND idempotency_key LIKE %s"
    " ORDER BY created_at DESC, id"
)


@dataclass(frozen=True)
class BlockedStream:
    tenant_id: UUID
    subscriber: str
    position: int
    head_seq: int
    rounds: int
    """عدد مهام التوصيل الميتة عند هذا الموضع."""
    failed_at: datetime
    attempts: int
    last_error: str | None
    """وصف الخطأ كما خزّنه الطابور (اسم الصنف أو رسالة خطأ المهام، بلا حمولة)."""


def key_prefix(subscriber: str, position: int) -> str:
    """بادئة مفاتيح مهام التوصيل عند الموضع، بنمط LIKE (``_`` في الاسم حرف لا بدل)."""
    return f"events:{subscriber}:{position}:".replace("_", r"\_") + "%"


def inspect(
    conn: Connection, tenant_id: UUID, subscriber: str, position: int, head: int
) -> BlockedStream | None:
    """حالة التيار المعلق من مهام توصيله (داخل نطاق المستأجر). ``None`` إن لم يكن متوقفاً."""
    prefix = key_prefix(subscriber, position)
    rows = conn.execute(_JOBS, (tenant_id, DELIVER_JOB, prefix)).fetchall()
    if not rows or rows[0][0] != "dead" or any(r[0] in ("queued", "running") for r in rows):
        return None
    rounds = sum(1 for r in rows if r[0] == "dead")
    return BlockedStream(tenant_id, subscriber, position, head, rounds, rows[0][1], rows[0][2],
                         rows[0][3])  # fmt: skip


class BlockedRetry:
    def __init__(
        self,
        bus: EventBus,
        jobs: Registry,
        job_settings: JobSettings,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.bus, self.jobs, self.job_settings, self._monotonic = bus, jobs, job_settings, monotonic
        self._next: float | None = None

    def step(self, conn: Connection, now: datetime) -> int:
        """خطوة العامل: تعيد عدد مهام الإعادة المُدرجة (0 قبل موعد الفحص التالي)."""
        tick = self._monotonic()
        if self._next is not None and tick < self._next:
            return 0
        settings = self.bus.settings
        self._next = tick + settings.retry_interval_seconds
        created = 0
        for subscriber in self.bus.registry.subscribers():
            with conn.transaction():
                pending = conn.execute(
                    _PENDING, (subscriber.name, list(subscriber.event_types),
                               settings.dispatch_batch),
                ).fetchall()  # fmt: skip
            for tenant_id, position, head in pending:
                with tenant_scope(conn, tenant_id):
                    blocked = inspect(conn, tenant_id, subscriber.name, int(position), int(head))
                if blocked is None:
                    continue
                due = blocked.failed_at + timedelta(
                    seconds=settings.retry_delay_seconds(blocked.rounds)
                )
                if now < due:
                    continue
                key = f"events:{subscriber.name}:{position}:{head}:retry:{blocked.rounds}"
                enqueued = enqueue(
                    conn, self.jobs, self.job_settings, tenant_id, DELIVER_JOB,
                    DeliverPayload(subscriber=subscriber.name), now=now, idempotency_key=key,
                )  # fmt: skip
                if enqueued.created:
                    created += 1
                    log.warning("إعادة تيار متوقف: %s للمستأجر %s عند %s (الجولة %d)",
                                subscriber.name, tenant_id, position,
                                blocked.rounds + 1)  # fmt: skip
        return created


__all__ = ["BlockedRetry", "BlockedStream", "inspect", "key_prefix"]
