"""الاستحقاق الفعلي وقرارات القدرة والحصة (C15، S1، G-04؛ T-014b). بلا قاعدة ولا ساعة.

**القرار في OPA/Rego منذ T-018e** (``app/policy/rego/mansati/capability.rego`` و ``quota.rego``؛
DS-09.R011): هنا يُحسب الاستحقاق الفعلي ويُبنى المدخل ويُترجم الرد، والقرار نفسه في Rego. تعذّر القرار
← رفض برمز التعذّر (``policy_unavailable`` ...، فشل مغلق)، وكل قرار يُسجَّل (``decision_log``).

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

from app.commercial.api import ENFORCEMENT, LicenseStatus
from app.policy.authorize import Record, Subject, decide
from app.policy.capability.catalog import Activation, Tier, TierCatalog, canonical_activation
from app.policy.opa import PolicyFailure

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


SYSTEM_SUBJECT = ("system", "00000000-0000-0000-0000-000000000000")


def _actor(subject: Subject | None) -> tuple[str, str]:
    """الفاعل في سجل القرارات (Q-189): المستخدم البشري إن مُرِّر، وإلا فاعل النظام."""
    if subject is None or subject.system:
        return SYSTEM_SUBJECT
    return ("user", str(subject.user_id))


def _tier_limit(tier: Tier, kind: str) -> int | None:
    return {
        "users": tier.max_users,
        "active_agents": tier.max_active_agents,
        "monthly_tokens": tier.token_budget.monthly_tokens,
        "packs": tier.packs.max_enabled,
    }.get(kind, 0)


def catalog_input(catalog: TierCatalog) -> dict[str, Any]:
    """إسقاط الكتالوج الموقع (بعد التحقق من توقيعه) لمدخل Rego: الترقية وحزم الكتالوج."""
    return {
        "packs": sorted(catalog.packs()),
        "tiers": [{"tier": t.tier, "rank": t.rank, "features": [f.name for f in t.features],
                   "connectors": list(t.connectors),
                   "limits": {k: _tier_limit(t, k) for k in QUOTA_KINDS}}
                  for t in catalog.ordered()],
    }  # fmt: skip


def entitlement_input(ent: Entitlements, name: str | None = None) -> dict[str, Any]:
    """الاستحقاق الفعلي لمدخل Rego؛ مع ``name`` القدرة المسماة وحدها وهل هي خارج الباقة."""
    capability = None if name is None else ent.capabilities.get(name)
    tier = ent.tier
    return {
        "problem": ent.problem,
        "license_state": ent.license_state,
        "operations": sorted(ent.operations),
        "tier": None if tier is None else {"tier": tier.tier, "rank": tier.rank,
                                           "connectors": list(tier.connectors)},
        "packs": sorted(ent.packs),
        "quotas": dict(ent.quotas),
        "outside_tier": name in ent.outside_tier,
        "capability": None if capability is None else {
            "enabled": capability.enabled, "activation": capability.activation,
            "activations": list(capability.activations),
            "monthly_token_cap": capability.monthly_token_cap,
            "threshold": None if capability.threshold is None else {
                "metric": capability.threshold.metric,
                "direction": capability.threshold.direction},
        },
    }  # fmt: skip


def _signal_input(
    capability: Capability | None, trigger: str, signal: tuple[str, Decimal] | None
) -> dict[str, Any] | None:
    """القراءة لمدخل Rego: المقياس وإشارة فرقها عن قيمة العتبة (مقارنة عشرية دقيقة هنا، فلا يحسب
    Rego أرقاماً عشرية). لا مقارنة لغير نمط العتبة أو لمقياس آخر؛ و NaN ← بلا إشارة (لا يعبر)."""
    if signal is None:
        return None
    rule = None if capability is None else capability.threshold
    cmp = None
    if trigger == "threshold" and rule is not None and signal[0] == rule.metric:
        sign = Decimal(signal[1]).compare(rule.value)
        cmp = None if sign.is_nan() else int(sign)
    return {"metric": signal[0], "cmp": cmp}


def capability_input(
    ent: Entitlements,
    catalog: TierCatalog,
    name: str,
    trigger: str,
    signal: tuple[str, Decimal] | None,
) -> dict[str, Any]:
    """مدخل ``data.mansati.capability``."""
    return {
        "name": name, "trigger": trigger, "entitlement": entitlement_input(ent, name),
        "signal": _signal_input(ent.capabilities.get(name), trigger, signal),
        "catalog": catalog_input(catalog),
    }  # fmt: skip


def quota_input(
    ent: Entitlements, catalog: TierCatalog, kind: str, amount: int, used: int
) -> dict[str, Any]:
    """مدخل ``data.mansati.quota``."""
    return {
        "kind": kind, "amount": amount, "used": used,
        "entitlement": entitlement_input(ent), "catalog": catalog_input(catalog),
    }  # fmt: skip


def capability_result(result: Mapping[str, Any]) -> tuple[Decision, bool, str]:
    """رد Rego ← ``Decision``؛ شكل غير متوقع ← ``policy_error`` (لا قبول أبداً)."""
    allowed, reason = result.get("allowed"), result.get("reason")
    upgrade, limit = result.get("upgrade_tier"), result.get("limit")
    if (
        not isinstance(allowed, bool)
        or not isinstance(reason, str)
        or (allowed and reason != "allowed")
        or (not allowed and reason == "allowed")
        or not (upgrade is None or isinstance(upgrade, str))
        or not (limit is None or (isinstance(limit, int) and not isinstance(limit, bool)))
    ):
        raise PolicyFailure("policy_error")
    return Decision(allowed, reason, upgrade, limit), allowed, reason  # fmt: skip


def _failed(code: str) -> Decision:
    return Decision(False, code)


def capability_decision(
    ent: Entitlements,
    catalog: TierCatalog,
    name: str,
    trigger: Trigger = "on_demand",
    signal: tuple[str, Decimal] | None = None,
    *,
    subject: Subject | None = None,
) -> Decision:
    """القرار من Rego (``data.mansati.capability``؛ T-018e) ويُسجَّل؛ تعذّره رفض برمزه."""
    document = capability_input(ent, catalog, name, trigger, signal)
    record = Record(ent.tenant_id, _actor(subject), "capability.check", ("capability", name))
    return decide("capability", document, record, capability_result, _failed)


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


def quota_decision(
    ent: Entitlements, catalog: TierCatalog, kind: str, amount: int, used: int,
    *, subject: Subject | None = None,
) -> Decision:  # fmt: skip
    """القرار من Rego (``data.mansati.quota``؛ T-018e) ويُسجَّل؛ تعذّره رفض برمزه."""
    if kind not in QUOTA_KINDS:
        raise ValueError(f"نوع حصة غير معروف: {kind}")
    if amount < 0 or used < 0:
        raise ValueError("الكمية والمستهلك لا يكونان سالبين")
    document = quota_input(ent, catalog, kind, amount, used)
    record = Record(ent.tenant_id, _actor(subject), "quota.check", ("quota", kind))
    return decide("quota", document, record, capability_result, _failed)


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
