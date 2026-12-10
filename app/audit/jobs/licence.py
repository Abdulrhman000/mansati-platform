"""الرخصة والمهام (C11، Q-71، Q-59؛ T-014-cont): المهمة تُدرج وتُنفذ بفاعل النظام عبر
``authorize()``، بالإجراء ``job.run.<الفئة>`` (``registry.JobType.job_class``) وحالة رخصة مستأجرها.

في ``expired`` و ``clock_rollback`` تستمر ``read`` و ``export`` و ``retention`` وحدها، وفي
``invalid`` لا شيء. ``fire_due`` يتخطى موعد النوع المرفوض (لا لحاق بعد التجديد، كالجدول المعطَّل)،
والتنفيذ يعيد المهمة المحجوزة إلى الطابور بعد ``jobs.license_deferral_seconds`` دون احتساب محاولة.
"""

from __future__ import annotations

from typing import Protocol
from uuid import UUID

from app.audit.jobs.registry import JobType
from app.commercial.api import LicenseState
from app.policy.api import Decision, Resource, Subject, authorize


class LicenseStates(Protocol):
    """``LicenseService.state_for`` من ``app.commercial.api``."""

    def state_for(self, tenant_id: UUID) -> LicenseState: ...


def job_decision(licensing: LicenseStates, tenant_id: UUID, job_type: JobType) -> Decision:
    subject = Subject.for_system(tenant_id, licensing.state_for(tenant_id))
    return authorize(subject, f"job.run.{job_type.job_class}", Resource("job", tenant_id))
