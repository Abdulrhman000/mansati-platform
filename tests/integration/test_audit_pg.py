"""T-005: سجل التدقيق على PostgreSQL حقيقي. القبول (C10): التعديل اليدوي يُكتشف في موضعه."""

from __future__ import annotations

import threading
import uuid
from datetime import UTC, datetime, timedelta, timezone

import psycopg
import pytest
from psycopg.types.json import Jsonb

from app.audit.chain import GENESIS_HASH, event_hash
from app.audit.log import Actor, append, check_chain, verify
from app.shared import migrate
from app.shared.contracts import validate

SYSTEM = Actor(type="system", id="audit-tests")
ARABIC_DETAILS = {
    "ملاحظة": 'نص عربي مع "اقتباس" و\\ و\nسطر و\ttab و\u0001',
    "list": [3, -1, 0, True, None, {"ب": "أ", "a": "z"}],
    "nested": {"z": {}, "A": [], "é": "ü", "العدد": 1234567890123},
}


def _chain(database, tenant, count):
    with database.app_scope(tenant) as conn:
        return [
            append(
                conn,
                tenant_id=tenant,
                actor=SYSTEM,
                action="evidence.submitted",
                resource_type="evidence_item",
                resource_id=str(uuid.uuid4()),
                details={"n": index},
            )
            for index in range(count)
        ]


def _tamper(database, statement, params=()):
    """تجاوز الحماية كمستخدم مميز في الاختبار فقط: session_replication_role يعطّل الـ triggers."""
    with database.owner_conn() as conn, conn.transaction():
        conn.execute("SET LOCAL session_replication_role = replica")
        conn.execute(statement, params)


def _check(database, tenant):
    with database.app_scope(tenant) as conn:
        return check_chain(conn, tenant)


# --- الإلحاق والتسلسل ---


def test_append_builds_a_gapless_linked_chain_that_matches_the_contract(database):
    tenant = uuid.uuid4()
    events = _chain(database, tenant, 5)
    assert [e["seq"] for e in events] == [1, 2, 3, 4, 5]
    assert events[0]["prev_hash"] == GENESIS_HASH
    for previous, current in zip(events, events[1:], strict=False):
        assert current["prev_hash"] == previous["hash"]
    for event in events:
        validate("audit-event", event)
        assert event_hash(event) == event["hash"]
    result = _check(database, tenant)
    assert result.intact and result.checked == 5


def test_each_tenant_has_its_own_chain(database):
    first, second = uuid.uuid4(), uuid.uuid4()
    _chain(database, first, 3)
    events = _chain(database, second, 2)
    assert [e["seq"] for e in events] == [1, 2]
    assert events[0]["prev_hash"] == GENESIS_HASH
    assert _check(database, first).checked == 3


def test_python_and_sql_hash_agree_on_arabic_escapes_and_nesting(database):
    tenant = uuid.uuid4()
    offset = timezone(timedelta(hours=3))
    with database.app_scope(tenant) as conn:
        event = append(
            conn,
            tenant_id=tenant,
            actor=Actor(type="agent", id="drafting", ip="10.0.0.1", agent_id=uuid.uuid4()),
            action="evidence.submitted",
            resource_type="evidence_item",
            details=ARABIC_DETAILS,
            now=datetime(2026, 12, 9, 13, 5, 7, 120, tzinfo=offset),
        )
        row = conn.execute(
            "SELECT audit.event_hash(e), audit.canonical_json(audit.event_document(e)) "
            "FROM audit.events e WHERE tenant_id = %s",
            (tenant,),
        ).fetchone()
    assert event["occurred_at"] == "2026-12-09T10:05:07.000120Z"
    assert row[0] == event["hash"]
    assert '"ملاحظة"' in row[1] and ": " not in row[1]


def test_concurrent_appends_stay_gapless(database):
    tenant, errors = uuid.uuid4(), []

    def writer():
        try:
            _chain(database, tenant, 10)
        except Exception as exc:  # pragma: no cover - يظهر في التأكيد أدناه
            errors.append(exc)

    threads = [threading.Thread(target=writer) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert errors == []
    result = _check(database, tenant)
    assert result.intact and result.checked == 40


# --- منع التعديل والحذف على مستوى القاعدة ---


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit.events SET action = 'x' WHERE tenant_id = %s",
        "DELETE FROM audit.events WHERE tenant_id = %s",
    ],
)
def test_app_role_cannot_update_or_delete(database, statement):
    tenant = uuid.uuid4()
    _chain(database, tenant, 1)
    with database.app_conn() as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(statement, (tenant,))


def test_app_role_cannot_truncate_or_alter(database):
    with database.app_conn() as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("TRUNCATE audit.events")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("ALTER TABLE audit.events DISABLE TRIGGER events_reject_update_delete")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("SET session_replication_role = replica")


def test_app_role_has_only_select_and_insert(database):
    privileges = ["SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"]
    with database.app_conn() as conn:
        granted = {
            p
            for p in privileges
            if conn.execute(
                "SELECT has_table_privilege(current_user, 'audit.events', %s)", (p,)
            ).fetchone()[0]
        }
        role = conn.execute(
            "SELECT rolsuper, rolcreaterole, rolcreatedb, rolbypassrls FROM pg_roles "
            "WHERE rolname = current_user"
        ).fetchone()
        can_create = conn.execute("SELECT has_schema_privilege('audit', 'CREATE')").fetchone()[0]
    assert granted == {"SELECT", "INSERT"}
    assert role == (False, False, False, False)
    assert can_create is False


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE audit.events SET action = 'x' WHERE tenant_id = %s",
        "DELETE FROM audit.events WHERE tenant_id = %s",
    ],
)
def test_trigger_blocks_update_and_delete_even_for_the_owner(database, statement):
    tenant = uuid.uuid4()
    _chain(database, tenant, 1)
    with database.owner_conn() as conn, pytest.raises(psycopg.errors.InsufficientPrivilege) as exc:
        conn.execute(statement, (tenant,))
    assert "إلحاقي فقط" in str(exc.value)


def test_trigger_blocks_truncate_even_for_the_owner(database):
    with database.owner_conn() as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("TRUNCATE audit.events")


# --- INSERT خارج الواجهة ---


def _raw_event(tenant, seq, prev_hash, **overrides):
    event = {
        "seq": seq,
        "id": str(uuid.uuid4()),
        "tenant_id": str(tenant),
        "occurred_at": "2026-12-09T10:00:00.000000Z",
        "actor": {"type": "system", "id": "raw"},
        "action": "evidence.submitted",
        "resource": {"type": "evidence_item", "id": None},
        "outcome": "success",
        "details": {},
        "prev_hash": prev_hash,
    }
    event["hash"] = event_hash(event)
    event.update(overrides)
    return event


def _raw_insert(conn, event):
    conn.execute(
        "INSERT INTO audit.events (tenant_id, seq, id, occurred_at, actor, action, resource, "
        "outcome, details, prev_hash, hash) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (
            event["tenant_id"],
            event["seq"],
            event["id"],
            datetime(2026, 12, 9, 10, 0, tzinfo=UTC),
            Jsonb(event["actor"]),
            event["action"],
            Jsonb(event["resource"]),
            event["outcome"],
            Jsonb(event["details"]),
            event["prev_hash"],
            event["hash"],
        ),
    )


def test_raw_insert_with_a_correct_hash_is_accepted(database):
    tenant = uuid.uuid4()
    with database.app_scope(tenant) as conn:
        _raw_insert(conn, _raw_event(tenant, 1, GENESIS_HASH))
    assert _check(database, tenant).intact


@pytest.mark.parametrize(
    ("seq", "prev_hash", "overrides", "message"),
    [
        (1, GENESIS_HASH, {"hash": "a" * 64}, "hash غير صحيح"),
        (1, GENESIS_HASH, {"action": "audit.verified"}, "hash غير صحيح"),
        (2, GENESIS_HASH, {}, "غير متتالٍ"),
        (1, "b" * 64, {}, "prev_hash"),
    ],
)
def test_raw_insert_outside_the_interface_needs_a_valid_chain_link(
    database, seq, prev_hash, overrides, message
):
    tenant = uuid.uuid4()
    event = _raw_event(tenant, seq, prev_hash, **overrides)
    with pytest.raises(psycopg.errors.CheckViolation) as exc, database.app_scope(tenant) as conn:
        _raw_insert(conn, event)
    assert message in str(exc.value)


def test_sql_canonical_json_rejects_fractions(database):
    with database.app_conn() as conn, pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("SELECT audit.canonical_json('{\"a\": 1.5}'::jsonb)")


# --- التحقق: التعديل اليدوي يُكتشف في موضعه ---


def test_field_tampering_is_detected_at_its_seq(database):
    tenant = uuid.uuid4()
    _chain(database, tenant, 5)
    _tamper(
        database,
        "UPDATE audit.events SET details = '{\"n\": 99}' WHERE tenant_id = %s AND seq = 3",
        (tenant,),
    )
    assert _check(database, tenant).first_broken_seq == 3


def test_deleted_row_is_detected_at_the_gap(database):
    tenant = uuid.uuid4()
    _chain(database, tenant, 5)
    _tamper(database, "DELETE FROM audit.events WHERE tenant_id = %s AND seq = 2", (tenant,))
    result = _check(database, tenant)
    assert result.first_broken_seq == 2 and result.checked == 1


def test_reordering_is_detected(database):
    tenant = uuid.uuid4()
    _chain(database, tenant, 5)
    swap = "UPDATE audit.events SET seq = %s WHERE tenant_id = %s AND seq = %s"
    for new, old in ((1000, 2), (2, 3), (3, 1000)):
        _tamper(database, swap, (new, tenant, old))
    assert _check(database, tenant).first_broken_seq == 2


def test_wrong_prev_hash_is_detected_even_with_a_recomputed_hash(database):
    tenant = uuid.uuid4()
    _chain(database, tenant, 4)
    _tamper(
        database,
        "UPDATE audit.events SET prev_hash = %s WHERE tenant_id = %s AND seq = 3",
        ("c" * 64, tenant),
    )
    _tamper(
        database,
        "UPDATE audit.events e SET hash = audit.event_hash(e) WHERE tenant_id = %s AND seq = 3",
        (tenant,),
    )
    assert _check(database, tenant).first_broken_seq == 3


def test_verify_records_an_audit_verified_event(database):
    tenant = uuid.uuid4()
    _chain(database, tenant, 2)
    user = Actor(type="user", id="auditor-1", ip="127.0.0.1")
    with database.app_scope(tenant) as conn:
        result = verify(conn, tenant, actor=user)
        row = conn.execute(
            "SELECT seq, action, outcome, details, actor FROM audit.events "
            "WHERE tenant_id = %s ORDER BY seq DESC LIMIT 1",
            (tenant,),
        ).fetchone()
    assert result.intact and result.checked == 2
    assert row == (
        3,
        "audit.verified",
        "success",
        {
            "intact": True,
            "checked": 2,
            "first_broken_seq": None,
            "reason": None,
            "from_seq": 1,
            "to_seq": None,
        },
        {"type": "user", "id": "auditor-1", "ip": "127.0.0.1"},
    )
    assert _check(database, tenant).checked == 3


def test_verify_on_a_broken_chain_records_failure_with_the_broken_seq(database):
    tenant = uuid.uuid4()
    _chain(database, tenant, 3)
    _tamper(
        database,
        "UPDATE audit.events SET outcome = 'denied' WHERE tenant_id = %s AND seq = 2",
        (tenant,),
    )
    with database.app_scope(tenant) as conn:
        result = verify(conn, tenant, actor=SYSTEM)
        row = conn.execute(
            "SELECT outcome, details FROM audit.events WHERE tenant_id = %s AND seq = 4",
            (tenant,),
        ).fetchone()
    assert result.first_broken_seq == 2
    assert row == (
        "failure",
        {
            "intact": False,
            "checked": 1,
            "first_broken_seq": 2,
            "reason": "hash",
            "from_seq": 1,
            "to_seq": None,
        },
    )


# --- الهجرات ---


def test_migrations_are_idempotent_and_reject_edited_files(database):
    migrations = migrate.discover()
    with database.owner_conn() as conn:
        assert migrate.apply(conn, migrations) == []
        edited = [migrate.Migration(m.version, m.name, m.sql + "\n-- edited") for m in migrations]
        with pytest.raises(migrate.MigrationError, match="تغيّر محتواها"):
            migrate.apply(conn, edited)


def test_login_role_refreshes_its_password_and_stays_unprivileged(database):
    with database.owner_conn() as conn:
        migrate.ensure_login_role(
            conn, database.app.user, database.app.password, database.owner.user
        )
    with database.app_conn() as conn:
        assert conn.execute("SELECT pg_has_role('mansati_app', 'MEMBER')").fetchone()[0]


def test_sql_reproduces_the_known_answer_vector(database):
    from tests.unit.test_audit_chain import VECTOR_CANONICAL, VECTOR_EVENT, VECTOR_HASH

    with database.app_conn() as conn:
        canonical, digest = conn.execute(
            "SELECT audit.canonical_json(%(doc)s), "
            "encode(sha256(convert_to(%(prev)s || audit.canonical_json(%(doc)s), 'UTF8')), 'hex')",
            {"doc": Jsonb(VECTOR_EVENT), "prev": VECTOR_EVENT["prev_hash"]},
        ).fetchone()
    assert canonical == VECTOR_CANONICAL
    assert digest == VECTOR_HASH


# --- نطاق التحقق (T-020) ---


def test_range_verification_anchors_on_the_stored_previous_hash(database):
    tenant = uuid.uuid4()
    _chain(database, tenant, 5)
    with database.app_scope(tenant) as conn:
        assert check_chain(conn, tenant, from_seq=3, to_seq=5).checked == 3
        with pytest.raises(ValueError):
            check_chain(conn, tenant, from_seq=4, to_seq=3)
        tail = check_chain(conn, tenant, from_seq=4, to_seq=8)
        assert (tail.first_broken_seq, tail.reason, tail.checked) == (6, "gap", 2)
    _tamper(database, "DELETE FROM audit.events WHERE tenant_id = %s AND seq = 2", (tenant,))
    with database.app_scope(tenant) as conn:
        anchorless = check_chain(conn, tenant, from_seq=3)
    assert (anchorless.first_broken_seq, anchorless.reason) == (2, "gap")
