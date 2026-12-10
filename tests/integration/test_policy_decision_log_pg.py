"""T-018h و T-018i على PostgreSQL: سجل قرارات السياسة تحت RLS وإلحاقي وبالاحتفاظ (0026)، والكاتبان
(خيط ``api`` وخطوة العامل)، وفحص صحة OPA بحدث واحد لكل نافذة تعذّر (C21؛ DS-11.R010)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.audit.jobs import JobSettings, JobWorker, Registry
from app.commercial.api import LicenseState
from app.main import create_app
from app.policy import decision_log as dl
from app.policy.authorize import Grant, Resource, Role, Subject, authorize
from app.policy.health import ACTION, PROBE_ACTION, HealthCheck
from tests.capability_helpers import licence_status
from tests.integration.test_capability_api_pg import BootableLicensing
from tests.integration.test_engines_pg import ensure_tenant
from tests.licensing_helpers import StaticLicence

T0 = datetime(2027, 1, 1, tzinfo=UTC)
SETTINGS = dl.WriterSettings(0.01, 2, 365, 1.0)


@pytest.fixture
def tenants(database):
    a, b = uuid.uuid4(), uuid.uuid4()
    ensure_tenant(database, a)
    ensure_tenant(database, b)
    return a, b


def _admin(tenant: uuid.UUID) -> Subject:
    return Subject(uuid.uuid4(), tenant, frozenset({Grant(Role.SYSTEM_ADMIN)}), LicenseState.ACTIVE)


def _rows(database, tenant) -> list[tuple[Any, ...]]:
    with database.app_scope(tenant) as conn:
        return conn.execute(
            "SELECT tenant_id, subject_type, action, resource_type, resource_id, allowed,"
            " reason_code, bundle_revision, input_hash FROM policy.decision_log ORDER BY seq"
        ).fetchall()


def test_flush_writes_each_tenant_under_rls(database, tenants, decision_log):
    a, b = tenants
    authorize(_admin(a), "user.read", Resource("user", a, "u1"))
    authorize(_admin(b), "user.read", Resource("user", a, "u2"))  # عبور: يُسجَّل لمستأجر الفاعل
    authorize(_admin(a), "settings.read", Resource("settings", a))
    with database.app_conn() as conn:
        assert dl.flush(decision_log, conn, 2) == 2
        assert dl.flush(decision_log, conn, 2) == 1
    rows_a, rows_b = _rows(database, a), _rows(database, b)
    assert [(r[2], r[5], r[6]) for r in rows_a] == [("user.read", True, "granted"),
                                                    ("settings.read", True, "granted")]  # fmt: skip
    assert [(r[0], r[4], r[6]) for r in rows_b] == [(b, "u2", "cross_tenant")]
    with database.app_conn() as conn:  # بلا مستأجر: لا صفوف (فشل مغلق)
        assert conn.execute("SELECT count(*) FROM policy.decision_log").fetchone() == (0,)


def test_rows_from_another_tenant_are_refused(database, tenants):
    a, b = tenants
    entry = dl.Entry.build(tenant_id=b, subject=("user", "u"), action="user.read",
                           resource=("user", None), allowed=True, reason_code="granted",
                           revision="1.1.0", document={}, now=T0)  # fmt: skip
    with database.app_scope(a) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(dl._INSERT, entry.row())


def test_the_log_is_append_only(database, tenants, decision_log):
    a, _ = tenants
    authorize(_admin(a), "user.read", Resource("user", a))
    with database.app_conn() as conn:
        dl.flush(decision_log, conn, 10)
    for statement in ("UPDATE policy.decision_log SET allowed = false",
                      "DELETE FROM policy.decision_log"):  # fmt: skip
        with database.app_scope(a) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(statement)
    owner_refused = ("UPDATE policy.decision_log SET allowed = false",
                     "DELETE FROM policy.decision_log", "TRUNCATE policy.decision_log")  # fmt: skip
    for statement in owner_refused:
        with database.owner_conn() as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(statement)
    assert len(_rows(database, a)) == 1


def test_retention_removes_only_expired_rows(database, tenants, decision_log):
    a, _ = tenants
    old = dl.Entry.build(tenant_id=a, subject=("user", "u"), action="user.read",
                         resource=("user", "old"), allowed=True, reason_code="granted",
                         revision="1.1.0", document={"old": 1},
                         now=datetime.now(UTC) - timedelta(days=400))  # fmt: skip
    with database.owner_conn() as conn:
        conn.execute(dl._INSERT, old.row())
    authorize(_admin(a), "user.read", Resource("user", a, "fresh"))
    with database.app_conn() as conn:
        dl.flush(decision_log, conn, 10)
        step = dl.purge_step(SETTINGS, enabled=lambda: True)
        assert step(conn, T0) >= 1
        with pytest.raises(psycopg.errors.InvalidParameterValue):
            dl.purge(conn, 0)
        with pytest.raises(psycopg.errors.InvalidParameterValue):
            dl.purge(conn, 364)  # أرضية القاعدة (Q-185)
    assert [r[4] for r in _rows(database, a)] == ["fresh"]


def test_a_failed_write_keeps_the_rows_for_the_next_flush(database, tenants, decision_log):
    a, _ = tenants
    authorize(_admin(a), "user.read", Resource("user", a))
    conn = database.app_conn()
    conn.close()
    with pytest.raises(psycopg.OperationalError):
        dl.flush(decision_log, conn, 10)
    assert len(decision_log) == 1
    with database.app_conn() as live:
        assert dl.flush_step(SETTINGS, lambda: decision_log)(live, T0) == 1
    assert len(_rows(database, a)) == 1


def test_the_api_writer_thread_flushes_and_drains_on_stop(database, tenants, decision_log):
    a, _ = tenants
    writer = dl.Writer(decision_log, database.app.connect, SETTINGS)
    writer.start()
    for i in range(5):
        authorize(_admin(a), "user.read", Resource("user", a, str(i)))
    writer.stop()
    assert len(decision_log) == 0
    assert sorted(r[4] for r in _rows(database, a)) == ["0", "1", "2", "3", "4"]


def test_the_api_starts_the_writer_only_once_the_contract_is_merged(
    database, tenants, decision_log, monkeypatch
):
    a, _ = tenants
    app = create_app()
    app.state.db_settings = database.app
    app.state.decision_writer_db = database.app
    app.state.licensing = BootableLicensing(licence_status(None, a))
    app.state.capabilities = object()
    app.state.agents = object()
    with TestClient(app, base_url="https://testserver"):
        pass  # العقد غير مدموج: لا كاتب
    monkeypatch.setattr(dl, "wired", lambda: True)
    with TestClient(app, base_url="https://testserver"):
        authorize(_admin(a), "user.read", Resource("user", a, "via-api"))
    assert [r[4] for r in _rows(database, a)] == ["via-api"]


def test_worker_steps_flush_its_own_decisions(database, tenants, decision_log):
    a, _ = tenants
    authorize(_admin(a), "user.read", Resource("user", a, "w"))
    worker = JobWorker(database.app.connect, Registry(), JobSettings.from_defaults(),
                       licensing=StaticLicence(),
                       pre_steps=[dl.flush_step(SETTINGS, lambda: decision_log)])  # fmt: skip
    try:
        worker.step()
    finally:
        worker.close()
    assert [r[4] for r in _rows(database, a)] == ["w"]


# --- فحص صحة OPA (T-018i) ---


def _outage_events(database, tenant) -> list[dict[str, Any]]:
    with database.app_scope(tenant) as conn:
        rows = conn.execute(
            "SELECT details, outcome, actor->>'id' FROM audit.events"
            " WHERE action = %s ORDER BY seq",
            (ACTION,),
        ).fetchall()
    return [{"details": r[0], "outcome": r[1], "actor": r[2]} for r in rows]


def test_one_event_per_tenant_per_outage_window_and_none_while_healthy(database, tenants):
    a, b = tenants
    codes: list[str | None] = [None, None, "policy_unavailable", "policy_timeout", None, None,
                               "policy_timeout"]  # fmt: skip
    check = HealthCheck(0, lambda: codes.pop(0))
    with database.app_conn() as conn:
        for _ in range(2):
            assert check.step(conn, T0) == 0  # سليم: لا شيء
        assert _outage_events(database, a) == []
        assert check.step(conn, T0) >= 2  # تعذّر: كل مستأجر مرة
        assert check.step(conn, T0) == 0  # النافذة نفسها: لا شيء
        c = uuid.uuid4()
        ensure_tenant(database, c)
        check._check = lambda: "policy_timeout"  # type: ignore[method-assign]
        assert check.step(conn, T0) == 1  # مستأجر نشأ أثناء النافذة
        check._check = lambda: None  # type: ignore[method-assign]
        assert check.step(conn, T0) == 0  # عاد
        check._check = lambda: "policy_timeout"  # type: ignore[method-assign]
        assert check.step(conn, T0) >= 3  # نافذة جديدة
    events = _outage_events(database, a)
    assert [e["details"] for e in events] == [
        {"code": "policy_unavailable", "action": PROBE_ACTION},
        {"code": "policy_timeout", "action": PROBE_ACTION},
    ]
    assert {(e["outcome"], e["actor"]) for e in events} == {("failure", "policy.health")}
    assert len(_outage_events(database, b)) == 2 and len(_outage_events(database, c)) == 2


def test_a_failing_audit_write_does_not_stop_the_worker(database, caplog):
    check = HealthCheck(0, lambda: "policy_unavailable")
    conn = database.app_conn()
    conn.close()
    assert check.step(conn, T0) == 0
    assert "تعذّرت كتابة حدث" in caplog.text
