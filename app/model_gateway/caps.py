"""سقوف التوكنز للمستأجر والإدارة والقدرة (C9 §قواعد قبل الاستدعاء 3، T-009c؛ DS-10.R027).

- ``CapSource`` يعطي السقوف السارية للاستدعاء. المصدر الافتراضي ``ConfigCapSource`` من
  ``config/defaults.toml`` (``model_gateway.caps.*``) بنافذة متحركة. الاستحقاقات من الرخصة
  (capability-entitlement: ``quotas.max_monthly_tokens`` و ``capabilities[].monthly_token_cap``)
  تأتي في T-014 بمصدر آخر يطبق الواجهة نفسها، دون تغيير البوابة.
- ``UsageSource`` يعطي المستهلك منذ بداية نافذة السقف (من سجلات ``model_invocation``).
- الفحص قبل أي استدعاء: المستهلك + ``max_tokens`` المطلوب > السقف ← ``TokenCapReached``.
  ``max_tokens`` حد أعلى لمخرج الاستدعاء، فلا يتجاوز استدعاء مقبول السقف بمخرجه.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, Protocol
from uuid import UUID

from app.shared.config import Setting, load_defaults

CapScope = Literal["tenant", "department", "capability"]


@dataclass(frozen=True)
class CapLimit:
    scope: CapScope
    scope_id: str
    limit: int
    window_start: datetime


class TokenCapReached(Exception):  # noqa: N818 - الاسم من المواصفة (02 C9)
    """تجاوز سقف توكنز: الاستدعاء مرفوض قبل أي اتصال."""

    def __init__(self, cap: CapLimit, used: int, requested: int) -> None:
        super().__init__(f"token_cap_reached:{cap.scope}")
        self.cap, self.used, self.requested = cap, used, requested


class CapSource(Protocol):
    def limits(
        self,
        tenant_id: UUID,
        department_id: str | None,
        capability: str | None,
        now: datetime,
    ) -> Sequence[CapLimit]: ...


class UsageSource(Protocol):
    def used(self, tenant_id: UUID, scope: CapScope, scope_id: str, since: datetime) -> int: ...


@dataclass(frozen=True)
class ConfigCapSource:
    """سقف واحد لكل نطاق من الإعداد. الإدارة والقدرة تُفحصان حين يمررهما المستدعي فقط."""

    window: timedelta
    tenant_tokens: int
    department_tokens: int
    capability_tokens: int

    def __post_init__(self) -> None:
        if self.window <= timedelta(0):
            raise ValueError("نافذة السقف يجب أن تكون موجبة")
        if min(self.tenant_tokens, self.department_tokens, self.capability_tokens) < 0:
            raise ValueError("السقف لا يكون سالباً")

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> ConfigCapSource:
        settings = load_defaults() if settings is None else settings

        def value(key: str) -> int | float:
            return settings[f"model_gateway.caps.{key}"].value

        return cls(
            window=timedelta(hours=value("window_hours")),
            tenant_tokens=int(value("tenant_tokens")),
            department_tokens=int(value("department_tokens")),
            capability_tokens=int(value("capability_tokens")),
        )

    def limits(
        self,
        tenant_id: UUID,
        department_id: str | None,
        capability: str | None,
        now: datetime,
    ) -> Sequence[CapLimit]:
        start = now - self.window
        limits = [CapLimit("tenant", str(tenant_id), self.tenant_tokens, start)]
        if department_id is not None:
            limits.append(CapLimit("department", department_id, self.department_tokens, start))
        if capability is not None:
            limits.append(CapLimit("capability", capability, self.capability_tokens, start))
        return limits


def check_caps(
    source: CapSource,
    usage: UsageSource,
    *,
    tenant_id: UUID,
    department_id: str | None,
    capability: str | None,
    requested: int,
    now: datetime,
) -> None:
    """يرفع ``TokenCapReached`` لأول سقف يتجاوزه الاستدعاء (المستأجر ثم الإدارة ثم القدرة)."""
    for cap in source.limits(tenant_id, department_id, capability, now):
        used = usage.used(tenant_id, cap.scope, cap.scope_id, cap.window_start)
        if used + requested > cap.limit:
            raise TokenCapReached(cap, used, requested)
