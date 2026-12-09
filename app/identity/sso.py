"""الدخول بـ OIDC (T-019a، DS-11.R004، DS-12.R004): Authorization Code مع PKCE (S256)
و state و nonce.

التدفق:
1. ``start``: طلب معلق لمرة واحدة بمدة ``identity.sso.state_ttl``؛ لا يُخزن إلا sha256 لـ state
   و nonce ورمز ربط المتصفح (cookie)، ومحقق PKCE مشفر (T-021). يعيد رابط مزود الهوية.
2. ``callback``: يُستهلك الطلب أولاً (ولو فشل ما بعده)، ثم ربط المتصفح، وتبادل الرمز، والتحقق من رمز
   الهوية (``oidc.validate_id_token``)، ثم الربط بمستخدم قائم:
   - لا إنشاء تلقائي (Q-17). أول دخول: بريد موثق (``email_verified``) في نطاق مسموح لمستخدم نشط،
     فيُربط (المزود، ``sub``)؛ وبعده المطابقة بـ (المزود، ``sub``) وحده.
3. MFA (Q-12): ``amr`` بعامل ثانٍ ← جلسة نشطة؛ وإلا جلسة ``mfa_pending`` يكملها TOTP المحلي
   (``/auth/mfa/verify``)؛ ومن لا TOTP له لا جلسة.

كل فشل بعد معرفة المستأجر ← ``auth.login_failed`` بسببه و ``method = oidc``، والرد رسالة واحدة.
"""

from __future__ import annotations

import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from urllib.parse import urlencode
from uuid import UUID, uuid4

from app.audit.api import Actor, append
from app.identity import oidc, sessions, sso_providers
from app.identity.auth import AUTH_ACTOR_ID, AuthFailed, _load_user, _UserRow
from app.identity.sessions import ACTIVE, MFA_PENDING, IssuedSession, token_hash
from app.identity.settings import IdentitySettings, identity_settings
from app.shared import keyring
from app.shared.tenancy import Connection, tenant_scope

VERIFIER_COLUMN = "identity.sso_login_states.code_verifier"
SCOPE = "openid email"


@dataclass(frozen=True)
class Started:
    authorization_url: str
    binding: str
    """قيمة cookie ربط المتصفح؛ تُطابق عند العودة (منع CSRF الدخول)."""


class _Denied(Exception):
    def __init__(self, reason: str, user_id: UUID | None = None) -> None:
        super().__init__(reason)
        self.reason, self.user_id = reason, user_id


def default_transport(settings: IdentitySettings | None = None) -> oidc.Transport:
    return oidc.UrllibTransport((settings or identity_settings()).sso_http_timeout)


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
        if provider is None or not provider.enabled or provider.oidc is None:
            raise AuthFailed
        config = provider.oidc
        try:
            meta = oidc.discover(transport, config.issuer, now, settings.sso_metadata_ttl)
        except oidc.OidcError as exc:  # مزود الهوية غير متاح ← فشل مغلق
            raise AuthFailed from exc
        state_id = uuid4()
        conn.execute(
            "INSERT INTO identity.sso_login_states (tenant_id, id, provider_id, state_hash, "
            "nonce_hash, binding_hash, verifier_enc, created_at, expires_at) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (tenant_id, state_id, provider.id, token_hash(state), token_hash(nonce),
             token_hash(binding),
             keyring.encrypt_field(conn, tenant_id, VERIFIER_COLUMN, state_id, verifier),
             now, now + settings.sso_state_ttl),
        )  # fmt: skip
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
    settings = settings or identity_settings()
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
            issued = _complete(
                conn, tenant_id, provider_id, pending, code, binding, transport, ip, now, settings
            )
        except _Denied as denied:
            append(
                conn,
                tenant_id=tenant_id,
                actor=Actor(type="system", id=AUTH_ACTOR_ID, ip=ip),
                action="auth.login_failed",
                outcome="denied",
                resource_type="user",
                resource_id=str(denied.user_id) if denied.user_id else None,
                details={
                    "reason": denied.reason,
                    "method": "oidc",
                    "provider_id": str(provider_id),
                },
            )
    if issued is None:
        raise AuthFailed
    return issued


def _complete(
    conn: Connection,
    tenant_id: UUID,
    provider_id: UUID,
    pending: tuple[Any, ...],
    code: str,
    binding: str | None,
    transport: oidc.Transport,
    ip: str | None,
    now: datetime,
    settings: IdentitySettings,
) -> IssuedSession:
    state_id, state_provider, nonce_hash, binding_hash, verifier_enc, expires_at = pending
    if state_provider != provider_id:
        raise _Denied("provider_mismatch")
    if binding is None or not hmac.compare_digest(binding_hash, token_hash(binding)):
        raise _Denied("browser_mismatch")
    if now >= expires_at:
        raise _Denied("state_expired")
    provider = sso_providers.find(conn, provider_id)
    if provider is None or not provider.enabled:
        raise _Denied("provider_disabled")
    if provider.oidc is None:  # pragma: no cover - الحالة لا تُنشأ إلا لمزود OIDC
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
    user, linked = _link(conn, tenant_id, provider, claims)
    if user.status != "active":
        raise _Denied("disabled", user.id)
    if user.locked(now):
        raise _Denied("locked", user.id)
    if oidc.has_second_factor(claims):
        issued = sessions.create(conn, tenant_id, user.id, ACTIVE, settings, now, provider_id)
        append(
            conn,
            tenant_id=tenant_id,
            actor=Actor(type="user", id=str(user.id), ip=ip),
            action="auth.login_succeeded",
            resource_type="session",
            resource_id=str(issued.session_id),
            details={"method": "oidc", "mfa_method": "idp_amr", "provider_id": str(provider_id),
                     "linked": linked},
        )  # fmt: skip
        return issued
    if not user.mfa_enabled:  # لا amr بعامل ثانٍ ولا TOTP محلي ← لا جلسة (Q-12)
        raise _Denied("mfa_required", user.id)
    return sessions.create(conn, tenant_id, user.id, MFA_PENDING, settings, now, provider_id)


def _link(
    conn: Connection, tenant_id: UUID, provider: sso_providers.Provider, claims: dict[str, Any]
) -> tuple[_UserRow, bool]:
    subject = claims["sub"]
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
    email = claims.get("email")
    if claims.get("email_verified") is not True:
        raise _Denied("email_unverified")
    if not isinstance(email, str) or "@" not in email:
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
    if not inserted:  # المستخدم مربوط بـ sub آخر لدى هذا المزود
        raise _Denied("already_linked", user.id)
    return user, True
