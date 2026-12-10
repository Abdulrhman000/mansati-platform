"""T-013 على PostgreSQL حقيقي: Outbox في معاملة الكتابة، والتوصيل بالترتيب مرة على الأقل بأثر
واحد، والسقوط بين التوصيل والإثبات، والموزعون المتزامنون، وعزل المستأجرين، وتشفير الحمولة
(C18، DS-10.R003، DS-10.R007، DS-10.R010، DS-10.R031). الساعة محقونة في كل اختبار."""

from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from pydantic import BaseModel, ConfigDict

from app.audit.api import Actor
from app.audit.events import (
    DELIVER_JOB,
    EVENT_PAYLOAD_COLUMN,
    Aggregate,
    DeliverPayload,
    EventBus,
    EventError,
    EventRegistry,
    EventSettings,
    InvalidEventPayload,
    UnknownEventType,
    dispatch_in,
    publish,
)
from app.audit.jobs import JobSettings, JobWorker, Registry, enqueue
from app.shared.crypto import CryptoError
from app.shared.keyring import decrypt_json
from app.shared.tenancy import tenant_scope
from tests.licensing_helpers import StaticLicence

LICENCE = StaticLicence()

T0 = datetime(2026, 1, 1, tzinfo=UTC)
JOBS = JobSettings(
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
# إعادة التيار المتوقف (T-027b): الفحص كل دورة، ثم 100 ث تتضاعف حتى 400 ث
RETRY = {"retry_interval_seconds": 0.001, "retry_backoff_base_seconds": 100,
         "retry_backoff_max_seconds": 400}  # fmt: skip
TENANT_A = uuid.uuid4()
TENANT_B = uuid.uuid4()
ACTOR = Actor(type="user", id=str(uuid.uuid4()))
PRIVATE_NOTE = "ملاحظة-سرية-لا-تُخزن-صريحة"


class Clock:
    def __init__(self, now: datetime = T0) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


class Changed(BaseModel):
    model_config = ConfigDict(extra="forbid")
    value: int
    note: str = ""


def record(ctx, event) -> None:
    """أثر المشترك في القاعدة داخل معاملة التوصيل، مع ما يراه تحت RLS."""
    assert event.tenant_id == ctx.tenant_id
    seen = ctx.conn.execute("SELECT DISTINCT tenant_id FROM audit.domain_events").fetchall()
    assert {row[0] for row in seen} == {ctx.tenant_id}
    ctx.conn.execute(
        "INSERT INTO audit.test_event_effects (tenant_id, subscriber, event_id, seq, aggregate_id,"
        " value) VALUES (%s, %s, %s, %s, %s, %s)",
        (ctx.tenant_id, ctx.subscriber, event.id, event.seq, event.aggregate.id,
         event.payload.value),
    )  # fmt: skip


def make_bus(handler=record, *, deliver_batch: int = 100, extra=()):
    events = EventRegistry()
    events.define("test.changed", Changed)
    events.define("test.other", Changed)
    events.subscribe("test.recorder", ["test.changed"], handler)
    for name, types, fn in extra:
        events.subscribe(name, types, fn)
    bus = EventBus(events, EventSettings(deliver_batch=deliver_batch, dispatch_batch=100, **RETRY))
    jobs = Registry()
    bus.install(jobs)
    return events, bus, jobs


def worker(database, bus, jobs, clock) -> JobWorker:
    return JobWorker(database.app_conn, jobs, JOBS, licensing=LICENCE,
                     worker_id=f"w-{uuid.uuid4().hex[:6]}",
                     clock=clock, pre_steps=[dispatch_in(bus, jobs, JOBS)])  # fmt: skip


def drain(job_worker: JobWorker, limit: int = 500) -> int:
    for count in range(limit):
        if job_worker.step() is None:
            return count
    raise AssertionError("الطابور لم يفرغ")


def emit(database, events, tenant_id, value, *, aggregate="agg-1", event_type="test.changed",
         note=""):  # fmt: skip
    with database.app_conn() as conn, conn.transaction():
        return publish(conn, events, tenant_id, event_type, {"value": value, "note": note},
                       aggregate=Aggregate("thing", aggregate), actor=ACTOR, now=T0)  # fmt: skip


def effects(database, tenant_id=None) -> list[tuple]:
    with database.owner_conn() as conn:
        query = "SELECT tenant_id, seq, aggregate_id, value FROM audit.test_event_effects"
        if tenant_id is None:
            return conn.execute(query + " ORDER BY n").fetchall()
        return conn.execute(query + " WHERE tenant_id = %s ORDER BY n", (tenant_id,)).fetchall()


@pytest.fixture(scope="module", autouse=True)
def effects_table(database):
    with database.owner_conn() as conn:
        for tenant_id in (TENANT_A, TENANT_B):
            conn.execute(
                "INSERT INTO identity.tenants (id, slug, name) VALUES (%s, %s, 'أحداث')"
                " ON CONFLICT (id) DO NOTHING",
                (tenant_id, f"events-{tenant_id.hex[:12]}"),
            )
        conn.execute(
            "CREATE TABLE audit.test_event_effects (n bigserial, tenant_id uuid NOT NULL,"
            " subscriber text NOT NULL, event_id uuid NOT NULL, seq bigint NOT NULL,"
            " aggregate_id text NOT NULL, value integer NOT NULL);"
            "ALTER TABLE audit.test_event_effects ENABLE ROW LEVEL SECURITY;"
            "ALTER TABLE audit.test_event_effects FORCE ROW LEVEL SECURITY;"
            "CREATE POLICY t ON audit.test_event_effects"
            " USING (tenant_id = identity.current_tenant())"
            " WITH CHECK (tenant_id = identity.current_tenant());"
            "GRANT SELECT, INSERT ON audit.test_event_effects TO mansati_app;"
            "GRANT USAGE ON SEQUENCE audit.test_event_effects_n_seq TO mansati_app"
        )
    yield
    with database.owner_conn() as conn:
        conn.execute("DROP TABLE audit.test_event_effects")


@pytest.fixture(autouse=True)
def empty_spine(database):
    with database.owner_conn() as conn:
        conn.execute(
            "DELETE FROM audit.event_inbox; DELETE FROM audit.event_cursors;"
            "DELETE FROM audit.domain_events; DELETE FROM audit.jobs;"
            "DELETE FROM audit.test_event_effects"
        )


def count_events(database) -> int:
    with database.owner_conn() as conn:
        return conn.execute("SELECT count(*) FROM audit.domain_events").fetchone()[0]


# --- الذرية: لا حدث بلا معاملة، ولا معاملة تُفقد حدثها ---


def test_rollback_leaves_no_event_and_commit_leaves_exactly_one(database):
    events, _, _ = make_bus()

    class Boom(Exception):
        pass

    with pytest.raises(Boom), database.app_conn() as conn, tenant_scope(conn, TENANT_A):
        conn.execute(
            "INSERT INTO audit.test_event_effects (tenant_id, subscriber, event_id, seq,"
            " aggregate_id, value) VALUES (%s, 'domain', %s, 0, 'x', 1)",
            (TENANT_A, uuid.uuid4()),
        )
        publish(conn, events, TENANT_A, "test.changed", {"value": 1},
                aggregate=Aggregate("thing", "x"), actor=ACTOR, now=T0)  # fmt: skip
        raise Boom
    assert count_events(database) == 0
    assert effects(database) == []

    with database.app_conn() as conn, tenant_scope(conn, TENANT_A):
        conn.execute(
            "INSERT INTO audit.test_event_effects (tenant_id, subscriber, event_id, seq,"
            " aggregate_id, value) VALUES (%s, 'domain', %s, 0, 'x', 1)",
            (TENANT_A, uuid.uuid4()),
        )
        published = publish(conn, events, TENANT_A, "test.changed", {"value": 1},
                             aggregate=Aggregate("thing", "x"), actor=ACTOR, now=T0)  # fmt: skip
    assert count_events(database) == 1
    assert published.seq == 1
    assert len(effects(database)) == 1


def test_publish_outside_a_transaction_is_refused(database):
    events, _, _ = make_bus()
    with database.app_conn() as conn, pytest.raises(EventError):
        publish(conn, events, TENANT_A, "test.changed", {"value": 1},
                aggregate=Aggregate("thing", "x"), actor=ACTOR, now=T0)  # fmt: skip
    assert count_events(database) == 0


def test_publish_for_another_tenant_inside_a_tenant_scope_is_refused(database):
    events, _, _ = make_bus()
    with database.app_conn() as conn, tenant_scope(conn, TENANT_A), pytest.raises(EventError):
        publish(conn, events, TENANT_B, "test.changed", {"value": 1},
                aggregate=Aggregate("thing", "x"), actor=ACTOR, now=T0)  # fmt: skip
    assert count_events(database) == 0


def test_seq_is_per_tenant_and_gap_free(database):
    events, _, _ = make_bus()
    seqs_a = [emit(database, events, TENANT_A, i).seq for i in range(3)]
    seqs_b = [emit(database, events, TENANT_B, i).seq for i in range(2)]
    assert seqs_a == [1, 2, 3]
    assert seqs_b == [1, 2]


def test_concurrent_publishers_get_commit_ordered_seq(database):
    events, _, _ = make_bus()
    errors: list[BaseException] = []

    def publisher(offset: int) -> None:
        try:
            for i in range(10):
                emit(database, events, TENANT_A, offset + i, aggregate=f"agg-{offset}")
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=publisher, args=(k * 100,)) for k in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    with database.owner_conn() as conn:
        seqs = [r[0] for r in conn.execute("SELECT seq FROM audit.domain_events ORDER BY seq")]
    assert seqs == list(range(1, 41))


# --- الحمولة: مشفرة بمفتاح المستأجر، ومُتحقق منها بنموذج نوعها ---


def test_payload_is_encrypted_with_the_tenant_key_and_bound_to_the_event(database):
    events, _, _ = make_bus()
    first = emit(database, events, TENANT_A, 7, note=PRIVATE_NOTE)
    second = emit(database, events, TENANT_A, 8)
    with database.owner_conn() as conn:
        columns = {
            r[0]
            for r in conn.execute(
                "SELECT column_name FROM information_schema.columns"
                " WHERE table_schema = 'audit' AND table_name = 'domain_events'"
            )
        }
        blob = conn.execute(
            "SELECT payload_enc FROM audit.domain_events WHERE id = %s", (first.id,)
        ).fetchone()[0]
    assert "payload" not in columns
    assert PRIVATE_NOTE.encode() not in bytes(blob)
    with database.app_scope(TENANT_A) as conn:
        assert decrypt_json(conn, TENANT_A, EVENT_PAYLOAD_COLUMN, first.id, blob) == {
            "value": 7,
            "note": PRIVATE_NOTE,
        }
        with pytest.raises(CryptoError):  # نص منسوخ إلى حدث آخر لا يُفك
            decrypt_json(conn, TENANT_A, EVENT_PAYLOAD_COLUMN, second.id, blob)
    with database.app_scope(TENANT_B) as conn, pytest.raises(CryptoError):
        decrypt_json(conn, TENANT_B, EVENT_PAYLOAD_COLUMN, first.id, blob)


def test_invalid_payload_and_unknown_type_are_rejected_before_writing(database):
    events, _, _ = make_bus()
    with database.app_scope(TENANT_A) as conn:
        with pytest.raises(InvalidEventPayload):
            publish(conn, events, TENANT_A, "test.changed", {"value": 1, "body": "x"},
                    aggregate=Aggregate("thing", "x"), actor=ACTOR, now=T0)  # fmt: skip
        with pytest.raises(UnknownEventType):
            publish(conn, events, TENANT_A, "test.missing", {"value": 1},
                    aggregate=Aggregate("thing", "x"), actor=ACTOR, now=T0)  # fmt: skip
    assert count_events(database) == 0


def test_events_are_append_only_for_the_app_role(database):
    events, _, _ = make_bus()
    emit(database, events, TENANT_A, 1)
    for statement in (
        "UPDATE audit.domain_events SET event_type = 'test.other'",
        "DELETE FROM audit.domain_events",
        "DELETE FROM audit.event_inbox",
    ):
        with database.app_conn() as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(statement)


# --- التوصيل: الترتيب، ومرة على الأقل، وأثر واحد ---


def test_each_subscriber_receives_a_tenant_stream_in_seq_order(database):
    events, bus, jobs = make_bus(deliver_batch=4)
    published = []
    for i in range(15):
        published.append(emit(database, events, TENANT_A, i, aggregate=f"agg-{i % 3}"))
        if i % 5 == 0:
            emit(database, events, TENANT_A, -1, event_type="test.other")  # لا يخص المشترك
    drain(worker(database, bus, jobs, Clock()))
    got = effects(database, TENANT_A)
    assert [row[1] for row in got] == [p.seq for p in published]
    assert [row[3] for row in got] == list(range(15))
    for aggregate in ("agg-0", "agg-1", "agg-2"):
        values = [row[3] for row in got if row[2] == aggregate]
        assert values == sorted(values)
    with database.owner_conn() as conn:
        position = conn.execute(
            "SELECT position FROM audit.event_cursors WHERE tenant_id = %s", (TENANT_A,)
        ).fetchone()[0]
    assert position == published[-1].seq


def test_a_failing_event_blocks_its_stream_then_retries_in_order_without_double_effect(database):
    failures = {"left": 1}

    def flaky(ctx, event) -> None:
        record(ctx, event)
        if event.payload.value == 2 and failures["left"]:
            failures["left"] -= 1
            raise RuntimeError("النظام المرتبط معطل")

    events, bus, jobs = make_bus(flaky)
    for i in range(5):
        emit(database, events, TENANT_A, i)
    clock = Clock()
    job_worker = worker(database, bus, jobs, clock)
    drain(job_worker)
    assert effects(database) == []  # الدفعة كلها تراجعت؛ التيار متوقف عند الحدث 3
    clock.advance(seconds=JOBS.backoff_base_seconds)
    drain(job_worker)
    assert [row[3] for row in effects(database)] == [0, 1, 2, 3, 4]


def test_crash_between_relay_and_ack_redelivers_and_dedup_prevents_double_effect(database):
    external: list[uuid.UUID] = []  # أثر خارجي لا تحميه المعاملة (Q-68)
    crashes = {"left": 1}

    def crashing(ctx, event) -> None:
        external.append(event.id)
        record(ctx, event)
        if crashes["left"]:
            crashes["left"] -= 1
            ctx.conn.execute("SELECT pg_terminate_backend(pg_backend_pid())")

    events, bus, jobs = make_bus(crashing)
    published = emit(database, events, TENANT_A, 1)
    clock = Clock()
    job_worker = worker(database, bus, jobs, clock)
    assert job_worker.step() is None  # سقط الاتصال قبل الإثبات
    assert effects(database) == []
    clock.advance(seconds=JOBS.lease_seconds + 1)
    drain(job_worker)
    assert external == [published.id, published.id]  # مرة على الأقل: الأثر الخارجي تكرر
    assert len(effects(database)) == 1  # أثر القاعدة مرة واحدة

    # إعادة التوصيل بعد الإثبات (مؤشر أُعيد، أو توصيل متداخل): صندوق الوارد يمنع الأثر
    with database.owner_conn() as conn:
        conn.execute("UPDATE audit.event_cursors SET position = 0")
    with database.app_conn() as conn:  # مفتاح الموزع لهذا الموضع استُعمل؛ توصيل يدوي متداخل
        enqueue(conn, jobs, JOBS, TENANT_A, DELIVER_JOB,
                DeliverPayload(subscriber="test.recorder"), now=clock())  # fmt: skip
    drain(job_worker)
    assert external == [published.id, published.id]
    assert len(effects(database)) == 1
    with database.owner_conn() as conn:
        assert conn.execute("SELECT position FROM audit.event_cursors").fetchone()[0] == 1
        inbox = conn.execute("SELECT event_id FROM audit.event_inbox").fetchall()
    assert inbox == [(published.id,)]


def test_concurrent_dispatchers_and_workers_deliver_each_event_once_in_order(database):
    events, bus, jobs = make_bus(deliver_batch=3)
    clock = Clock()
    stop = threading.Event()
    errors: list[BaseException] = []

    def run() -> None:
        job_worker = worker(database, bus, jobs, clock)
        try:
            while not stop.is_set():
                job_worker.step()
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)
        finally:
            job_worker.close()

    threads = [threading.Thread(target=run) for _ in range(4)]
    for thread in threads:
        thread.start()
    try:
        for i in range(30):
            emit(database, events, TENANT_A, i, aggregate=f"agg-{i % 4}")
            emit(database, events, TENANT_B, i)
        deadline = datetime.now(UTC) + timedelta(seconds=60)
        while len(effects(database)) < 60 and datetime.now(UTC) < deadline:
            stop.wait(0.05)
    finally:
        stop.set()
        for thread in threads:
            thread.join()
    assert errors == []
    for tenant_id in (TENANT_A, TENANT_B):
        assert [row[3] for row in effects(database, tenant_id)] == list(range(30))
    with database.owner_conn() as conn:
        statuses = conn.execute("SELECT DISTINCT status FROM audit.jobs").fetchall()
    assert statuses == [("succeeded",)]


# --- العزل والحالات النهائية ---


def test_tenant_isolation_of_events_cursors_and_inbox(database):
    events, bus, jobs = make_bus()
    emit(database, events, TENANT_A, 1)
    emit(database, events, TENANT_B, 2)
    drain(worker(database, bus, jobs, Clock()))
    assert [(r[0], r[3]) for r in effects(database, TENANT_A)] == [(TENANT_A, 1)]
    assert [(r[0], r[3]) for r in effects(database, TENANT_B)] == [(TENANT_B, 2)]
    for table in ("domain_events", "event_cursors", "event_inbox"):
        with database.app_scope(TENANT_B) as conn:
            rows = conn.execute(f"SELECT DISTINCT tenant_id FROM audit.{table}").fetchall()  # noqa: S608
        assert rows == [(TENANT_B,)]
        with database.app_conn() as conn:  # بلا نطاق مستأجر: لا صفوف (فشل مغلق)
            assert conn.execute(f"SELECT count(*) FROM audit.{table}").fetchone()[0] == 0  # noqa: S608
    with pytest.raises(psycopg.errors.InsufficientPrivilege), database.app_scope(TENANT_B) as conn:
        conn.execute(
            "INSERT INTO audit.event_cursors (tenant_id, subscriber, position, updated_at)"
            " VALUES (%s, 'test.recorder', 0, %s)",
            (TENANT_A, T0),
        )


def test_dispatch_is_idempotent_across_dispatchers(database):
    events, bus, jobs = make_bus()
    emit(database, events, TENANT_A, 1)
    with database.app_conn() as conn:
        assert bus.dispatch(conn, jobs, JOBS, now=T0) == 1
        assert bus.dispatch(conn, jobs, JOBS, now=T0) == 0
    emit(database, events, TENANT_A, 2)  # آخر seq تغير: مهمة جديدة تلحق بالأولى
    with database.app_conn() as conn:
        assert bus.dispatch(conn, jobs, JOBS, now=T0) == 1
    drain(worker(database, bus, jobs, Clock()))
    assert [row[3] for row in effects(database)] == [1, 2]


def test_unknown_subscriber_and_newer_schema_go_dead_with_audit(database):
    events, bus, jobs = make_bus()
    with database.app_conn() as conn:
        enqueue(conn, jobs, JOBS, TENANT_A, DELIVER_JOB, DeliverPayload(subscriber="test.gone"),
                now=T0)  # fmt: skip
    drain(worker(database, bus, jobs, Clock()))

    newer = EventRegistry()
    newer.define("test.changed", Changed, schema_version=2)
    emit(database, newer, TENANT_A, 1)
    drain(worker(database, bus, jobs, Clock()))
    with database.owner_conn() as conn:
        dead = conn.execute("SELECT count(*) FROM audit.jobs WHERE status = 'dead'").fetchone()[0]
        audited = conn.execute(
            "SELECT count(*) FROM audit.events WHERE tenant_id = %s"
            " AND action = 'job.dead_lettered'",
            (TENANT_A,),
        ).fetchone()[0]
    assert dead == 2
    assert audited >= 2
    assert effects(database) == []
