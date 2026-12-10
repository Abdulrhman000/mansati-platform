"""T-027 على PostgreSQL حقيقي: الغلاف بعقد ``domain-event`` عند النشر والتوصيل، وإعادة المحاولة
الدورية للتيار المتوقف (C18، DS-10.R003، DS-10.R007، DS-10.R010، Q-120..Q-122). الساعة محقونة."""

from __future__ import annotations

import uuid
from datetime import datetime

import pytest

from app.audit.events import (
    EVENT_PAYLOAD_COLUMN,
    Aggregate,
    EventRegistry,
    InvalidEnvelope,
    publish,
)
from app.shared.keyring import encrypt_json
from app.shared.tenancy import tenant_scope
from tests.integration.test_events_pg import (  # noqa: F401 - تجهيزات الجدول والتفريغ
    ACTOR,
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


def audit_rows(database, tenant_id, action):
    with database.owner_conn() as conn:
        return conn.execute(
            "SELECT actor, resource, details FROM audit.events WHERE tenant_id = %s"
            " AND action = %s ORDER BY seq",
            (tenant_id, action),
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
