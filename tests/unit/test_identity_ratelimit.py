"""T-026a: حد المعدل بنافذة ثابتة لنقطة اكتشاف SSO (Q-108)."""

from datetime import UTC, datetime, timedelta

import pytest

from app.identity.ratelimit import RateLimiter
from app.identity.settings import identity_settings

T0 = datetime(2027, 1, 1, tzinfo=UTC)


def _limiter(limit=2, max_keys=10_000):
    clock = [T0]
    return RateLimiter(limit, timedelta(seconds=60), lambda: clock[0], max_keys), clock


def test_limit_per_key_with_retry_after_then_a_new_window():
    limiter, clock = _limiter()
    assert [limiter.hit("a"), limiter.hit("a"), limiter.hit("b")] == [None, None, None]
    clock[0] = T0 + timedelta(seconds=15)
    assert limiter.hit("a") == 45
    clock[0] = T0 + timedelta(seconds=60)
    assert limiter.hit("a") is None


def test_key_flood_is_bounded_and_fails_closed():
    limiter, clock = _limiter(max_keys=2)
    assert limiter.hit("a") is None and limiter.hit("b") is None
    assert limiter.hit("c") == 60  # ممتلئ بنوافذ حية: يُرفض الجديد
    clock[0] = T0 + timedelta(seconds=61)
    assert limiter.hit("c") is None  # النوافذ المنتهية تُحذف أولاً


@pytest.mark.parametrize("limit, window", [(0, 60), (1, 0)])
def test_invalid_settings_are_refused(limit, window):
    with pytest.raises(ValueError):
        RateLimiter(limit, timedelta(seconds=window), lambda: T0)


def test_defaults_come_from_config():
    settings = identity_settings()
    assert settings.sso_discover_rate_limit == 20
    assert settings.sso_discover_rate_window == timedelta(seconds=60)
