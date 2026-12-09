"""الدعوات (Q-17، T-006c): كل مستخدم جديد يُنشأ بدعوة لمرة واحدة، ولا يحدد المدير كلمة مرور لغيره.

- الرمز عشوائي (``secrets``)، لا يُخزن إلا sha256 له، ويُعاد بنصه مرة واحدة: للمدير في استجابة
  ``POST /users``، ومن ``bootstrap`` في مخرجاتها. لا بريد صادر (لا اتصال صادر).
- الرابط ``/invite#<token>`` (و ``/mfa-reset#<token>`` لإعادة التسجيل، Q-37): الرمز في الـ fragment
  فلا يصل إلى سجلات الخادم أو الوكيل.
- القبول (``auth.accept_invitation``) يعيّن كلمة المرور و MFA معاً في معاملة واحدة.
- الغرض (T-022): ``invitation`` (Q-17، Q-23) أو ``mfa_reset`` لإعادة تسجيل TOTP (Q-24). إصدار أي رمز
  يبطل كل رمز سابق للمستخدم لم يُستخدم؛ والإصدار والإبطال يُكتبان في سجل التدقيق.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID, uuid4

from app.audit.api import Actor, append
from app.identity.sessions import token_hash
from app.identity.settings import IdentitySettings
from app.shared.tenancy import Connection

Purpose = Literal["invitation", "mfa_reset"]
INVITATION: Purpose = "invitation"
MFA_RESET: Purpose = "mfa_reset"
PATHS: dict[Purpose, str] = {INVITATION: "/invite", MFA_RESET: "/mfa-reset"}


@dataclass(frozen=True)
class Invitation:
    token: str
    expires_at: datetime
    purpose: Purpose = INVITATION

    @property
    def path(self) -> str:
        return f"{PATHS[self.purpose]}#{self.token}"


def revoke_open(
    conn: Connection,
    tenant_id: UUID,
    user_id: UUID,
    actor: Actor,
    now: datetime,
    reason: str | None = None,
) -> int:
    """يبطل كل رمز لم يُستخدم للمستخدم (أي غرض)، ويسجل ``user.invitation_revoked`` إن أبطل شيئاً.
    ``reason``: سبب غير الإصدار الجديد، مثل ``sso_login`` (Q-44)."""
    count = conn.execute(
        "UPDATE identity.invitations SET revoked_at = %s "
        "WHERE user_id = %s AND used_at IS NULL AND revoked_at IS NULL",
        (now, user_id),
    ).rowcount
    if count:
        append(
            conn,
            tenant_id=tenant_id,
            actor=actor,
            action="user.invitation_revoked",
            resource_type="user",
            resource_id=str(user_id),
            details={"count": count} | ({"reason": reason} if reason else {}),
        )
    return count


def issue(
    conn: Connection,
    tenant_id: UUID,
    user_id: UUID,
    actor: Actor,
    created_by: UUID | None,
    settings: IdentitySettings,
    now: datetime,
    purpose: Purpose = INVITATION,
) -> Invitation:
    revoke_open(conn, tenant_id, user_id, actor, now)
    token, invitation_id = secrets.token_urlsafe(32), uuid4()
    ttl = settings.mfa_reset_ttl if purpose == MFA_RESET else settings.invitation_ttl  # Q-35
    expires_at = now + ttl
    conn.execute(
        "INSERT INTO identity.invitations (tenant_id, id, user_id, token_hash, created_by, "
        "created_at, expires_at, purpose) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
        (tenant_id, invitation_id, user_id, token_hash(token), created_by, now, expires_at,
         purpose),
    )  # fmt: skip
    append(
        conn,
        tenant_id=tenant_id,
        actor=actor,
        action="user.invitation_issued",
        resource_type="user",
        resource_id=str(user_id),
        details={"invitation_id": str(invitation_id), "purpose": purpose},
    )
    return Invitation(token, expires_at, purpose)


def tenant_of(conn: Connection, token: str) -> UUID | None:
    """قبل ``tenant_scope``: مستأجر دعوة لم تُستخدم (دالة ``SECURITY DEFINER``)."""
    row = conn.execute("SELECT identity.invitation_tenant(%s)", (token_hash(token),)).fetchone()
    return row[0] if row else None


def find(conn: Connection, token: str, now: datetime, purpose: Purpose) -> tuple[UUID, UUID] | None:
    """(معرّف الدعوة، المستخدم) لرمز بهذا الغرض لم يُستخدم ولم يُبطل ولم ينتهِ؛ مقفل حتى نهاية
    المعاملة."""
    row = conn.execute(
        "SELECT id, user_id FROM identity.invitations WHERE token_hash = %s AND purpose = %s "
        "AND used_at IS NULL AND revoked_at IS NULL AND expires_at > %s FOR UPDATE",
        (token_hash(token), purpose, now),
    ).fetchone()
    return (row[0], row[1]) if row else None


def consume(conn: Connection, invitation_id: UUID, now: datetime) -> None:
    conn.execute("UPDATE identity.invitations SET used_at = %s WHERE id = %s", (now, invitation_id))
