"""سقوف التوكنز للمستأجر والإدارة والقدرة (C9 §قواعد قبل الاستدعاء 3، T-009c؛ DS-10.R027).

- ``CapSource`` يعطي السقوف السارية للاستدعاء بنافذة متحركة (``model_gateway.caps.window_hours``).
  مصدر التشغيل ``EntitlementCapSource`` (T-014، Q-85): من خدمة القدرات (C15) أي الأصغر بين الرخصة
  (``quotas.max_monthly_tokens`` و ``capabilities[].monthly_token_cap``) و ``token_budget`` الباقة
  ولوحة المفاتيح، لكل مستأجر وإدارة وقدرة؛ القدرة غير المستحقة سقفها صفر. ``ConfigCapSource``
  سقوف ثابتة يمررها المستدعي، للاختبارات وحدها (Q-133: لا سقوف في ``config/defaults.toml``؛ يستعملها
  ``tests/unit/test_model_gateway.py`` و ``tests/unit/test_model_gateway_breaker_caps.py`` و
  ``tests/integration/test_model_gateway_pg.py``). لا يبنيه مسار تشغيل.
- ``UsageSource`` يعطي المستهلك منذ بداية نافذة السقف (من سجلات ``model_invocation``).
- الفحص قبل أي استدعاء: المستهلك + ``max_tokens`` المطلوب > السقف ← ``TokenCapReached``.
  ``max_tokens`` حد أعلى لمخرج الاستدعاء، فلا يتجاوز استدعاء مقبول السقف بمخرجه.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal, Protocol, cast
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
    """سقف ثابت لكل نطاق (للاختبار). الإدارة والقدرة تُفحصان حين يمررهما المستدعي فقط."""

    window: timedelta
    tenant_tokens: int
    department_tokens: int
    capability_tokens: int

    def __post_init__(self) -> None:
        if self.window <= timedelta(0):
            raise ValueError("نافذة السقف يجب أن تكون موجبة")
        if min(self.tenant_tokens, self.department_tokens, self.capability_tokens) < 0:
            raise ValueError("السقف لا يكون سالباً")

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


class TokenBudgetSource(Protocol):
    """``CapabilityService.token_budgets`` من ``app.policy.api``: ``(النطاق، معرّفه، السقف)``."""

    def token_budgets(
        self, tenant_id: UUID, department_id: str | None, capability: str | None
    ) -> Sequence[tuple[str, str, int]]: ...


@dataclass(frozen=True)
class EntitlementCapSource:
    """السقوف من الاستحقاق والباقة (Q-85). دلالة الرفض كما C9: ``TokenCapReached`` لا تحويل."""

    budgets: TokenBudgetSource
    window: timedelta

    @classmethod
    def from_defaults(
        cls, budgets: TokenBudgetSource, settings: Mapping[str, Setting] | None = None
    ) -> EntitlementCapSource:
        settings = load_defaults() if settings is None else settings
        hours = settings["model_gateway.caps.window_hours"].value
        return cls(budgets, timedelta(hours=hours))

    def limits(
        self,
        tenant_id: UUID,
        department_id: str | None,
        capability: str | None,
        now: datetime,
    ) -> Sequence[CapLimit]:
        start = now - self.window
        return [
            CapLimit(cast(CapScope, scope), scope_id, limit, start)
            for scope, scope_id, limit in self.budgets.token_budgets(
                tenant_id, department_id, capability
            )
        ]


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
