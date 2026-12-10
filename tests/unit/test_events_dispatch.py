"""T-013b دون قاعدة: إعدادات الموزع، وحمولة مهمة التوصيل، وتسجيلها (C18، DS-10.R007)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.audit.events import (
    BUS,
    EVENTS,
    BlockedRetry,
    DeliverPayload,
    EventBus,
    EventRegistry,
    EventSettings,
)
from app.audit.events.retry import key_prefix
from app.audit.jobs import JobContext, PermanentJobError, Registry
from app.shared.config import load_defaults

NOW = datetime(2026, 1, 1, tzinfo=UTC)
RETRY = {"retry_interval_seconds": 1, "retry_backoff_base_seconds": 10,
         "retry_backoff_max_seconds": 40}  # fmt: skip


def test_settings_come_from_defaults_and_must_be_positive():
    settings = EventSettings.from_defaults()
    assert settings == EventSettings.from_defaults(load_defaults())
    assert settings.deliver_batch >= 1 and settings.dispatch_batch >= 1
    with pytest.raises(ValueError):
        EventSettings(deliver_batch=0, dispatch_batch=1, **RETRY)
    assert EventBus(EventRegistry()).settings == settings


def test_deliver_payload_carries_a_subscriber_name_only():
    assert DeliverPayload(subscriber="cockpit.feed").subscriber == "cockpit.feed"
    with pytest.raises(ValidationError):
        DeliverPayload(subscriber="cockpit.feed", note="x")  # type: ignore[call-arg]
    with pytest.raises(ValidationError):
        DeliverPayload(subscriber="Not A Name")


def test_install_registers_the_delivery_job_type():
    jobs = Registry()
    EventBus(EventRegistry()).install(jobs)
    assert jobs.names() == ["events.deliver"]


def test_deliver_for_a_removed_subscriber_is_a_permanent_failure():
    bus = EventBus(EventRegistry(), EventSettings(deliver_batch=1, dispatch_batch=1, **RETRY))
    ctx = JobContext(None, uuid.uuid4(), uuid.uuid4(), "events.deliver", 1, NOW)  # type: ignore[arg-type]
    with pytest.raises(PermanentJobError):
        bus.deliver(ctx, DeliverPayload(subscriber="cockpit.gone"))


def test_module_singletons_share_one_registry():
    assert BUS.registry is EVENTS


# --- إعادة التيار المتوقف (T-027b) ---


def test_retry_settings_back_off_exponentially_up_to_the_cap():
    settings = EventSettings(deliver_batch=1, dispatch_batch=1, **RETRY)
    assert [settings.retry_delay_seconds(n) for n in (0, 1, 2, 3, 4, 500)] == [
        10, 10, 20, 40, 40, 40,
    ]  # fmt: skip
    with pytest.raises(ValueError):
        EventSettings(deliver_batch=1, dispatch_batch=1, **(RETRY | {"retry_interval_seconds": 0}))
    with pytest.raises(ValueError):
        EventSettings(deliver_batch=1, dispatch_batch=1,
                      **(RETRY | {"retry_backoff_max_seconds": 5}))  # fmt: skip


def test_job_key_prefix_escapes_like_wildcards_in_subscriber_names():
    assert key_prefix("cockpit.kpi_feed", 7) == r"events:cockpit.kpi\_feed:7:%"


class _Conn:
    """اتصال وهمي: بلا مشتركين لا يُستعلم شيء؛ يكفي لعدّ مرات الفحص."""

    def transaction(self):  # pragma: no cover - لا مشتركين
        raise AssertionError("لا استعلام بلا مشتركين")


def test_retry_step_is_rate_limited_by_the_configured_interval():
    ticks = iter([0.0, 0.5, 1.0, 1.5, 2.1])
    calls = []
    bus = EventBus(EventRegistry(), EventSettings(deliver_batch=1, dispatch_batch=1, **RETRY))

    class Counting(EventRegistry):
        def subscribers(self):
            calls.append(1)
            return []

    bus.registry = Counting()
    retry = BlockedRetry(bus, Registry(), None, monotonic=lambda: next(ticks))  # type: ignore[arg-type]
    for _ in range(5):
        assert retry.step(_Conn(), NOW) == 0  # type: ignore[arg-type]
    assert len(calls) == 3  # عند 0 و 1.0 و 2.1 (الفاصل 1 ث)
