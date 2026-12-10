"""حالات الرخصة الأربع والإنفاذ المتدرج (C11 §السلوك، DS-12.R001، DS-12.R002؛ T-007b).

دالة حتمية من (المطالبات، الآن، ``last_seen_at``، الإعدادات) إلى حالة. لا ساعة مخفية: الآن يُمرَّر.

| الحالة | متى | المسموح |
|---|---|---|
| ``active`` | ``valid_from ≤ الآن < valid_until`` | كل شيء |
| ``grace`` | ``valid_until ≤ الآن < valid_until + مهلة السماح`` | كل شيء، مع تنبيه بالتجديد |
| ``expired`` | ``الآن ≥ valid_until + مهلة السماح`` | القراءة والتدقيق والتصدير والتجديد¹ |
| ``clock_rollback`` | ``الآن < last_seen_at − السماحية`` | مثل ``expired`` حتى تُصحَّح الساعة |

ومعها ``invalid`` (ليست حالة تشغيل بل فشل مغلق): لا رخصة، أو توقيع أو مفتاح أو تثبيت خاطئ، أو قبل
``valid_from``. عند الإقلاع ← لا إقلاع؛ أثناء التشغيل ← لا شيء إلا تثبيت رخصة صالحة.
لا احتجاز للبيانات (ADR-001): القراءة والتدقيق والتصدير تبقى في ``expired`` و ``clock_rollback``.
¹ ومعها مهام الاحتفاظ المجدولة (``Operation.RETENTION``، Q-71).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from app.commercial.licensing.claims import LicenseClaims
from app.shared.config import Setting, load_defaults


class LicenseState(StrEnum):
    ACTIVE = "active"
    GRACE = "grace"
    EXPIRED = "expired"
    CLOCK_ROLLBACK = "clock_rollback"
    INVALID = "invalid"


class Operation(StrEnum):
    """فئات العمليات التي يسأل عنها المستهلكون (``capability`` و ``authorize`` ووسيط الإنفاذ).

    الدخول والجلسات لا تُحجب بالرخصة: القراءة تحتاجها."""

    READ = "read"
    AUDIT = "audit"
    EXPORT = "export"
    LICENSE_RENEW = "license_renew"
    WRITE = "write"
    WORKSPACE_CREATE = "workspace_create"
    AGENT_ACTIVATE = "agent_activate"
    TASK_START = "task_start"
    """يشمل الصياغة والمحركات وسير العمل (ADR-001: قبل كل عملية صياغة)."""
    TOOL_RUN = "tool_run"
    RETENTION = "retention"
    """مهام الاحتفاظ والحذف المجدولة (Q-71): تستمر في ``expired`` كي لا تُحتجز البيانات."""


READ_ONLY = frozenset(
    {
        Operation.READ,
        Operation.AUDIT,
        Operation.EXPORT,
        Operation.LICENSE_RENEW,
        Operation.RETENTION,
    }
)
ENFORCEMENT: Mapping[LicenseState, frozenset[Operation]] = {
    LicenseState.ACTIVE: frozenset(Operation),
    LicenseState.GRACE: frozenset(Operation),
    LicenseState.EXPIRED: READ_ONLY,
    LicenseState.CLOCK_ROLLBACK: READ_ONLY,
    LicenseState.INVALID: frozenset({Operation.LICENSE_RENEW}),
}
WARNING_STATES = frozenset({LicenseState.GRACE, LicenseState.EXPIRED, LicenseState.CLOCK_ROLLBACK})


@dataclass(frozen=True)
class LicensingSettings:
    grace_period_days: int
    clock_rollback_tolerance: timedelta
    cache_ttl: timedelta

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> LicensingSettings:
        settings = load_defaults() if settings is None else settings
        return cls(
            grace_period_days=int(settings["licensing.grace_period_days"].value),
            clock_rollback_tolerance=timedelta(
                seconds=settings["licensing.clock_rollback_tolerance"].value
            ),
            cache_ttl=timedelta(seconds=settings["licensing.cache_ttl"].value),
        )


@dataclass(frozen=True)
class LicenseStatus:
    state: LicenseState
    reason: str
    """رمز ثابت: حالة التشغيل نفسها، أو رمز ``LicenseInvalid``."""
    message: str
    checked_at: datetime
    claims: LicenseClaims | None = None
    grace_ends_at: datetime | None = None

    @property
    def warning(self) -> bool:
        """تنبيه إداري بالتجديد أو بالساعة (اللوحة تعرضه)."""
        return self.state in WARNING_STATES

    def permits(self, operation: Operation) -> bool:
        return operation in ENFORCEMENT[self.state]


def grace_ends_at(claims: LicenseClaims, settings: LicensingSettings) -> datetime:
    days = claims.grace_period_days
    return claims.valid_until + timedelta(days=settings.grace_period_days if days is None else days)


def evaluate(
    claims: LicenseClaims,
    now: datetime,
    last_seen_at: datetime | None,
    settings: LicensingSettings,
) -> LicenseStatus:
    """حالة رخصة تحقق توقيعها وربطها. الترتيب: الساعة أولاً، ثم السريان، ثم الانتهاء."""
    ends = grace_ends_at(claims, settings)

    def status(state: LicenseState, message: str, reason: str | None = None) -> LicenseStatus:
        return LicenseStatus(state, reason or state.value, message, now, claims, ends)

    if last_seen_at is not None and now < last_seen_at - settings.clock_rollback_tolerance:
        return status(
            LicenseState.CLOCK_ROLLBACK,
            "ساعة الخادم أقدم من آخر وقت مسجل؛ المهام الجديدة متوقفة حتى تصحيحها",
        )
    if now < claims.valid_from:
        return status(LicenseState.INVALID, "الرخصة لم تبدأ صلاحيتها بعد", "not_yet_valid")
    if now < claims.valid_until:
        return status(LicenseState.ACTIVE, "الرخصة سارية")
    if now < ends:
        return status(LicenseState.GRACE, "انتهت الرخصة وهي في مهلة السماح؛ جدّدها")
    return status(
        LicenseState.EXPIRED,
        "انتهت الرخصة ومهلة السماح؛ المتاح القراءة والتدقيق والتصدير حتى التجديد",
    )
