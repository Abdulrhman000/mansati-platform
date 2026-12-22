"""T-006c على PostgreSQL حقيقي: الدعوات، و bootstrap، وتعديل المستخدم وتعطيله، وتغيير كلمة المرور،
و ``GET /auth/session``، مع اختبارات الصلاحيات والتسرب (A6)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.identity import auth, bootstrap, mfa, routes, sessions, users
from app.identity.web import CSRF_HEADER
from app.main import create_app
from app.policy.api import Grant, PermissionDenied, Role, Subject
from app.shared import keyring
from tests.integration.test_auth_pg import PASSWORD, SETTINGS, WRONG, _member, _org, accept
from tests.licensing_helpers import StaticLicence

NEW_PASSWORD = "another long passphrase"  # noqa: S105 - كلمة مرور اختبار


@pytest.fixture(scope="module")
def orgs(database):
    return _org(database, "adm-a"), _org(database, "adm-b")


@pytest.fixture
def http(database):
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = StaticLicence()
    return TestClient(app, base_url="https://testserver")


def _actions(database, org):
    with database.app_scope(org.id) as conn:
        return [r[0] for r in conn.execute("SELECT action FROM audit.events ORDER BY seq")]


def _login(database, http, org, email, password=PASSWORD) -> dict[str, str]:
    """دخول كامل عبر HTTP لمستخدم مسجّل MFA؛ يعيد ترويسة CSRF للجلسة النشطة."""
    login = http.post(
        "/auth/login", json={"tenant": org.slug, "email": email, "password": password}
    )
    assert login.status_code == 200, login.text
    with database.owner_conn() as conn:  # مالك: يقرأ السر، ويمحو حارس إعادة الاستخدام للاختبار
        user_id, blob = conn.execute(
            "UPDATE identity.users SET mfa_last_step = NULL WHERE tenant_id = %s AND email = %s "
            "RETURNING id, mfa_secret_enc",
            (org.id, email),
        ).fetchone()
        secret = keyring.decrypt_field(conn, org.id, keyring.TOTP_COLUMN, user_id, blob)
    code = mfa.current_code(secret, SETTINGS, datetime.now(UTC))
    verify = http.post(
        "/auth/mfa/verify", json={"code": code}, headers={CSRF_HEADER: login.json()["csrf_token"]}
    )
    assert verify.status_code == 200, verify.text
    return {CSRF_HEADER: verify.json()["csrf_token"]}


# --- الدعوات (Q-17) ---


def test_invitation_sets_password_and_mfa_together(database, orgs, http):
    a, _ = orgs
    http.app.dependency_overrides[routes.current_subject] = a.admin
    email = f"inv-{uuid.uuid4().hex[:6]}@x.test"
    created = http.post("/users", json={"email": email, "display_name": "مدعو"})
    http.app.dependency_overrides.clear()
    assert created.status_code == 201, created.text
    invitation = created.json()["invitation"]
    token = invitation["token"]
    assert invitation["path"] == f"/invite#{token}" and invitation["purpose"] == "invitation"
    login = {"tenant": a.slug, "email": email, "password": PASSWORD}
    assert http.post("/auth/login", json=login).status_code == 401  # قبل القبول: لا كلمة مرور
    secret = http.post("/auth/invitation/begin", json={"token": token}).json()["secret"]
    code = mfa.current_code(secret, SETTINGS, datetime.now(UTC))
    body = {"token": token, "password": PASSWORD, "code": code}
    weak = http.post("/auth/invitation/accept", json=body | {"password": "short"})
    assert weak.status_code == 422  # والدعوة تبقى صالحة
    assert http.post("/auth/invitation/accept", json=body | {"code": "000000"}).status_code == 401
    accepted = http.post("/auth/invitation/accept", json=body)
    assert accepted.status_code == 200 and len(accepted.json()["recovery_codes"]) == 10
    assert http.post("/auth/invitation/accept", json=body).status_code == 401  # مرة واحدة
    assert http.post("/auth/invitation/begin", json={"token": token}).status_code == 401
    assert http.post("/auth/login", json=login).json()["state"] == "mfa_pending"
    with database.app_scope(a.id) as conn:
        stored = conn.execute(
            "SELECT token_hash, used_at FROM identity.invitations i JOIN identity.users u "
            "ON u.id = i.user_id WHERE u.email = %s",
            (email,),
        ).fetchone()
        events = [
            r[0]
            for r in conn.execute(
                "SELECT action FROM audit.events WHERE resource->>'id' = "
                "(SELECT id::text FROM identity.users WHERE email = %s) ORDER BY seq",
                (email,),
            )
        ]
    assert stored[0] == sessions.token_hash(token) and stored[1] is not None
    assert events[:6] == ["user.created", "user.invitation_issued", "auth.login_failed",
                          "user.password_changed", "user.invitation_accepted",
                          "auth.mfa_enrolled"]  # fmt: skip


def test_expired_or_unknown_invitation_fails(database, orgs):
    a, _ = orgs
    with database.app_scope(a.id) as conn:
        _, invitation = users.create_user(conn, a.admin(), email="late@x.test", display_name="م")
    later = invitation.expires_at + timedelta(seconds=1)
    with database.app_conn() as conn:
        for token in (invitation.token, "x" * 43):
            with pytest.raises(auth.AuthFailed):
                auth.begin_invitation(conn, token, now=later)


# --- bootstrap (Q-14) ---


def test_bootstrap_creates_tenant_and_prints_one_invitation(database, monkeypatch, capsys):
    monkeypatch.setattr(bootstrap.DbSettings, "from_env", lambda role: database.app)
    slug = f"boot-{uuid.uuid4().hex[:6]}"
    args = ["--tenant-slug", slug, "--tenant-name", "جهة", "--market", "sa",
            "--admin-email", "root@b.test", "--admin-name", "المدير"]  # fmt: skip
    assert bootstrap.main(args) == 0
    out = capsys.readouterr().out
    token = next(line for line in out.splitlines() if line.startswith("/invite#"))[8:]
    assert bootstrap.main(args) == 1  # لا تكرار ولا دعوة ثانية
    assert "موجود" in capsys.readouterr().err
    accept(database, token)
    with database.app_conn() as conn:
        issued = auth.login(
            conn, tenant_slug=slug, email="root@b.test", password=PASSWORD, now=datetime.now(UTC)
        )
        tenant_id = issued.tenant_id
    assert issued.state == sessions.MFA_PENDING
    with database.app_scope(tenant_id) as conn:
        actions = [r[0] for r in conn.execute("SELECT action FROM audit.events ORDER BY seq")]
    assert actions[:3] == ["tenant.created", "user.created", "user.role_assigned"]
    with database.app_scope(tenant_id) as conn:  # السوق يُضبط عند التأهيل (Q-242)
        created = conn.execute(
            "SELECT details FROM audit.events WHERE action = 'tenant.created'"
        ).fetchone()[0]
        market = conn.execute("SELECT market FROM identity.tenants").fetchone()[0]
    assert created == {"market": "sa"} and market == "sa"


@pytest.mark.parametrize("market", [None, "eg", "AE"])
def test_bootstrap_requires_a_known_market(market):
    """Q-242: لا قيمة افتراضية للسوق عند التأهيل."""
    extra = [] if market is None else ["--market", market]
    args = ["--tenant-slug", "x", "--tenant-name", "جهة", "--admin-email", "a@b.test",
            "--admin-name", "المدير", *extra]  # fmt: skip
    with pytest.raises(SystemExit):
        bootstrap.parse_args(args)


# --- PATCH /users/{id} ---


def test_patch_updates_and_disable_revokes(database, orgs, http):
    a, _ = orgs
    user_id, email = _member(database, a)
    member_csrf = _login(database, http, a, email)
    member_cookies = dict(http.cookies)
    http.cookies.clear()
    http.app.dependency_overrides[routes.current_subject] = a.admin
    renamed = http.patch(f"/users/{user_id}", json={"display_name": "اسم جديد"})
    disabled = http.patch(f"/users/{user_id}", json={"status": "disabled"})
    again = http.patch(f"/users/{user_id}", json={"status": "disabled"})
    http.app.dependency_overrides.clear()
    assert renamed.json()["display_name"] == "اسم جديد"
    assert disabled.json()["status"] == "disabled" and again.status_code == 200
    http.cookies.update(member_cookies)
    assert http.get("/auth/session", headers=member_csrf).status_code == 401
    login = {"tenant": a.slug, "email": email, "password": PASSWORD}
    assert http.post("/auth/login", json=login).status_code == 401
    assert _actions(database, a)[-4:] == [
        "user.updated", "user.disabled", "auth.session_revoked", "auth.login_failed",
    ]  # fmt: skip


# --- POST /users/{id}/password ---


def test_password_change_is_self_only_and_revokes_sessions(database, orgs, http):
    a, b = orgs
    user_id, email = _member(database, a)
    other_id, _ = _member(database, a)
    csrf = _login(database, http, a, email)
    body = {"current_password": PASSWORD, "new_password": NEW_PASSWORD}
    assert http.post(f"/users/{other_id}/password", json=body, headers=csrf).status_code == 403
    assert http.post(f"/users/{b.admin_id}/password", json=body, headers=csrf).status_code == 403
    assert http.post(f"/users/{user_id}/password", json=body).status_code == 403  # بلا CSRF
    wrong = http.post(f"/users/{user_id}/password", json=body | {"current_password": WRONG},
                      headers=csrf)  # fmt: skip
    weak = http.post(f"/users/{user_id}/password", json=body | {"new_password": "short"},
                     headers=csrf)  # fmt: skip
    assert (wrong.status_code, weak.status_code) == (401, 422)
    assert http.post(f"/users/{user_id}/password", json=body, headers=csrf).status_code == 204
    assert http.get("/auth/session").status_code == 401  # الجلسة الحالية أُبطلت كذلك
    assert _actions(database, a)[-2:] == ["user.password_changed", "auth.session_revoked"]
    old = {"tenant": a.slug, "email": email, "password": PASSWORD}
    assert http.post("/auth/login", json=old).status_code == 401
    assert _login(database, http, a, email, NEW_PASSWORD)


def test_admin_cannot_set_another_users_password(database, orgs, http):
    a, _ = orgs
    user_id, _ = _member(database, a)
    http.app.dependency_overrides[routes.current_subject] = a.admin
    body = {"current_password": PASSWORD, "new_password": NEW_PASSWORD}
    assert http.post(f"/users/{user_id}/password", json=body).status_code == 403


# --- GET /auth/session (Q-21) ---


def test_session_state_for_the_ui_shows_only_own_tenant(database, orgs, http):
    a, b = orgs
    user_id, email = _member(database, a, Grant(Role.REVIEWER))
    csrf = _login(database, http, a, email)
    info = http.get("/auth/session")
    assert info.status_code == 200, info.text
    body = info.json()
    assert body["user_id"] == str(user_id) and body["tenant_slug"] == a.slug
    assert body["tenant_id"] == str(a.id) != str(b.id)
    assert body["roles"] == [{"role": "reviewer", "scope_kind": "tenant", "scope_id": "",
                              "manages_structure": False}]  # fmt: skip
    assert body["mfa_enabled"] is True and body["csrf_token"] == csrf[CSRF_HEADER]
    assert http.cookies.get("__Host-mansati_csrf") == csrf[CSRF_HEADER]
    http.cookies.clear()
    assert http.get("/auth/session").status_code == 401


def test_update_user_service_cannot_cross_tenants(database, orgs):
    a, b = orgs
    with database.app_scope(b.id) as conn, pytest.raises(users.UserNotFound):
        users.update_user(conn, b.admin(), a.admin_id, status="disabled")
    reviewer = Subject(a.admin_id, a.id, frozenset({Grant(Role.REVIEWER)}))
    with database.app_scope(a.id) as conn, pytest.raises(PermissionDenied):
        users.update_user(conn, reviewer, a.admin_id, display_name="x")
