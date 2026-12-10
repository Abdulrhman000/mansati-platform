"""T-013b دون قاعدة: إعدادات الموزع، وحمولة مهمة التوصيل، وتسجيلها (C18، DS-10.R007)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from pydantic import ValidationError

from app.audit.events import (
    BUS,
    EVENTS,
    DeliverPayload,
    EventBus,
    EventRegistry,
    EventSettings,
)
from app.audit.jobs import JobContext, PermanentJobError, Registry
from app.shared.config import load_defaults

NOW = datetime(2026, 1, 1, tzinfo=UTC)


def test_settings_come_from_defaults_and_must_be_positive():
    settings = EventSettings.from_defaults()
    assert settings == EventSettings.from_defaults(load_defaults())
    assert settings.deliver_batch >= 1 and settings.dispatch_batch >= 1
    with pytest.raises(ValueError):
        EventSettings(deliver_batch=0, dispatch_batch=1)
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
    bus = EventBus(EventRegistry(), EventSettings(deliver_batch=1, dispatch_batch=1))
    ctx = JobContext(None, uuid.uuid4(), uuid.uuid4(), "events.deliver", 1, NOW)  # type: ignore[arg-type]
    with pytest.raises(PermanentJobError):
        bus.deliver(ctx, DeliverPayload(subscriber="cockpit.gone"))


def test_module_singletons_share_one_registry():
    assert BUS.registry is EVENTS
