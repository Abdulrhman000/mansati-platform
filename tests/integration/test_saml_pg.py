"""T-019b3 على PostgreSQL حقيقي: الدخول بـ SAML 2.0 عبر HTTP بمزود محلي (tests/fake_saml_idp.py)،
والربط بلا إنشاء تلقائي (Q-17)، و MFA بـ AuthnContext وإلا TOTP (Q-12)، والمدعو (Q-44)، والتدقيق،
والعزل (A6)."""

from __future__ import annotations

import copy
import secrets
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from lxml import etree

from app.audit.api import check_chain
from app.identity import auth, saml, sessions, sso, sso_providers, users
from app.identity.auth_routes import SAML_COOKIE, SAML_DONE, SSO_COOKIE
from app.identity.web import CSRF_HEADER, SESSION_COOKIE
from app.main import create_app
from tests.fake_saml_idp import PASSWORD_CONTEXT, FakeSamlIdP, encode, find, key_and_cert
from tests.integration.test_auth_pg import _activate, _member, _org, fresh_code
from tests.licensing_helpers import StaticLicence

ACS = "https://mansati.test/api/auth/saml/acs"
SP = "https://mansati.test/saml"


@pytest.fixture(scope="module")
def orgs(database):
    return _org(database, "saml-a"), _org(database, "saml-b")


@pytest.fixture
def idp():
    return FakeSamlIdP()


@pytest.fixture
def http(database):
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = StaticLicence()
    return TestClient(app, base_url="https://testserver")


def _provider(database, org, idp, **overrides) -> uuid.UUID:
    values = {
        "protocol": "saml",
        "name": "SAML IdP",
        "idp_entity_id": idp.entity_id,
        "sso_url": idp.sso_url,
        "idp_certificates": [idp.cert],
        "sp_entity_id": SP,
        "acs_url": ACS,
        "allowed_domains": [f"{org.slug}.test"],
    } | overrides
    with database.app_scope(org.id) as conn:
        return sso_providers.create(conn, org.admin(), **values).id


def _start(http, org, provider_id):
    return http.get(f"/auth/sso/{provider_id}/start", params={"tenant": org.slug})


def _begin(http, idp, org, provider_id):
    started = _start(http, org, provider_id)
    assert started.status_code == 200, started.text
    assert SAML_COOKIE in started.cookies and SSO_COOKIE not in started.cookies
    return idp.receive(started.json()["authorization_url"])


def _post(http, xml: bytes | str, relay: str):
    body = {"SAMLResponse": xml if isinstance(xml, str) else encode(xml), "RelayState": relay}
    return http.post("/auth/saml/acs", data=body, follow_redirects=False)


def _result(response) -> str:
    assert response.status_code == 303
    location = response.headers["location"]
    assert location.startswith(SAML_DONE)
    return location.removeprefix(SAML_DONE)


def _login(http, idp, org, provider_id, *, name_id, **kwargs) -> str:
    request, relay = _begin(http, idp, org, provider_id)
    return _result(_post(http, idp.response(request, name_id=name_id, **kwargs), relay))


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


def test_first_login_links_by_email_then_by_name_id_only(database, orgs, http, idp):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    user_id, email = _member(database, a)
    assert _login(http, idp, a, provider_id, name_id=email.upper()) == "active"
    assert SAML_COOKIE not in http.cookies  # cookie الربط مُزال
    session = http.get("/auth/session")
    assert session.status_code == 200 and session.json()["user_id"] == str(user_id)
    _, details = _events(database, a, "auth.login_succeeded")[-1]
    assert details == {
        "method": "saml", "mfa_method": "idp_authn_context", "provider_id": str(provider_id),
        "linked": True,
    }  # fmt: skip
    with database.app_scope(a.id) as conn:
        token = http.cookies.get(SESSION_COOKIE)
        assert sessions.find(conn, token).method == "saml"
    # بعد الربط: NameID وحده، ولو خرج عن صيغة البريد ونطاقه
    persistent = "urn:oasis:names:tc:SAML:2.0:nameid-format:persistent"
    assert _login(http, idp, a, provider_id, name_id=email.upper(), name_id_format=persistent) == (
        "active"
    )
    assert _events(database, a, "auth.login_succeeded")[-1][1]["linked"] is False
    with database.app_scope(a.id) as conn:
        assert check_chain(conn, a.id).intact


def test_email_from_a_configured_attribute(database, orgs, http, idp):
    a, _ = orgs
    provider_id = _provider(database, a, idp, email_attribute="mail")
    user_id, email = _member(database, a)
    persistent = "urn:oasis:names:tc:SAML:2.0:nameid-format:persistent"
    no_attr = _login(http, idp, a, provider_id, name_id="opaque-1", name_id_format=persistent)
    assert no_attr == "failed" and _last_failure(database, a)["reason"] == "email_missing"
    assert _login(http, idp, a, provider_id, name_id="opaque-1", name_id_format=persistent,
                  attributes={"mail": email}) == "active"  # fmt: skip
    assert http.get("/auth/session").json()["user_id"] == str(user_id)


def test_without_mfa_context_the_local_totp_completes_the_session(database, orgs, http, idp):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    user_id, email = _member(database, a)
    assert _login(http, idp, a, provider_id, name_id=email, context=PASSWORD_CONTEXT) == (
        "mfa_pending"
    )
    assert http.get("/auth/session").status_code == 401  # المعلقة ليست جلسة
    verify = http.post(
        "/auth/mfa/verify",
        json={"code": fresh_code(database, a, user_id)},
        headers={CSRF_HEADER: http.cookies.get("__Host-mansati_csrf")},
    )
    assert verify.status_code == 200 and verify.json()["state"] == "active"
    assert _events(database, a, "auth.login_succeeded")[-1][1] == {
        "mfa_method": "totp", "method": "saml",
    }  # fmt: skip


def test_user_after_mfa_reset_needs_idp_mfa(database, orgs, http, idp):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    user_id, email = _member(database, a)
    with database.app_scope(a.id) as conn:
        users.reset_mfa(conn, a.admin(), user_id)
    assert _login(http, idp, a, provider_id, name_id=email, context=PASSWORD_CONTEXT) == "failed"
    assert _last_failure(database, a)["reason"] == "mfa_required"


def test_pending_invitee_needs_idp_mfa_which_revokes_the_invitation(database, orgs, http, idp):
    """Q-44: بلا MFA من المزود لا جلسة؛ ومعه دخول يبطل الدعوة المعلقة بحدث واحد."""
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    email = f"inv-{uuid.uuid4().hex[:6]}@{a.slug}.test"
    with database.app_scope(a.id) as conn:
        user, invitation = users.create_user(conn, a.admin(), email=email, display_name="مدعو")
    assert _login(http, idp, a, provider_id, name_id=email, context=PASSWORD_CONTEXT) == "failed"
    assert _last_failure(database, a)["reason"] == "invitation_pending"
    assert http.get("/auth/session").status_code == 401
    assert _login(http, idp, a, provider_id, name_id=email) == "active"
    revoked = [d for r, d in _events(database, a, "user.invitation_revoked") if r == str(user.id)]
    assert revoked == [{"count": 1, "reason": "sso_login"}]
    with database.app_conn() as conn, pytest.raises(auth.AuthFailed):
        auth.begin_invitation(conn, invitation.token, now=datetime.now(UTC))
    assert _login(http, idp, a, provider_id, name_id=email) == "active"
    assert (
        len([r for r, _ in _events(database, a, "user.invitation_revoked") if r == str(user.id)])
        == 1
    )


# --- التأكيد المرفوض ---


def _unsigned(request, idp, email):
    return idp.response(request, name_id=email, sign_assertion=False)


def _forged(request, idp, email):
    key, cert = key_and_cert("attacker")
    return idp.response(request, name_id=email, key=key, cert=cert)


def _wrapped(request, idp, email):
    root = etree.fromstring(idp.response(request, name_id=email))
    evil = copy.deepcopy(find(root, "saml:Assertion"))
    evil.set("ID", "_evil")
    evil.remove(find(evil, "ds:Signature"))
    root.insert(2, evil)
    return etree.tostring(root)


def _moved(request, idp, email):
    root = etree.fromstring(idp.response(request, name_id=email))
    signed = find(root, "saml:Assertion")
    evil = copy.deepcopy(signed)
    evil.set("ID", "_evil")
    root.remove(signed)
    etree.SubElement(root, f"{{{saml.NS['samlp']}}}Extensions").append(signed)
    root.append(evil)
    return etree.tostring(root)


def _xxe(request, idp, email):
    return (
        b'<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
        b'<samlp:Response xmlns:samlp="urn:oasis:names:tc:SAML:2.0:protocol">&x;</samlp:Response>'
    )


def _past(minutes):
    return (datetime.now(UTC) - timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")


@pytest.mark.parametrize(
    ("build", "reason"),
    [
        (_unsigned, "unsigned_assertion"),
        (_forged, "bad_signature"),
        (_wrapped, "assertion_count"),
        (_moved, "assertion_count"),
        (_xxe, "dtd_forbidden"),
        (lambda r, i, e: i.response(r, name_id=e, algorithm="rsa-sha1"), "weak_algorithm"),
        (lambda r, i, e: i.response(r, name_id=e, issuer="https://evil.test"), "invalid_issuer"),
        (lambda r, i, e: i.response(r, name_id=e, audience="https://x.test"), "invalid_audience"),
        (lambda r, i, e: i.response(r, name_id=e, destination="https://x.test"),
         "invalid_destination"),
        (lambda r, i, e: i.response(r, name_id=e, recipient="https://x.test"), "invalid_recipient"),
        (lambda r, i, e: i.response(r, name_id=e, not_on_or_after=_past(10)), "expired"),
        (lambda r, i, e: i.response(r, name_id=e, bearer_not_on_or_after=_past(10)), "expired"),
        (lambda r, i, e: i.response(r, name_id=e, not_before="2999-01-01T00:00:00Z"),
         "not_yet_valid"),
        (lambda r, i, e: i.response(r, name_id=e, in_response_to="_unknown",
                                    assertion_in_response_to="_unknown"), "invalid_in_response_to"),
        (lambda r, i, e: i.response(r, name_id=e, in_response_to=None,
                                    assertion_in_response_to=None), "unsolicited"),
        (lambda r, i, e: i.response(r, name_id="x@not-allowed.test"), "domain_not_allowed"),
        (lambda r, i, e: i.response(r, name_id=e.replace("m-", "ghost-")), "unknown_user"),
    ],
)  # fmt: skip
def test_rejected_responses_are_audited_and_issue_no_session(
    database, orgs, http, idp, build, reason
):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    _, email = _member(database, a)
    request, relay = _begin(http, idp, a, provider_id)
    assert _result(_post(http, build(request, idp, email), relay)) == "failed"
    failure = _last_failure(database, a)
    assert failure["reason"] == reason
    assert failure["method"] == "saml" and failure["provider_id"] == str(provider_id)
    assert http.get("/auth/session").status_code == 401
    assert SESSION_COOKIE not in http.cookies


def test_unknown_user_is_never_created(database, orgs, http, idp):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    with database.app_scope(a.id) as conn:
        before = conn.execute("SELECT count(*) FROM identity.users").fetchone()[0]
    assert _login(http, idp, a, provider_id, name_id=f"ghost@{a.slug}.test") == "failed"
    with database.app_scope(a.id) as conn:
        assert conn.execute("SELECT count(*) FROM identity.users").fetchone()[0] == before


# --- الطلب المعلق: إعادة التشغيل، والطلب غير المرسل، وربط المتصفح ---


def test_replayed_response_is_rejected(database, orgs, http, idp):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    _, email = _member(database, a)
    request, relay = _begin(http, idp, a, provider_id)
    xml = idp.response(request, name_id=email)
    assert _result(_post(http, xml, relay)) == "active"
    failures = len(_events(database, a, "auth.login_failed"))
    http.cookies.clear()
    assert _result(_post(http, xml, relay)) == "failed"  # RelayState مستهلك: لا مستأجر
    assert len(_events(database, a, "auth.login_failed")) == failures
    _, new_relay = _begin(http, idp, a, provider_id)  # طلب جديد، والرد القديم لطلب سابق
    assert _result(_post(http, xml, new_relay)) == "failed"
    assert _last_failure(database, a)["reason"] == "invalid_in_response_to"


def test_unsolicited_and_malformed_posts_fail_closed(database, orgs, http, idp):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    _, email = _member(database, a)
    request, relay = _begin(http, idp, a, provider_id)
    xml = encode(idp.response(request, name_id=email))
    failures = len(_events(database, a, "auth.login_failed"))
    for body in ({"SAMLResponse": xml}, {"RelayState": relay}, {"SAMLResponse": xml,
                 "RelayState": "short"}):  # fmt: skip
        assert _result(http.post("/auth/saml/acs", data=body, follow_redirects=False)) == "failed"
    as_json = http.post("/auth/saml/acs", json={"SAMLResponse": xml, "RelayState": relay},
                        follow_redirects=False)  # fmt: skip
    assert _result(as_json) == "failed"
    huge = http.post("/auth/saml/acs", data={"SAMLResponse": "A" * 600_000, "RelayState": relay},
                     follow_redirects=False)  # fmt: skip
    assert _result(huge) == "failed"
    raw = http.post("/auth/saml/acs", content=b"RelayState=\xff\xfe", follow_redirects=False,
                    headers={"content-type": "application/x-www-form-urlencoded"})  # fmt: skip
    assert _result(raw) == "failed"
    assert len(_events(database, a, "auth.login_failed")) == failures  # لا مستأجر معروف
    assert _result(_post(http, xml, relay)) == "active"  # الطلب لم يُستهلك بما سبق


def test_post_from_another_browser_is_rejected(database, orgs, http, idp):
    """منع CSRF الدخول: RelayState صالح بلا cookie الربط ← رفض، والطلب مستهلك."""
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    _, email = _member(database, a)
    request, relay = _begin(http, idp, a, provider_id)
    http.cookies.clear()
    assert _result(_post(http, idp.response(request, name_id=email), relay)) == "failed"
    assert _last_failure(database, a)["reason"] == "browser_mismatch"


def test_expired_request_is_rejected(database, orgs, idp):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    _, email = _member(database, a)
    now = datetime.now(UTC)
    with database.app_conn() as conn:
        started = sso.start(conn, tenant_slug=a.slug, provider_id=provider_id, transport=None,
                            now=now)  # fmt: skip
        assert started.protocol == "saml"
        request, relay = idp.receive(started.authorization_url)
        late = now + sso.identity_settings().sso_state_ttl + timedelta(seconds=1)
        with pytest.raises(auth.AuthFailed):
            sso.acs(conn, relay_state=relay, binding=started.binding, now=late,
                    saml_response=encode(idp.response(request, name_id=email)))  # fmt: skip
    assert _last_failure(database, a)["reason"] == "state_expired"


# --- المستخدم والمزود المعطلان، وتدوير الشهادات ---


def test_disabled_user_cannot_log_in(database, orgs, http, idp):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    user_id, email = _member(database, a)
    assert _login(http, idp, a, provider_id, name_id=email) == "active"
    with database.app_scope(a.id) as conn:
        users.update_user(conn, a.admin(), user_id, status="disabled")
    assert _login(http, idp, a, provider_id, name_id=email) == "failed"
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
    assert _login(http, idp, a, provider_id, name_id=email) == "failed"
    assert _last_failure(database, a)["reason"] == "locked"


def test_disabling_a_provider_blocks_login_and_revokes_its_sessions(database, orgs, http, idp):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    user_id, email = _member(database, a)
    assert _login(http, idp, a, provider_id, name_id=email) == "active"
    saml_token = http.cookies.get(SESSION_COOKIE)
    fresh_code(database, a, user_id)
    password_session = _activate(database, a, email, datetime.now(UTC), user_id)
    request, relay = _begin(http, idp, a, provider_id)  # بدأ قبل التعطيل
    with database.app_scope(a.id) as conn:
        sso_providers.update(conn, a.admin(), provider_id, {"enabled": False}, datetime.now(UTC))
    resource, details = _events(database, a, "auth.session_revoked")[-1]
    assert resource == str(provider_id)
    assert details == {"reason": "sso_provider_disabled", "count": 1, "method": "saml"}
    with database.app_conn() as conn:
        now = datetime.now(UTC)
        assert auth.authenticate(conn, saml_token, now=now) is None
        assert auth.authenticate(conn, password_session.token, now=now) is not None
    assert _result(_post(http, idp.response(request, name_id=email), relay)) == "failed"
    assert _last_failure(database, a)["reason"] == "provider_disabled"
    assert _start(http, a, provider_id).status_code == 401


def test_certificate_rotation_through_provider_update(database, orgs, http, idp):
    a, _ = orgs
    provider_id = _provider(database, a, idp)
    _, email = _member(database, a)
    old_cert = idp.cert
    idp.key, idp.cert = key_and_cert("rotated")
    assert _login(http, idp, a, provider_id, name_id=email) == "failed"
    assert _last_failure(database, a)["reason"] == "bad_signature"
    with database.app_scope(a.id) as conn:
        rotation = {"idp_certificates": [old_cert, idp.cert]}
        sso_providers.update(conn, a.admin(), provider_id, rotation, datetime.now(UTC))
    assert _login(http, idp, a, provider_id, name_id=email) == "active"


# --- البروتوكول والعزل بين المستأجرين (A6) ---


def test_states_cannot_cross_protocols(database, orgs, http, idp):
    a, _ = orgs
    saml_id = _provider(database, a, idp)
    _, relay = _begin(http, idp, a, saml_id)  # طلب SAML في نقطة عودة OIDC
    http.cookies.set(SSO_COOKIE, http.cookies.get(SAML_COOKIE))
    oidc_callback = http.post(f"/auth/sso/{saml_id}/callback", json={"state": relay, "code": "c"})
    assert oidc_callback.status_code == 401
    assert _last_failure(database, a) | {"provider_id": "-"} == {
        "reason": "protocol_mismatch", "method": "oidc", "provider_id": "-",
    }  # fmt: skip
    state, binding = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
    with database.app_scope(a.id) as conn:  # طلب OIDC في ACS
        oidc_id = sso_providers.create(
            conn, a.admin(), name="o", allowed_domains=["x.test"], issuer="https://o.test",
            client_id="c", client_secret="s", redirect_uri="https://m.test/cb",  # noqa: S106
        ).id  # fmt: skip
        hashes = (sessions.token_hash(state), "0" * 64, sessions.token_hash(binding))
        sso._store(conn, a.id, oidc_id, hashes, "verifier", datetime.now(UTC),
                   sso.identity_settings())  # fmt: skip
    with database.app_conn() as conn, pytest.raises(auth.AuthFailed):
        sso.acs(conn, relay_state=state, binding=binding, now=datetime.now(UTC), saml_response="x")
    assert _last_failure(database, a) == {
        "reason": "protocol_mismatch", "method": "saml", "provider_id": str(oidc_id),
    }  # fmt: skip


def test_providers_states_and_users_do_not_cross_tenants(database, orgs, http, idp):
    a, b = orgs
    provider_a = _provider(database, a, idp)
    provider_b = _provider(database, b, idp, allowed_domains=[f"{a.slug}.test"])
    _, email_a = _member(database, a)
    assert _start(http, b, provider_a).status_code == 401  # مزود A باسم مستأجر B
    # مزود B يقبل نطاق A، لكن مستخدمي A لا يُرون من B
    assert _login(http, idp, b, provider_b, name_id=email_a) == "failed"
    assert _last_failure(database, b)["reason"] == "unknown_user"
    request, relay = _begin(http, idp, a, provider_a)
    assert _result(_post(http, idp.response(request, name_id=email_a), relay)) == "active"
    with database.app_scope(b.id) as conn:
        assert {
            r[0] for r in conn.execute("SELECT DISTINCT tenant_id FROM identity.sso_login_states")
        } == {b.id}
        assert conn.execute("SELECT count(*) FROM identity.sso_identities WHERE provider_id = %s",
                            (provider_a,)).fetchone()[0] == 0  # fmt: skip
