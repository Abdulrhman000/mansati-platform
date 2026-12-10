"""Q-193: مهلة قرار OPA للاختبار في وضع ``opa`` وحده؛ إعداد الإنتاج لا يتغير (T-026b)."""

from __future__ import annotations

import pytest

from app.policy.opa import OpaSettings
from app.shared.config import load_defaults
from tests.conftest import (
    DEFAULT_TEST_OPA_DECISION_TIMEOUT_MS,
    TEST_OPA_TIMEOUT_ENV,
    opa_test_settings,
)

URL = "http://127.0.0.1:1"
PRODUCTION = OpaSettings.from_env({"MANSATI_OPA_URL": URL})


def test_production_default_is_untouched():
    assert load_defaults()["policy.opa.decision_timeout_ms"].value == 250
    assert opa_test_settings(URL, {}) == PRODUCTION
    assert opa_test_settings(URL, {TEST_OPA_TIMEOUT_ENV: "9000"}) == PRODUCTION  # بلا وضع opa


def test_opa_mode_uses_the_test_timeout():
    opa = {"MANSATI_TEST_POLICY_ENGINE": "opa"}
    got = opa_test_settings(URL, opa)
    assert got.decision_timeout_seconds == DEFAULT_TEST_OPA_DECISION_TIMEOUT_MS / 1000
    assert got.load_timeout_seconds == PRODUCTION.load_timeout_seconds
    assert (
        opa_test_settings(URL, opa | {TEST_OPA_TIMEOUT_ENV: "1500"}).decision_timeout_seconds == 1.5
    )


@pytest.mark.parametrize("raw", ["0", "-5", "abc", "60001"])
def test_invalid_test_timeout_fails_loudly(raw):
    with pytest.raises(pytest.fail.Exception):
        opa_test_settings(URL, {"MANSATI_TEST_POLICY_ENGINE": "opa", TEST_OPA_TIMEOUT_ENV: raw})
