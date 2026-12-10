"""T-018e: قرار القدرة والحصة عبر المحرك (Rego أو مرآته) يساوي قرار Python قبل النقل في كل خلية:
كل باقة × كل قدرة وموصل × أنماط التفعيل × المطلقات والعتبة × حالات الرخصة ومخالفاتها، والحصص تحت
الحد وعنده وفوقه (DS-09.R011، DS-12.R014). ومع ``MANSATI_TEST_POLICY_ENGINE=opa`` على OPA حقيقي.
والمصفوفة نفسها على OPA دفعةً في ``tests/integration/test_capability_opa_parity.py``."""

from __future__ import annotations

import pytest

from app.policy.capability.entitlement import capability_decision, quota_decision
from tests.capability_parity import CATALOG, NAMES, SIGNALS, TIERS, entitlements, quota_cases
from tests.policy_reference import legacy_capability_decision, legacy_quota_decision


@pytest.mark.parametrize("tier", TIERS)
def test_capability_decision_equals_python_over_the_tier_matrix(tier, decision_log):
    count = 0
    for label, ent in entitlements():
        if not label.startswith(f"{tier}/"):
            continue
        for name in NAMES:
            for trigger, signal in SIGNALS:
                got = capability_decision(ent, CATALOG, name, trigger, signal)  # type: ignore[arg-type]
                want = legacy_capability_decision(ent, CATALOG, name, trigger, signal)  # type: ignore[arg-type]
                assert got == want, (label, name, trigger, signal)
                count += 1
    assert len(decision_log) == count  # لا قرار بلا سجل


@pytest.mark.parametrize("tier", TIERS)
def test_quota_decision_equals_python_under_at_and_over_each_limit(tier):
    for label, ent in entitlements(settings=False):
        if not label.startswith(f"{tier}/"):
            continue
        for kind, amount, used in quota_cases(ent):
            got = quota_decision(ent, CATALOG, kind, amount, used)
            want = legacy_quota_decision(ent, CATALOG, kind, amount, used)
            assert got == want, (label, kind, used)


def test_the_matrix_reaches_every_reason():
    reasons = set()
    for _, ent in entitlements():
        for name in NAMES:
            for trigger, signal in SIGNALS:
                reasons.add(legacy_capability_decision(ent, CATALOG, name, trigger, signal).reason)  # type: ignore[arg-type]
        for kind, amount, used in quota_cases(ent):
            reasons.add(legacy_quota_decision(ent, CATALOG, kind, amount, used).reason)
    assert reasons >= {
        "allowed", "not_entitled", "outside_tier", "pack_not_enabled", "disabled",
        "activation_outside_tier", "activation_mode", "threshold_not_crossed", "quota_exceeded",
        "license_invalid", "tenant_not_licensed", "deployment_outside_tier", "packs_exceed_tier",
        "license_expired", "license_clock_rollback",
    }  # fmt: skip
