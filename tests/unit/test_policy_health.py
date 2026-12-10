"""T-018i: فحص صحة OPA في العامل (C21؛ DS-11.R010): محدود المعدل، ولا كتابة والمحرك سليم، وسطر
استعادة عند العودة. كتابة الحدث في القاعدة في ``tests/integration/test_policy_health_pg.py``."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

import pytest

from app.policy import authorize as az
from app.policy.health import HealthCheck, probe
from app.policy.opa import PolicyFailure

T0 = datetime(2027, 1, 1, tzinfo=UTC)


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def use():
    saved = az._engine
    yield az.configure_engine
    az.configure_engine(saved)


def test_a_healthy_engine_writes_nothing_and_is_asked_at_most_once_per_interval():
    calls, clock = [], Clock()
    check = HealthCheck(30, lambda: calls.append(1), clock)  # type: ignore[arg-type,func-returns-value]
    for second in (0, 1, 29.9, 30, 59, 60):
        clock.now = second
        assert check.step(None, T0) == 0  # type: ignore[arg-type]  # سليم: لا اتصال ولا كتابة
    assert len(calls) == 3 and check.outage is None


def test_recovery_closes_the_window_with_a_log_line(caplog):
    codes, clock = ["policy_unavailable", None], Clock()
    check = HealthCheck(0, lambda: codes.pop(0), clock)
    check._notify = lambda conn, now: 0  # type: ignore[method-assign]
    with caplog.at_level(logging.WARNING, "mansati.policy.health"):
        check.step(None, T0)  # type: ignore[arg-type]
        assert check.outage == "policy_unavailable"
        check.step(None, T0)  # type: ignore[arg-type]
    assert check.outage is None
    assert "policy_unavailable" in caplog.text and "عاد محرك السياسات" in caplog.text


def test_probe_reports_the_engine_failure_code(use):
    assert probe() is None  # محرك الاختبار يقرر

    class Down:
        def decide(self, document: Any, query: str = "authz") -> Any:
            raise PolicyFailure("policy_timeout")

    class Bug:
        def decide(self, document: Any, query: str = "authz") -> Any:
            return {"allowed": "yes"}

    use(Down())
    assert probe() == "policy_timeout"
    use(Bug())
    assert probe() == "policy_error"

    class Crash:
        def decide(self, document: Any, query: str = "authz") -> Any:
            raise RuntimeError("boom")

    use(Crash())
    assert probe() == "policy_error"


def test_defaults_come_from_config():
    assert HealthCheck.from_defaults().interval_seconds > 0
