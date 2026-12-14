"""T-006b على PostgreSQL حقيقي: الدخول و MFA والجلسات و CSRF والقفل، والإبطال، والعزل (A6)."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.commercial.api import LicenseState
from app.identity import auth, mfa, routes, sessions, users
from app.identity.settings import identity_settings
from app.identity.web import CSRF_HEADER, SESSION_COOKIE
from app.main import create_app
from app.policy.api import Grant, Role, Scope, ScopeKind, Subject
from app.shared import keyring
from tests.licensing_helpers import StaticLicence

ACTIVE = LicenseState.ACTIVE
PASSWORD = "correct horse battery"  # noqa: S105 - كلمة مرور اختبار
WRONG = "wrong password"  # noqa: S105
SETTINGS = identity_settings()


@dataclass(frozen=True)
class Org:
    id: uuid.UUID
    slug: str
    admin_id: uuid.UUID
    admin_email: str

    def admin(self) -> Subject:
        return Subject(self.admin_id, self.id, frozenset({Grant(Role.SYSTEM_ADMIN)}), ACTIVE)


def _org(database, label) -> Org:
    slug = f"{label}-{uuid.uuid4().hex[:8]}"
    email = f"admin@{slug}.test"
    with database.app_conn() as conn:
        created = users.create_tenant(
            conn, slug=slug, name=label, admin_email=email, admin_name="مدير", market="ae"
        )
    return Org(created.tenant_id, slug, created.admin_id, email)


@pytest.fixture(scope="module")
def orgs(database):
    return _org(database, "auth-a"), _org(database, "auth-b")


def accept(database, token, password=PASSWORD) -> list[str]:
    """قبول دعوة بالخدمة: سر TOTP ثم كلمة المرور وأول رمز (Q-17)."""
    now = datetime.now(UTC)
    with database.app_conn() as conn:
        secret = auth.begin_invitation(conn, token, now=now).secret
        code = mfa.current_code(secret, SETTINGS, now)
        return auth.accept_invitation(conn, token, password, code, now=now)


def _member(database, org, *grants) -> tuple[uuid.UUID, str]:
    """مستخدم قَبِل دعوته (كلمة المرور و MFA مسجّلان)."""
    email = f"m-{uuid.uuid4().hex[:8]}@{org.slug}.test"
    with database.app_scope(org.id) as conn:
        user, invitation = users.create_user(conn, org.admin(), email=email, display_name="عضو")
        for grant in grants:
            users.assign_role(conn, org.admin(), user.id, grant)
    accept(database, invitation.token)
    return user.id, email


def _secret(database, org, user_id) -> str:
    with database.app_scope(org.id) as conn:
        blob = conn.execute(
            "SELECT mfa_secret_enc FROM identity.users WHERE id = %s", (user_id,)
        ).fetchone()[0]
        return keyring.decrypt_field(conn, org.id, keyring.TOTP_COLUMN, user_id, blob)


def fresh_code(database, org, user_id) -> str:
    """رمز TOTP الآن بعد محو حارس إعادة الاستخدام (بدور المالك؛ للاختبار فقط)."""
    with database.owner_conn() as conn:
        conn.execute("UPDATE identity.users SET mfa_last_step = NULL WHERE id = %s", (user_id,))
    return mfa.current_code(_secret(database, org, user_id), SETTINGS, datetime.now(UTC))


def _activate(database, org, email, now, user_id) -> sessions.IssuedSession:
    """دخول كامل بالخدمة وبزمن محدد: كلمة مرور، ثم رمز TOTP."""
    secret = _secret(database, org, user_id)
    with database.app_conn() as conn:
        issued = auth.login(conn, tenant_slug=org.slug, email=email, password=PASSWORD, now=now)
        code = mfa.current_code(secret, SETTINGS, now)
        return auth.complete_mfa(conn, issued.token, issued.csrf, code, now=now).session


def _authenticate(database, token, now):
    with database.app_conn() as conn:
        return auth.authenticate(conn, token, now=now)


def _actions(database, org):
    with database.app_scope(org.id) as conn:
        return [r[0] for r in conn.execute("SELECT action FROM audit.events ORDER BY seq")]


@pytest.fixture
def http(database):
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = StaticLicence()
    return TestClient(app, base_url="https://testserver")


# --- التدفق الكامل عبر HTTP ---


def test_full_flow_login_verify_use_and_logout(database, orgs, http):
    a, _ = orgs
    user_id, email = _member(database, a, Grant(Role.SYSTEM_ADMIN))
    login = http.post("/auth/login", json={"tenant": a.slug, "email": email, "password": PASSWORD})
    assert login.status_code == 200 and login.json()["state"] == "mfa_pending"
    cookie = login.headers.get_list("set-cookie")
    assert any("HttpOnly" in c and "Secure" in c and "SameSite=strict" in c
               for c in cookie if c.startswith(SESSION_COOKIE))  # fmt: skip
    csrf = {CSRF_HEADER: login.json()["csrf_token"]}
    assert http.get("/users").status_code == 401  # الجلسة المعلقة لا تُدخل
    code = fresh_code(database, a, user_id)
    assert http.post("/auth/mfa/verify", json={"code": code}).status_code == 401  # بلا CSRF
    verified = http.post("/auth/mfa/verify", json={"code": code}, headers=csrf)
    assert verified.status_code == 200, verified.text
    body = verified.json()
    assert body["state"] == "active" and body["recovery_codes"] == []
    csrf = {CSRF_HEADER: body["csrf_token"]}
    assert body["csrf_token"] != login.json()["csrf_token"]  # رموز جديدة بعد MFA
    assert http.get("/users").status_code == 200
    new_user = {"email": f"n-{uuid.uuid4().hex[:6]}@x.test", "display_name": "ن",
                "password": PASSWORD}  # fmt: skip
    assert http.post("/users", json=new_user).status_code == 403  # بلا CSRF
    assert http.post("/users", json=new_user, headers={CSRF_HEADER: "wrong"}).status_code == 403
    assert http.post("/users", json=new_user, headers=csrf).status_code == 201
    assert http.post("/auth/logout", headers=csrf).status_code == 204
    assert http.get("/users").status_code == 401
    assert _actions(database, a)[-4:] == [
        "auth.login_succeeded", "user.created", "user.invitation_issued", "auth.logout",
    ]  # fmt: skip


def test_one_generic_failure_for_every_reason(database, orgs, http):
    a, _ = orgs
    _, email = _member(database, a)
    attempts = [
        {"tenant": "no-such-tenant", "email": email, "password": PASSWORD},
        {"tenant": a.slug, "email": "nobody@x.test", "password": PASSWORD},
        {"tenant": a.slug, "email": email, "password": WRONG},
    ]
    responses = [http.post("/auth/login", json=body) for body in attempts]
    assert {r.status_code for r in responses} == {401}
    assert len({r.text for r in responses}) == 1
    assert http.post("/auth/mfa/verify", json={"code": "123456"}).status_code == 401


# --- MFA: الرموز وإعادة الاستخدام ورموز الاسترداد ---


def test_second_login_needs_totp_and_rejects_replay(database, orgs):
    a, _ = orgs
    user_id, email = _member(database, a)
    t0 = datetime(2030, 1, 1, 9, 0, tzinfo=UTC)
    _activate(database, a, email, t0, user_id)
    secret = _secret(database, a, user_id)
    with database.app_conn() as conn:
        issued = auth.login(conn, tenant_slug=a.slug, email=email, password=PASSWORD, now=t0)
        assert issued.state == sessions.MFA_PENDING
        with pytest.raises(auth.AuthFailed):  # الرمز نفسه في الخطوة نفسها
            auth.complete_mfa(
                conn, issued.token, issued.csrf, mfa.current_code(secret, SETTINGS, t0), now=t0
            )
        later = t0 + timedelta(seconds=60)
        result = auth.complete_mfa(
            conn, issued.token, issued.csrf, mfa.current_code(secret, SETTINGS, later), now=later
        )
    assert result.session.state == sessions.ACTIVE and result.recovery_codes == []


def test_recovery_code_works_once(database, orgs):
    a, _ = orgs
    user_id, email = _member(database, a)
    t0 = datetime.now(UTC)  # رمز إعادة التسجيل بمدة من الآن
    with database.app_scope(a.id) as conn:
        token = users.reset_mfa(conn, a.admin(), user_id).token
    with database.app_conn() as conn:
        secret = auth.begin_invitation(conn, token, now=t0, purpose="mfa_reset").secret
        code = mfa.current_code(secret, SETTINGS, t0)
        codes = auth.reenroll_mfa(conn, token, PASSWORD, code, now=t0)
        for expected in (True, False):
            pending = auth.login(conn, tenant_slug=a.slug, email=email, password=PASSWORD, now=t0)
            if expected:
                assert auth.complete_mfa(conn, pending.token, pending.csrf, codes[0], now=t0)
            else:
                with pytest.raises(auth.AuthFailed):
                    auth.complete_mfa(conn, pending.token, pending.csrf, codes[0], now=t0)
    with database.app_scope(a.id) as conn:
        hashes = conn.execute(
            "SELECT code_hash FROM identity.mfa_recovery_codes WHERE user_id = %s", (user_id,)
        ).fetchall()
    assert len(hashes) == 10 and all(codes[0] not in h[0] for h in hashes)


def test_pending_session_expires_after_the_challenge_ttl(database, orgs):
    a, _ = orgs
    user_id, email = _member(database, a)
    t0 = datetime(2030, 1, 3, 9, 0, tzinfo=UTC)
    later = t0 + timedelta(minutes=6)
    code = mfa.current_code(_secret(database, a, user_id), SETTINGS, later)
    with database.app_conn() as conn:
        issued = auth.login(conn, tenant_slug=a.slug, email=email, password=PASSWORD, now=t0)
        with pytest.raises(auth.AuthFailed):
            auth.complete_mfa(conn, issued.token, issued.csrf, code, now=later)


# --- القفل التصاعدي ---


def test_progressive_lockout_after_threshold(database, orgs):
    a, _ = orgs
    user_id, email = _member(database, a)
    t0 = datetime(2030, 1, 4, 9, 0, tzinfo=UTC)
    with database.app_conn() as conn:
        for _ in range(SETTINGS.lockout_threshold):
            with pytest.raises(auth.AuthFailed):
                auth.login(conn, tenant_slug=a.slug, email=email, password=WRONG, now=t0)
        with pytest.raises(auth.AuthFailed):  # الصحيحة لا تكفي أثناء القفل
            auth.login(conn, tenant_slug=a.slug, email=email, password=PASSWORD, now=t0)
        after = t0 + SETTINGS.lockout_base_delay
        assert auth.login(conn, tenant_slug=a.slug, email=email, password=PASSWORD, now=after)
    with database.app_scope(a.id) as conn:
        rows = conn.execute(
            "SELECT details FROM audit.events WHERE action = 'auth.login_failed' "
            "AND resource->>'id' = %s ORDER BY seq",
            (str(user_id),),
        ).fetchall()
        attempts = conn.execute(
            "SELECT failed_attempts, locked_until FROM identity.users WHERE id = %s", (user_id,)
        ).fetchone()
    reasons = [r[0]["reason"] for r in rows]
    assert reasons == ["bad_password"] * 5 + ["locked"]
    assert rows[4][0]["locked_seconds"] == 60
    # كلمة المرور الصحيحة لا تصفّر العداد؛ يصفّره نجاح MFA وحده، فلا تتجدد محاولات تخمين MFA.
    assert attempts[0] == SETTINGS.lockout_threshold


def test_bad_mfa_codes_count_towards_the_lockout(database, orgs):
    a, _ = orgs
    user_id, email = _member(database, a)
    t0 = datetime(2030, 1, 5, 9, 0, tzinfo=UTC)
    secret = _secret(database, a, user_id)
    with database.app_conn() as conn:
        issued = auth.login(conn, tenant_slug=a.slug, email=email, password=PASSWORD, now=t0)
        for _ in range(SETTINGS.lockout_threshold):
            with pytest.raises(auth.AuthFailed):
                auth.complete_mfa(conn, issued.token, issued.csrf, "000000", now=t0)
        with pytest.raises(auth.AuthFailed):
            auth.complete_mfa(
                conn, issued.token, issued.csrf, mfa.current_code(secret, SETTINGS, t0), now=t0
            )


# --- الجلسات: الخمول والمدة المطلقة والإبطال ---


def test_idle_and_absolute_expiry(database, orgs):
    a, _ = orgs
    user_id, email = _member(database, a)
    t0 = datetime(2030, 1, 6, 9, 0, tzinfo=UTC)
    issued = _activate(database, a, email, t0, user_id)
    assert _authenticate(database, issued.token, t0 + timedelta(minutes=29))
    assert _authenticate(database, issued.token, t0 + timedelta(minutes=58))  # لمسة تمدد الخمول
    assert _authenticate(database, issued.token, t0 + timedelta(minutes=89)) is None
    issued = _activate(database, a, email, t0 + timedelta(minutes=60), user_id)
    for minutes in range(80, 561, 20):
        last = _authenticate(database, issued.token, t0 + timedelta(minutes=minutes))
    assert last is None  # بعد 8 ساعات من بدء الدخول رغم النشاط


@pytest.mark.parametrize("change", ["assign", "revoke", "mfa_reset", "disable"])
def test_role_change_mfa_reset_or_disable_revokes_sessions(database, orgs, change):
    a, _ = orgs
    grant = Grant(Role.REVIEWER, Scope(ScopeKind.CRITERION, "2.1"))
    user_id, email = _member(database, a, grant)
    t0 = datetime(2030, 1, 7, 9, 0, tzinfo=UTC)
    issued = _activate(database, a, email, t0, user_id)
    assert _authenticate(database, issued.token, t0).subject.grants == frozenset({grant})
    with database.app_scope(a.id) as conn:
        if change == "assign":
            users.assign_role(conn, a.admin(), user_id, Grant(Role.REVIEWER))
        elif change == "revoke":
            users.revoke_role(conn, a.admin(), user_id, grant)
        elif change == "mfa_reset":
            users.reset_mfa(conn, a.admin(), user_id)
        else:
            users.update_user(conn, a.admin(), user_id, status="disabled")
    assert _authenticate(database, issued.token, t0) is None
    if change == "mfa_reset":  # ثم رمز إعادة التسجيل، ولا جلسة بكلمة المرور وحدها (Q-24)
        assert _actions(database, a)[-3:] == [
            "auth.mfa_reset", "auth.session_revoked", "user.invitation_issued",
        ]  # fmt: skip
        with database.app_conn() as conn, pytest.raises(auth.AuthFailed):
            auth.login(conn, tenant_slug=a.slug, email=email, password=PASSWORD, now=t0)
        return
    assert _actions(database, a)[-1] == "auth.session_revoked"
    if change == "disable":
        assert _actions(database, a)[-2] == "user.disabled"


# --- صلاحيات /users/{id}/mfa/reset والعزل ---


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
def test_mfa_reset_permission_matrix(database, orgs, http, grants, expected):
    a, _ = orgs
    target, _ = _member(database, a)
    subject = Subject(a.admin_id, a.id, frozenset(grants))
    http.app.dependency_overrides[routes.current_subject] = lambda: subject
    assert http.post(f"/users/{target}/mfa/reset").status_code == expected


def test_mfa_reset_cannot_cross_tenants(database, orgs, http):
    a, b = orgs
    target, _ = _member(database, a)
    http.app.dependency_overrides[routes.current_subject] = b.admin
    assert http.post(f"/users/{target}/mfa/reset").status_code == 404


@pytest.mark.parametrize("table", ["identity.sessions", "identity.mfa_recovery_codes"])
def test_new_tables_are_tenant_isolated(database, orgs, table):
    a, b = orgs
    user_id, email = _member(database, a)
    _activate(database, a, email, datetime(2030, 1, 8, 9, 0, tzinfo=UTC), user_id)
    with database.app_scope(b.id) as conn:
        seen = conn.execute(
            f"SELECT count(*) FROM {table} WHERE tenant_id = %s",  # noqa: S608
            (a.id,),
        ).fetchone()[0]
    assert seen == 0
    with database.app_conn() as conn:
        assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0  # noqa: S608
    with pytest.raises(psycopg.errors.InsufficientPrivilege), database.app_scope(b.id) as conn:
        conn.execute(
            "INSERT INTO identity.sessions (tenant_id, id, user_id, token_hash, csrf_hash, "
            "state, expires_at) VALUES (%s, %s, %s, %s, %s, 'active', now())",
            (a.id, uuid.uuid4(), user_id, "a" * 64, "b" * 64),
        )


def test_definer_lookups_reveal_only_a_tenant_id(database, orgs):
    a, _ = orgs
    with database.app_conn() as conn:
        assert conn.execute("SELECT identity.tenant_by_slug(%s)", (a.slug,)).fetchone()[0] == a.id
        assert conn.execute("SELECT identity.session_tenant(%s)", ("0" * 64,)).fetchone()[0] is None
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("UPDATE identity.sessions SET expires_at = now()")
