"""خطوة العامل: إدراج مواعيد الجداول المستحقة والخطوات السابقة (موزع الأحداث C18، T-013) ثم
تنفيذ مهمة واحدة (C13؛ T-008e).

تستدعيها حلقة ``app/worker.py``. الاتصال بدور التطبيق ويُعاد فتحه إن سقط؛ سقوطه أثناء مهمة لا يضيعها
(الإيجار يعيدها). عدة عمال (حاويات أو عمليات) آمنون معاً.
"""

from __future__ import annotations

import logging
import os
import socket
from collections.abc import Callable, Sequence
from datetime import datetime

import psycopg

from app.audit.jobs.licence import LicenseStates
from app.audit.jobs.queue import Clock, JobRunner, RunResult, utc_now
from app.audit.jobs.registry import MAIN_QUEUE, Registry
from app.audit.jobs.schedules import fire_due
from app.audit.jobs.settings import JobSettings
from app.shared.tenancy import Connection

log = logging.getLogger(__name__)


def default_worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"[:200]


class JobWorker:
    def __init__(
        self,
        connect: Callable[[], Connection],
        registry: Registry,
        settings: JobSettings,
        *,
        licensing: LicenseStates,
        worker_id: str | None = None,
        clock: Clock = utc_now,
        pre_steps: Sequence[Callable[[Connection, datetime], object]] = (),
        queue: str = MAIN_QUEUE,
    ) -> None:
        self._connect = connect
        self.pre_steps = tuple(pre_steps)
        self._conn: Connection | None = None
        self.registry = registry
        self.settings = settings
        self.clock = clock
        self.licensing = licensing
        self.runner = JobRunner(registry, settings, worker_id=worker_id or default_worker_id(),
                                licensing=licensing, clock=clock, queue=queue)  # fmt: skip

    def step(self) -> RunResult | None:
        """دورة واحدة. ``None`` إن لم تُنفذ مهمة (الطابور فارغ أو القاعدة غير متاحة)."""
        try:
            conn = self._connection()
            if self.runner.queue == MAIN_QUEUE:  # الجداول والموتى لعامل واحد يعرف كل الأنواع
                fire_due(conn, self.registry, self.settings, now=self.clock(),
                         licensing=self.licensing)  # fmt: skip
            for pre_step in self.pre_steps:  # مثل موزع الأحداث (C18): يُدرج مهاماً قبل الحجز
                pre_step(conn, self.clock())
            return self.runner.run_once(conn)
        except psycopg.OperationalError as exc:
            log.warning("اتصال الطابور بالقاعدة سقط: %s", type(exc).__name__)
            self.close()
            return None

    def _connection(self) -> Connection:
        if self._conn is None or self._conn.closed or self._conn.broken:
            self._conn = self._connect()
        return self._conn

    def close(self) -> None:
        if self._conn is not None:
            self._conn.close()
            self._conn = None
