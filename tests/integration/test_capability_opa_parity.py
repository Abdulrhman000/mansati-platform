"""T-018e على OPA حقيقي (الصورة المعتمدة): ``capability.rego`` و ``quota.rego`` تساويان قرار
Python قبل النقل في المصفوفة كاملة (``tests/capability_parity.py``؛ DS-09.R011، DS-12.R014).

يتطلب ``MANSATI_TEST_OPA_URL``، وإلا يُتخطى بسبب صريح. المدخلات تُبنى بدوال الإنتاج نفسها
(``capability_input`` و ``quota_input``) وتُقيَّم دفعاتٍ عبر وحدة اختبار ``mansati_parity_c15``
تُرفع إلى OPA الاختبار وحده (ليست في الحزمة).
"""

from __future__ import annotations

import json
import os
import urllib.request
from typing import Any

import pytest

from app.policy.capability.entitlement import capability_input, capability_result, quota_input
from app.policy.opa import OpaEngine, OpaSettings
from tests.capability_parity import CATALOG, NAMES, SIGNALS, TIERS, entitlements, quota_cases
from tests.policy_reference import legacy_capability_decision, legacy_quota_decision

URL = os.environ.get("MANSATI_TEST_OPA_URL", "").rstrip("/")
pytestmark = pytest.mark.skipif(not URL, reason="MANSATI_TEST_OPA_URL غير مضبوط: لا OPA للاختبار")
PARITY = (
    "package mansati_parity_c15\n\n"
    "capability := [r | some c in input.cases;\n"
    "  r := data.mansati.capability.result with input as c]\n\n"
    "quota := [r | some c in input.cases; r := data.mansati.quota.result with input as c]\n"
)
BATCH = 2000


def _post(rule: str, cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    body = json.dumps({"input": {"cases": cases}}).encode()
    request = urllib.request.Request(  # noqa: S310 - اختبار محلي
        f"{URL}/v1/data/mansati_parity_c15/{rule}", data=body, method="POST"
    )
    with urllib.request.urlopen(request, timeout=120) as response:  # noqa: S310
        result: list[dict[str, Any]] = json.loads(response.read())["result"]
    assert len(result) == len(cases)
    return result


@pytest.fixture(scope="module")
def loaded() -> str:
    """الحزمة على OPA بالمحول نفسه (بصمة وإصدار)، ثم وحدة التكافؤ."""
    engine = OpaEngine(OpaSettings.from_env({"MANSATI_OPA_URL": URL}))
    revision = engine._ensure_loaded()
    request = urllib.request.Request(  # noqa: S310 - اختبار محلي
        f"{URL}/v1/policies/mansati_parity_c15.rego", data=PARITY.encode(), method="PUT"
    )
    urllib.request.urlopen(request, timeout=30).close()  # noqa: S310
    return revision


def _check(rule: str, cases: list[tuple[Any, dict[str, Any]]], revision: str) -> None:
    for start in range(0, len(cases), BATCH):
        chunk = cases[start : start + BATCH]
        results = _post(rule, [d for _, d in chunk])
        for (expected, document), result in zip(chunk, results, strict=True):
            assert result["revision"] == revision
            assert capability_result(result)[0] == expected, document


@pytest.mark.parametrize("tier", TIERS)
def test_capability_rego_equals_python_over_the_tier_matrix(loaded, tier):
    cases = []
    for label, ent in entitlements():
        if label.startswith(f"{tier}/"):
            for name in NAMES:
                for trigger, signal in SIGNALS:
                    expected = legacy_capability_decision(ent, CATALOG, name, trigger, signal)  # type: ignore[arg-type]
                    cases.append((expected, capability_input(ent, CATALOG, name, trigger, signal)))
    _check("capability", cases, loaded)


@pytest.mark.parametrize("tier", TIERS)
def test_quota_rego_equals_python_under_at_and_over_each_limit(loaded, tier):
    cases = []
    for label, ent in entitlements(settings=False):
        if label.startswith(f"{tier}/"):
            for kind, amount, used in quota_cases(ent):
                expected = legacy_quota_decision(ent, CATALOG, kind, amount, used)
                cases.append((expected, quota_input(ent, CATALOG, kind, amount, used)))
    _check("quota", cases, loaded)
