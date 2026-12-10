"""T-014b: الاستحقاق الفعلي و capability_check و quota_check والعتبة (C15، S1، G-04، DS-12.R014،
DS-09.R011، DS-07.R001). حدود كل باقة تُقرأ من الكتالوج المشحون، فتبقى الاختبارات صحيحة إن عُدّلت
القيم (بيانات لا كود)."""

from __future__ import annotations

from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

import pytest

from app.commercial.api import LicenseState
from app.policy.capability.catalog import TIERS_DIR, parse_catalog, read_files
from app.policy.capability.entitlement import (
    TRIGGERS,
    Setting,
    ThresholdRule,
    capability_decision,
    quota_decision,
    resolve,
    threshold_activations,
    token_budgets,
)
from tests.capability_helpers import BIG, licence_status, tier_entitlement

CATALOG = parse_catalog(read_files(TIERS_DIR))
TIERS = [t.tier for t in CATALOG.ordered()]
TENANT = uuid4()


def entitlement(tier: str = "core", **over: Any) -> dict[str, Any]:
    return tier_entitlement(CATALOG, tier, **over)


def status(ent: dict[str, Any] | None, state=LicenseState.ACTIVE, tenant: UUID = TENANT):
    return licence_status(ent, tenant, state)


def ent_for(tier="core", settings=None, state=LicenseState.ACTIVE, **over):
    return resolve(status(entitlement(tier, **over), state), TENANT, CATALOG, settings or {})


# --- حد الوكلاء النشطين (M51: 15 / 50 / غير محدود) لكل باقة ---


@pytest.mark.parametrize("tier", TIERS)
def test_active_agent_limit_of_each_tier(tier):
    ent = ent_for(tier)
    limit = CATALOG.tiers[tier].max_active_agents
    if limit is None:
        assert quota_decision(ent, CATALOG, "active_agents", 1, used=BIG).allowed
        return
    assert quota_decision(ent, CATALOG, "active_agents", 1, used=limit - 1).allowed
    denied = quota_decision(ent, CATALOG, "active_agents", 1, used=limit)
    assert (denied.allowed, denied.reason, denied.limit) == (False, "quota_exceeded", limit)
    upgrade = CATALOG.tiers[denied.upgrade_tier]
    assert upgrade.rank > CATALOG.tiers[tier].rank
    assert upgrade.max_active_agents is None or upgrade.max_active_agents > limit


def test_licence_quota_tighter_than_tier_wins():
    ent = ent_for("gov", quotas={"max_users": 5, "max_active_agents": 3, "max_monthly_tokens": 7})
    assert ent.quotas["active_agents"] == 3 and ent.quotas["users"] == 5
    assert ent.quotas["monthly_tokens"] == 7 and ent.quotas["tenants"] == 1
    assert not quota_decision(ent, CATALOG, "users", 1, used=5).allowed


@pytest.mark.parametrize("tier", TIERS)
def test_monthly_token_limit_of_each_tier(tier):
    ent = ent_for(tier)
    budget = CATALOG.tiers[tier].token_budget.monthly_tokens
    assert ent.quotas["monthly_tokens"] == budget
    assert quota_decision(ent, CATALOG, "monthly_tokens", budget, used=0).allowed
    assert not quota_decision(ent, CATALOG, "monthly_tokens", 1, used=budget).allowed


def test_top_tier_has_no_upgrade_and_tenants_quota_has_none():
    ent = ent_for("sovereign", quotas={"max_users": 2, "max_active_agents": 1,
                                       "max_monthly_tokens": 1})  # fmt: skip
    assert quota_decision(ent, CATALOG, "users", 5, used=0).upgrade_tier is None
    assert quota_decision(ent, CATALOG, "tenants", 1, used=1).upgrade_tier is None


def test_quota_input_is_validated():
    ent = ent_for()
    with pytest.raises(ValueError, match="حصة"):
        quota_decision(ent, CATALOG, "seats", 1, used=0)
    with pytest.raises(ValueError, match="سالب"):
        quota_decision(ent, CATALOG, "users", -1, used=0)


# --- الحزم والموصلات والنشر والقدرات لكل باقة ---


@pytest.mark.parametrize("tier", TIERS)
def test_pack_limit_of_each_tier(tier):
    spec = CATALOG.tiers[tier]
    assert ent_for(tier).quotas["packs"] == spec.packs.max_enabled
    if spec.packs.max_enabled is None:
        return
    too_many = list(CATALOG.packs())[: spec.packs.max_enabled + 1]
    if len(too_many) > spec.packs.max_enabled:
        assert ent_for(tier, enabled_packs=too_many).problem == "packs_exceed_tier"


def test_pack_outside_tier_disables_its_capabilities():
    ent = ent_for("pilot", enabled_packs=["iso"],
                  capabilities=[{"name": "excellence.draft", "activation": "lean"}])  # fmt: skip
    assert capability_decision(ent, CATALOG, "excellence.draft").reason == "pack_not_enabled"


@pytest.mark.parametrize("tier", TIERS)
def test_connector_limit_of_each_tier(tier):
    ent = ent_for(tier)
    every = {c for t in CATALOG.tiers.values() for c in t.connectors}
    for connector in every:
        decision = capability_decision(ent, CATALOG, f"connector.{connector}")
        assert decision.allowed == (connector in CATALOG.tiers[tier].connectors)
        if not decision.allowed:
            assert decision.reason == "outside_tier"
            assert connector in CATALOG.tiers[decision.upgrade_tier].connectors


@pytest.mark.parametrize("tier", TIERS)
def test_deployment_limit_of_each_tier(tier):
    for mode in ("on_premise", "dedicated_cloud", "shared_cloud", "air_gapped"):
        ent = ent_for(tier, deployment_mode=mode)
        inside = mode in CATALOG.tiers[tier].deployment
        assert (ent.problem is None) == inside
        if not inside:
            assert ent.problem == "deployment_outside_tier"
            assert not capability_decision(ent, CATALOG, "excellence.draft").allowed


@pytest.mark.parametrize("tier", TIERS)
def test_feature_limit_of_each_tier(tier):
    every = sorted({f.name for t in CATALOG.tiers.values() for f in t.features})
    caps = [{"name": n, "activation": "on_demand"} for n in every]
    ent = ent_for(tier, capabilities=caps, enabled_packs=["excellence"])
    for name in every:
        decision = capability_decision(ent, CATALOG, name)
        feature = CATALOG.tiers[tier].feature(name)
        if feature is None:
            assert decision.reason == "outside_tier"
            assert CATALOG.tiers[decision.upgrade_tier].feature(name) is not None
        elif name.split(".")[0] in CATALOG.packs() and not name.startswith("excellence."):
            assert decision.reason == "pack_not_enabled"
        else:
            assert decision.allowed, (name, decision)


@pytest.mark.parametrize("tier", TIERS)
def test_token_budget_of_each_tier(tier):
    budget = CATALOG.tiers[tier].token_budget
    ent = ent_for(tier)
    name = CATALOG.tiers[tier].features[0].name
    assert list(token_budgets(ent, "dept-1", name)) == [
        ("tenant", str(TENANT), budget.monthly_tokens),
        ("department", "dept-1", budget.department_monthly_tokens),
        ("capability", name, budget.capability_monthly_tokens),
    ]
    assert list(token_budgets(ent, None, None)) == [("tenant", str(TENANT), budget.monthly_tokens)]


def test_token_budgets_take_the_licence_and_switchboard_caps():
    caps = [{"name": "excellence.draft", "activation": "lean", "monthly_token_cap": 300}]
    ent = ent_for("core", capabilities=caps)
    assert ent.capabilities["excellence.draft"].cap_ceiling == 300
    assert list(token_budgets(ent, None, "excellence.draft"))[-1][2] == 300
    tighter = ent_for("core", {"excellence.draft": Setting(True, "lean", 50)}, capabilities=caps)
    assert list(token_budgets(tighter, None, "excellence.draft"))[-1][2] == 50


def test_token_budgets_reject_unentitled_or_disabled_capability():
    assert list(token_budgets(ent_for(), None, "analysis.unknown"))[-1] == (
        "capability", "analysis.unknown", 0)  # fmt: skip
    off = ent_for("core", {"excellence.draft": Setting(False, "lean")})
    assert list(token_budgets(off, None, "excellence.draft"))[-1][2] == 0
    invalid = resolve(status(None), TENANT, CATALOG, {})
    assert list(token_budgets(invalid, "d", "excellence.draft")) == [("tenant", str(TENANT), 0)]


# --- الرفض افتراضي ---


def test_unnamed_capability_is_denied():
    decision = capability_decision(ent_for(), CATALOG, "analysis.never_named")
    assert (decision.allowed, decision.reason) == (False, "not_entitled")


@pytest.mark.parametrize(
    ("ent", "problem"),
    [
        (resolve(status(None), TENANT, CATALOG, {}), "license_invalid"),
        (
            resolve(status(entitlement(), tenant=uuid4()), TENANT, CATALOG, {}),
            "tenant_not_licensed",
        ),
        (
            resolve(
                status(entitlement()),
                TENANT,
                parse_catalog({"gov.yaml": read_files(TIERS_DIR)["gov.yaml"]}),
                {},
            ),
            "unknown_tier",
        ),
    ],
)
def test_inconsistent_entitlement_denies_everything(ent, problem):
    assert ent.problem == problem
    assert capability_decision(ent, CATALOG, "excellence.draft").reason == problem
    assert quota_decision(ent, CATALOG, "users", 1, used=0).reason == problem


@pytest.mark.parametrize(
    ("state", "allowed"),
    [
        (LicenseState.ACTIVE, True),
        (LicenseState.GRACE, True),
        (LicenseState.EXPIRED, False),
        (LicenseState.CLOCK_ROLLBACK, False),
    ],
)
def test_licence_state_gates_capabilities_and_quotas(state, allowed):
    ent = ent_for(state=state)
    cap = capability_decision(ent, CATALOG, "excellence.draft")
    quota = quota_decision(ent, CATALOG, "users", 1, used=0)
    assert cap.allowed == quota.allowed == allowed
    if not allowed:
        assert cap.reason == quota.reason == f"license_{state.value}"


# --- لوحة المفاتيح وأنماط التفعيل ---

RULE = ThresholdRule("satisfaction.index", "below", Decimal("70"))


def test_disabled_capability_is_denied():
    ent = ent_for("core", {"excellence.draft": Setting(False, "lean")})
    assert capability_decision(ent, CATALOG, "excellence.draft").reason == "disabled"


def test_activation_outside_tier_is_denied():
    ent = ent_for("core", {"excellence.draft": Setting(True, "threshold", threshold=RULE)})
    assert capability_decision(ent, CATALOG, "excellence.draft").reason == "activation_outside_tier"


@pytest.mark.parametrize(
    ("activation", "trigger", "allowed"),
    [
        ("lean", "on_demand", True),
        ("lean", "schedule", True),
        ("on_demand", "on_demand", True),
        ("on_demand", "schedule", False),
        ("on_demand", "threshold", False),
        ("scheduled", "schedule", True),
        ("scheduled", "on_demand", True),
        ("scheduled", "threshold", False),
        ("threshold", "on_demand", True),
        ("threshold", "schedule", False),
    ],
)
def test_activation_modes_admit_their_triggers(activation, trigger, allowed):
    rule = RULE if activation == "threshold" else None
    ent = ent_for("gov", {"analysis.deep_gap": Setting(True, activation, threshold=rule)})
    if activation == "lean":
        caps = [{"name": "excellence.draft", "activation": "lean"}]
        ent, name = ent_for("gov", capabilities=caps), "excellence.draft"
    else:
        name = "analysis.deep_gap"
    decision = capability_decision(ent, CATALOG, name, trigger)
    assert decision.allowed == allowed
    if not allowed:
        assert decision.reason == "activation_mode"


# --- التفعيل بالعتبة (G-04) ---


@pytest.mark.parametrize(
    ("rule", "observed", "fires"),
    [
        (RULE, Decimal("69.9"), True),
        (RULE, Decimal("70"), False),  # يجب أن تعبر القيمة تماماً
        (RULE, Decimal("85"), False),
        (ThresholdRule("backlog.days", "above", Decimal("30")), Decimal("31"), True),
        (ThresholdRule("backlog.days", "above", Decimal("30")), Decimal("30"), False),
    ],
)
def test_threshold_activation_is_deterministic(rule, observed, fires):
    ent = ent_for("gov", {"analysis.deep_gap": Setting(True, "threshold", threshold=rule)})
    decision = capability_decision(ent, CATALOG, "analysis.deep_gap", "threshold",
                                   (rule.metric, observed))  # fmt: skip
    assert decision.allowed == fires
    assert threshold_activations(ent, CATALOG, {rule.metric: observed}) == (
        ["analysis.deep_gap"] if fires else [])  # fmt: skip


def test_threshold_needs_the_rule_metric():
    ent = ent_for("gov", {"analysis.deep_gap": Setting(True, "threshold", threshold=RULE)})
    for signal in (None, ("other.metric", Decimal("1"))):
        decision = capability_decision(ent, CATALOG, "analysis.deep_gap", "threshold", signal)
        assert decision.reason == "threshold_not_crossed"
    assert threshold_activations(ent, CATALOG, {"other.metric": Decimal("1")}) == []


def test_threshold_activation_respects_the_switch_and_the_licence():
    settings = {"analysis.deep_gap": Setting(False, "threshold", threshold=RULE),
                "analysis.scenarios": Setting(True, "threshold", threshold=RULE)}  # fmt: skip
    low = {RULE.metric: Decimal("10")}
    assert threshold_activations(ent_for("gov", settings), CATALOG, low) == ["analysis.scenarios"]
    expired = ent_for("gov", settings, LicenseState.EXPIRED)
    assert threshold_activations(expired, CATALOG, low) == []


def test_deprecated_always_in_a_licence_or_setting_reads_as_lean():
    """Q-129: رخصة أو إعداد قديم بـ ``always`` يعمل كـ ``lean`` تماماً."""
    old = ent_for("core", capabilities=[{"name": "excellence.draft", "activation": "always"}])
    assert old.capabilities["excellence.draft"].activation == "lean"
    from app.policy.capability.catalog import canonical_activation

    assert (
        canonical_activation("always") == "lean"
        and canonical_activation("on_demand") == "on_demand"
    )
    assert "always" not in TRIGGERS
