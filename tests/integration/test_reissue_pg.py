"""T-022 على PostgreSQL حقيقي: إعادة إصدار الدعوة (Q-23)، ورمز إعادة تسجيل MFA (Q-24)، وأحداث
تدقيق الدعوات والمفاتيح (Q-30)، مع اختبارات الصلاحيات والتسرب (A6)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.audit.api import check_chain
from app.identity import auth, mfa, routes, users
from app.main import create_app
from app.policy.api import Grant, Role, Scope, ScopeKind, Subject
from app.shared import crypto, keyring
from tests.integration.test_auth_pg import (
    PASSWORD,
    SETTINGS,
    WRONG,
    _activate,
    _authenticate,
    _member,
    _org,
    accept,
)
from tests.licensing_helpers import StaticLicence


@pytest.fixture(scope="module")
def orgs(database):
    return _org(database, "re-a"), _org(database, "re-b")


@pytest.fixture
def http(database):
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = StaticLicence()
    return TestClient(app, base_url="https://testserver")


def _as(http, subject: Subject) -> None:
    http.app.dependency_overrides[routes.current_subject] = lambda: subject


def _user_actions(database, org, user_id) -> list[str]:
    with database.app_scope(org.id) as conn:
        rows = conn.execute(
            "SELECT action FROM audit.events WHERE resource->>'id' = %s ORDER BY seq",
            (str(user_id),),
        )
        return [r[0] for r in rows]


def _login(http, org, email, password=PASSWORD):
    return http.post("/auth/login", json={"tenant": org.slug, "email": email, "password": password})


# --- POST /users/{id}/invitation: الصلاحيات والعزل ---


@pytest.mark.parametrize(
    ("grants", "expected"),
    [
        ([Grant(Role.SYSTEM_ADMIN)], 200),
        ([Grant(Role.CRITERION_OWNER)], 403),
        ([Grant(Role.EVIDENCE_CONTRIBUTOR, Scope(ScopeKind.CRITERION, "1"))], 403),
        ([Grant(Role.REVIEWER)], 403),
        ([], 403),
    ],
)
def test_reissue_permission_matrix(database, orgs, http, grants, expected):
    a, _ = orgs
    target, _ = _member(database, a)
    _as(http, Subject(a.admin_id, a.id, frozenset(grants)))
    assert http.post(f"/users/{target}/invitation").status_code == expected


def test_reissue_cannot_cross_tenants_or_target_self(database, orgs, http):
    a, b = orgs
    target, _ = _member(database, a)
    _as(http, b.admin())
    assert http.post(f"/users/{target}/invitation").status_code == 404
    assert http.post(f"/users/{uuid.uuid4()}/invitation").status_code == 404
    _as(http, a.admin())
    assert http.post(f"/users/{a.admin_id}/invitation").status_code == 422
    assert _user_actions(database, a, a.admin_id).count("user.invitation_issued") == 1


# --- إعادة الإصدار: ما يُبطل وما يُكتب ---


def test_reissue_revokes_password_mfa_sessions_and_issues_a_new_link(database, orgs, http):
    a, _ = orgs
    user_id, email = _member(database, a)
    t0 = datetime(2030, 2, 1, 9, 0, tzinfo=UTC)
    session = _activate(database, a, email, t0, user_id)
    _as(http, a.admin())
    reissued = http.post(f"/users/{user_id}/invitation")
    assert reissued.status_code == 200, reissued.text
    token = reissued.json()["token"]
    assert reissued.json()["path"] == f"/invite#{token}"
    assert reissued.json()["purpose"] == "invitation"
    http.app.dependency_overrides.clear()
    assert _authenticate(database, session.token, t0) is None
    assert _login(http, a, email).status_code == 401
    with database.app_scope(a.id) as conn:
        row = conn.execute(
            "SELECT password_hash, mfa_enabled, mfa_secret_enc FROM identity.users WHERE id = %s",
            (user_id,),
        ).fetchone()
        codes = conn.execute(
            "SELECT count(*) FROM identity.mfa_recovery_codes WHERE user_id = %s", (user_id,)
        ).fetchone()[0]
    assert row == (None, False, None) and codes == 0
    assert _user_actions(database, a, user_id)[-3:] == [
        "auth.session_revoked", "user.invitation_issued", "auth.login_failed",
    ]  # fmt: skip
    accept(database, token)  # الرابط الجديد يعمل، بكلمة مرور و MFA جديدين
    assert _login(http, a, email).json()["state"] == "mfa_pending"


def test_reissue_invalidates_the_previous_invitation(database, orgs, http):
    a, _ = orgs
    with database.app_scope(a.id) as conn:
        user, first = users.create_user(conn, a.admin(), email="re@x.test", display_name="م")
        second = users.reissue_invitation(conn, a.admin(), user.id)
    assert http.post("/auth/invitation/begin", json={"token": first.token}).status_code == 401
    assert http.post("/auth/invitation/begin", json={"token": second.token}).status_code == 200
    actions = _user_actions(database, a, user.id)
    assert actions == [
        "user.created", "user.invitation_issued", "user.invitation_revoked",
        "user.invitation_issued",
    ]  # fmt: skip
    with database.app_scope(a.id) as conn:
        open_tokens = conn.execute(
            "SELECT count(*) FROM identity.invitations WHERE user_id = %s "
            "AND used_at IS NULL AND revoked_at IS NULL",
            (user.id,),
        ).fetchone()[0]
    assert open_tokens == 1


# --- إعادة تعيين MFA (Q-24): لا تسجيل بكلمة المرور وحدها ---


def _reset(http, org, user_id) -> str:
    _as(http, org.admin())
    before = datetime.now(UTC)
    response = http.post(f"/users/{user_id}/mfa/reset")
    http.app.dependency_overrides.clear()
    assert response.status_code == 200, response.text
    body = response.json()
    # Q-37: الغرض في الاستجابة ومسار مستقل؛ Q-35: مدة identity.mfa_reset.ttl لا مدة الدعوة
    assert body["purpose"] == "mfa_reset" and body["path"] == f"/mfa-reset#{body['token']}"
    expires = datetime.fromisoformat(body["expires_at"])
    assert before + SETTINGS.mfa_reset_ttl <= expires <= datetime.now(UTC) + SETTINGS.mfa_reset_ttl
    return str(body["token"])


def test_after_mfa_reset_the_password_alone_cannot_enrol(database, orgs, http):
    a, _ = orgs
    user_id, email = _member(database, a)
    token = _reset(http, a, user_id)
    assert _login(http, a, email).status_code == 401  # لا جلسة، فلا تسجيل بجلسة كلمة المرور
    assert http.post("/auth/mfa/enroll").status_code in {404, 405}  # المسار القديم أُزيل
    with database.app_scope(a.id) as conn:
        sessions_left = conn.execute(
            "SELECT count(*) FROM identity.sessions WHERE user_id = %s AND revoked_at IS NULL",
            (user_id,),
        ).fetchone()[0]
    assert sessions_left == 0
    # رمز إعادة التسجيل لا يصلح دعوةً، ورمز عشوائي لا يصلح
    assert http.post("/auth/invitation/begin", json={"token": token}).status_code == 401
    assert http.post("/auth/mfa/reenroll/begin", json={"token": "x" * 43}).status_code == 401
    secret = http.post("/auth/mfa/reenroll/begin", json={"token": token}).json()["secret"]
    code = mfa.current_code(secret, SETTINGS, datetime.now(UTC))
    body = {"token": token, "password": PASSWORD, "code": code}
    assert http.post("/auth/mfa/reenroll", json=body | {"password": WRONG}).status_code == 401
    assert http.post("/auth/mfa/reenroll", json=body | {"code": "000000"}).status_code == 401
    done = http.post("/auth/mfa/reenroll", json=body)
    assert done.status_code == 200 and len(done.json()["recovery_codes"]) == 10
    assert http.post("/auth/mfa/reenroll", json=body).status_code == 401  # مرة واحدة
    assert _login(http, a, email).json()["state"] == "mfa_pending"
    actions = _user_actions(database, a, user_id)
    tail = actions[actions.index("auth.mfa_reset") :]
    assert tail == [
        "auth.mfa_reset", "user.invitation_issued", "auth.login_failed", "auth.login_failed",
        "auth.login_failed", "user.invitation_accepted", "auth.mfa_enrolled",
    ]  # fmt: skip


def test_reenrol_token_is_bound_to_the_users_password_and_tenant(database, orgs, http):
    a, b = orgs
    user_id, _ = _member(database, a)
    other_id, _ = _member(database, b)
    token = _reset(http, a, user_id)
    _reset(http, b, other_id)
    with database.app_scope(b.id) as conn:  # RLS: المستأجر ب لا يرى رموز أ
        seen = conn.execute(
            "SELECT count(*) FROM identity.invitations WHERE tenant_id = %s", (a.id,)
        ).fetchone()[0]
    assert seen == 0
    secret = http.post("/auth/mfa/reenroll/begin", json={"token": token}).json()["secret"]
    code = mfa.current_code(secret, SETTINGS, datetime.now(UTC))
    body = {"token": token, "password": "another tenant password", "code": code}
    assert http.post("/auth/mfa/reenroll", json=body).status_code == 401


def test_second_reset_revokes_the_first_token(database, orgs, http):
    a, _ = orgs
    user_id, _ = _member(database, a)
    first = _reset(http, a, user_id)
    second = _reset(http, a, user_id)
    assert http.post("/auth/mfa/reenroll/begin", json={"token": first}).status_code == 401
    assert http.post("/auth/mfa/reenroll/begin", json={"token": second}).status_code == 200
    assert _user_actions(database, a, user_id).count("user.invitation_revoked") == 1


def test_mfa_reset_before_acceptance_asks_for_a_reissue(database, orgs, http):
    a, _ = orgs
    with database.app_scope(a.id) as conn:
        user, invitation = users.create_user(conn, a.admin(), email="pend@x.test", display_name="م")
    _as(http, a.admin())
    assert http.post(f"/users/{user.id}/mfa/reset").status_code == 422
    assert http.post(f"/users/{uuid.uuid4()}/mfa/reset").status_code == 404
    assert http.post("/auth/invitation/begin", json={"token": invitation.token}).status_code == 200


def test_locked_user_cannot_reenrol(database, orgs):
    a, _ = orgs
    user_id, _ = _member(database, a)
    with database.app_scope(a.id) as conn:
        token = users.reset_mfa(conn, a.admin(), user_id).token
    now = datetime.now(UTC)
    with database.app_conn() as conn:
        secret = auth.begin_invitation(conn, token, now=now, purpose="mfa_reset").secret
        for _ in range(SETTINGS.lockout_threshold):
            with pytest.raises(auth.AuthFailed):
                auth.reenroll_mfa(conn, token, WRONG, "000000", now=now)
        with pytest.raises(auth.AuthFailed):
            code = mfa.current_code(secret, SETTINGS, now)
            auth.reenroll_mfa(conn, token, PASSWORD, code, now=now)
    reasons = []
    with database.app_scope(a.id) as conn:
        for (details,) in conn.execute(
            "SELECT details FROM audit.events WHERE action = 'auth.login_failed' "
            "AND resource->>'id' = %s ORDER BY seq",
            (str(user_id),),
        ):
            reasons.append(details["reason"])
    assert reasons[-1] == "locked"


# --- أحداث المفاتيح (Q-30) ---


def _key_events(conn, tenant_id, action):
    return conn.execute(
        "SELECT details FROM audit.events WHERE tenant_id = %s AND action = %s",
        (tenant_id, action),
    ).fetchall()


def test_data_key_creation_is_audited_once(database):
    c = _org(database, "re-c")
    for _ in range(2):
        with database.app_scope(c.id) as conn:
            keyring.encrypt_field(conn, c.id, keyring.TOTP_COLUMN, uuid.uuid4(), "x")
    with database.app_scope(c.id) as conn:
        events = _key_events(conn, c.id, "key.data_key_created")
    assert len(events) == 1 and events[0][0]["master_key_id"].startswith("local-file:v")


def test_rotation_writes_one_event_per_rewrapped_tenant(database, local_key_file):
    c, d = _org(database, "re-d"), _org(database, "re-e")
    for org in (c, d):
        with database.app_scope(org.id) as conn:
            keyring.encrypt_field(conn, org.id, keyring.TOTP_COLUMN, uuid.uuid4(), "x")
    version = crypto.add_local_key(local_key_file)
    crypto.key_provider.cache_clear()
    with database.owner_conn() as conn:
        keyring.rotate(conn, crypto.key_provider())
        assert keyring.rotate(conn, crypto.key_provider()) == 0  # لا تدوير ولا حدث
        for org in (c, d):
            events = _key_events(conn, org.id, "key.rotated")
            assert len(events) == 1
            assert events[0][0]["to_master_key_id"] == f"local-file:v{version}"
    with database.app_scope(c.id) as conn:
        assert check_chain(conn, c.id).intact
