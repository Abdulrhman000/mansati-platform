"""T-028 (Q-212) على PostgreSQL حقيقي: لا سحب لـ ``system_admin`` ولا تعطيل يترك المستأجر بلا مدير
نظام نشط، من الخادم لا من الواجهة وحدها، وتحت التزامن (قفل استشاري لكل مستأجر في المعاملة).

T-029 (Q-219): «النشط» يشترط قبول الدعوة (كلمة مرور مضبوطة أو هوية SSO مربوطة)؛ الدعوة المعلقة لا
تُعدّ. لذا يقبل مدير المستأجر الأول دعوته في ``_org`` هنا."""

from __future__ import annotations

import threading
import time
import uuid

import pytest
from fastapi.testclient import TestClient

from app.identity import routes, sso_providers, users
from app.main import create_app
from app.policy.api import Grant, Role, Subject
from tests.fake_idp import CLIENT_ID, CLIENT_SECRET
from tests.integration.test_auth_pg import ACTIVE, Org, _member, accept
from tests.licensing_helpers import StaticLicence

ADMIN = Grant(Role.SYSTEM_ADMIN)


@pytest.fixture
def http(database):
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = StaticLicence()
    return TestClient(app, base_url="https://testserver")


def _org(database, label) -> Org:
    """مستأجر قَبِل مديره الأول دعوة التأسيس (كلمة المرور و MFA مسجّلان)."""
    slug = f"{label}-{uuid.uuid4().hex[:8]}"
    email = f"admin@{slug}.test"
    with database.app_conn() as conn:
        created = users.create_tenant(
            conn, slug=slug, name=label, admin_email=email, admin_name="مدير", market="ae"
        )
    accept(database, created.invitation.token)
    return Org(created.tenant_id, slug, created.admin_id, email)


def _pending(database, org, *grants) -> uuid.UUID:
    """مستخدم مدعو لم يقبل دعوته: لا كلمة مرور ولا هوية SSO."""
    email = f"p-{uuid.uuid4().hex[:8]}@{org.slug}.test"
    with database.app_scope(org.id) as conn:
        user, _ = users.create_user(conn, org.admin(), email=email, display_name="مدعو")
        for grant in grants:
            users.assign_role(conn, org.admin(), user.id, grant)
    return user.id


def _link_sso(database, org, user_id, *, accepted: bool = True) -> None:
    """هوية SSO مربوطة بمستخدم لم يضبط كلمة مرور (كما يربطها ``sso._link`` عند أول دخول)."""
    with database.app_scope(org.id) as conn:
        provider = sso_providers.create(
            conn, org.admin(), name="IdP", issuer="https://idp.test", client_id=CLIENT_ID,
            client_secret=CLIENT_SECRET, redirect_uri="https://mansati.test/sso/callback",
            allowed_domains=[f"{org.slug}.test"],
        )  # fmt: skip
        conn.execute(
            "INSERT INTO identity.sso_identities (tenant_id, provider_id, subject, user_id) "
            "VALUES (%s, %s, %s, %s)",
            (org.id, provider.id, f"sub-{user_id}", user_id),
        )
        if accepted:  # الدخول الناجح يبطل الدعوة المفتوحة (sso_login)
            conn.execute(
                "UPDATE identity.invitations SET revoked_at = now() "
                "WHERE user_id = %s AND used_at IS NULL AND revoked_at IS NULL",
                (user_id,),
            )
        password = conn.execute(
            "SELECT password_hash FROM identity.users WHERE id = %s", (user_id,)
        ).fetchone()[0]
    assert password is None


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


def test_a_pending_invite_admin_is_not_the_other_admin(database):
    """Q-219: دعوة معلقة بمنحة ``system_admin`` لا تُبقي المستأجر مُداراً: يُرفض سحب الدور من آخر
    مدير مقبول وتعطيله، ولو بقيت الدعوة."""
    org = _org(database, "last-pending")
    pending = _pending(database, org, ADMIN)
    with pytest.raises(users.LastSystemAdmin), database.app_scope(org.id) as conn:
        users.revoke_role(conn, org.admin(), org.admin_id, ADMIN)
    with pytest.raises(users.LastSystemAdmin), database.app_scope(org.id) as conn:
        users.update_user(conn, _subject(org, pending), org.admin_id, status="disabled")
    assert _admins(database, org) == {org.admin_id, pending}
    with database.app_scope(org.id) as conn:  # المدعو ليس مديراً معدوداً: سحب دوره لا يُحرس
        assert users.revoke_role(conn, org.admin(), pending, ADMIN) is True
    assert _admins(database, org) == {org.admin_id}


def test_a_pending_admin_counts_once_the_invitation_is_accepted(database):
    org = _org(database, "last-accepted")
    email = f"p-{uuid.uuid4().hex[:8]}@{org.slug}.test"
    with database.app_scope(org.id) as conn:
        user, invitation = users.create_user(conn, org.admin(), email=email, display_name="مدعو")
        users.assign_role(conn, org.admin(), user.id, ADMIN)
    with pytest.raises(users.LastSystemAdmin), database.app_scope(org.id) as conn:
        users.revoke_role(conn, org.admin(), org.admin_id, ADMIN)
    accept(database, invitation.token)
    with database.app_scope(org.id) as conn:
        assert users.revoke_role(conn, org.admin(), org.admin_id, ADMIN) is True
    assert _admins(database, org) == {user.id}


def test_a_password_admin_counts(database):
    org = _org(database, "last-password")
    second, _ = _member(database, org, ADMIN)
    with database.app_scope(org.id) as conn:
        assert users.revoke_role(conn, _subject(org, second), org.admin_id, ADMIN) is True
    with pytest.raises(users.LastSystemAdmin), database.app_scope(org.id) as conn:
        users.revoke_role(conn, _subject(org, second), second, ADMIN)
    assert _admins(database, org) == {second}


def test_an_sso_only_admin_counts(database):
    """مدير بهوية SSO مربوطة بلا كلمة مرور مقبولٌ: يُعدّ «المدير الآخر»، ويُحرس هو كآخر مدير."""
    org = _org(database, "last-sso")
    sso_admin = _pending(database, org, ADMIN)
    _link_sso(database, org, sso_admin)
    with database.app_scope(org.id) as conn:
        assert users.revoke_role(conn, org.admin(), org.admin_id, ADMIN) is True
    with pytest.raises(users.LastSystemAdmin), database.app_scope(org.id) as conn:
        users.update_user(conn, org.admin(), sso_admin, status="disabled")
    with pytest.raises(users.LastSystemAdmin), database.app_scope(org.id) as conn:
        users.revoke_role(conn, _subject(org, sso_admin), sso_admin, ADMIN)
    assert _admins(database, org) == {sso_admin}


def test_an_sso_link_whose_login_was_refused_does_not_count(database):
    """Q-223: ``sso._link`` يربط الهوية ثم يُرفض الدخول (بلا MFA) فتبقى الدعوة مفتوحة: ليس مديراً
    مقبولاً بعد، فلا يُعدّ «المدير الآخر»."""
    org = _org(database, "last-sso-refused")
    linked = _pending(database, org, ADMIN)
    _link_sso(database, org, linked, accepted=False)
    with pytest.raises(users.LastSystemAdmin), database.app_scope(org.id) as conn:
        users.revoke_role(conn, org.admin(), org.admin_id, ADMIN)
    assert _admins(database, org) == {org.admin_id, linked}


def test_reissuing_the_last_admins_invitation_is_refused(database):
    """Q-224: إعادة الإصدار تمحو كلمة المرور فتُسقط المدير من العدّ: تُحرس كالسحب والتعطيل."""
    org = _org(database, "last-reissue")
    second, _ = _member(database, org, ADMIN)
    with database.app_scope(org.id) as conn:  # بقي مدير آخر مقبول: تمر
        users.reissue_invitation(conn, _subject(org, second), org.admin_id)
    with pytest.raises(users.LastSystemAdmin), database.app_scope(org.id) as conn:
        users.reissue_invitation(conn, org.admin(), second)
