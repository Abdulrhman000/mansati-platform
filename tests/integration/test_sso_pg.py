"""T-019a2 على PostgreSQL حقيقي: الدخول بـ OIDC عبر HTTP بمزود محلي (tests/fake_idp.py)، والربط بلا
إنشاء تلقائي (Q-17)، و MFA بـ amr وإلا TOTP (Q-12)، والتدقيق، والعزل (A6)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from app.audit.api import check_chain
from app.identity import auth, oidc, sessions, sso, sso_providers, users
from app.identity.auth_routes import SSO_COOKIE
from app.identity.web import CSRF_HEADER
from app.main import create_app
from tests.fake_idp import CLIENT_ID, CLIENT_SECRET, DROP, FakeIdP
from tests.integration.test_auth_pg import _activate, _member, _org, fresh_code
from tests.licensing_helpers import StaticLicence


@pytest.fixture(autouse=True)
def _fresh_cache():
    oidc.clear_cache()
    yield
    oidc.clear_cache()


@pytest.fixture(scope="module")
def orgs(database):
    return _org(database, "oidc-a"), _org(database, "oidc-b")


def _provider(database, org, idp, **overrides) -> uuid.UUID:
    values = {
        "name": "IdP",
        "issuer": idp.issuer,
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
        "redirect_uri": "https://mansati.test/sso/callback",
        "allowed_domains": [f"{org.slug}.test"],
    } | overrides
    with database.app_scope(org.id) as conn:
        return sso_providers.create(conn, org.admin(), **values).id


@pytest.fixture
def idp():
    return FakeIdP()


@pytest.fixture
def http(database, idp):
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = StaticLicence()
    app.state.sso_transport = idp
    return TestClient(app, base_url="https://testserver")


def _start(http, org, provider_id):
    return http.get(f"/auth/sso/{provider_id}/start", params={"tenant": org.slug})


def _sso(http, idp, org, provider_id, *, sub=None, email, **claims):
    started = _start(http, org, provider_id)
    assert started.status_code == 200, started.text
    code, state = idp.authorize(
        started.json()["authorization_url"], sub=sub or f"sub-{email}", email=email, **claims
    )
    return http.post(f"/auth/sso/{provider_id}/callback", json={"state": state, "code": code})


def _events(database, org, action):
    with database.app_scope(org.id) as conn:
        return [
            (row[0], row[1])
            for row in conn.execute(
                "SELECT resource->>'id', details FROM audit.events WHERE action = %s ORDER BY seq",
                (action,),
            )
        ]


def _last_failure(database, org) -> dict:
    return _events(database, org, "auth.login_failed")[-1][1]


# --- المسار السعيد ---


def test_first_login_links_by_verified_email_then_by_sub_only(database, orgs, http, idp):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    user_id, email = _member(database, a)
    response = _sso(http, idp, a, provider_id, sub="entra-1", email=email.upper())
    assert response.status_code == 200, response.text
    assert response.json()["state"] == "active"
    assert http.get("/auth/session").json()["user_id"] == str(user_id)
    _, details = _events(database, a, "auth.login_succeeded")[-1]
    assert details == {
        "method": "oidc", "mfa_method": "idp_amr", "provider_id": str(provider_id), "linked": True,
    }  # fmt: skip
    # بعد الربط: (المزود، sub) وحده، ولو تغير البريد أو خرج نطاقه
    again = _sso(http, idp, a, provider_id, sub="entra-1", email="renamed@elsewhere.test")
    assert (
        again.status_code == 200
        and _events(database, a, "auth.login_succeeded")[-1][1]["linked"] is False
    )
    # sub آخر بالبريد نفسه لا يُربط بالمستخدم نفسه
    other = _sso(http, idp, a, provider_id, sub="entra-2", email=email)
    assert other.status_code == 401
    assert _last_failure(database, a)["reason"] == "already_linked"
    with database.app_scope(a.id) as conn:
        assert check_chain(conn, a.id).intact


def test_without_amr_mfa_the_local_totp_completes_the_session(database, orgs, http, idp):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    user_id, email = _member(database, a)
    pending = _sso(http, idp, a, provider_id, email=email, amr=["pwd"])
    assert pending.status_code == 200 and pending.json()["state"] == "mfa_pending"
    assert http.get("/auth/session").status_code == 401  # المعلقة ليست جلسة
    verify = http.post(
        "/auth/mfa/verify",
        json={"code": fresh_code(database, a, user_id)},
        headers={CSRF_HEADER: pending.json()["csrf_token"]},
    )
    assert verify.status_code == 200 and verify.json()["state"] == "active"
    _, details = _events(database, a, "auth.login_succeeded")[-1]
    assert details == {"mfa_method": "totp", "method": "oidc"}


def test_pending_invitee_needs_amr_mfa_which_revokes_the_invitation(database, orgs, http, idp):
    """Q-44 (T-019b): المدعو لا جلسة له بلا MFA من المزود؛ ومعه تُبطل دعوته مرة واحدة."""
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    email = f"new-{uuid.uuid4().hex[:6]}@{a.slug}.test"
    with database.app_scope(a.id) as conn:  # دعوة لم تُقبل: لا TOTP
        user, invitation = users.create_user(conn, a.admin(), email=email, display_name="مدعو")
    for amr in (DROP, ["pwd"]):
        no_amr = _sso(http, idp, a, provider_id, email=email, amr=amr)
        assert no_amr.status_code == 401 and http.get("/auth/session").status_code == 401
        assert _last_failure(database, a) | {"provider_id": "-"} == {
            "reason": "invitation_pending", "method": "oidc", "provider_id": "-",
        }  # fmt: skip
        assert _events(database, a, "auth.login_failed")[-1][0] == str(user.id)
    assert not [e for e in _events(database, a, "user.invitation_revoked") if e[0] == str(user.id)]
    assert _sso(http, idp, a, provider_id, email=email, amr=["hwk"]).status_code == 200
    assert http.get("/auth/session").json()["user_id"] == str(user.id)
    revoked = [d for r, d in _events(database, a, "user.invitation_revoked") if r == str(user.id)]
    assert revoked == [{"count": 1, "reason": "sso_login"}]
    with database.app_conn() as conn, pytest.raises(auth.AuthFailed):
        auth.begin_invitation(conn, invitation.token, now=datetime.now(UTC))  # الرمز مُبطل
    # دخول لاحق بـ MFA: لا دعوة معلقة، فلا حدث إبطال ثانٍ
    assert _sso(http, idp, a, provider_id, email=email, amr=["mfa"]).status_code == 200
    assert (
        len([e for e in _events(database, a, "user.invitation_revoked") if e[0] == str(user.id)])
        == 1
    )


# --- رمز الهوية المرفوض ---


@pytest.mark.parametrize(
    ("claims", "reason"),
    [
        ({"alg": "forged"}, "bad_signature"),
        ({"alg": "none"}, "bad_signature"),
        ({"alg": "HS256"}, "bad_signature"),
        ({"iss": "https://evil.test"}, "invalid_claim:iss"),
        ({"aud": "someone-else"}, "invalid_claim:aud"),
        ({"aud": [CLIENT_ID, "other"]}, "invalid_claim:azp"),
        ({"azp": "other"}, "invalid_claim:azp"),
        ({"exp": 1_000_000}, "expired_token:exp"),
        ({"iat": 4_000_000_000}, "invalid_claim:iat"),
        ({"nonce": "replayed-nonce"}, "invalid_claim:nonce"),
        ({"nonce": DROP}, "invalid_claim:nonce"),
        ({"email_verified": False}, "email_unverified"),
        ({"email_verified": "true"}, "email_unverified"),
        ({"email": DROP}, "email_missing"),
        ({"email": "someone@not-allowed.test"}, "domain_not_allowed"),
        ({"sub": "x" * 300}, "bad_sub"),
    ],
)
def test_rejected_tokens_are_audited_and_issue_no_session(
    database, orgs, http, idp, claims, reason
):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    _, email = _member(database, a)
    response = _sso(http, idp, a, provider_id, **({"email": email} | claims))
    assert response.status_code == 401 and response.json()["detail"] == auth.GENERIC_FAILURE
    assert _last_failure(database, a)["reason"] == reason
    assert http.get("/auth/session").status_code == 401


def test_es256_is_accepted_and_key_rotation_refetches_jwks(database, orgs, http, idp):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    _, email = _member(database, a)
    assert _sso(http, idp, a, provider_id, email=email, alg="ES256").status_code == 200
    jwks_calls = idp.calls.count(f"{idp.issuer}/jwks")
    idp.rotate()
    assert _sso(http, idp, a, provider_id, email=email).status_code == 200
    assert idp.calls.count(f"{idp.issuer}/jwks") == jwks_calls + 1
    discovery = f"{idp.issuer}/.well-known/openid-configuration"
    assert idp.calls.count(discovery) == 1  # الاكتشاف من الذاكرة المؤقتة


def test_unknown_user_is_never_created(database, orgs, http, idp):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    with database.app_scope(a.id) as conn:
        before = conn.execute("SELECT count(*) FROM identity.users").fetchone()[0]
    response = _sso(http, idp, a, provider_id, email=f"ghost@{a.slug}.test")
    assert response.status_code == 401
    assert _last_failure(database, a)["reason"] == "unknown_user"
    with database.app_scope(a.id) as conn:
        assert conn.execute("SELECT count(*) FROM identity.users").fetchone()[0] == before


# --- state و PKCE وربط المتصفح ---


def test_state_is_single_use_even_after_success(database, orgs, http, idp):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    _, email = _member(database, a)
    started = _start(http, a, provider_id).json()["authorization_url"]
    code, state = idp.authorize(started, sub="s", email=email)
    first = http.post(f"/auth/sso/{provider_id}/callback", json={"state": state, "code": code})
    assert first.status_code == 200
    code2, _ = idp.authorize(started, sub="s", email=email)
    replay = http.post(f"/auth/sso/{provider_id}/callback", json={"state": state, "code": code2})
    assert replay.status_code == 401


def test_pkce_mismatch_fails_at_the_token_endpoint(database, orgs, http, idp):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    _, email = _member(database, a)
    started = _start(http, a, provider_id).json()["authorization_url"]
    code, state = idp.authorize(started, sub="s", email=email, challenge="attacker-challenge")
    response = http.post(f"/auth/sso/{provider_id}/callback", json={"state": state, "code": code})
    assert response.status_code == 401
    assert _last_failure(database, a)["reason"] == "token_error"


def test_callback_from_another_browser_is_rejected(database, orgs, http, idp):
    """منع CSRF الدخول: state صالح بلا cookie الربط (متصفح الضحية) ← رفض، والطلب مستهلك."""
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    _, email = _member(database, a)
    started = _start(http, a, provider_id)
    assert SSO_COOKIE in started.cookies
    code, state = idp.authorize(started.json()["authorization_url"], sub="s", email=email)
    http.cookies.clear()
    response = http.post(f"/auth/sso/{provider_id}/callback", json={"state": state, "code": code})
    assert response.status_code == 401
    assert _last_failure(database, a)["reason"] == "browser_mismatch"


def test_expired_state_is_rejected(database, orgs, idp):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    _, email = _member(database, a)
    now = datetime.now(UTC)
    with database.app_conn() as conn:
        started = sso.start(
            conn, tenant_slug=a.slug, provider_id=provider_id, transport=idp, now=now
        )
        code, state = idp.authorize(started.authorization_url, sub="s", email=email)
        late = now + sso.identity_settings().sso_state_ttl + timedelta(seconds=1)
        with pytest.raises(auth.AuthFailed):
            sso.callback(
                conn, provider_id=provider_id, state=state, code=code,
                binding=started.binding, transport=idp, now=late,
            )  # fmt: skip
    assert _last_failure(database, a)["reason"] == "state_expired"


def test_unknown_state_and_unavailable_idp_fail_closed(database, orgs, http, idp):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    bogus = {"state": "s" * 43, "code": "c"}
    assert http.post(f"/auth/sso/{provider_id}/callback", json=bogus).status_code == 401
    unknown_tenant = {"tenant": "no-such-tenant"}
    assert http.get(f"/auth/sso/{provider_id}/start", params=unknown_tenant).status_code == 401
    idp.down = True
    assert _start(http, a, provider_id).status_code == 401
    assert _start(http, a, uuid.uuid4()).status_code == 401
    assert isinstance(sso.default_transport(), oidc.UrllibTransport)


# --- المستخدم والمزود المعطلان ---


def test_disabled_user_cannot_log_in(database, orgs, http, idp):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    user_id, email = _member(database, a)
    assert _sso(http, idp, a, provider_id, sub="dis", email=email).status_code == 200
    with database.app_scope(a.id) as conn:
        users.update_user(conn, a.admin(), user_id, status="disabled")
    assert _sso(http, idp, a, provider_id, sub="dis", email=email).status_code == 401
    assert _last_failure(database, a)["reason"] == "disabled"
    # ولا يُربط معطل لأول مرة
    other_id, other = _member(database, a)
    with database.app_scope(a.id) as conn:
        users.update_user(conn, a.admin(), other_id, status="disabled")
    assert _sso(http, idp, a, provider_id, email=other).status_code == 401
    assert _last_failure(database, a)["reason"] == "disabled"


def test_locked_user_cannot_log_in(database, orgs, http, idp):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    user_id, email = _member(database, a)
    with database.owner_conn() as conn:
        conn.execute(
            "UPDATE identity.users SET locked_until = now() + interval '1 hour' WHERE id = %s",
            (user_id,),
        )
    assert _sso(http, idp, a, provider_id, email=email).status_code == 401
    assert _last_failure(database, a)["reason"] == "locked"


def test_disabling_a_provider_blocks_login_and_revokes_its_sessions(database, orgs, http, idp):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    user_id, email = _member(database, a)
    assert _sso(http, idp, a, provider_id, email=email).status_code == 200
    oidc_token = http.cookies.get("__Host-mansati_session")
    fresh_code(database, a, user_id)  # يمحو حارس إعادة استخدام TOTP بعد القبول
    password_session = _activate(database, a, email, datetime.now(UTC), user_id)
    started = _start(http, a, provider_id).json()["authorization_url"]  # بدأ قبل التعطيل
    with database.app_scope(a.id) as conn:
        sso_providers.update(conn, a.admin(), provider_id, {"enabled": False}, datetime.now(UTC))
    resource, details = _events(database, a, "auth.session_revoked")[-1]
    assert resource == str(provider_id)
    assert details == {"reason": "sso_provider_disabled", "count": 1, "method": "oidc"}
    with database.app_conn() as conn:
        now = datetime.now(UTC)
        assert auth.authenticate(conn, oidc_token, now=now) is None
        assert auth.authenticate(conn, password_session.token, now=now) is not None
    code, state = idp.authorize(started, sub="s", email=email)
    late = http.post(f"/auth/sso/{provider_id}/callback", json={"state": state, "code": code})
    assert late.status_code == 401
    assert _last_failure(database, a)["reason"] == "provider_disabled"
    assert _start(http, a, provider_id).status_code == 401


# --- العزل بين المستأجرين (A6) ---


def test_providers_states_and_users_do_not_cross_tenants(database, orgs, http, idp):
    a, b = orgs
    provider_a = _provider(database, a, idp)
    provider_b = _provider(database, b, idp, allowed_domains=[f"{a.slug}.test"])
    _, email_a = _member(database, a)
    # مزود A باسم مستأجر B ← غير موجود
    assert _start(http, b, provider_a).status_code == 401
    # state من A مع مزود B ← رفض في سلسلة A
    started = _start(http, a, provider_a).json()["authorization_url"]
    code, state = idp.authorize(started, sub="x", email=email_a)
    assert (
        http.post(f"/auth/sso/{provider_b}/callback", json={"state": state, "code": code})
    ).status_code == 401
    assert _last_failure(database, a)["reason"] == "provider_mismatch"
    # مزود B يقبل نطاق A، لكن مستخدمي A لا يُرون من B
    assert _sso(http, idp, b, provider_b, email=email_a).status_code == 401
    assert _last_failure(database, b)["reason"] == "unknown_user"
    with database.app_scope(b.id) as conn:
        assert conn.execute("SELECT count(*) FROM identity.sso_login_states").fetchone()[0] >= 1
        assert {
            r[0] for r in conn.execute("SELECT DISTINCT tenant_id FROM identity.sso_login_states")
        } == {b.id}


def test_password_sessions_report_their_method(database, orgs):
    a, _ = orgs
    user_id, email = _member(database, a)
    fresh_code(database, a, user_id)
    issued = _activate(database, a, email, datetime.now(UTC), user_id)
    with database.app_scope(a.id) as conn:
        assert sessions.find(conn, issued.token).method == "password"
    assert _events(database, a, "auth.login_succeeded")[-1][1]["method"] == "password"
