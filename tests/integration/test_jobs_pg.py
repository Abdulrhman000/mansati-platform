"""T-008 على PostgreSQL حقيقي: الحجز المتزامن، والإيجار، والتراجع، و dead، و idempotency،
وتفرد مواعيد الجداول، والاستئناف بعد إعادة التشغيل، وعزل المستأجرين (C13، DS-10.R004، DS-10.R007،
DS-10.R010، DS-10.R031). الساعة محقونة في كل اختبار."""

from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from pydantic import BaseModel, ConfigDict

from app.audit.jobs import (
    InvalidPayload,
    JobRunner,
    JobSettings,
    JobWorker,
    PermanentJobError,
    Registry,
    UnknownJobType,
    create_schedule,
    enqueue,
    fire_due,
    set_schedule_enabled,
)
from app.shared.tenancy import tenant_scope
from tests.licensing_helpers import StaticLicence

LICENCE = StaticLicence()

T0 = datetime(2026, 1, 1, tzinfo=UTC)
SETTINGS = JobSettings(
    lease_seconds=30,
    poll_interval_seconds=0.01,
    max_attempts=3,
    backoff_base_seconds=10,
    backoff_max_seconds=60,
    max_catchup_slots=5,
    due_batch=100,
    max_lease_seconds=90,
    license_deferral_seconds=300,
)
TENANT_A = uuid.uuid4()
TENANT_B = uuid.uuid4()


class Clock:
    def __init__(self, now: datetime = T0) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


class Echo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: int


def record(ctx, payload: Echo) -> None:
    """أثر في القاعدة داخل معاملة المهمة، مع ما يراه المعالج تحت RLS."""
    seen = ctx.conn.execute("SELECT DISTINCT tenant_id FROM audit.jobs").fetchall()
    setting = ctx.conn.execute("SELECT current_setting('app.tenant_id')").fetchone()[0]
    assert setting == str(ctx.tenant_id)
    assert {row[0] for row in seen} == {ctx.tenant_id}
    ctx.conn.execute(
        "INSERT INTO audit.test_job_effects (tenant_id, job_id, value, attempt)"
        " VALUES (%s, %s, %s, %s)",
        (ctx.tenant_id, ctx.job_id, payload.value, ctx.attempt),
    )


def registry_with(handler=record, **kwargs) -> Registry:
    registry = Registry()
    registry.register("test.echo", Echo, handler, **kwargs)
    return registry


def ensure_tenants(database, *tenant_ids) -> None:
    """مفتاح بيانات المستأجر (حمولة مشفرة، T-024) يحتاج صف المستأجر."""
    with database.owner_conn() as conn:
        for tenant_id in tenant_ids:
            conn.execute(
                "INSERT INTO identity.tenants (id, slug, name) VALUES (%s, %s, 'مهام')"
                " ON CONFLICT (id) DO NOTHING",
                (tenant_id, f"jobs-{tenant_id.hex[:12]}"),
            )


@pytest.fixture(scope="module", autouse=True)
def effects_table(database):
    ensure_tenants(database, TENANT_A, TENANT_B)
    with database.owner_conn() as conn:
        conn.execute(
            "CREATE TABLE audit.test_job_effects (tenant_id uuid NOT NULL, job_id uuid NOT NULL,"
            " value integer NOT NULL, attempt integer NOT NULL);"
            "ALTER TABLE audit.test_job_effects ENABLE ROW LEVEL SECURITY;"
            "ALTER TABLE audit.test_job_effects FORCE ROW LEVEL SECURITY;"
            "CREATE POLICY t ON audit.test_job_effects"
            " USING (tenant_id = identity.current_tenant())"
            " WITH CHECK (tenant_id = identity.current_tenant());"
            "GRANT SELECT, INSERT ON audit.test_job_effects TO mansati_app"
        )
    yield
    with database.owner_conn() as conn:
        conn.execute("DROP TABLE audit.test_job_effects")


@pytest.fixture(autouse=True)
def empty_queue(database):
    with database.owner_conn() as conn:
        conn.execute("DELETE FROM audit.jobs; DELETE FROM audit.job_schedules;")
        conn.execute("DELETE FROM audit.test_job_effects")


def jobs(database, *columns: str) -> list[tuple]:
    with database.owner_conn() as conn:
        return conn.execute(
            f"SELECT {', '.join(columns)} FROM audit.jobs ORDER BY run_at, created_at"  # noqa: S608
        ).fetchall()


def effects(database) -> list[tuple]:
    with database.owner_conn() as conn:
        return conn.execute(
            "SELECT tenant_id, job_id, value, attempt FROM audit.test_job_effects"
        ).fetchall()


def put(database, registry, tenant=TENANT_A, value=1, now=T0, **kwargs):
    with database.app_conn() as conn:
        return enqueue(conn, registry, SETTINGS, tenant, "test.echo", {"value": value}, now=now,
                       **kwargs)  # fmt: skip


def runner(registry, clock, name="w1") -> JobRunner:
    return JobRunner(registry, SETTINGS, worker_id=name, licensing=LICENCE, clock=clock)


# --- الإدراج و idempotency ---


def test_payload_is_validated_before_enqueue(database):
    registry = registry_with()
    with database.app_conn() as conn:
        with pytest.raises(InvalidPayload):
            enqueue(conn, registry, SETTINGS, TENANT_A, "test.echo", {"value": "x"}, now=T0)
        with pytest.raises(UnknownJobType):
            enqueue(conn, registry, SETTINGS, TENANT_A, "test.missing", {}, now=T0)
    assert jobs(database, "id") == []


def test_idempotency_key_enqueues_once_per_tenant(database):
    registry = registry_with()
    first = put(database, registry, idempotency_key="event-1")
    again = put(database, registry, value=2, idempotency_key="event-1")
    other = put(database, registry, tenant=TENANT_B, idempotency_key="event-1")
    assert first.created and not again.created and other.created
    assert again.job_id == first.job_id != other.job_id
    assert len(jobs(database, "id")) == 2
    clock = Clock()
    with database.app_conn() as conn:
        while runner(registry, clock).run_once(conn):
            pass
    assert sorted(row[2] for row in effects(database)) == [1, 1]


def test_enqueue_joins_the_callers_tenant_transaction(database):
    registry = registry_with()
    with database.app_conn() as conn:
        with pytest.raises(RuntimeError), tenant_scope(conn, TENANT_A):
            enqueue(conn, registry, SETTINGS, TENANT_A, "test.echo", {"value": 1}, now=T0)
            raise RuntimeError("تراجع العملية الأصلية")
    assert jobs(database, "id") == []


# --- التنفيذ والحجز ---


def test_job_runs_once_under_its_tenant(database):
    registry = registry_with()
    job = put(database, registry, value=7)
    future = put(database, registry, value=8, run_at=T0 + timedelta(minutes=5))
    clock = Clock()
    with database.app_conn() as conn:
        result = runner(registry, clock).run_once(conn)
        assert result.outcome == "succeeded" and result.claim.job_id == job.job_id
        assert runner(registry, clock).run_once(conn) is None  # الأخرى لم يحن موعدها
    assert effects(database) == [(TENANT_A, job.job_id, 7, 1)]
    assert jobs(database, "id", "status", "attempts", "claim_token", "lease_until") == [
        (job.job_id, "succeeded", 1, None, None),
        (future.job_id, "queued", 0, None, None),
    ]


def test_concurrent_workers_never_process_a_job_twice(database):
    def slow(ctx, payload):
        record(ctx, payload)
        ctx.conn.execute("SELECT pg_sleep(0.005)")

    registry = registry_with(slow)
    for index in range(60):
        put(database, registry, tenant=(TENANT_A, TENANT_B)[index % 2], value=index)
    clock, barrier, errors = Clock(), threading.Barrier(6), []

    def work(name: str) -> None:
        try:
            with database.app_conn() as conn:
                barrier.wait()
                while runner(registry, clock, name).run_once(conn):
                    pass
        except Exception as exc:  # pragma: no cover - يظهر في التأكيد
            errors.append(exc)

    threads = [threading.Thread(target=work, args=(f"w{i}",)) for i in range(6)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    done = effects(database)
    assert len(done) == 60
    assert len({row[1] for row in done}) == 60
    assert sorted(row[2] for row in done) == list(range(60))
    assert {row for row in jobs(database, "status", "attempts")} == {("succeeded", 1)}


def test_expired_lease_is_reclaimed_and_the_old_claim_is_fenced(database):
    registry = registry_with()
    job = put(database, registry)
    clock = Clock()
    with database.app_conn() as conn_a, database.app_conn() as conn_b:
        worker_a, worker_b = runner(registry, clock, "a"), runner(registry, clock, "b")
        claim_a = worker_a.claim(conn_a)  # ثم "يتجمد" العامل a
        clock.advance(seconds=29)
        assert worker_b.claim(conn_b) is None  # الإيجار ساري
        clock.advance(seconds=1)
        claim_b = worker_b.claim(conn_b)
        assert claim_b.job_id == job.job_id and claim_b.token != claim_a.token
        assert worker_a.execute(conn_a, claim_a).outcome == "lease_lost"
        assert worker_b.execute(conn_b, claim_b).outcome == "succeeded"
    assert [row[3] for row in effects(database)] == [2]
    assert jobs(database, "status", "attempts", "locked_by") == [("succeeded", 2, "b")]


def test_worker_killed_mid_job_is_resumed_by_a_new_worker(database):
    """عامل يُقتل اتصاله أثناء المعالج: آثاره تتراجع، والمهمة تكتمل بعامل جديد بعد الإيجار."""
    started, release, pids = threading.Event(), threading.Event(), []

    def blocking(ctx, payload):
        record(ctx, payload)
        pids.append(ctx.conn.execute("SELECT pg_backend_pid()").fetchone()[0])
        started.set()
        release.wait(10)

    clock = Clock()
    put(database, registry_with())
    doomed = JobWorker(database.app_conn, registry_with(blocking), SETTINGS, licensing=LICENCE,
                       worker_id="doomed",
                       clock=clock)  # fmt: skip
    outcome: list = []
    thread = threading.Thread(target=lambda: outcome.append(doomed.step()))
    thread.start()
    assert started.wait(10)
    with database.owner_conn() as conn:
        conn.execute("SELECT pg_terminate_backend(%s)", (pids[0],))
    release.set()
    thread.join()
    assert outcome == [None]
    assert effects(database) == []
    assert jobs(database, "status", "attempts") == [("running", 1)]

    fresh = JobWorker(
        database.app_conn,
        registry_with(),
        SETTINGS,
        licensing=LICENCE,
        worker_id="fresh",
        clock=clock,
    )
    assert fresh.step() is None  # الإيجار لم ينته بعد
    clock.advance(seconds=SETTINGS.lease_seconds)
    assert fresh.step().outcome == "succeeded"
    fresh.close()
    doomed.close()
    assert [row[3] for row in effects(database)] == [2]
    assert jobs(database, "status", "attempts") == [("succeeded", 2)]


# --- إعادة المحاولة و dead ---


def test_failures_back_off_then_dead_letter_at_max_attempts(database):
    def broken(ctx, payload):
        record(ctx, payload)
        raise RuntimeError("password=secret")

    registry = registry_with(broken)
    put(database, registry)
    clock = Clock()
    with database.app_conn() as conn:
        work = runner(registry, clock)
        assert work.run_once(conn).outcome == "retry"
        assert jobs(database, "status", "attempts", "run_at", "last_error") == [
            ("queued", 1, T0 + timedelta(seconds=10), "RuntimeError")
        ]
        clock.advance(seconds=9)
        assert work.run_once(conn) is None
        clock.advance(seconds=1)
        assert work.run_once(conn).outcome == "retry"
        assert jobs(database, "run_at") == [(clock.now + timedelta(seconds=20),)]
        clock.advance(seconds=20)
        assert work.run_once(conn).outcome == "dead"
        clock.advance(days=1)
        assert work.run_once(conn) is None
    assert jobs(database, "status", "attempts", "finished_at") == [
        ("dead", 3, clock.now - timedelta(days=1))
    ]
    assert effects(database) == []  # آثار المحاولات الفاشلة تراجعت


def test_type_limit_overrides_default_max_attempts(database):
    registry = registry_with(max_attempts=1)
    put(database, registry)
    assert jobs(database, "max_attempts") == [(1,)]


@pytest.mark.parametrize("cause", ["permanent", "unknown_type", "stale_payload"])
def test_permanent_failures_dead_letter_immediately(database, cause):
    def refuse(ctx, payload):
        raise PermanentJobError("مرفوض نهائياً")

    class Strict(BaseModel):
        value: str

    registry = {
        "permanent": registry_with(refuse),
        "unknown_type": Registry(),
        "stale_payload": Registry(),
    }[cause]
    if cause == "stale_payload":
        registry.register("test.echo", Strict, record)
    put(database, registry_with())
    with database.app_conn() as conn:
        assert runner(registry, Clock()).run_once(conn).outcome == "dead"
    ((status, attempts, error),) = jobs(database, "status", "attempts", "last_error")
    assert (status, attempts) == ("dead", 1)
    assert error.split(":")[0] in {"PermanentJobError", "UnknownJobType", "InvalidPayload"}


def test_lease_expiry_after_last_attempt_dead_letters(database):
    registry = registry_with(max_attempts=1)
    put(database, registry)
    clock = Clock()
    with database.app_conn() as conn:
        assert runner(registry, clock, "a").claim(conn) is not None
        clock.advance(seconds=SETTINGS.lease_seconds)
        assert runner(registry, clock, "b").run_once(conn) is None
    assert jobs(database, "status", "last_error", "claim_token") == [
        ("dead", "lease_expired", None)
    ]


# --- العزل والصلاحيات ---


def test_rls_isolates_tenants_and_blocks_unscoped_access(database):
    registry = registry_with()
    put(database, registry, tenant=TENANT_A)
    put(database, registry, tenant=TENANT_B)
    with database.app_conn() as conn:
        assert conn.execute("SELECT count(*) FROM audit.jobs").fetchone()[0] == 0
        with tenant_scope(conn, TENANT_A):
            assert conn.execute("SELECT DISTINCT tenant_id FROM audit.jobs").fetchall() == [
                (TENANT_A,)
            ]
        with pytest.raises(psycopg.errors.InsufficientPrivilege), tenant_scope(conn, TENANT_A):
            conn.execute(
                "INSERT INTO audit.jobs (tenant_id, id, job_type, payload_enc, max_attempts,"
                " run_at, created_at) VALUES (%s, gen_random_uuid(), 'test.echo', %s, 1, now(),"
                " now())",
                (TENANT_B, b"\x01" * 29),
            )


@pytest.mark.parametrize(
    "statement",
    [
        "DELETE FROM audit.jobs",
        "UPDATE audit.jobs SET payload_enc = payload_enc",
        "UPDATE audit.jobs SET tenant_id = gen_random_uuid()",
        "UPDATE audit.job_schedules SET job_type = 'x.y'",
        "DELETE FROM audit.job_schedules",
    ],
)
def test_app_role_cannot_delete_or_rewrite_jobs(database, statement):
    with database.app_conn() as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege), tenant_scope(conn, TENANT_A):
            conn.execute(statement)


# --- الجدولة الدائمة ---


def schedule(database, registry, now=T0, tenant=TENANT_A, name="daily", **kwargs):
    with database.app_conn() as conn:
        return create_schedule(conn, registry, tenant, name=name, job_type="test.echo",
                               payload={"value": 1}, now=now, **kwargs)  # fmt: skip


def fire(database, registry, now) -> int:
    with database.app_conn() as conn:
        return fire_due(conn, registry, SETTINGS, now=now, licensing=LICENCE)


def schedule_row(database, *columns: str) -> tuple:
    with database.owner_conn() as conn:
        return conn.execute(f"SELECT {', '.join(columns)} FROM audit.job_schedules").fetchone()  # noqa: S608


def test_cron_schedule_enqueues_each_slot_once(database):
    registry = registry_with()
    sid = schedule(database, registry, cron="0  6 * * *")
    assert schedule_row(database, "cron", "next_run_at") == ("0 6 * * *", T0 + timedelta(hours=6))
    assert fire(database, registry, T0 + timedelta(hours=5, minutes=59)) == 0
    assert fire(database, registry, T0 + timedelta(hours=6)) == 1
    assert fire(database, registry, T0 + timedelta(hours=6)) == 0
    assert jobs(database, "run_at", "idempotency_key", "schedule_id") == [
        (T0 + timedelta(hours=6), f"schedule:{sid}:2026-01-01T06:00:00+00:00", sid)
    ]
    assert schedule_row(database, "next_run_at", "last_slot_at") == (
        T0 + timedelta(days=1, hours=6),
        T0 + timedelta(hours=6),
    )


def test_schedule_names_are_unique_per_tenant(database):
    registry = registry_with()
    schedule(database, registry, interval_seconds=60)
    schedule(database, registry, interval_seconds=60, tenant=TENANT_B)
    with pytest.raises(psycopg.errors.UniqueViolation):
        schedule(database, registry, interval_seconds=60)


def test_each_slot_is_enqueued_once_across_concurrent_workers(database):
    registry = registry_with()
    for index in range(10):
        schedule(database, registry, name=f"s{index}", interval_seconds=60,
                 tenant=(TENANT_A, TENANT_B)[index % 2])  # fmt: skip
    now = T0 + timedelta(minutes=3)
    barrier, totals, errors = threading.Barrier(8), [], []

    def work() -> None:
        try:
            with database.app_conn() as conn:
                barrier.wait()
                totals.append(fire_due(conn, registry, SETTINGS, now=now, licensing=LICENCE))
        except Exception as exc:  # pragma: no cover - يظهر في التأكيد
            errors.append(exc)

    threads = [threading.Thread(target=work) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    assert sum(totals) == 10  # سياسة latest: موعد واحد لكل جدول
    keys = [row[0] for row in jobs(database, "idempotency_key")]
    assert len(keys) == len(set(keys)) == 10


@pytest.mark.parametrize(
    ("catchup", "expected_minutes"), [("latest", [600]), ("all", [596, 597, 598, 599, 600])]
)
def test_missed_slots_after_downtime_follow_the_catchup_policy(database, catchup, expected_minutes):
    registry = registry_with()
    schedule(database, registry, interval_seconds=60, catchup=catchup)
    downtime_end = T0 + timedelta(minutes=600, seconds=30)
    assert fire(database, registry, downtime_end) == len(expected_minutes)
    assert [row[0] for row in jobs(database, "run_at")] == [
        T0 + timedelta(minutes=m) for m in expected_minutes
    ]
    assert schedule_row(database, "next_run_at") == (T0 + timedelta(minutes=601),)


def test_schedule_resumes_after_worker_restart(database):
    """العامل يتوقف قبل الموعد ويعود بعده بعملية جديدة: الموعد الفائت يُدرج ويُنفذ مرة واحدة."""
    registry = registry_with()
    clock = Clock()
    schedule(database, registry, cron="0 6 * * *")
    before = JobWorker(
        database.app_conn, registry, SETTINGS, licensing=LICENCE, worker_id="before", clock=clock
    )
    assert before.step() is None
    before.close()  # توقف الخادم لحظة الموعد
    clock.advance(hours=30)
    after = JobWorker(
        database.app_conn, registry, SETTINGS, licensing=LICENCE, worker_id="after", clock=clock
    )
    result = after.step()
    assert result.outcome == "succeeded"
    assert after.step() is None
    after.close()
    assert [row[3] for row in effects(database)] == [1]
    assert jobs(database, "run_at", "status") == [(T0 + timedelta(days=1, hours=6), "succeeded")]
    assert schedule_row(database, "next_run_at") == (T0 + timedelta(days=2, hours=6),)


def test_disabled_schedule_does_not_fire_or_catch_up(database):
    registry = registry_with()
    sid = schedule(database, registry, interval_seconds=60)
    with database.app_conn() as conn:
        assert set_schedule_enabled(conn, TENANT_A, sid, False, now=T0)
        assert not set_schedule_enabled(conn, TENANT_B, sid, True, now=T0)  # مستأجر آخر
    assert fire(database, registry, T0 + timedelta(hours=1)) == 0
    with database.app_conn() as conn:
        assert set_schedule_enabled(conn, TENANT_A, sid, True, now=T0 + timedelta(hours=1))
    assert schedule_row(database, "enabled", "next_run_at") == (
        True,
        T0 + timedelta(hours=1, minutes=1),
    )
    assert fire(database, registry, T0 + timedelta(hours=1, minutes=1)) == 1


def test_schedule_for_unregistered_type_advances_without_enqueue(database):
    schedule(database, registry_with(), interval_seconds=60)
    assert fire(database, Registry(), T0 + timedelta(minutes=5)) == 0
    assert jobs(database, "id") == []
    assert schedule_row(database, "next_run_at", "last_slot_at") == (
        T0 + timedelta(minutes=6),
        T0 + timedelta(minutes=5),
    )


def test_schedules_are_isolated_per_tenant(database):
    registry = registry_with()
    schedule(database, registry, interval_seconds=60, tenant=TENANT_B)
    with database.app_conn() as conn, tenant_scope(conn, TENANT_A):
        assert conn.execute("SELECT count(*) FROM audit.job_schedules").fetchone()[0] == 0
    assert fire(database, registry, T0 + timedelta(minutes=1)) == 1
    assert jobs(database, "tenant_id") == [(TENANT_B,)]
