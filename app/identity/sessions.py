"""الجلسات (C1، T-006b): رمز معتم عشوائي، لا JWT، ولا يُخزن إلا sha256 له.

- كل جلسة تحمل رمز CSRF مشتقاً من رمزها (ومجزأً كذلك)
  يُرسل في ترويسة ``X-CSRF-Token`` مع كل طلب يغيّر حالة.
- عند اكتمال MFA يُستبدل الرمزان (منع تثبيت الجلسة).
- الجلسة النشطة تنتهي بالخمول أو بالمدة المطلقة، وتُبطل عند تغيير الدور أو إعادة تعيين MFA.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from app.audit.api import Actor, append
from app.identity.settings import IdentitySettings
from app.shared.tenancy import Connection

ENROLL_PENDING, MFA_PENDING, ACTIVE = "enroll_pending", "mfa_pending", "active"


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def csrf_matches(csrf_hash: str, presented: str | None) -> bool:
    return presented is not None and hmac.compare_digest(csrf_hash, token_hash(presented))


@dataclass(frozen=True)
class IssuedSession:
    """ما يُعاد للعميل مرة واحدة: الرمزان بنصهما (لا يُخزنان)."""

    tenant_id: UUID
    session_id: UUID
    user_id: UUID
    state: str
    token: str
    csrf: str


@dataclass(frozen=True)
class SessionRow:
    tenant_id: UUID
    id: UUID
    user_id: UUID
    state: str
    csrf_hash: str
    created_at: datetime
    last_seen_at: datetime
    expires_at: datetime
    sso_provider_id: UUID | None = None
    """مزود SSO إن بدأت الجلسة به (T-019a)، وإلا كلمة المرور."""
    sso_protocol: str | None = None
    """بروتوكول ذلك المزود: ``oidc`` أو ``saml`` (T-019b)."""

    @property
    def method(self) -> str:
        return (self.sso_protocol or "oidc") if self.sso_provider_id else "password"


def csrf_for(token: str) -> str:
    """رمز CSRF مشتق من رمز الجلسة (لا يكشفه: sha256 باتجاه واحد)، فيعيده ``GET /auth/session``
    دون تخزينه بنصه."""
    return hashlib.sha256(b"mansati-csrf:" + token.encode("utf-8")).hexdigest()


def _tokens() -> tuple[str, str]:
    token = secrets.token_urlsafe(32)
    return token, csrf_for(token)


def create(
    conn: Connection,
    tenant_id: UUID,
    user_id: UUID,
    state: str,
    settings: IdentitySettings,
    now: datetime,
    sso_provider_id: UUID | None = None,
) -> IssuedSession:
    """جلسة معلقة (قبل MFA). ``expires_at`` المدة المطلقة من بداية الدخول، ولا تتغير بعد التفعيل."""
    expires_at = now + settings.absolute_lifetime
    token, csrf = _tokens()
    session_id = uuid4()
    conn.execute(
        "INSERT INTO identity.sessions (tenant_id, id, user_id, token_hash, csrf_hash, state, "
        "created_at, last_seen_at, expires_at, sso_provider_id) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (
            tenant_id,
            session_id,
            user_id,
            token_hash(token),
            token_hash(csrf),
            state,
            now,
            now,
            expires_at,
            sso_provider_id,
        ),
    )
    return IssuedSession(tenant_id, session_id, user_id, state, token, csrf)


def activate(
    conn: Connection, session: SessionRow, settings: IdentitySettings, now: datetime
) -> IssuedSession:
    """ترقية جلسة معلقة إلى نشطة برمزين جديدين ومدة مطلقة جديدة."""
    token, csrf = _tokens()
    conn.execute(
        "UPDATE identity.sessions SET token_hash = %s, csrf_hash = %s, state = %s, "
        "last_seen_at = %s WHERE id = %s AND revoked_at IS NULL",
        (token_hash(token), token_hash(csrf), ACTIVE, now, session.id),
    )
    return IssuedSession(session.tenant_id, session.id, session.user_id, ACTIVE, token, csrf)


def tenant_of(conn: Connection, token: str) -> UUID | None:
    """المستأجر صاحب الجلسة (دالة SECURITY DEFINER؛ قبل فتح tenant_scope)."""
    row = conn.execute("SELECT identity.session_tenant(%s)", (token_hash(token),)).fetchone()
    return row[0] if row else None


def find(conn: Connection, token: str) -> SessionRow | None:
    """الجلسة غير المبطلة لهذا الرمز، داخل tenant_scope (RLS)."""
    row = conn.execute(
        "SELECT tenant_id, id, user_id, state, csrf_hash, created_at, last_seen_at, expires_at, "
        "sso_provider_id, (SELECT protocol FROM identity.sso_providers p "
        "WHERE p.id = s.sso_provider_id) FROM identity.sessions s "
        "WHERE token_hash = %s AND revoked_at IS NULL",
        (token_hash(token),),
    ).fetchone()
    return SessionRow(*row) if row else None


def is_valid(session: SessionRow, settings: IdentitySettings, now: datetime) -> bool:
    """المطلقة (``expires_at``) دائماً؛ والمعلقة بمهلة التحدي؛ والنشطة بمهلة الخمول."""
    if now >= session.expires_at:
        return False
    if session.state != ACTIVE:
        return now < session.created_at + settings.mfa_challenge_ttl
    return now < session.last_seen_at + settings.idle_timeout


def touch(conn: Connection, session: SessionRow, now: datetime) -> None:
    conn.execute("UPDATE identity.sessions SET last_seen_at = %s WHERE id = %s", (now, session.id))


def revoke(conn: Connection, session_id: UUID, reason: str, now: datetime) -> None:
    conn.execute(
        "UPDATE identity.sessions SET revoked_at = %s, revoked_reason = %s "
        "WHERE id = %s AND revoked_at IS NULL",
        (now, reason, session_id),
    )


def revoke_user_sessions(
    conn: Connection, tenant_id: UUID, user_id: UUID, reason: str, actor: Actor, now: datetime
) -> int:
    """يبطل كل جلسات المستخدم (ومنها المعلقة)، ويسجل ``auth.session_revoked`` إن أبطل شيئاً."""
    count = conn.execute(
        "UPDATE identity.sessions SET revoked_at = %s, revoked_reason = %s "
        "WHERE user_id = %s AND revoked_at IS NULL",
        (now, reason, user_id),
    ).rowcount
    if count:
        append(
            conn,
            tenant_id=tenant_id,
            actor=actor,
            action="auth.session_revoked",
            resource_type="user",
            resource_id=str(user_id),
            details={"reason": reason, "count": count},
        )
    return count
