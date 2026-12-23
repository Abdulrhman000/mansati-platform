"""T-205 على OPA حقيقي: ``attribution.rego`` تمنع الازدواج بالحد نفسه الذي تمنعه مرآته في Python
(DS-07.R008). يتطلب ``MANSATI_TEST_OPA_URL``، وإلا يُتخطى بسبب صريح."""

from __future__ import annotations

import itertools
import os
from datetime import date

import pytest

from app.policy.api import Operation, Split
from app.policy.attribution import attribution_input
from app.policy.opa import OpaEngine, OpaSettings
from tests.policy_reference import ReferenceEngine

URL = os.environ.get("MANSATI_TEST_OPA_URL", "").rstrip("/")
pytestmark = pytest.mark.skipif(not URL, reason="MANSATI_TEST_OPA_URL غير مضبوط: لا OPA للاختبار")

DAYS = [date(2026, 2, d) for d in (1, 14, 28)]
SPANS = [(a, b) for a, b in itertools.product(DAYS, DAYS)]


def test_overlap_matches_the_reference_on_every_pair_of_periods():
    engine = OpaEngine(OpaSettings.from_env({"MANSATI_OPA_URL": URL}))
    mirror, seen = ReferenceEngine(), set()
    for (a, b), (c, d), key in itertools.product(SPANS, SPANS, ("procedure:1", "procedure:2")):
        document = attribution_input([Operation("procedure:1", a, b)], [Operation(key, c, d)])
        result = engine.decide(document, "attribution")
        assert result == mirror.decide(document, "attribution"), document
        seen.add(result["reason"])
    empty = attribution_input([], [])
    assert engine.decide(empty, "attribution") == mirror.decide(empty, "attribution")
    assert seen == {"allowed", "double_count", "attribution_malformed"}


def test_share_sums_match_the_reference():
    engine = OpaEngine(OpaSettings.from_env({"MANSATI_OPA_URL": URL}))
    mirror, seen = ReferenceEngine(), set()
    claimed = [Operation("procedure:1", DAYS[0], DAYS[2])]
    large = 10**18 + 1  # فوق دقة الأعداد العشرية الثنائية
    for saving, extra in itertools.product((10, large), (-1, 0, 1)):
        splits = [Split(saving, (saving - 3, 3 + extra)), Split(4, (2, 2))]
        document = attribution_input(claimed, [], splits)
        result = engine.decide(document, "attribution")
        assert result == mirror.decide(document, "attribution"), document
        seen.add(result["reason"])
    assert seen == {"allowed", "shares_exceed_saving", "shares_incomplete"}
