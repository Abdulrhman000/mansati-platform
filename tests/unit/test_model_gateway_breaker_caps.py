"""T-009c: قاطع الدائرة بساعة محقونة، وسقوف التوكنز (C9، DS-10.R027، DS-10.R031)."""

from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.model_gateway.breaker import BreakerBoard, BreakerSettings, BreakerState, CircuitBreaker
from app.model_gateway.caps import (
    CapLimit,
    ConfigCapSource,
    TokenCapReached,
    check_caps,
)
from app.shared.config import load_defaults

T0 = datetime(2026, 6, 1, tzinfo=UTC)
SETTINGS = BreakerSettings(3, timedelta(seconds=60), timedelta(seconds=30))


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


def test_settings_come_from_defaults():
    settings = BreakerSettings.from_defaults()
    defaults = load_defaults()
    assert settings.failure_threshold == defaults["model_gateway.breaker.failure_threshold"].value
    assert settings.window.total_seconds() == defaults["model_gateway.breaker.window_seconds"].value
    assert settings.open_for.total_seconds() == defaults["model_gateway.breaker.open_seconds"].value


@pytest.mark.parametrize(
    "args",
    [(0, timedelta(seconds=1), timedelta(seconds=1)), (1, timedelta(0), timedelta(seconds=1))],
)
def test_settings_reject_invalid(args):
    with pytest.raises(ValueError):
        BreakerSettings(*args)


def test_breaker_opens_at_threshold_within_window():
    clock = Clock()
    breaker = CircuitBreaker(SETTINGS, clock)
    for _ in range(2):
        breaker.record_failure()
    assert breaker.state is BreakerState.CLOSED and breaker.allow()
    breaker.record_failure()
    assert breaker.state is BreakerState.OPEN
    assert not breaker.allow()
    assert breaker.retry_at() == T0 + timedelta(seconds=30)


def test_failures_outside_window_do_not_open():
    clock = Clock()
    breaker = CircuitBreaker(SETTINGS, clock)
    breaker.record_failure()
    breaker.record_failure()
    clock.advance(61)
    breaker.record_failure()
    assert breaker.state is BreakerState.CLOSED
    assert breaker.retry_at() is None


def test_success_resets_failure_count():
    breaker = CircuitBreaker(SETTINGS, Clock())
    breaker.record_failure()
    breaker.record_failure()
    breaker.record_success()
    breaker.record_failure()
    breaker.record_failure()
    assert breaker.state is BreakerState.CLOSED


def open_breaker(clock: Clock) -> CircuitBreaker:
    breaker = CircuitBreaker(SETTINGS, clock)
    for _ in range(3):
        breaker.record_failure()
    return breaker


def test_half_open_allows_one_trial_then_closes_on_success():
    clock = Clock()
    breaker = open_breaker(clock)
    clock.advance(29)
    assert not breaker.allow()
    clock.advance(1)
    assert breaker.state is BreakerState.HALF_OPEN
    assert breaker.retry_at() is None
    assert breaker.allow()
    assert not breaker.allow()  # تجربة واحدة فقط
    breaker.record_success()
    assert breaker.state is BreakerState.CLOSED and breaker.allow()


def test_half_open_trial_failure_reopens_for_full_period():
    clock = Clock()
    breaker = open_breaker(clock)
    clock.advance(30)
    assert breaker.allow()
    breaker.record_failure()
    assert breaker.state is BreakerState.OPEN
    assert breaker.retry_at() == clock.now + timedelta(seconds=30)
    clock.advance(30)
    assert breaker.allow()


def test_only_one_thread_gets_the_half_open_trial():
    clock = Clock()
    breaker = open_breaker(clock)
    clock.advance(30)
    results = []
    threads = [threading.Thread(target=lambda: results.append(breaker.allow())) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == [False] * 7 + [True]


def test_board_keeps_one_breaker_per_adapter():
    board = BreakerBoard(SETTINGS, Clock())
    assert board.get("local") is board.get("local")
    assert board.get("local") is not board.get("sov")


# --- السقوف ---

TENANT = uuid.uuid4()


class Usage:
    def __init__(self, used: dict) -> None:
        self.data, self.calls = used, []

    def used(self, tenant_id, scope, scope_id, since):
        self.calls.append((tenant_id, scope, scope_id, since))
        return self.data.get(scope, 0)


SOURCE = ConfigCapSource(timedelta(hours=24), 1000, 300, 500)


def test_defaults_carry_only_the_cap_window():
    """Q-133: السقوف من الاستحقاق؛ الإعداد يحمل النافذة وحدها."""
    keys = {k for k in load_defaults() if k.startswith("model_gateway.caps.")}
    assert keys == {"model_gateway.caps.window_hours"}
    assert not hasattr(ConfigCapSource, "from_defaults")


@pytest.mark.parametrize(
    "args",
    [(timedelta(0), 1, 1, 1), (timedelta(hours=1), -1, 1, 1)],
)
def test_config_cap_source_rejects_invalid(args):
    with pytest.raises(ValueError):
        ConfigCapSource(*args)


def test_limits_include_department_and_capability_only_when_given():
    assert [c.scope for c in SOURCE.limits(TENANT, None, None, T0)] == ["tenant"]
    limits = SOURCE.limits(TENANT, "hr", "drafting", T0)
    assert limits == [
        CapLimit("tenant", str(TENANT), 1000, T0 - timedelta(hours=24)),
        CapLimit("department", "hr", 300, T0 - timedelta(hours=24)),
        CapLimit("capability", "drafting", 500, T0 - timedelta(hours=24)),
    ]


def check(usage, requested, department="hr", capability="drafting"):
    check_caps(
        SOURCE,
        usage,
        tenant_id=TENANT,
        department_id=department,
        capability=capability,
        requested=requested,
        now=T0,
    )


def test_within_all_caps_passes_and_queries_each_window():
    usage = Usage({"tenant": 500, "department": 100, "capability": 100})
    check(usage, 200)
    assert [c[1] for c in usage.calls] == ["tenant", "department", "capability"]
    assert all(c[3] == T0 - timedelta(hours=24) for c in usage.calls)


@pytest.mark.parametrize(
    ("used", "scope"),
    [
        ({"tenant": 900}, "tenant"),
        ({"department": 250}, "department"),
        ({"capability": 450}, "capability"),
    ],
)
def test_each_cap_rejects_when_exceeded(used, scope):
    with pytest.raises(TokenCapReached) as err:
        check(Usage(used), 101)
    assert err.value.cap.scope == scope
    assert err.value.requested == 101
    assert str(err.value) == f"token_cap_reached:{scope}"


def test_exactly_at_cap_is_allowed():
    check(Usage({"department": 200}), 100)
