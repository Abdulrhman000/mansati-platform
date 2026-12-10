"""Q-191 / Q-207: الحجز يأخذ مهمة واحدة لكل استدعاء أياً كانت خطة المخطِّط (T-026b؛ C13، DS-10.R004).

**السبب الجذري:** ``audit.jobs_claim`` كتب الحجز ``UPDATE audit.jobs j ... FROM (SELECT ... LIMIT 1
FOR UPDATE SKIP LOCKED) c``. إن حلّل autovacuum الجدول وهو فارغ (بعد ``DELETE`` تفريغ الطابور بين
الاختبارات) قدّر المخطِّط ``j`` بصف واحد فجعله الحلقة الخارجية، وأعاد مسح الاستعلام الفرعي لكل صف
منها. الصف المحدَّث في الأمر نفسه يُتخطى عند إعادة القفل (SKIP LOCKED)، فيعيد الاستعلام الفرعي المهمة
التالية، فيحجز الاستدعاء الواحد مهمتين أو أكثر. ``JobRunner.claim`` يأخذ الأولى (``fetchone``)،
والباقية تبقى ``running`` برمز حجز لا يعرفه أحد وإيجار بعد الساعة المحقونة:
"مهمة واحدة من أربع تُحجز".
نادر لأنه يتوقف على توقيت autovacuum في التشغيل البارد الطويل.

**الإصلاح (migrations/0027):** المرشح في CTE بـ ``MATERIALIZED`` يُحسب مرة واحدة.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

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
    registry_with,
    runner,
)


def analyze_empty_queue(database) -> None:
    """ما يفعله autovacuum بعد تفريغ الطابور بين الاختبارات: جدول له صفحات وإحصاؤه صفر صف."""
    registry = registry_with()
    for index in range(20):
        put(database, registry, value=index)
    with database.owner_conn() as conn:
        conn.execute("DELETE FROM audit.jobs")
        conn.execute("ANALYZE audit.jobs")
        stats = conn.execute(
            "SELECT reltuples, relpages FROM pg_class WHERE oid = 'audit.jobs'::regclass"
        ).fetchone()
    assert stats[0] == 0 and stats[1] > 0


def claim_rows(database, now=T0) -> list[tuple]:
    with database.app_conn() as conn:
        return conn.execute(
            "SELECT tenant_id, id, claim_token FROM audit.jobs_claim(%s, %s, %s)",
            ("probe", now, SETTINGS.lease_seconds),
        ).fetchall()


@pytest.mark.parametrize("count", [2, 4, 9])
def test_one_claim_takes_exactly_one_job_even_with_empty_table_statistics(database, count):
    registry = registry_with()
    analyze_empty_queue(database)
    for index in range(count):
        put(database, registry, tenant=(TENANT_A, TENANT_B)[index % 2], value=index)
    for taken in range(1, count + 1):
        assert len(claim_rows(database)) == 1
        statuses = [row[0] for row in jobs(database, "status")]
        assert statuses.count("running") == taken
    assert claim_rows(database) == []


def test_a_drain_after_empty_statistics_runs_every_job_once(database):
    registry = registry_with()
    analyze_empty_queue(database)
    for index in range(4):
        put(database, registry, value=index)
    clock = Clock()
    with database.app_conn() as conn:
        work = runner(registry, clock)
        outcomes = []
        while (result := work.run_once(conn)) is not None:
            outcomes.append(result.outcome)
    assert outcomes == ["succeeded"] * 4
    assert sorted(row[2] for row in effects(database)) == [0, 1, 2, 3]
    assert set(jobs(database, "status", "locked_by")) == {("succeeded", "w1")}


def test_expired_running_jobs_are_also_reclaimed_one_at_a_time(database):
    registry = registry_with()
    analyze_empty_queue(database)
    for index in range(3):
        put(database, registry, value=index)
    for _ in range(3):
        assert len(claim_rows(database)) == 1
    later = T0 + timedelta(seconds=SETTINGS.lease_seconds)
    for _ in range(3):
        assert len(claim_rows(database, later)) == 1
    assert claim_rows(database, later) == []
    assert {row[0] for row in jobs(database, "attempts")} == {2}


def test_failure_capture_shows_jobs_lock_holders_and_live_threads(database):
    """التقاط الفشل (``tests/jobs_diagnostics.py``): صف المهمة، وحاجز قفلها، وخيط حي."""
    import threading

    from tests.jobs_diagnostics import capture

    put(database, registry_with(), value=1)
    stop = threading.Event()
    holder = threading.Thread(target=stop.wait, name="q207-leaked-worker", daemon=True)
    holder.start()
    with database.owner_conn() as locker:
        locker.autocommit = False
        locker.execute("SELECT id FROM audit.jobs FOR UPDATE")
        try:
            sections = dict(capture(database.owner_conn))
        finally:
            locker.rollback()
            stop.set()
            holder.join()
    assert "'test.echo', 'queued'" in sections["Q-207 audit.jobs"]
    locks = sections["Q-207 pg_locks + pg_stat_activity"]
    assert "audit.jobs" in locks and "RowShareLock" in locks and "idle in transaction" in locks
    assert "q207-leaked-worker" in sections["Q-207 live Python threads"]
    broken = capture(lambda: (_ for _ in ()).throw(RuntimeError("down")))
    assert all("RuntimeError" in text for title, text in broken if "threads" not in title)
