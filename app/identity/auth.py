"""الدخول و MFA والقفل التصاعدي (C1، T-006b).

التدفق: ``login`` (كلمة مرور) ← جلسة معلقة ← ``complete_mfa`` (TOTP أو رمز استرداد) ← جلسة نشطة
برمزين جديدين. MFA إلزامي لكل المستخدمين (Q-12). لا تسجيل TOTP بكلمة المرور وحدها (Q-24): بالدعوة
أو برمز إعادة التسجيل (``reenroll_mfa``)، ومستخدم بلا MFA لا يُصدر له الدخول جلسة.

الحماية من التخمين:
- رسالة فشل واحدة (``AuthFailed``) لكل الأسباب: مستأجر أو مستخدم غير موجود، كلمة مرور أو رمز
  خاطئ، حساب مقفل أو معطل. السبب الفعلي في سجل التدقيق وحده.
- تجزئة وهمية حين لا يوجد مستخدم، فلا يكشف الزمن وجود الحساب.
- كل فشل (كلمة مرور أو MFA) يزيد العداد، وبعد العتبة قفل مؤقت يتضاعف حتى السقف.
- سجلات الفشل تُحفظ قبل رفع الخطأ (معاملة مستقلة)، فلا يمحوها التراجع.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from functools import cache
from typing import Any
from uuid import UUID

from app.audit.api import Actor, append
from app.identity import invitations, mfa, sessions
from app.identity.passwords import hash_password, needs_rehash, verify_password
from app.identity.sessions import MFA_PENDING, IssuedSession, SessionRow
from app.identity.settings import IdentitySettings, identity_settings
from app.identity.users import load_grants, revoke_sessions
from app.policy.api import Subject
from app.shared import keyring
from app.shared.tenancy import Connection, tenant_scope

GENERIC_FAILURE = "تعذر تسجيل الدخول. تحقق من البيانات وحاول مجدداً."
AUTH_ACTOR_ID = "identity.auth"


class AuthFailed(Exception):
    """فشل دخول أو تحقق؛ رسالته واحدة دائماً."""

    def __init__(self) -> None:
        super().__init__(GENERIC_FAILURE)


@dataclass(frozen=True)
class Enrollment:
    secret: str
    provisioning_uri: str


@dataclass(frozen=True)
class MfaResult:
    session: IssuedSession
    recovery_codes: list[str]
    """رموز الاسترداد بنصها، مرة واحدة عند التسجيل فقط؛ فارغة في الدخول العادي."""


@cache
def _dummy_hash() -> str:
    return hash_password("timing-equalizer-not-a-password")


def _system(ip: str | None) -> Actor:
    return Actor(type="system", id=AUTH_ACTOR_ID, ip=ip)


def _user(user_id: UUID, ip: str | None) -> Actor:
    return Actor(type="user", id=str(user_id), ip=ip)


_USER_COLUMNS = (
    "tenant_id, id, email, password_hash, status, mfa_enabled, mfa_secret_enc, mfa_last_step, "
    "failed_attempts, locked_until"
)


@dataclass(frozen=True)
class _UserRow:
    tenant_id: UUID
    id: UUID
    email: str
    password_hash: str | None
    status: str
    mfa_enabled: bool
    mfa_secret_enc: bytes | None
    mfa_last_step: int | None
    failed_attempts: int
    locked_until: datetime | None

    def locked(self, now: datetime) -> bool:
        return self.locked_until is not None and now < self.locked_until

    def mfa_secret(self, conn: Connection) -> str | None:
        """سر TOTP مفكوكاً (T-021)؛ لا يُحمَّل ولا يُفك إلا عند التحقق من رمز."""
        if self.mfa_secret_enc is None:
            return None
        return keyring.decrypt_field(
            conn, self.tenant_id, keyring.TOTP_COLUMN, self.id, self.mfa_secret_enc
        )


def _store_mfa_secret(conn: Connection, user: _UserRow, secret: str) -> None:
    blob = keyring.encrypt_field(conn, user.tenant_id, keyring.TOTP_COLUMN, user.id, secret)
    conn.execute("UPDATE identity.users SET mfa_secret_enc = %s WHERE id = %s", (blob, user.id))


def _load_user(conn: Connection, where: str, value: Any) -> _UserRow | None:
    row = conn.execute(
        f"SELECT {_USER_COLUMNS} FROM identity.users WHERE {where} = %s FOR UPDATE",  # noqa: S608
        (value,),
    ).fetchone()
    return _UserRow(*row) if row else None


def _record_failure(
    conn: Connection,
    tenant_id: UUID,
    user: _UserRow | None,
    reason: str,
    ip: str | None,
    settings: IdentitySettings,
    now: datetime,
) -> None:
    details: dict[str, object] = {"reason": reason}
    if user is not None and reason != "locked":
        attempts = user.failed_attempts + 1
        delay = settings.lock_delay(attempts)
        locked_until = now + delay if delay else None
        conn.execute(
            "UPDATE identity.users SET failed_attempts = %s, locked_until = %s WHERE id = %s",
            (attempts, locked_until, user.id),
        )
        details["failed_attempts"] = attempts
        if delay:
            details["locked_seconds"] = int(delay.total_seconds())
    append(
        conn,
        tenant_id=tenant_id,
        actor=_system(ip),
        action="auth.login_failed",
        outcome="denied",
        resource_type="user",
        resource_id=str(user.id) if user else None,
        details=details,
    )


def login(
    conn: Connection,
    *,
    tenant_slug: str,
    email: str,
    password: str,
    ip: str | None = None,
    now: datetime,
    settings: IdentitySettings | None = None,
) -> IssuedSession:
    """كلمة المرور. النجاح يعيد جلسة معلقة (``mfa_pending``) لا نشطة."""
    settings = settings or identity_settings()
    row = conn.execute("SELECT identity.tenant_by_slug(%s)", (tenant_slug,)).fetchone()
    tenant_id = row[0] if row else None
    if tenant_id is None:
        verify_password(_dummy_hash(), password)
        raise AuthFailed
    issued: IssuedSession | None = None
    with tenant_scope(conn, tenant_id):
        user = _load_user(conn, "email", email.strip().lower())
        if user is None:
            verify_password(_dummy_hash(), password)
            _record_failure(conn, tenant_id, None, "unknown_user", ip, settings, now)
        elif user.locked(now):
            verify_password(_dummy_hash(), password)
            _record_failure(conn, tenant_id, user, "locked", ip, settings, now)
        elif user.password_hash is None:  # دعوة لم تُقبل بعد
            verify_password(_dummy_hash(), password)
            _record_failure(conn, tenant_id, user, "invitation_pending", ip, settings, now)
        elif not verify_password(user.password_hash, password):
            _record_failure(conn, tenant_id, user, "bad_password", ip, settings, now)
        elif user.status != "active":
            _record_failure(conn, tenant_id, user, "disabled", ip, settings, now)
        elif not user.mfa_enabled:  # بعد إعادة تعيين MFA: رمز إعادة التسجيل وحده (Q-24)
            _record_failure(conn, tenant_id, user, "mfa_reset_pending", ip, settings, now)
        else:
            if needs_rehash(user.password_hash):
                conn.execute(
                    "UPDATE identity.users SET password_hash = %s WHERE id = %s",
                    (hash_password(password), user.id),
                )
            issued = sessions.create(conn, tenant_id, user.id, MFA_PENDING, settings, now)
    if issued is None:
        raise AuthFailed
    return issued


def _pending(
    conn: Connection,
    token: str,
    csrf: str | None,
    states: set[str],
    settings: IdentitySettings,
    now: datetime,
) -> SessionRow | None:
    session = sessions.find(conn, token)
    if session is None or session.state not in states:
        return None
    if not sessions.csrf_matches(session.csrf_hash, csrf):
        return None
    if not sessions.is_valid(session, settings, now):
        return None
    return session


def _store_recovery_codes(
    conn: Connection, tenant_id: UUID, user_id: UUID, settings: IdentitySettings
) -> list[str]:
    codes = mfa.new_recovery_codes(settings)
    conn.execute("DELETE FROM identity.mfa_recovery_codes WHERE user_id = %s", (user_id,))
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO identity.mfa_recovery_codes (tenant_id, user_id, code_hash) "
            "VALUES (%s, %s, %s)",
            [(tenant_id, user_id, mfa.recovery_code_hash(code)) for code in codes],
        )
    return codes


def _use_recovery_code(conn: Connection, user_id: UUID, code: str, now: datetime) -> bool:
    cur = conn.execute(
        "UPDATE identity.mfa_recovery_codes SET used_at = %s "
        "WHERE user_id = %s AND code_hash = %s AND used_at IS NULL",
        (now, user_id, mfa.recovery_code_hash(code)),
    )
    return cur.rowcount == 1


def complete_mfa(
    conn: Connection,
    token: str,
    csrf: str | None,
    code: str,
    *,
    ip: str | None = None,
    now: datetime,
    settings: IdentitySettings | None = None,
) -> MfaResult:
    """رمز TOTP أو رمز استرداد ← جلسة نشطة برمزين جديدين."""
    settings = settings or identity_settings()
    tenant_id = sessions.tenant_of(conn, token)
    if tenant_id is None:
        raise AuthFailed
    result: MfaResult | None = None
    with tenant_scope(conn, tenant_id):
        session = _pending(conn, token, csrf, {MFA_PENDING}, settings, now)
        user = _load_user(conn, "id", session.user_id) if session else None
        if session is None or user is None:
            raise AuthFailed
        blocked = user.locked(now) or user.status != "active" or not user.mfa_enabled
        secret = None if blocked else user.mfa_secret(conn)
        if secret is None:
            _record_failure(
                conn,
                tenant_id,
                user,
                "locked" if user.locked(now) else "mfa_state",
                ip,
                settings,
                now,
            )
        else:
            step = mfa.match_totp(secret, code, settings, now, user.mfa_last_step)
            method = "totp" if step is not None else None
            if step is None and _use_recovery_code(conn, user.id, code, now):
                method = "recovery_code"
            if method is None:
                _record_failure(conn, tenant_id, user, "bad_mfa", ip, settings, now)
            else:
                conn.execute(
                    "UPDATE identity.users SET failed_attempts = 0, locked_until = NULL, "
                    "mfa_last_step = coalesce(%s, mfa_last_step) WHERE id = %s",
                    (step, user.id),
                )
                issued = sessions.activate(conn, session, settings, now)
                append(
                    conn,
                    tenant_id=tenant_id,
                    actor=_user(user.id, ip),
                    action="auth.login_succeeded",
                    resource_type="session",
                    resource_id=str(session.id),
                    details={"mfa_method": method, "method": session.method},
                )
                result = MfaResult(issued, [])
    if result is None:
        raise AuthFailed
    return result


def logout(
    conn: Connection,
    tenant_id: UUID,
    session_id: UUID,
    user_id: UUID,
    *,
    ip: str | None = None,
    now: datetime,
) -> None:
    """يبطل الجلسة الحالية. يُستدعى داخل tenant_scope المستأجر."""
    sessions.revoke(conn, session_id, "logout", now)
    append(
        conn,
        tenant_id=tenant_id,
        actor=_user(user_id, ip),
        action="auth.logout",
        resource_type="session",
        resource_id=str(session_id),
    )


@dataclass(frozen=True)
class Authenticated:
    subject: Subject
    session: SessionRow


def authenticate(
    conn: Connection, token: str, *, now: datetime, settings: IdentitySettings | None = None
) -> Authenticated | None:
    """جلسة نشطة صالحة لمستخدم نشط ← الفاعل بمنحه الحالية من القاعدة (لا من الجلسة)."""
    settings = settings or identity_settings()
    tenant_id = sessions.tenant_of(conn, token)
    if tenant_id is None:
        return None
    with tenant_scope(conn, tenant_id):
        session = sessions.find(conn, token)
        if session is None or session.state != sessions.ACTIVE:
            return None
        if not sessions.is_valid(session, settings, now):
            return None
        status = conn.execute(
            "SELECT status FROM identity.users WHERE id = %s", (session.user_id,)
        ).fetchone()
        if status is None or status[0] != "active":
            return None
        sessions.touch(conn, session, now)
        grants = load_grants(conn, session.user_id)
    return Authenticated(Subject(session.user_id, tenant_id, grants), session)


# --- الدعوات (Q-17، T-006c): كلمة المرور و MFA معاً، ثم دخول عادي ---


def _invited_user(
    conn: Connection, token: str, now: datetime, purpose: invitations.Purpose
) -> tuple[UUID, _UserRow]:
    """صاحب رمز صالح بهذا الغرض. الدعوة لمن لا كلمة مرور له، وإعادة التسجيل لمن له كلمة مرور."""
    found = invitations.find(conn, token, now, purpose)
    user = _load_user(conn, "id", found[1]) if found else None
    if found is None or user is None or user.status != "active" or user.mfa_enabled:
        raise AuthFailed
    if (user.password_hash is None) != (purpose == invitations.INVITATION):
        raise AuthFailed
    return found[0], user


def begin_invitation(
    conn: Connection,
    token: str,
    *,
    now: datetime,
    settings: IdentitySettings | None = None,
    purpose: invitations.Purpose = invitations.INVITATION,
) -> Enrollment:
    """سر TOTP جديد لصاحب الرمز (دعوة أو إعادة تسجيل)؛ لا يُستهلك الرمز ولا يُفعَّل MFA هنا."""
    settings = settings or identity_settings()
    tenant_id = invitations.tenant_of(conn, token)
    if tenant_id is None:
        raise AuthFailed
    with tenant_scope(conn, tenant_id):
        _, user = _invited_user(conn, token, now, purpose)
        secret = mfa.new_secret()
        _store_mfa_secret(conn, user, secret)
    return Enrollment(secret, mfa.provisioning_uri(secret, user.email, settings))


def accept_invitation(
    conn: Connection,
    token: str,
    password: str,
    code: str,
    *,
    ip: str | None = None,
    now: datetime,
    settings: IdentitySettings | None = None,
) -> list[str]:
    """كلمة مرور جديدة + أول رمز TOTP في معاملة واحدة؛ يعيد رموز الاسترداد مرة واحدة.

    ``PasswordPolicyError`` إن خالفت كلمة المرور السياسة (والدعوة تبقى صالحة).
    """
    settings = settings or identity_settings()
    tenant_id = invitations.tenant_of(conn, token)
    if tenant_id is None:
        raise AuthFailed
    with tenant_scope(conn, tenant_id):
        invitation_id, user = _invited_user(conn, token, now, invitations.INVITATION)
        secret = user.mfa_secret(conn)
        step = mfa.match_totp(secret, code, settings, now, None) if secret else None
        if step is None:
            raise AuthFailed
        conn.execute(
            "UPDATE identity.users SET password_hash = %s, mfa_enabled = true, "
            "mfa_last_step = %s, failed_attempts = 0, locked_until = NULL WHERE id = %s",
            (hash_password(password), step, user.id),
        )
        invitations.consume(conn, invitation_id, now)
        codes = _store_recovery_codes(conn, tenant_id, user.id, settings)
        for action, details in (
            ("user.password_changed", {"method": "invitation"}),
            ("user.invitation_accepted", {"invitation_id": str(invitation_id)}),
            ("auth.mfa_enrolled", {"recovery_codes": len(codes)}),
        ):
            append(
                conn,
                tenant_id=tenant_id,
                actor=_user(user.id, ip),
                action=action,
                resource_type="user",
                resource_id=str(user.id),
                details=details,
            )
    return codes


def reenroll_mfa(
    conn: Connection,
    token: str,
    password: str,
    code: str,
    *,
    ip: str | None = None,
    now: datetime,
    settings: IdentitySettings | None = None,
) -> list[str]:
    """رمز إعادة التسجيل + كلمة المرور الحالية + أول رمز TOTP (Q-24). الفشل يُحتسب في القفل."""
    settings = settings or identity_settings()
    tenant_id = invitations.tenant_of(conn, token)
    if tenant_id is None:
        raise AuthFailed
    codes: list[str] | None = None
    with tenant_scope(conn, tenant_id):
        invitation_id, user = _invited_user(conn, token, now, invitations.MFA_RESET)
        assert user.password_hash is not None  # noqa: S101 - يضمنه _invited_user
        secret = user.mfa_secret(conn)
        step = mfa.match_totp(secret, code, settings, now, None) if secret else None
        if user.locked(now) or not verify_password(user.password_hash, password):
            reason = "locked" if user.locked(now) else "bad_password"
            _record_failure(conn, tenant_id, user, reason, ip, settings, now)
        elif step is None:
            _record_failure(conn, tenant_id, user, "bad_mfa", ip, settings, now)
        else:
            conn.execute(
                "UPDATE identity.users SET mfa_enabled = true, mfa_last_step = %s, "
                "failed_attempts = 0, locked_until = NULL WHERE id = %s",
                (step, user.id),
            )
            invitations.consume(conn, invitation_id, now)
            codes = _store_recovery_codes(conn, tenant_id, user.id, settings)
            accepted = {"invitation_id": str(invitation_id), "purpose": invitations.MFA_RESET}
            for action, details in (
                ("user.invitation_accepted", accepted),
                ("auth.mfa_enrolled", {"recovery_codes": len(codes)}),
            ):
                append(
                    conn,
                    tenant_id=tenant_id,
                    actor=_user(user.id, ip),
                    action=action,
                    resource_type="user",
                    resource_id=str(user.id),
                    details=details,
                )
    if codes is None:
        raise AuthFailed
    return codes


def change_password(
    conn: Connection,
    subject: Subject,
    current: str,
    new: str,
    *,
    ip: str | None = None,
    now: datetime,
    settings: IdentitySettings | None = None,
) -> None:
    """المستخدم يغيّر كلمة مروره بنفسه (Q-17). الحالية الخاطئة فشلٌ يُحتسب في القفل.

    النجاح يبطل كل جلساته، ومنها الحالية (``auth.session_revoked``).
    """
    settings = settings or identity_settings()
    changed = False
    with tenant_scope(conn, subject.tenant_id):
        user = _load_user(conn, "id", subject.user_id)
        if user is None or user.password_hash is None:
            raise AuthFailed
        if user.locked(now) or not verify_password(user.password_hash, current):
            reason = "locked" if user.locked(now) else "bad_password"
            _record_failure(conn, subject.tenant_id, user, reason, ip, settings, now)
        else:
            conn.execute(
                "UPDATE identity.users SET password_hash = %s, failed_attempts = 0, "
                "locked_until = NULL WHERE id = %s",
                (hash_password(new), user.id),
            )
            append(
                conn,
                tenant_id=subject.tenant_id,
                actor=_user(user.id, ip),
                action="user.password_changed",
                resource_type="user",
                resource_id=str(user.id),
                details={"method": "self"},
            )
            revoke_sessions(conn, subject, user.id, "password_changed", now)
            changed = True
    if not changed:
        raise AuthFailed


@dataclass(frozen=True)
class SessionInfo:
    email: str
    display_name: str
    mfa_enabled: bool
    tenant_slug: str
    tenant_name: str


def session_info(conn: Connection, subject: Subject) -> SessionInfo:
    """بيانات الجلسة للواجهة (Q-21): المستخدم ومستأجره، تحت RLS."""
    with tenant_scope(conn, subject.tenant_id):
        row = conn.execute(
            "SELECT u.email, u.display_name, u.mfa_enabled, t.slug, t.name "
            "FROM identity.users u JOIN identity.tenants t ON t.id = u.tenant_id WHERE u.id = %s",
            (subject.user_id,),
        ).fetchone()
    if row is None:  # pragma: no cover - الجلسة النشطة تثبت وجود المستخدم
        raise AuthFailed
    return SessionInfo(*row)
