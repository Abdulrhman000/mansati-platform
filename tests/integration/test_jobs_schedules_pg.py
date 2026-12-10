"""T-024 على PostgreSQL حقيقي: منطقة زمنية لكل جدول (Q-66)، وتعديل الجدول، وأحداث
``job.schedule_created`` و ``job.schedule_updated`` مرة واحدة لكل تغيير (Q-73، DS-10.R010)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from app.audit.api import Actor, check_chain
from app.audit.jobs import (
    JobError,
    ScheduleError,
    ZoneError,
    create_schedule,
    fire_due,
    set_schedule_enabled,
    update_schedule,
)
from app.shared.tenancy import tenant_scope
from tests.integration.test_jobs_pg import (
    LICENCE,
    SETTINGS,
    T0,
    TENANT_A,
    TENANT_B,
    ensure_tenants,
    jobs,
    registry_with,
)


def at(*parts: int) -> datetime:
    return datetime(*parts, tzinfo=UTC)


@pytest.fixture(autouse=True)
def clean(database):
    ensure_tenants(database, TENANT_A, TENANT_B)
    with database.owner_conn() as conn:
        conn.execute("DELETE FROM audit.jobs; DELETE FROM audit.job_schedules;")


def new_tenant(database, timezone: str | None = None) -> uuid.UUID:
    tenant_id = uuid.uuid4()
    ensure_tenants(database, tenant_id)
    with database.owner_conn() as conn:
        conn.execute(
            "UPDATE identity.tenants SET timezone = %s WHERE id = %s", (timezone, tenant_id)
        )
    return tenant_id


def make(database, tenant=TENANT_A, now=T0, name="daily", **kwargs) -> uuid.UUID:
    with database.app_conn() as conn:
        return create_schedule(conn, registry_with(), tenant, name=name, job_type="test.echo",
                               payload={"value": 1}, now=now, **kwargs)  # fmt: skip


def update(database, sid, tenant=TENANT_A, now=T0, **changes):
    with database.app_conn() as conn:
        return update_schedule(conn, tenant, sid, now=now, registry=registry_with(), **changes)


def row(database, sid, *columns: str) -> tuple:
    with database.owner_conn() as conn:
        return conn.execute(
            f"SELECT {', '.join(columns)} FROM audit.job_schedules WHERE id = %s",  # noqa: S608
            (sid,),
        ).fetchone()


def events(database, sid) -> list[tuple]:
    with database.owner_conn() as conn:
        return conn.execute(
            "SELECT tenant_id, action, actor->>'id', details FROM audit.events"
            " WHERE resource->>'type' = 'job_schedule' AND resource->>'id' = %s ORDER BY seq",
            (str(sid),),
        ).fetchall()


def fire(database, now) -> int:
    with database.app_conn() as conn:
        return fire_due(conn, registry_with(), SETTINGS, now=now, licensing=LICENCE)


# --- المنطقة الزمنية ---


def test_cairo_schedule_keeps_local_time_across_spring_forward(database):
    sid = make(database, now=at(2026, 4, 22, 12), cron="0 6 * * *", timezone="Africa/Cairo")
    assert row(database, sid, "timezone", "next_run_at") == ("Africa/Cairo", at(2026, 4, 23, 4))
    assert fire(database, at(2026, 4, 23, 4)) == 1
    assert row(database, sid, "next_run_at") == (at(2026, 4, 24, 3),)  # 06:00 بالتوقيت الصيفي
    assert fire(database, at(2026, 4, 24, 3)) == 1
    assert [r[0] for r in jobs(database, "run_at")] == [at(2026, 4, 23, 4), at(2026, 4, 24, 3)]


def test_cairo_missing_and_repeated_local_times(database):
    gap = make(database, name="gap", now=at(2026, 4, 23, 12), cron="30 0 * * *",
               timezone="Africa/Cairo")  # fmt: skip
    assert row(database, gap, "next_run_at") == (at(2026, 4, 23, 22),)  # أول لحظة صالحة
    assert fire(database, at(2026, 4, 23, 22)) == 1
    with database.app_conn() as conn:
        assert set_schedule_enabled(conn, TENANT_A, gap, False, now=at(2026, 4, 23, 22))
    repeat = make(database, name="repeat", now=at(2026, 10, 29, 12), cron="30 23 * * *",
                  timezone="Africa/Cairo")  # fmt: skip
    assert row(database, repeat, "next_run_at") == (at(2026, 10, 29, 20, 30),)  # الورود الأول
    assert fire(database, at(2026, 10, 29, 21, 45)) == 1  # بعد الورود الثاني: لا موعد ثانٍ
    assert row(database, repeat, "next_run_at") == (at(2026, 10, 30, 21, 30),)


@pytest.mark.parametrize(("zone", "hour"), [("Asia/Riyadh", 3), ("Asia/Dubai", 2)])
def test_schedule_defaults_to_the_tenant_zone(database, zone, hour):
    tenant = new_tenant(database, zone)
    sid = make(database, tenant=tenant, cron="0 6 * * *")
    assert row(database, sid, "timezone", "next_run_at") == (zone, at(2026, 1, 1, hour))
    for month in (4, 7, 11):  # بلا توقيت صيفي: الإزاحة ثابتة طوال السنة
        assert update(database, sid, tenant=tenant, now=at(2026, month, 1), enabled=False)
        assert update(database, sid, tenant=tenant, now=at(2026, month, 1), enabled=True)
        assert row(database, sid, "next_run_at") == (at(2026, month, 1, hour),)


def test_tenant_without_a_zone_defaults_to_utc(database):
    sid = make(database, tenant=new_tenant(database), cron="0 6 * * *")
    assert row(database, sid, "timezone", "next_run_at") == ("UTC", at(2026, 1, 1, 6))


def test_invalid_zone_is_rejected_on_create_and_update(database):
    with pytest.raises(ZoneError):
        make(database, cron="0 6 * * *", timezone="Africa/Atlantis")
    broken = new_tenant(database, "Not/AZone")
    with pytest.raises(ZoneError):
        make(database, tenant=broken, cron="0 6 * * *")
    sid = make(database, cron="0 6 * * *")
    with pytest.raises(ZoneError):
        update(database, sid, timezone="Mars/Olympus")
    with database.owner_conn() as conn:
        assert conn.execute("SELECT count(*) FROM audit.job_schedules").fetchone()[0] == 1
    assert [e[1] for e in events(database, sid)] == ["job.schedule_created"]
    assert row(database, sid, "timezone") == ("UTC",)


def test_changing_the_zone_reschedules_from_now(database):
    sid = make(database, cron="0 6 * * *")
    assert update(database, sid, timezone="Asia/Riyadh") == ["timezone"]
    assert row(database, sid, "timezone", "next_run_at") == ("Asia/Riyadh", at(2026, 1, 1, 3))


# --- التعديل وأحداث التدقيق ---


def test_create_writes_one_created_event_without_the_payload(database):
    actor = Actor(type="user", id=str(uuid.uuid4()))
    with database.app_conn() as conn:
        sid = create_schedule(conn, registry_with(), TENANT_A, name="weekly", job_type="test.echo",
                              payload={"value": 42}, now=T0, cron="0 9 * * 4",
                              timezone="Asia/Riyadh", actor=actor)  # fmt: skip
    ((tenant, action, actor_id, details),) = events(database, sid)
    assert (tenant, action, actor_id) == (TENANT_A, "job.schedule_created", actor.id)
    assert details == {"name": "weekly", "job_type": "test.echo", "timezone": "Asia/Riyadh",
                       "catchup": "latest", "trigger": "cron"}  # fmt: skip
    assert "42" not in str(details)


def test_each_update_writes_one_event_listing_only_changed_field_names(database):
    sid = make(database, cron="0 6 * * *")
    assert update(database, sid, cron="0  6 * * *", catchup="latest") == []  # لا تغيير
    assert update(database, sid, cron="0 7 * * *", catchup="all") == ["catchup", "cron"]
    assert update(database, sid, payload={"value": 99}) == ["payload"]
    assert update(database, sid, payload={"value": 99}) == []
    assert update(database, sid, interval_seconds=120) == ["cron", "interval_seconds"]
    with database.app_conn() as conn:
        assert set_schedule_enabled(conn, TENANT_A, sid, False, now=T0)
        assert set_schedule_enabled(conn, TENANT_A, sid, False, now=T0)  # لا تغيير ولا حدث
        assert set_schedule_enabled(conn, TENANT_A, sid, True, now=T0 + timedelta(hours=1))
    recorded = [(e[1], e[3]) for e in events(database, sid)]
    assert recorded == [
        ("job.schedule_created", recorded[0][1]),
        ("job.schedule_updated", {"fields": ["catchup", "cron"]}),
        ("job.schedule_updated", {"fields": ["payload"]}),
        ("job.schedule_updated", {"fields": ["cron", "interval_seconds"]}),
        ("job.schedule_updated", {"fields": ["enabled"]}),
        ("job.schedule_updated", {"fields": ["enabled"]}),
    ]
    assert "99" not in str(recorded)
    columns = ("cron", "interval_seconds", "catchup", "enabled", "anchor_at", "next_run_at")
    expected = (None, 120, "all", True, T0, T0 + timedelta(hours=1, minutes=2))
    assert row(database, sid, *columns) == expected
    with database.app_scope(TENANT_A) as conn:
        assert check_chain(conn, TENANT_A).intact
    assert fire(database, T0 + timedelta(hours=1, minutes=2)) == 1
    with database.owner_conn() as conn:
        (blob,) = conn.execute("SELECT payload_enc FROM audit.jobs").fetchone()
    assert b"99" not in bytes(blob)


def test_failed_update_writes_nothing(database):
    sid = make(database, cron="0 6 * * *")
    for changes in (
        {"cron": "61 * * * *"},
        {"catchup": "some"},
        {"cron": None},
        {"cron": "0 6 * * *", "interval_seconds": 60},
        {"payload": {"value": "x"}},
        {"name": "renamed"},
    ):
        with pytest.raises((ValueError, JobError)):
            update(database, sid, **changes)
    with database.app_conn() as conn, pytest.raises(ScheduleError):
        update_schedule(conn, TENANT_A, sid, now=T0, payload={"value": 2})  # بلا سجل
    assert [e[1] for e in events(database, sid)] == ["job.schedule_created"]
    assert row(database, sid, "cron", "catchup") == ("0 6 * * *", "latest")


def test_updates_are_isolated_per_tenant(database):
    sid = make(database, tenant=TENANT_B, cron="0 6 * * *")
    assert update(database, sid, tenant=TENANT_A, enabled=False) is None
    with database.app_conn() as conn:
        assert not set_schedule_enabled(conn, TENANT_A, sid, False, now=T0)
    assert row(database, sid, "enabled") == (True,)
    assert [(e[0], e[1]) for e in events(database, sid)] == [(TENANT_B, "job.schedule_created")]


def test_app_role_cannot_rename_or_retype_a_schedule(database):
    sid = make(database, cron="0 6 * * *")
    for statement in (
        "UPDATE audit.job_schedules SET name = 'x'",
        "UPDATE audit.job_schedules SET tenant_id = gen_random_uuid()",
    ):
        with database.app_conn() as conn:
            with pytest.raises(psycopg.errors.InsufficientPrivilege), tenant_scope(conn, TENANT_A):
                conn.execute(statement)
    assert row(database, sid, "name") == ("daily",)
