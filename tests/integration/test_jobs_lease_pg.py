"""T-024 على PostgreSQL حقيقي: تمديد الإيجار للمعالجات الطويلة مع بقاء fencing (Q-70، DS-10.R007)،
وحدث ``job.dead_lettered`` مرة واحدة لكل انتقال إلى dead (Q-73، DS-10.R031)."""

from __future__ import annotations

import threading
from dataclasses import replace
from datetime import timedelta

import pytest

from app.audit.api import check_chain
from app.audit.jobs import JobContext, LeaseLost, PermanentJobError
from tests.integration.test_jobs_pg import (  # noqa: F401 - مثبتات الوحدة: الجدول وتفريغ الطابور
    SETTINGS,
    T0,
    TENANT_A,
    TENANT_B,
    Clock,
    effects,
    effects_table,
    empty_queue,
    jobs,
    put,
    record,
    registry_with,
    runner,
)

LEASE = SETTINGS.lease_seconds  # 30
MAX_LEASE = SETTINGS.max_lease_seconds  # 90


def dead_events(database, tenant=None) -> list[tuple]:
    with database.owner_conn() as conn:
        return conn.execute(
            "SELECT tenant_id, resource->>'id', actor->>'id', details FROM audit.events"
            " WHERE action = 'job.dead_lettered' AND (%s::uuid IS NULL OR tenant_id = %s)"
            " ORDER BY occurred_at, seq",
            (tenant, tenant),
        ).fetchall()


@pytest.fixture(autouse=True)
def no_dead_events(database):
    """السجل إلحاقي لا يُفرَّغ: يُعدّ ما يُكتب بعد بداية الاختبار فقط."""
    return {row[1] for row in dead_events(database)}


def new_dead_events(database, before) -> list[tuple]:
    return [row for row in dead_events(database) if row[1] not in before]


# --- تمديد الإيجار ---


def test_extending_the_lease_keeps_a_long_job(database):
    clock = Clock()
    leases = []

    def long_job(ctx, payload):
        for _ in range(3):
            clock.advance(seconds=LEASE - 5)
            leases.append(ctx.extend_lease())
        record(ctx, payload)

    registry = registry_with(long_job)
    job = put(database, registry)
    with database.app_conn() as conn, database.app_conn() as other:
        result = runner(registry, clock).run_once(conn)
        assert runner(registry, clock, "w2").run_once(other) is None
    assert result.outcome == "succeeded"
    # 25+30 و 50+30، ثم 75+30 يتجاوز السقف 90 فيُقص إليه
    assert leases == [T0 + timedelta(seconds=s) for s in (55, 80, MAX_LEASE)]
    assert effects(database) == [(TENANT_A, job.job_id, 1, 1)]
    assert jobs(database, "status", "attempts") == [("succeeded", 1)]


def test_a_handler_that_outlives_its_lease_without_extending_loses_the_claim(database):
    clock = Clock()

    def slow(ctx, payload):
        record(ctx, payload)
        clock.advance(seconds=LEASE)

    put(database, registry_with())
    with database.app_conn() as conn:
        assert runner(registry_with(slow), clock).run_once(conn).outcome == "lease_lost"
        assert effects(database) == []  # آثاره تراجعت
        assert jobs(database, "status", "attempts") == [("running", 1)]
        assert runner(registry_with(), clock, "w2").run_once(conn).outcome == "succeeded"
    assert [row[3] for row in effects(database)] == [2]


@pytest.mark.parametrize("swallow", [False, True])
def test_extension_after_the_lease_is_lost_fails_with_lease_lost(database, swallow):
    clock, raised = Clock(), []

    def late(ctx, payload):
        record(ctx, payload)
        clock.advance(seconds=LEASE + 1)
        try:
            ctx.extend_lease()
        except LeaseLost as exc:
            raised.append(exc)
            if not swallow:
                raise

    put(database, registry_with())
    with database.app_conn() as conn:
        assert runner(registry_with(late), clock).run_once(conn).outcome == "lease_lost"
    assert len(raised) == 1
    assert effects(database) == []
    assert jobs(database, "status", "attempts") == [("running", 1)]


def test_extension_is_capped_by_the_maximum_total_lease(database):
    clock, leases, raised = Clock(), [], []

    def endless(ctx, payload):
        try:
            while True:
                clock.advance(seconds=LEASE - 1)
                leases.append(ctx.extend_lease())
        except LeaseLost:
            raised.append(clock.now)
            raise

    put(database, registry_with())
    with database.app_conn() as conn:
        assert runner(registry_with(endless), clock).run_once(conn).outcome == "lease_lost"
    assert max(leases) == T0 + timedelta(seconds=MAX_LEASE)
    assert raised and raised[0] >= T0 + timedelta(seconds=MAX_LEASE)


def test_extension_is_fenced_by_the_claim_token(database):
    clock = Clock()
    job = put(database, registry_with())
    with database.app_conn() as conn_a, database.app_conn() as conn_b:
        worker_a, worker_b = (
            runner(registry_with(), clock, "a"),
            runner(registry_with(), clock, "b"),
        )
        claim_a = worker_a.claim(conn_a)
        clock.advance(seconds=LEASE)
        claim_b = worker_b.claim(conn_b)  # حجز أحدث بعد انتهاء إيجار a
        assert claim_b.job_id == job.job_id
        with conn_a.transaction(), pytest.raises(LeaseLost):
            worker_a._extend_lease(conn_a, claim_a)
        assert worker_b.execute(conn_b, claim_b).outcome == "succeeded"


def test_context_without_a_claim_cannot_extend():
    ctx = JobContext(None, TENANT_A, TENANT_B, "test.echo", 1, T0)
    with pytest.raises(LeaseLost):
        ctx.extend_lease()


# --- job.dead_lettered مرة واحدة ---


def test_dead_letter_after_max_attempts_is_audited_once(database, no_dead_events):
    def broken(ctx, payload):
        raise RuntimeError("password=secret")

    registry = registry_with(broken)
    job = put(database, registry)
    clock = Clock()
    with database.app_conn() as conn:
        work = runner(registry, clock)
        outcomes = []
        for expected in (0, 0, 1):
            outcomes.append(work.run_once(conn).outcome)
            assert len(new_dead_events(database, no_dead_events)) == expected
            clock.advance(hours=1)
        assert work.run_once(conn) is None
    assert outcomes == ["retry", "retry", "dead"]
    ((tenant, resource_id, actor, details),) = new_dead_events(database, no_dead_events)
    assert (tenant, resource_id, actor) == (TENANT_A, str(job.job_id), "audit.jobs")
    assert details == {"job_type": "test.echo", "attempts": 3, "max_attempts": 3,
                       "reason": "RuntimeError"}  # fmt: skip
    assert "secret" not in str(details)


def test_permanent_failure_is_audited_once(database, no_dead_events):
    def refuse(ctx, payload):
        raise PermanentJobError("مرفوض")

    job = put(database, registry_with(), tenant=TENANT_B)
    with database.app_conn() as conn:
        assert runner(registry_with(refuse), Clock()).run_once(conn).outcome == "dead"
        assert runner(registry_with(refuse), Clock()).run_once(conn) is None
    events = new_dead_events(database, no_dead_events)
    assert [(e[0], e[1], e[3]["reason"]) for e in events] == [
        (TENANT_B, str(job.job_id), "PermanentJobError")
    ]
    assert str(job.job_id) not in {e[1] for e in dead_events(database, TENANT_A)}


def test_lease_expiry_on_the_last_attempt_is_reaped_and_audited_once(database, no_dead_events):
    registry = registry_with(max_attempts=1)
    job = put(database, registry)
    clock = Clock()
    with database.app_conn() as conn:
        assert runner(registry, clock, "dying").claim(conn) is not None
        clock.advance(seconds=LEASE - 1)
        assert runner(registry, clock, "early").reap(conn) == 0
        clock.advance(seconds=1)
    barrier, counts, errors = threading.Barrier(4), [], []

    def reap() -> None:
        try:
            with database.app_conn() as conn:
                barrier.wait()
                counts.append(runner(registry, clock, "reaper").reap(conn))
        except Exception as exc:  # pragma: no cover - يظهر في التأكيد
            errors.append(exc)

    threads = [threading.Thread(target=reap) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == [] and sum(counts) == 1
    with database.app_conn() as conn:
        assert runner(registry, clock).run_once(conn) is None
    assert jobs(database, "status", "last_error", "attempts") == [("dead", "lease_expired", 1)]
    ((_, resource_id, _, details),) = new_dead_events(database, no_dead_events)
    assert resource_id == str(job.job_id) and details["reason"] == "lease_expired"
    with database.app_scope(TENANT_A) as conn:
        assert check_chain(conn, TENANT_A).intact


def test_success_and_retry_write_no_dead_letter_event(database, no_dead_events):
    attempts = []

    def flaky(ctx, payload):
        attempts.append(ctx.attempt)
        if ctx.attempt == 1:
            raise RuntimeError("مؤقت")

    registry = registry_with(flaky)
    put(database, registry)
    clock = Clock()
    with database.app_conn() as conn:
        assert runner(registry, clock).run_once(conn).outcome == "retry"
        clock.advance(minutes=1)
        assert runner(registry, clock).run_once(conn).outcome == "succeeded"
    assert attempts == [1, 2]
    assert new_dead_events(database, no_dead_events) == []


# --- أثر الموت على صاحب المهمة (T-118) ---


def dying(on_dead, handler=None):
    def boom(ctx, payload):
        raise RuntimeError("sensitive-detail")

    registry = registry_with(handler or boom, max_attempts=1)
    name = registry.names()[0]
    registry._types[name] = replace(registry.get(name), on_dead=on_dead)
    return registry


def test_on_dead_gets_the_payload_in_the_death_transaction(database):
    seen = []
    registry = dying(lambda dead: seen.append((dead.tenant_id, dead.job_id, dict(dead.payload))))
    job = put(database, registry)
    with database.app_conn() as conn:
        assert runner(registry, Clock()).run_once(conn).outcome == "dead"
        assert runner(registry, Clock()).run_once(conn) is None
    assert seen == [(TENANT_A, job.job_id, seen[0][2])] and seen[0][2]


def test_on_dead_runs_when_the_lease_of_the_last_attempt_expires(database):
    seen = []
    registry, clock = dying(lambda dead: seen.append(dead.job_id)), Clock()
    job = put(database, registry)
    with database.app_conn() as conn:
        runner(registry, clock, "dying").claim(conn)
        clock.advance(seconds=LEASE)
        assert runner(registry, clock, "reaper").reap(conn) == 1
    assert seen == [job.job_id]


def test_a_failing_on_dead_is_logged_and_the_job_still_dies(database, no_dead_events, caplog):
    def broken(dead):
        dead.conn.execute("SELECT 1 / 0")

    registry = dying(broken)
    put(database, registry)
    with database.app_conn() as conn:
        assert runner(registry, Clock()).run_once(conn).outcome == "dead"
    assert jobs(database, "status") == [("dead",)]
    assert len(new_dead_events(database, no_dead_events)) == 1
    assert "DivisionByZero" in caplog.text and "RuntimeError" in caplog.text
    assert "sensitive-detail" not in caplog.text
