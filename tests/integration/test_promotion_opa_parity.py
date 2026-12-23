"""T-208 على OPA حقيقي: ``promotion.rego`` ترفض كل شرط ناقص بالسبب نفسه في مرآتها، وحقل غائب لا يصير
قبولاً (DS-09.R013). يتطلب ``MANSATI_TEST_OPA_URL``، وإلا يُتخطى بسبب صريح."""

from __future__ import annotations

import itertools
import os

import pytest

from app.policy.opa import OpaEngine, OpaSettings
from app.policy.promotion import REASONS
from tests.policy_reference import ReferenceEngine

URL = os.environ.get("MANSATI_TEST_OPA_URL", "").rstrip("/")
pytestmark = pytest.mark.skipif(not URL, reason="MANSATI_TEST_OPA_URL غير مضبوط: لا OPA للاختبار")

BASE = {
    "stage": "apply", "from": "L2", "to": "L3", "score": 95.0, "threshold": 90.0, "latest": True,
    "fresh": True, "dry_run": True, "open_notice": False, "delegation": True, "requester": "r",
    "approvals": {"supervisor": "s", "management": "m"},
}  # fmt: skip
CHANGES = [
    {"stage": "request"}, {"to": "L4"}, {"from": "L1", "to": "L2"}, {"score": None},
    {"score": 89.99}, {"latest": False}, {"fresh": False}, {"dry_run": False},
    {"open_notice": True}, {"delegation": False}, {"requester": "s"}, {"requester": "m"},
    {"approvals": {}}, {"approvals": {"supervisor": "s"}}, {"threshold": 0.0}, {"requester": ""},
    {"approvals": {"supervisor": "s", "management": "s"}},
]  # fmt: skip


def test_every_pair_of_conditions_matches_the_reference():
    engine = OpaEngine(OpaSettings.from_env({"MANSATI_OPA_URL": URL}))
    mirror, seen = ReferenceEngine(), set()
    for first, second in itertools.product([{}, *CHANGES], repeat=2):
        document = {**BASE, **first, **second}
        result = engine.decide(document, "promotion")
        assert result == mirror.decide(document, "promotion"), document
        seen.add(result["reason"])
    assert seen == REASONS | {"allowed"}


@pytest.mark.parametrize("field", list(BASE))
def test_an_absent_field_is_never_an_approval(field):
    engine = OpaEngine(OpaSettings.from_env({"MANSATI_OPA_URL": URL}))
    document = {k: v for k, v in BASE.items() if k != field}
    assert engine.decide(document, "promotion")["allowed"] is False
