"""T-028 (Q-212) على PostgreSQL حقيقي: لا سحب لـ ``system_admin`` ولا تعطيل يترك المستأجر بلا مدير
نظام نشط، من الخادم لا من الواجهة وحدها، وتحت التزامن (قفل استشاري لكل مستأجر في المعاملة)."""

from __future__ import annotations

import threading
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from app.identity import routes, users
from app.main import create_app
from app.policy.api import Grant, Role, Subject
from tests.integration.test_auth_pg import ACTIVE, _member, _org
from tests.licensing_helpers import StaticLicence

ADMIN = Grant(Role.SYSTEM_ADMIN)


@pytest.fixture
def http(database):
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = StaticLicence()
    return TestClient(app, base_url="https://testserver")


def _subject(org, user_id) -> Subject:
    return Subject(user_id, org.id, frozenset({ADMIN}), ACTIVE)


def _admins(database, org) -> set[uuid.UUID]:
    """مديرو النظام النشطون في القاعدة."""
    with database.app_scope(org.id) as conn:
        rows = conn.execute(
            "SELECT u.id FROM identity.users u JOIN identity.role_assignments r "
            "ON r.user_id = u.id WHERE u.status = 'active' AND r.role = 'system_admin'"
        ).fetchall()
    return {row[0] for row in rows}


def _count(database, org, action) -> int:
    with database.app_scope(org.id) as conn:
        row = conn.execute("SELECT count(*) FROM audit.events WHERE action = %s", (action,))
        return row.fetchone()[0]


def test_the_only_admin_cannot_revoke_their_own_system_admin(database):
    org = _org(database, "last-a")
    revoked = _count(database, org, "user.role_revoked")
    with pytest.raises(users.LastSystemAdmin), database.app_scope(org.id) as conn:
        users.revoke_role(conn, org.admin(), org.admin_id, ADMIN)
    assert _admins(database, org) == {org.admin_id}
    assert _count(database, org, "user.role_revoked") == revoked


def test_revoke_passes_while_another_admin_remains_then_stops_at_the_last(database):
    org = _org(database, "last-b")
    second, _ = _member(database, org, ADMIN)
    with database.app_scope(org.id) as conn:
        assert users.revoke_role(conn, org.admin(), second, ADMIN) is True
    with pytest.raises(users.LastSystemAdmin), database.app_scope(org.id) as conn:
        users.revoke_role(conn, org.admin(), org.admin_id, ADMIN)
    assert _admins(database, org) == {org.admin_id}


def test_other_roles_and_criterion_grants_are_not_guarded(database):
    org = _org(database, "last-c")
    with database.app_scope(org.id) as conn:
        users.assign_role(conn, org.admin(), org.admin_id, Grant(Role.REVIEWER))
        assert users.revoke_role(conn, org.admin(), org.admin_id, Grant(Role.REVIEWER)) is True


def test_a_disabled_admin_does_not_count(database):
    org = _org(database, "last-d")
    second, _ = _member(database, org, ADMIN)
    with database.app_scope(org.id) as conn:
        users.update_user(conn, org.admin(), second, status="disabled")
    with pytest.raises(users.LastSystemAdmin), database.app_scope(org.id) as conn:
        users.revoke_role(conn, org.admin(), org.admin_id, ADMIN)
    with database.app_scope(org.id) as conn:  # سحب منحة مدير معطّل لا ينقص النشطين
        assert users.revoke_role(conn, org.admin(), second, ADMIN) is True
    assert _admins(database, org) == {org.admin_id}


def test_disabling_the_last_active_admin_is_refused_whatever_the_session_claims(database):
    """جلسة قديمة ما زالت تحمل ``system_admin`` بعد سحبه: الخادم يعدّ من القاعدة لا من الجلسة."""
    org = _org(database, "last-e")
    second, _ = _member(database, org, ADMIN)
    with database.app_scope(org.id) as conn:
        users.revoke_role(conn, _subject(org, second), org.admin_id, ADMIN)
    disabled = _count(database, org, "user.disabled")
    with pytest.raises(users.LastSystemAdmin), database.app_scope(org.id) as conn:
        users.update_user(conn, org.admin(), second, status="disabled")
    assert _admins(database, org) == {second}
    assert _count(database, org, "user.disabled") == disabled
    member, _ = _member(database, org)  # غير المدير يُعطَّل كالعادة
    with database.app_scope(org.id) as conn:
        assert users.update_user(conn, _subject(org, second), member,
                                 status="disabled").status == "disabled"  # fmt: skip


def _waiting_on_advisory_lock(database) -> bool:
    with database.owner_conn() as conn:
        row = conn.execute(
            "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted"
        ).fetchone()
    return row is not None and row[0] > 0


@pytest.mark.parametrize("second_op", ["revoke", "disable"])
def test_concurrent_changes_cannot_both_remove_the_last_two_admins(database, second_op):
    """التعارض الحقيقي: الأولى تمسك القفل دون أن تثبّت، والثانية تنتظره (نراها في ``pg_locks``)، ثم
    ترى ما ثبّتته الأولى فتُرفض. بلا قفل لرأت كل منهما مديراً آخر فمرّتا معاً."""
    org = _org(database, f"last-race-{second_op}")
    second, _ = _member(database, org, ADMIN)
    outcome: dict[str, object] = {}

    def other() -> None:
        try:
            with database.app_scope(org.id) as conn:
                if second_op == "revoke":
                    users.revoke_role(conn, org.admin(), second, ADMIN)
                else:
                    users.update_user(conn, org.admin(), second, status="disabled")
            outcome["result"] = "passed"
        except users.LastSystemAdmin:
            outcome["result"] = "refused"

    with database.app_scope(org.id) as conn:
        assert users.revoke_role(conn, _subject(org, second), org.admin_id, ADMIN) is True
        thread = threading.Thread(target=other)
        thread.start()
        deadline = time.monotonic() + 10
        while not _waiting_on_advisory_lock(database):
            assert time.monotonic() < deadline, "الثانية لم تنتظر القفل"
            time.sleep(0.05)
        assert "result" not in outcome
    thread.join(timeout=30)
    assert outcome == {"result": "refused"}
    assert _admins(database, org) == {second}


def test_api_answers_409_with_an_arabic_message(database, http):
    org = _org(database, "last-api")
    http.app.dependency_overrides[routes.current_subject] = org.admin
    body = {"role": "system_admin", "scope_kind": "tenant", "scope_id": ""}
    response = http.post(f"/users/{org.admin_id}/roles/revoke", json=body)
    assert response.status_code == 409, response.text
    assert response.json()["detail"] == users.LastSystemAdmin.message
    second, _ = _member(database, org, ADMIN)
    http.app.dependency_overrides[routes.current_subject] = lambda: _subject(org, second)
    assert http.post(f"/users/{org.admin_id}/roles/revoke", json=body).json() == {"changed": True}
    http.app.dependency_overrides[routes.current_subject] = org.admin  # جلسة قديمة
    disable = http.patch(f"/users/{second}", json={"status": "disabled"})
    assert disable.status_code == 409 and disable.json()["detail"] == users.LastSystemAdmin.message
    http.app.dependency_overrides.clear()
    assert _admins(database, org) == {second}
