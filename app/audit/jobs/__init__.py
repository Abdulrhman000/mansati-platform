"""C13: طابور المهام والجدولة الدائمة على PostgreSQL (T-008؛ الجداول في migrations/0012).

``REGISTRY`` السجل الذي يسجل فيه كل سياق أنواع مهامه، ويستعمله العامل (``app/worker.py``)؛ ومعه منذ
T-020 مهمة ``audit.verify_chain`` (``app/audit/jobs/verify.py``).
"""

from app.audit.jobs.cron import CronError, CronExpression, ZoneError, load_zone
from app.audit.jobs.licence import LicenseStates
from app.audit.jobs.queue import Enqueued, JobRunner, RunResult, enqueue, utc_now
from app.audit.jobs.registry import (
    JOB_CLASSES,
    InvalidPayload,
    JobClass,
    JobContext,
    JobError,
    LeaseLost,
    PermanentJobError,
    Registry,
    UnknownJobType,
)
from app.audit.jobs.schedules import (
    ScheduleError,
    create_schedule,
    fire_due,
    set_schedule_enabled,
    update_schedule,
)
from app.audit.jobs.settings import JobSettings
from app.audit.jobs.verify import install as install_verify
from app.audit.jobs.worker import JobWorker

REGISTRY = Registry()
install_verify(REGISTRY)  # مهام سياق audit نفسه (T-020: التحقق الطويل)

__all__ = [
    "JOB_CLASSES",
    "REGISTRY",
    "CronError",
    "CronExpression",
    "Enqueued",
    "InvalidPayload",
    "JobContext",
    "JobClass",
    "JobError",
    "JobRunner",
    "JobSettings",
    "JobWorker",
    "LeaseLost",
    "LicenseStates",
    "PermanentJobError",
    "Registry",
    "RunResult",
    "ScheduleError",
    "UnknownJobType",
    "ZoneError",
    "create_schedule",
    "enqueue",
    "fire_due",
    "load_zone",
    "set_schedule_enabled",
    "update_schedule",
    "utc_now",
]
