"""T-027 على PostgreSQL حقيقي: الغلاف بعقد ``domain-event`` عند النشر والتوصيل، وإعادة المحاولة
الدورية للتيار المتوقف (C18، DS-10.R003، DS-10.R007، DS-10.R010، Q-120..Q-122). الساعة محقونة."""

from __future__ import annotations

import itertools
import threading
import uuid
from datetime import datetime

import pytest

from app.audit.events import (
    EVENT_PAYLOAD_COLUMN,
    Aggregate,
    BlockedRetry,
    EventRegistry,
    InvalidEnvelope,
    dispatch_in,
    publish,
)
from app.audit.events.retry import inspect
from app.audit.jobs import JobWorker
from app.shared.keyring import encrypt_json
from app.shared.tenancy import tenant_scope
from tests.integration.test_events_pg import (  # noqa: F401 - تجهيزات الجدول والتفريغ
    ACTOR,
    JOBS,
    LICENCE,
    RETRY,
    T0,
    TENANT_A,
    TENANT_B,
    Changed,
    Clock,
    count_events,
    drain,
    effects,
    effects_table,
    emit,
    empty_spine,
    make_bus,
    record,
    worker,
)

LONG_TYPE = "test." + "l" * 100  # يقبله نمط القاعدة، ويرفضه العقد (maxLength 100)


MARK: dict[uuid.UUID, int] = {}


@pytest.fixture(autouse=True)
def audit_mark(database):
    """سجل التدقيق إلحاقي لا يُفرَّغ بين الاختبارات: كل اختبار يقرأ ما كُتب بعد بدايته وحده."""
    with database.owner_conn() as conn:
        for tenant_id in (TENANT_A, TENANT_B):
            MARK[tenant_id] = conn.execute(
                "SELECT coalesce(max(seq), 0) FROM audit.events WHERE tenant_id = %s",
                (tenant_id,),
            ).fetchone()[0]


def audit_rows(database, tenant_id, action):
    with database.owner_conn() as conn:
        return conn.execute(
            "SELECT actor, resource, details FROM audit.events WHERE tenant_id = %s"
            " AND action = %s AND seq > %s ORDER BY seq",
            (tenant_id, action, MARK.get(tenant_id, 0)),
        ).fetchall()


def cursor(database, tenant_id, subscriber="test.recorder"):
    with database.owner_conn() as conn:
        row = conn.execute(
            "SELECT position FROM audit.event_cursors WHERE tenant_id = %s AND subscriber = %s",
            (tenant_id, subscriber),
        ).fetchone()
    return None if row is None else row[0]


def legacy_event(database, tenant_id, event_type, value) -> int:
    """صف قديم كُتب قبل التحقق من الغلاف (بدور التطبيق مباشرة، كما تسمح القاعدة)."""
    event_id = uuid.uuid4()
    with database.app_conn() as conn, tenant_scope(conn, tenant_id):
        seq = conn.execute(
            "SELECT coalesce(max(seq), 0) + 1 FROM audit.domain_events WHERE tenant_id = %s",
            (tenant_id,),
        ).fetchone()[0]
        blob = encrypt_json(conn, tenant_id, EVENT_PAYLOAD_COLUMN, event_id,
                            {"value": value, "note": ""})  # fmt: skip
        conn.execute(
            "INSERT INTO audit.domain_events (tenant_id, seq, id, event_type, schema_version,"
            " aggregate_type, aggregate_id, actor_type, actor_id, occurred_at, payload_enc)"
            " VALUES (%s, %s, %s, %s, 1, 'thing', 'agg-1', 'system', 'legacy', %s, %s)",
            (tenant_id, seq, event_id, event_type, T0, blob),
        )
    return int(seq)


def long_bus():
    events, bus, jobs = make_bus()
    events.define(LONG_TYPE, Changed)
    bus.registry.subscribe("test.long", ["test.changed", LONG_TYPE], record)
    return events, bus, jobs


# --- الغلاف عند النشر (T-027a) ---


@pytest.mark.parametrize(
    ("event_type", "now"),
    [(LONG_TYPE, T0), ("test.changed", datetime(2026, 1, 1))],  # بلا منطقة زمنية
)
def test_publish_refuses_an_envelope_outside_the_contract_and_writes_nothing(
    database, event_type, now
):
    events = EventRegistry()
    events.define("test.changed", Changed)
    events.define(LONG_TYPE, Changed)
    with database.app_conn() as conn, conn.transaction():
        with pytest.raises(InvalidEnvelope):
            publish(conn, events, TENANT_A, event_type, {"value": 1},
                    aggregate=Aggregate("thing", "a"), actor=ACTOR, now=now)  # fmt: skip
        # المعاملة نفسها تبقى صالحة بعد الرفض، والنشر الصحيح بعده يأخذ seq الأول
        ok = publish(conn, events, TENANT_A, "test.changed", {"value": 2},
                     aggregate=Aggregate("thing", "a"), actor=ACTOR, now=T0)  # fmt: skip
    assert ok.seq == 1
    assert count_events(database) == 1


# --- الغلاف عند التوصيل: دفاع في العمق (T-027a) ---


def test_an_invalid_stored_envelope_is_dead_lettered_once_and_never_delivered(database):
    events, bus, jobs = long_bus()
    emit(database, events, TENANT_A, 1)
    bad = legacy_event(database, TENANT_A, LONG_TYPE, 99)
    emit(database, events, TENANT_A, 2)
    drain(worker(database, bus, jobs, Clock()))

    long_effects = effects(database, TENANT_A)
    assert sorted(r[3] for r in long_effects) == [1, 1, 2, 2]  # المشتركان، بلا 99
    assert 99 not in {r[3] for r in long_effects}
    assert cursor(database, TENANT_A, "test.long") == bad + 1
    rows = audit_rows(database, TENANT_A, "event.delivery_dead_lettered")
    assert len(rows) == 1
    actor, resource, details = rows[0]
    assert actor == {"type": "system", "id": "audit.events"}
    assert resource == {"type": "event_stream", "id": "test.long"}
    assert details["reason"] == "invalid_envelope" and details["fields"] == ["/type"]
    assert details["seq"] == bad and details["subscriber"] == "test.long"
    assert "payload" not in details and 99 not in details.values()
    with database.owner_conn() as conn:
        inboxed = conn.execute(
            "SELECT count(*) FROM audit.event_inbox WHERE seq = %s", (bad,)
        ).fetchone()[0]
    assert inboxed == 0
    assert audit_rows(database, TENANT_B, "event.delivery_dead_lettered") == []


# --- إعادة المحاولة الدورية للتيار المتوقف (T-027b) ---


def retry_worker(database, bus, jobs, clock, *, retry=None) -> JobWorker:
    ticks = itertools.count()
    retry = retry or BlockedRetry(bus, jobs, JOBS, monotonic=lambda: float(next(ticks)))
    return JobWorker(database.app_conn, jobs, JOBS, licensing=LICENCE, clock=clock,
                     worker_id=f"r-{uuid.uuid4().hex[:6]}",
                     pre_steps=[dispatch_in(bus, jobs, JOBS), retry.step])  # fmt: skip


def until_dead(job_worker, clock) -> None:
    """جولة توصيل كاملة: المحاولات الثلاث بتراجع الطابور (10 ث ثم 20 ث) حتى ``dead``."""
    drain(job_worker)
    clock.advance(seconds=JOBS.backoff_base_seconds)
    drain(job_worker)
    clock.advance(seconds=JOBS.backoff_base_seconds * 2)
    drain(job_worker)


def deliver_jobs(database, tenant_id) -> list[tuple]:
    with database.owner_conn() as conn:
        return conn.execute(
            "SELECT idempotency_key, status FROM audit.jobs WHERE tenant_id = %s"
            " AND job_type = 'events.deliver' ORDER BY created_at, idempotency_key",
            (tenant_id,),
        ).fetchall()


def poisoned(broken: dict):
    def handler(ctx, event) -> None:
        record(ctx, event)
        if event.payload.value == 2 and broken["on"]:
            raise RuntimeError("النظام المرتبط معطل")

    return handler


def test_a_blocked_stream_is_retried_without_a_new_event_and_recovers_in_order(database):
    broken = {"on": True}
    events, bus, jobs = make_bus(poisoned(broken))
    for i in range(5):
        emit(database, events, TENANT_A, i)
    clock = Clock()
    job_worker = retry_worker(database, bus, jobs, clock)
    until_dead(job_worker, clock)
    assert [s for _, s in deliver_jobs(database, TENANT_A)] == ["dead"]
    assert effects(database) == []

    broken["on"] = False  # أُصلح النظام المرتبط؛ لا حدث جديد
    clock.advance(seconds=RETRY["retry_backoff_base_seconds"] - 1)
    drain(job_worker)
    assert effects(database) == []  # قبل موعد الجولة: لا إعادة
    clock.advance(seconds=1)
    drain(job_worker)
    assert [row[3] for row in effects(database)] == [0, 1, 2, 3, 4]
    assert cursor(database, TENANT_A) == 5
    keys = deliver_jobs(database, TENANT_A)
    assert keys[-1] == ("events:test.recorder:0:5:retry:1", "succeeded")
    assert count_events(database) == 5
    assert len(audit_rows(database, TENANT_A, "job.dead_lettered")) == 1


def test_retry_rounds_back_off_exponentially_and_each_failed_round_is_audited(database):
    events, bus, jobs = make_bus(poisoned({"on": True}))
    for i in range(3):
        emit(database, events, TENANT_A, i)
    clock = Clock()
    job_worker = retry_worker(database, bus, jobs, clock)
    until_dead(job_worker, clock)  # الجولة 0 (الموزع)
    clock.advance(seconds=100)
    until_dead(job_worker, clock)  # الجولة 1 بعد 100 ث
    clock.advance(seconds=100)
    drain(job_worker)
    assert len(deliver_jobs(database, TENANT_A)) == 2  # الجولة 2 تحتاج 200 ث
    clock.advance(seconds=100)
    until_dead(job_worker, clock)
    clock.advance(seconds=400)
    until_dead(job_worker, clock)  # السقف 400 ث
    assert [k for k, _ in deliver_jobs(database, TENANT_A)] == [
        "events:test.recorder:0:3:0", "events:test.recorder:0:3:retry:1",
        "events:test.recorder:0:3:retry:2", "events:test.recorder:0:3:retry:3",
    ]  # fmt: skip
    assert len(audit_rows(database, TENANT_A, "job.dead_lettered")) == 4
    assert effects(database) == []


def test_concurrent_retry_steps_enqueue_one_job_per_round(database):
    events, bus, jobs = make_bus(poisoned({"on": True}))
    emit(database, events, TENANT_A, 2)
    clock = Clock()
    until_dead(worker(database, bus, jobs, clock), clock)
    clock.advance(seconds=100)
    steps = [BlockedRetry(bus, jobs, JOBS).step for _ in range(4)]
    results: list[int] = []

    def run(step) -> None:
        with database.app_conn() as conn:
            results.append(step(conn, clock.now))

    threads = [threading.Thread(target=run, args=(s,)) for s in steps]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sum(results) == 1
    assert [s for _, s in deliver_jobs(database, TENANT_A)] == ["dead", "queued"]


def test_retry_touches_only_the_blocked_tenant_stream(database):
    def only_a(ctx, event) -> None:
        record(ctx, event)
        if ctx.tenant_id == TENANT_A:
            raise RuntimeError("معطل لـ A وحده")

    events, bus, jobs = make_bus(only_a)
    emit(database, events, TENANT_A, 1)
    emit(database, events, TENANT_B, 1)
    clock = Clock()
    job_worker = retry_worker(database, bus, jobs, clock)
    until_dead(job_worker, clock)
    clock.advance(seconds=100)
    drain(job_worker)
    assert [row[3] for row in effects(database, TENANT_B)] == [1]
    assert [k for k, _ in deliver_jobs(database, TENANT_B)] == ["events:test.recorder:0:1:0"]
    assert len(deliver_jobs(database, TENANT_A)) == 2
    with database.app_conn() as conn, tenant_scope(conn, TENANT_B):
        assert inspect(conn, TENANT_B, "test.recorder", 1, 1) is None


def test_a_stream_with_a_live_job_or_a_new_event_is_not_retried(database):
    events, bus, jobs = make_bus(poisoned({"on": True}))
    emit(database, events, TENANT_A, 2)
    clock = Clock()
    job_worker = retry_worker(database, bus, jobs, clock)
    drain(job_worker)  # المحاولة الأولى فشلت: المهمة queued بتراجع
    with database.app_conn() as conn, tenant_scope(conn, TENANT_A):
        assert inspect(conn, TENANT_A, "test.recorder", 0, 1) is None
    clock.advance(seconds=10)
    drain(job_worker)
    clock.advance(seconds=20)
    drain(job_worker)
    emit(database, events, TENANT_A, 3)  # حدث جديد: الموزع يعيد التيار لا الإعادة
    drain(job_worker)
    assert [k for k, _ in deliver_jobs(database, TENANT_A)] == [
        "events:test.recorder:0:1:0", "events:test.recorder:0:2:0",
    ]  # fmt: skip
