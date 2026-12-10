"""T-008: أجزاء الطابور والجدولة الحتمية بلا قاعدة (C13، DS-10.R010، DS-10.R031)."""

from __future__ import annotations

import threading
from datetime import UTC, datetime, timedelta, timezone

import psycopg
import pytest
from pydantic import BaseModel, ConfigDict

from app.audit.jobs import (
    CronError,
    CronExpression,
    InvalidPayload,
    JobSettings,
    JobWorker,
    PermanentJobError,
    Registry,
    ScheduleError,
    UnknownJobType,
    create_schedule,
)
from app.audit.jobs.queue import _describe
from app.audit.jobs.schedules import missed_slots, next_slot
from app.shared.config import load_defaults
from app.worker import WorkerConfig, run
from tests.licensing_helpers import StaticLicence

LICENCE = StaticLicence()


def at(*parts: int) -> datetime:
    return datetime(*parts, tzinfo=UTC)


# --- cron ---


@pytest.mark.parametrize(
    ("expression", "after", "expected"),
    [
        ("0 6 * * *", at(2026, 1, 1, 0, 0), at(2026, 1, 1, 6, 0)),
        ("0 6 * * *", at(2026, 1, 1, 6, 0), at(2026, 1, 2, 6, 0)),
        ("0 9 * * 4", at(2026, 1, 1, 9, 0), at(2026, 1, 8, 9, 0)),  # الخميس
        ("*/15 * * * *", at(2026, 1, 1, 0, 7, 30), at(2026, 1, 1, 0, 15)),
        ("30 1-3/2 * * *", at(2026, 1, 1, 1, 30), at(2026, 1, 1, 3, 30)),
        ("0 0 1,15 * *", at(2026, 1, 2), at(2026, 1, 15)),
        ("0 0 * * 7", at(2026, 1, 1), at(2026, 1, 4)),  # 7 = الأحد
        ("0 0 13 * 5", at(2026, 1, 1), at(2026, 1, 2)),  # الجمعة أو يوم 13 (دلالة Vixie)
        ("0 0 29 2 *", at(2026, 1, 1), at(2028, 2, 29)),
        ("5/20 0 1 1 *", at(2026, 1, 1, 0, 5), at(2026, 1, 1, 0, 25)),
        ("59 23 31 12 *", at(2026, 12, 31, 23, 59), at(2027, 12, 31, 23, 59)),
    ],
)
def test_next_after_is_deterministic(expression, after, expected):
    cron = CronExpression.parse(expression)
    assert cron.next_after(after) == expected
    assert cron.next_after(after) == expected


def test_next_after_converts_other_offsets_to_utc():
    riyadh = datetime(2026, 1, 1, 11, 0, tzinfo=timezone(timedelta(hours=3)))  # 08:00 UTC
    assert CronExpression.parse("0 6 * * *").next_after(riyadh) == at(2026, 1, 2, 6, 0)


@pytest.mark.parametrize(
    "expression",
    [
        "* * * *",
        "* * * * * *",
        "60 * * * *",
        "* 24 * * *",
        "* * 0 * *",
        "* * * 13 *",
        "* * * * 8",
        "5-1 * * * *",
        "*/0 * * * *",
        "a * * * *",
        "1,,2 * * * *",
        "1-2-3 * * * *",
        "0 0 30 2 *",
        "0 0 31 4,6,9,11 *",
    ],
)
def test_invalid_or_unsatisfiable_cron_is_rejected(expression):
    with pytest.raises(CronError):
        CronExpression.parse(expression)


def test_slots_lists_every_minute_in_half_open_range_and_needs_aware_times():
    cron = CronExpression.parse("*/30 * * * *")
    slots = list(cron.slots(at(2026, 1, 1, 0, 0), at(2026, 1, 1, 2, 0)))
    assert slots == [
        at(2026, 1, 1, 0, 30),
        at(2026, 1, 1, 1),
        at(2026, 1, 1, 1, 30),
        at(2026, 1, 1, 2),
    ]
    with pytest.raises(ValueError):
        list(cron.slots(datetime(2026, 1, 1), at(2026, 1, 2)))


# --- الجدولة بلا قاعدة ---


def test_interval_slots_are_anchored_and_computed_without_iteration():
    anchor = at(2026, 1, 1)
    assert next_slot(None, 60, anchor, anchor - timedelta(hours=1)) == anchor
    assert next_slot(None, 60, anchor, anchor) == anchor + timedelta(minutes=1)
    assert next_slot(None, 60, anchor, anchor + timedelta(seconds=90)) == anchor + timedelta(
        minutes=2
    )
    first = anchor + timedelta(minutes=1)
    now = anchor + timedelta(days=365, seconds=30)
    latest = missed_slots(None, 60, anchor, first, now, 1)
    assert latest == [anchor + timedelta(days=365)]
    recent = missed_slots(None, 60, anchor, first, now, 3)
    assert recent == [anchor + timedelta(days=365, minutes=-m) for m in (2, 1, 0)]
    assert missed_slots(None, 60, anchor, first, first - timedelta(seconds=1), 3) == []
    assert missed_slots(None, 60, anchor, first, first, 3) == [first]


def test_cron_missed_slots_keep_the_most_recent():
    first = at(2026, 1, 1, 6)
    slots = missed_slots("0 6 * * *", None, first, first, at(2026, 1, 10, 7), 3)
    assert slots == [at(2026, 1, 8, 6), at(2026, 1, 9, 6), at(2026, 1, 10, 6)]


@pytest.mark.parametrize(
    "kwargs",
    [
        {},
        {"cron": "0 6 * * *", "interval_seconds": 60},
        {"interval_seconds": 60, "catchup": "some"},
        {"cron": "bad"},
    ],
)
def test_invalid_schedule_definitions_are_rejected_before_the_database(kwargs):
    with pytest.raises((ScheduleError, CronError)):
        create_schedule(
            None, Registry(), None, name="x", job_type="t.x", payload={}, now=at(2026, 1, 1),
            **kwargs,
        )  # fmt: skip


def test_zero_interval_is_rejected():
    with pytest.raises(ScheduleError):
        next_slot(None, 0, at(2026, 1, 1), at(2026, 1, 1))


# --- الإعدادات والتراجع ---


def test_settings_come_from_documented_defaults():
    settings = JobSettings.from_defaults(load_defaults())
    assert settings.lease_seconds == 300
    assert settings.max_attempts == 5
    assert settings.max_lease_seconds == 1800
    keys = ("lease_seconds", "poll_interval_seconds", "max_attempts", "backoff.base_seconds",
            "max_lease_seconds")  # fmt: skip
    for key in keys:
        assert load_defaults()[f"jobs.{key}"].source


def _settings(**overrides):
    values = dict(
        lease_seconds=30,
        poll_interval_seconds=1.0,
        max_attempts=3,
        backoff_base_seconds=10.0,
        backoff_max_seconds=60.0,
        max_catchup_slots=5,
        due_batch=10,
        max_lease_seconds=60,
        license_deferral_seconds=300,
    )
    values.update(overrides)
    return JobSettings(**values)


def test_backoff_is_exponential_and_capped():
    settings = _settings()
    assert [settings.backoff_seconds(n) for n in (0, 1, 2, 3, 4, 500)] == [
        10.0,
        10.0,
        20.0,
        40.0,
        60.0,
        60.0,
    ]


@pytest.mark.parametrize(
    "overrides",
    [
        {"lease_seconds": 0},
        {"max_attempts": 0},
        {"poll_interval_seconds": 0},
        {"backoff_base_seconds": -1},
        {"backoff_max_seconds": 5.0},
        {"max_lease_seconds": 29},
    ],
)
def test_invalid_settings_are_rejected(overrides):
    with pytest.raises(ValueError):
        _settings(**overrides)


# --- السجل ---


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: int


def test_registry_validates_payload_and_names():
    registry = Registry()
    job_type = registry.register("test.echo", Payload, lambda ctx, p: None, max_attempts=2)
    assert registry.names() == ["test.echo"]
    assert registry.payload_json("test.echo", {"value": 3}) == {"value": 3}
    assert registry.payload_json("test.echo", Payload(value=4)) == {"value": 4}
    assert job_type.max_attempts == 2
    with pytest.raises(InvalidPayload, match="value"):
        registry.payload_json("test.echo", {"value": "x"})
    with pytest.raises(InvalidPayload):
        registry.payload_json("test.echo", {"value": 1, "extra": 1})
    with pytest.raises(UnknownJobType):
        registry.get("test.missing")


@pytest.mark.parametrize(
    ("name", "kwargs"),
    [("Echo", {}), ("echo", {}), ("test.echo", {}), ("test.other", {"max_attempts": 0})],
)
def test_registry_rejects_bad_registrations(name, kwargs):
    registry = Registry()
    registry.register("test.echo", Payload, lambda ctx, p: None)
    with pytest.raises(ValueError):
        registry.register(name, Payload, lambda ctx, p: None, **kwargs)


def test_stored_error_keeps_job_error_messages_only():
    assert _describe(PermanentJobError("سبب")) == "PermanentJobError: سبب"
    assert _describe(RuntimeError("password=secret")) == "RuntimeError"
    assert len(_describe(PermanentJobError("x" * 900))) == 500


# --- العامل ---


def test_job_worker_survives_an_unreachable_database():
    def connect():
        raise psycopg.OperationalError("down")

    worker = JobWorker(connect, Registry(), _settings(), licensing=LICENCE, worker_id="w")
    assert worker.step() is None
    worker.close()


def test_worker_loop_runs_step_and_skips_the_wait_when_busy(tmp_path):
    config = WorkerConfig(tmp_path / "beat", interval_seconds=30, max_age_seconds=60)
    stop = threading.Event()
    results = iter(["job", "job", None])

    def step():
        result = next(results, None)
        if result is None:
            stop.set()
        return result

    assert run(config, stop, step, poll_seconds=0.01) == 3


def test_default_clock_and_worker_id():
    from app.audit.jobs import utc_now
    from app.audit.jobs.worker import default_worker_id

    assert utc_now().tzinfo is UTC
    assert ":" in default_worker_id()
