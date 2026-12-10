"""الدخول بـ SSO (DS-11.R004، DS-12.R004): OIDC (T-019a) بـ Authorization Code مع PKCE (S256)
و state و nonce، و SAML 2.0 (T-019b) بطلب من مزود الخدمة (SP-initiated) وحده.

التدفق:
1. ``start``: طلب معلق لمرة واحدة بمدة ``identity.sso.state_ttl``؛ لا يُخزن إلا sha256 لـ state
   (أو RelayState) ولـ nonce (أو معرّف AuthnRequest) ولرمز ربط المتصفح (cookie)، ومحقق PKCE مشفر
   (T-021) لـ OIDC. يعيد رابط مزود الهوية.
2. ``callback`` (OIDC) أو ``acs`` (SAML): يُستهلك الطلب أولاً (ولو فشل ما بعده)، ثم ربط المتصفح،
   ثم التحقق (``oidc.validate_id_token`` أو ``saml.validate_response``)، ثم الربط بمستخدم قائم:
   - لا إنشاء تلقائي (Q-17). أول دخول: بريد (موثق في OIDC، ومن سمة مضبوطة أو NameID بصيغة
     emailAddress في SAML) في نطاق مسموح لمستخدم نشط، فيُربط (المزود، المعرّف)؛ وبعده المطابقة
     بـ (المزود، ``sub``/NameID) وحده.
3. MFA (Q-12): ``amr`` بعامل ثانٍ أو ``AuthnContextClassRef`` متعدد العوامل ← جلسة نشطة؛ وإلا جلسة
   ``mfa_pending`` يكملها TOTP المحلي (``/auth/mfa/verify``)؛ ومن لا TOTP له لا جلسة.
4. مدعو لم يقبل دعوته (Q-44): يدخل فقط إن أثبت المزود MFA، فتُبطل دعوته المعلقة
   (``user.invitation_revoked`` و ``reason = sso_login``)؛ وبلا MFA من المزود لا جلسة.

كل فشل بعد معرفة المستأجر ← ``auth.login_failed`` بسببه و ``method`` البروتوكول، والرد رسالة واحدة.
"""

from __future__ import annotations

import hmac
import secrets
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlencode
from uuid import UUID, uuid4

from app.audit.api import Actor, append
from app.identity import invitations, oidc, saml, sessions, sso_providers
from app.identity.auth import AUTH_ACTOR_ID, AuthFailed, _load_user, _UserRow
from app.identity.sessions import ACTIVE, MFA_PENDING, IssuedSession, token_hash
from app.identity.settings import IdentitySettings, identity_settings
from app.shared import keyring
from app.shared.tenancy import Connection, tenant_scope

VERIFIER_COLUMN = "identity.sso_login_states.code_verifier"
SCOPE = "openid email"
Pending = tuple[Any, ...]


@dataclass(frozen=True)
class Started:
    authorization_url: str
    binding: str
    """قيمة cookie ربط المتصفح؛ تُطابق عند العودة (منع CSRF الدخول)."""
    protocol: str = sso_providers.OIDC


class _Denied(Exception):
    def __init__(self, reason: str, user_id: UUID | None = None) -> None:
        super().__init__(reason)
        self.reason, self.user_id = reason, user_id


def default_transport(settings: IdentitySettings | None = None) -> oidc.Transport:
    return oidc.UrllibTransport((settings or identity_settings()).sso_http_timeout)


def _store(
    conn: Connection, tenant_id: UUID, provider_id: UUID, hashes: tuple[str, str, str],
    verifier: str | None, now: datetime, settings: IdentitySettings,
) -> None:  # fmt: skip
    state_id = uuid4()
    verifier_enc = (
        keyring.encrypt_field(conn, tenant_id, VERIFIER_COLUMN, state_id, verifier)
        if verifier is not None
        else None
    )
    conn.execute(
        "INSERT INTO identity.sso_login_states (tenant_id, id, provider_id, state_hash, "
        "nonce_hash, binding_hash, verifier_enc, created_at, expires_at) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (
            tenant_id,
            state_id,
            provider_id,
            *hashes,
            verifier_enc,
            now,
            now + settings.sso_state_ttl,
        ),
    )


@dataclass(frozen=True)
class Discovered:
    id: UUID
    name: str


def discover(conn: Connection, tenant_slug: str) -> list[Discovered]:
    """مزودو SSO المفعّلون لمستأجر قبل الدخول (Q-108): المعرّف والاسم المعروض فقط، بلا أسرار ولا
    نطاقات ولا بروتوكول. مستأجر غير موجود ← قائمة فارغة كمستأجر بلا مزود (لا تعداد للمستأجرين)،
    ولا مستخدمين هنا أصلاً (لا تعداد للمستخدمين)."""
    row = conn.execute("SELECT identity.tenant_by_slug(%s)", (tenant_slug,)).fetchone()
    if row is None or row[0] is None:
        return []
    with tenant_scope(conn, row[0]):
        found = conn.execute(
            "SELECT id, name FROM identity.sso_providers WHERE enabled ORDER BY name, id"
        ).fetchall()
    return [Discovered(r[0], r[1]) for r in found]


def start(
    conn: Connection,
    *,
    tenant_slug: str,
    provider_id: UUID,
    transport: oidc.Transport,
    now: datetime,
    settings: IdentitySettings | None = None,
) -> Started:
    settings = settings or identity_settings()
    row = conn.execute("SELECT identity.tenant_by_slug(%s)", (tenant_slug,)).fetchone()
    if row is None or row[0] is None:
        raise AuthFailed
    tenant_id: UUID = row[0]
    state, nonce, verifier, binding = (secrets.token_urlsafe(32) for _ in range(4))
    with tenant_scope(conn, tenant_id):
        provider = sso_providers.find(conn, provider_id)
        if provider is None or not provider.enabled:
            raise AuthFailed
        if provider.saml is not None:
            cfg = provider.saml
            request_id = saml.new_request_id()
            hashes = (token_hash(state), saml.request_id_hash(request_id), token_hash(binding))
            _store(conn, tenant_id, provider.id, hashes, None, now, settings)
            xml = saml.authn_request(
                request_id, sp_entity_id=cfg.sp_entity_id, acs_url=cfg.acs_url,
                destination=cfg.sso_url, now=now,
            )  # fmt: skip
            return Started(saml.redirect_url(cfg.sso_url, xml, state), binding, provider.protocol)
        assert provider.oidc is not None  # noqa: S101 - قيد البروتوكول في 0010
        config = provider.oidc
        try:
            meta = oidc.discover(transport, config.issuer, now, settings.sso_metadata_ttl)
        except oidc.OidcError as exc:  # مزود الهوية غير متاح ← فشل مغلق
            raise AuthFailed from exc
        hashes = (token_hash(state), token_hash(nonce), token_hash(binding))
        _store(conn, tenant_id, provider.id, hashes, verifier, now, settings)
    query = urlencode(
        {
            "response_type": "code",
            "client_id": config.client_id,
            "redirect_uri": config.redirect_uri,
            "scope": SCOPE,
            "state": state,
            "nonce": nonce,
            "code_challenge": oidc.pkce_challenge(verifier),
            "code_challenge_method": "S256",
        }
    )
    separator = "&" if "?" in meta.authorization_endpoint else "?"
    return Started(f"{meta.authorization_endpoint}{separator}{query}", binding)


def _consume(
    conn: Connection,
    state: str,
    method: str,
    provider_id: UUID | None,
    ip: str | None,
    now: datetime,
    finish: Callable[[UUID, Pending], IssuedSession],
) -> IssuedSession:
    row = conn.execute("SELECT identity.sso_state_tenant(%s)", (token_hash(state),)).fetchone()
    if row is None or row[0] is None:
        raise AuthFailed  # state مجهول أو مستهلك: لا مستأجر نكتب في سلسلته
    tenant_id: UUID = row[0]
    issued: IssuedSession | None = None
    with tenant_scope(conn, tenant_id):
        pending = conn.execute(
            "UPDATE identity.sso_login_states SET used_at = %s "
            "WHERE state_hash = %s AND used_at IS NULL "
            "RETURNING id, provider_id, nonce_hash, binding_hash, verifier_enc, expires_at",
            (now, token_hash(state)),
        ).fetchone()
        try:
            if pending is None:  # pragma: no cover - سباق: استهلكه طلب متزامن بعد الدالة
                raise _Denied("state_reused")
            issued = finish(tenant_id, pending)
        except _Denied as denied:
            audited = provider_id or (pending[1] if pending else None)
            append(
                conn,
                tenant_id=tenant_id,
                actor=Actor(type="system", id=AUTH_ACTOR_ID, ip=ip),
                action="auth.login_failed",
                outcome="denied",
                resource_type="user",
                resource_id=str(denied.user_id) if denied.user_id else None,
                details={"reason": denied.reason, "method": method,
                         "provider_id": str(audited) if audited else None},
            )  # fmt: skip
    if issued is None:
        raise AuthFailed
    return issued


def _pending_provider(
    conn: Connection, pending: Pending, binding: str | None, now: datetime
) -> sso_providers.Provider:
    _, provider_id, _, binding_hash, _, expires_at = pending
    if binding is None or not hmac.compare_digest(binding_hash, token_hash(binding)):
        raise _Denied("browser_mismatch")
    if now >= expires_at:
        raise _Denied("state_expired")
    provider = sso_providers.find(conn, provider_id)
    if provider is None or not provider.enabled:
        raise _Denied("provider_disabled")
    return provider


def callback(
    conn: Connection,
    *,
    provider_id: UUID,
    state: str,
    code: str,
    binding: str | None,
    transport: oidc.Transport,
    ip: str | None = None,
    now: datetime,
    settings: IdentitySettings | None = None,
) -> IssuedSession:
    resolved = settings or identity_settings()

    def finish(tenant_id: UUID, pending: Pending) -> IssuedSession:
        return _complete_oidc(conn, tenant_id, provider_id, pending, code, binding, transport, ip,
                              now, resolved)  # fmt: skip

    return _consume(conn, state, sso_providers.OIDC, provider_id, ip, now, finish)


def _complete_oidc(
    conn: Connection,
    tenant_id: UUID,
    provider_id: UUID,
    pending: Pending,
    code: str,
    binding: str | None,
    transport: oidc.Transport,
    ip: str | None,
    now: datetime,
    settings: IdentitySettings,
) -> IssuedSession:
    state_id, state_provider, nonce_hash, _, verifier_enc, _ = pending
    if state_provider != provider_id:
        raise _Denied("provider_mismatch")
    provider = _pending_provider(conn, pending, binding, now)
    if provider.oidc is None or verifier_enc is None:
        raise _Denied("protocol_mismatch")
    config = provider.oidc
    verifier = keyring.decrypt_field(conn, tenant_id, VERIFIER_COLUMN, state_id, verifier_enc)
    secret = sso_providers.client_secret(conn, tenant_id, provider_id)
    expected = oidc.Expected(config.issuer, config.client_id, nonce_hash, settings.sso_clock_skew)
    try:
        meta = oidc.discover(transport, config.issuer, now, settings.sso_metadata_ttl)
        form = {
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": config.redirect_uri,
            "code_verifier": verifier,
        }
        tokens = transport.post_form(meta.token_endpoint, form, (config.client_id, secret))
        claims = oidc.validate_id_token(
            transport, meta, tokens.get("id_token"), expected, now, settings.sso_metadata_ttl
        )
    except oidc.OidcError as exc:
        raise _Denied(exc.reason) from exc
    email = claims.get("email")
    user, linked = _link(conn, tenant_id, provider, claims["sub"], email if isinstance(email, str)
                         else None, verified=claims.get("email_verified") is True)  # fmt: skip
    return _issue(conn, tenant_id, provider, user, linked, oidc.has_second_factor(claims),
                  "idp_amr", ip, now, settings)  # fmt: skip


def acs(
    conn: Connection,
    *,
    relay_state: str,
    saml_response: str,
    binding: str | None,
    ip: str | None = None,
    now: datetime,
    settings: IdentitySettings | None = None,
) -> IssuedSession:
    """نقطة استهلاك التأكيد (ACS) بربط HTTP-POST. المزود من الطلب المعلق لا من العميل."""
    resolved = settings or identity_settings()

    def finish(tenant_id: UUID, pending: Pending) -> IssuedSession:
        provider = _pending_provider(conn, pending, binding, now)
        if provider.saml is None:
            raise _Denied("protocol_mismatch")
        cfg = provider.saml
        expected = saml.Expected(cfg.idp_entity_id, cfg.sp_entity_id, cfg.acs_url, pending[2],
                                 resolved.sso_clock_skew)  # fmt: skip
        try:
            assertion = saml.validate_response(saml_response, cfg.idp_certificates, expected, now)
        except saml.SamlError as exc:
            raise _Denied(exc.reason) from exc
        email = assertion.email(cfg.email_attribute)
        user, linked = _link(conn, tenant_id, provider, assertion.name_id, email)
        return _issue(conn, tenant_id, provider, user, linked, assertion.has_mfa,
                      "idp_authn_context", ip, now, resolved)  # fmt: skip

    return _consume(conn, relay_state, sso_providers.SAML, None, ip, now, finish)


def _issue(
    conn: Connection,
    tenant_id: UUID,
    provider: sso_providers.Provider,
    user: _UserRow,
    linked: bool,
    idp_mfa: bool,
    mfa_method: str,
    ip: str | None,
    now: datetime,
    settings: IdentitySettings,
) -> IssuedSession:
    if user.status != "active":
        raise _Denied("disabled", user.id)
    if user.locked(now):
        raise _Denied("locked", user.id)
    invitee = user.password_hash is None  # دعوة لم تُقبل بعد
    if not idp_mfa:
        if invitee:  # Q-44: المدعو لا يدخل إلا بـ MFA من المزود
            raise _Denied("invitation_pending", user.id)
        if not user.mfa_enabled:  # لا MFA من المزود ولا TOTP محلي ← لا جلسة (Q-12)
            raise _Denied("mfa_required", user.id)
        return sessions.create(conn, tenant_id, user.id, MFA_PENDING, settings, now, provider.id)
    actor = Actor(type="user", id=str(user.id), ip=ip)
    if invitee:
        invitations.revoke_open(conn, tenant_id, user.id, actor, now, reason="sso_login")
    issued = sessions.create(conn, tenant_id, user.id, ACTIVE, settings, now, provider.id)
    append(
        conn,
        tenant_id=tenant_id,
        actor=actor,
        action="auth.login_succeeded",
        resource_type="session",
        resource_id=str(issued.session_id),
        details={"method": provider.protocol, "mfa_method": mfa_method,
                 "provider_id": str(provider.id), "linked": linked},
    )  # fmt: skip
    return issued


def _link(
    conn: Connection,
    tenant_id: UUID,
    provider: sso_providers.Provider,
    subject: str,
    email: str | None,
    *,
    verified: bool = True,
) -> tuple[_UserRow, bool]:
    if len(subject) > 255:
        raise _Denied("bad_sub")
    row = conn.execute(
        "SELECT user_id FROM identity.sso_identities WHERE provider_id = %s AND subject = %s",
        (provider.id, subject),
    ).fetchone()
    if row is not None:
        user = _load_user(conn, "id", row[0])
        assert user is not None  # noqa: S101 - مفتاح أجنبي
        return user, False
    if not verified:
        raise _Denied("email_unverified")
    if email is None or "@" not in email:
        raise _Denied("email_missing")
    email = email.strip().lower()
    if email.rsplit("@", 1)[1] not in provider.allowed_domains:
        raise _Denied("domain_not_allowed")
    user = _load_user(conn, "email", email)
    if user is None:
        raise _Denied("unknown_user")
    if user.status != "active":
        raise _Denied("disabled", user.id)
    inserted = conn.execute(
        "INSERT INTO identity.sso_identities (tenant_id, provider_id, subject, user_id) "
        "VALUES (%s, %s, %s, %s) ON CONFLICT DO NOTHING",
        (tenant_id, provider.id, subject, user.id),
    ).rowcount
    if not inserted:  # المستخدم مربوط بمعرّف آخر لدى هذا المزود
        raise _Denied("already_linked", user.id)
    return user, True
