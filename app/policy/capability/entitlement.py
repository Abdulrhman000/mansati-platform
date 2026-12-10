"""الاستحقاق الفعلي وقرارات القدرة والحصة (C15، S1، G-04؛ T-014b). دوال حتمية بلا قاعدة ولا ساعة.

**الاستحقاق الفعلي** = الرخصة الموقعة (عقد ``capability-entitlement``) ∩ حدود باقتها في الكتالوج ∩
لوحة المفاتيح (إعدادات المستأجر). الأرقام: الأصغر بين الرخصة والباقة (``None`` = غير محدود).
رخصة تخالف باقتها (باقة غير موجودة، أو نمط نشر خارجها، أو حزم أكثر من سقفها) ← كل شيء مرفوض.

**``capability_check``** (الرفض افتراضي، بالترتيب): مخالفة الاستحقاق، ثم حالة الرخصة
(``task_start``)، ثم القدرة غير المسماة في الرخصة ← ``not_entitled``، ثم غير المذكورة في الباقة
← ``outside_tier`` مع أقرب باقة أعلى تضمها (زر "ترقية الباقة")، ثم حزمتها غير مفعّلة،
ثم المعطّلة من اللوحة، ثم نمط التفعيل. الموصلات ``connector.<id>`` من قائمة موصلات الباقة.

**أنماط التفعيل** (عقد الاستحقاق 1.1.0، Q-129؛ ``always`` اسم مهجور يُقرأ ``lean``) وما يطلقها:
``lean`` (الافتراضي) أي مطلق؛ ``on_demand`` طلب صريح؛ ``scheduled`` الجدولة أو طلب صريح؛
``threshold`` العتبة أو طلب صريح. **العتبة (G-04):** قاعدة حتمية ``metric`` و
``above``/``below`` و ``value``؛ تُفعَّل القدرة حين تعبر القراءة المرصودة القيمة تماماً. المحركات
تمرر القراءات؛ لا نموذج ولا توكنز.

**``quota_check``**: ``used + amount`` ≤ الحد، وإلا ``quota_exceeded`` مع أقرب باقة أعلى يسع حدها.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from typing import Any, Literal, get_args
from uuid import UUID

from app.commercial.api import ENFORCEMENT, LicenseStatus, Operation
from app.policy.capability.catalog import Activation, Tier, TierCatalog, canonical_activation

Trigger = Literal["on_demand", "schedule", "threshold"]
Direction = Literal["above", "below"]
QuotaKind = Literal["users", "active_agents", "monthly_tokens", "tenants", "packs"]
QUOTA_KINDS: tuple[QuotaKind, ...] = get_args(QuotaKind)
TRIGGERS: Mapping[str, frozenset[str]] = {
    "lean": frozenset({"on_demand", "schedule", "threshold"}),
    "on_demand": frozenset({"on_demand"}),
    "scheduled": frozenset({"schedule", "on_demand"}),
    "threshold": frozenset({"threshold", "on_demand"}),
}
CONNECTOR_PREFIX = "connector."


@dataclass(frozen=True)
class ThresholdRule:
    metric: str
    direction: Direction
    value: Decimal

    def crossed(self, observed: Decimal) -> bool:
        return observed > self.value if self.direction == "above" else observed < self.value


@dataclass(frozen=True)
class Setting:
    """صف لوحة المفاتيح لقدرة في مستأجر (``policy.capability_settings``)."""

    enabled: bool
    activation: Activation
    monthly_token_cap: int | None = None
    threshold: ThresholdRule | None = None


@dataclass(frozen=True)
class Capability:
    name: str
    enabled: bool
    activation: str
    activations: tuple[str, ...]
    """أنماط التفعيل التي تسمح بها الباقة لهذه القدرة."""
    cap_ceiling: int | None
    """أعلى سقف شهري تسمح به الرخصة والباقة؛ ``None`` = بلا سقف خاص بالقدرة."""
    monthly_token_cap: int | None
    threshold: ThresholdRule | None


@dataclass(frozen=True)
class Entitlements:
    tenant_id: UUID
    license_state: str
    operations: frozenset[str]
    problem: str | None = None
    """رمز مخالفة تجعل كل قدرة وحصة مرفوضة؛ ``None`` = استحقاق متسق."""
    tier: Tier | None = None
    quotas: Mapping[str, int | None] = field(default_factory=dict)
    packs: frozenset[str] = frozenset()
    capabilities: Mapping[str, Capability] = field(default_factory=dict)
    outside_tier: frozenset[str] = frozenset()
    """قدرات تسميها الرخصة ولا تضمها الباقة."""


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str
    upgrade_tier: str | None = None
    limit: int | None = None


def smallest(*values: int | None) -> int | None:
    present = [v for v in values if v is not None]
    return min(present) if present else None


def _denied(status: LicenseStatus, tenant_id: UUID, problem: str) -> Entitlements:
    ops = frozenset(op.value for op in ENFORCEMENT[status.state])
    return Entitlements(tenant_id, status.state.value, ops, problem)


def resolve(
    status: LicenseStatus,
    tenant_id: UUID,
    catalog: TierCatalog,
    settings: Mapping[str, Setting],
) -> Entitlements:
    claims = status.claims
    if claims is None:
        return _denied(status, tenant_id, "license_invalid")
    if claims.tenant_id != tenant_id:
        return _denied(status, tenant_id, "tenant_not_licensed")
    lic: Mapping[str, Any] = claims.entitlement
    tier = catalog.tiers.get(lic["tier"])
    if tier is None:
        return _denied(status, tenant_id, "unknown_tier")
    if lic["deployment_mode"] not in tier.deployment:
        return _denied(status, tenant_id, "deployment_outside_tier")
    packs = frozenset(lic["enabled_packs"]) & frozenset(tier.packs.allowed)
    if tier.packs.max_enabled is not None and len(lic["enabled_packs"]) > tier.packs.max_enabled:
        return _denied(status, tenant_id, "packs_exceed_tier")
    quotas = lic["quotas"]
    monthly = smallest(quotas["max_monthly_tokens"], tier.token_budget.monthly_tokens)
    limits: dict[str, int | None] = {
        "users": smallest(quotas["max_users"], tier.max_users),
        "active_agents": smallest(quotas["max_active_agents"], tier.max_active_agents),
        "monthly_tokens": monthly,
        "tenants": quotas.get("max_tenants", 1),
        "packs": tier.packs.max_enabled,
    }
    capabilities: dict[str, Capability] = {}
    outside: set[str] = set()
    for item in lic["capabilities"]:
        feature = tier.feature(item["name"])
        if feature is None:
            outside.add(item["name"])
            continue
        ceiling = smallest(
            item.get("monthly_token_cap"), tier.token_budget.capability_monthly_tokens, monthly
        )
        chosen = settings.get(item["name"], Setting(True, canonical_activation(item["activation"])))
        capabilities[item["name"]] = Capability(
            name=item["name"],
            enabled=chosen.enabled,
            activation=chosen.activation,
            activations=feature.activations,
            cap_ceiling=ceiling,
            monthly_token_cap=smallest(chosen.monthly_token_cap, ceiling),
            threshold=chosen.threshold,
        )
    ops = frozenset(op.value for op in ENFORCEMENT[status.state])
    return Entitlements(
        tenant_id, status.state.value, ops, None, tier, limits, packs, capabilities,
        frozenset(outside),
    )  # fmt: skip


def _upgrade(catalog: TierCatalog, current: Tier | None, fits: Any) -> str | None:
    rank = -1 if current is None else current.rank
    return next((t.tier for t in catalog.ordered() if t.rank > rank and fits(t)), None)


def capability_decision(
    ent: Entitlements,
    catalog: TierCatalog,
    name: str,
    trigger: Trigger = "on_demand",
    signal: tuple[str, Decimal] | None = None,
) -> Decision:
    if ent.problem is not None or ent.tier is None:
        return Decision(False, ent.problem or "license_invalid")
    if Operation.TASK_START.value not in ent.operations:
        return Decision(False, f"license_{ent.license_state}")
    if name.startswith(CONNECTOR_PREFIX):
        connector = name.removeprefix(CONNECTOR_PREFIX)
        if connector in ent.tier.connectors:
            return Decision(True, "allowed")
        upgrade = _upgrade(catalog, ent.tier, lambda t: connector in t.connectors)
        return Decision(False, "outside_tier", upgrade)
    if name in ent.outside_tier:
        upgrade = _upgrade(catalog, ent.tier, lambda t: t.feature(name) is not None)
        return Decision(False, "outside_tier", upgrade)
    capability = ent.capabilities.get(name)
    if capability is None:
        return Decision(False, "not_entitled")
    pack = name.split(".", 1)[0]
    if pack in catalog.packs() and pack not in ent.packs:
        return Decision(False, "pack_not_enabled")
    if not capability.enabled:
        return Decision(False, "disabled")
    if capability.activation not in capability.activations:
        return Decision(False, "activation_outside_tier")
    if trigger not in TRIGGERS[capability.activation]:
        return Decision(False, "activation_mode")
    if trigger == "threshold":
        rule = capability.threshold
        if rule is None or signal is None or not _fires(rule, signal):
            return Decision(False, "threshold_not_crossed")
    return Decision(True, "allowed", limit=capability.monthly_token_cap)


def _fires(rule: ThresholdRule, signal: tuple[str, Decimal]) -> bool:
    return signal[0] == rule.metric and rule.crossed(signal[1])


def threshold_activations(
    ent: Entitlements, catalog: TierCatalog, observations: Mapping[str, Decimal]
) -> list[str]:
    """القدرات التي تطلقها القراءات الآن (G-04): نمط ``threshold`` وعبرت قراءة مقياسها العتبة."""
    fired = []
    for name, capability in sorted(ent.capabilities.items()):
        rule = capability.threshold
        if capability.activation != "threshold" or rule is None or rule.metric not in observations:
            continue
        signal = (rule.metric, observations[rule.metric])
        if capability_decision(ent, catalog, name, "threshold", signal).allowed:
            fired.append(name)
    return fired


def _tier_limit(tier: Tier, kind: str) -> int | None:
    return {
        "users": tier.max_users,
        "active_agents": tier.max_active_agents,
        "monthly_tokens": tier.token_budget.monthly_tokens,
        "packs": tier.packs.max_enabled,
    }.get(kind, 0)


def quota_decision(
    ent: Entitlements, catalog: TierCatalog, kind: str, amount: int, used: int
) -> Decision:
    if kind not in QUOTA_KINDS:
        raise ValueError(f"نوع حصة غير معروف: {kind}")
    if amount < 0 or used < 0:
        raise ValueError("الكمية والمستهلك لا يكونان سالبين")
    if ent.problem is not None:
        return Decision(False, ent.problem)
    if Operation.WRITE.value not in ent.operations:
        return Decision(False, f"license_{ent.license_state}")
    limit = ent.quotas[kind]
    if limit is None or used + amount <= limit:
        return Decision(True, "allowed", limit=limit)

    def fits(tier: Tier) -> bool:
        bound = _tier_limit(tier, kind)
        return bound is None or used + amount <= bound

    return Decision(False, "quota_exceeded", _upgrade(catalog, ent.tier, fits), limit)


def token_budgets(
    ent: Entitlements, department_id: str | None, capability: str | None
) -> Iterable[tuple[str, str, int]]:
    """سقوف التوكنز للبوابة (Q-85): المستأجر، ثم الإدارة، ثم القدرة. غير المستحق ← سقف صفر."""
    tenant = str(ent.tenant_id)
    if ent.problem is not None or ent.tier is None:
        return [("tenant", tenant, 0)]
    monthly = ent.quotas["monthly_tokens"]
    budgets: list[tuple[str, str, int]] = [] if monthly is None else [("tenant", tenant, monthly)]
    department = smallest(ent.tier.token_budget.department_monthly_tokens, monthly)
    if department_id is not None and department is not None:
        budgets.append(("department", department_id, department))
    if capability is not None:
        entry = ent.capabilities.get(capability)
        cap = 0 if entry is None or not entry.enabled else entry.monthly_token_cap
        if cap is not None:
            budgets.append(("capability", capability, cap))
    return budgets
