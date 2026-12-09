"""الدعوات (Q-17، T-006c): كل مستخدم جديد يُنشأ بدعوة لمرة واحدة، ولا يحدد المدير كلمة مرور لغيره.

- الرمز عشوائي (``secrets``)، لا يُخزن إلا sha256 له، ويُعاد بنصه مرة واحدة: للمدير في استجابة
  ``POST /users``، ومن ``bootstrap`` في مخرجاتها. لا بريد صادر (لا اتصال صادر).
- الرابط ``/invite#<token>``: الرمز في الـ fragment فلا يصل إلى سجلات الخادم أو الوكيل.
- القبول (``auth.accept_invitation``) يعيّن كلمة المرور و MFA معاً في معاملة واحدة.
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from app.identity.sessions import token_hash
from app.identity.settings import IdentitySettings
from app.shared.tenancy import Connection

ACCEPT_PATH = "/invite"


@dataclass(frozen=True)
class Invitation:
    token: str
    expires_at: datetime

    @property
    def path(self) -> str:
        return f"{ACCEPT_PATH}#{self.token}"


def issue(
    conn: Connection,
    tenant_id: UUID,
    user_id: UUID,
    created_by: UUID | None,
    settings: IdentitySettings,
    now: datetime,
) -> Invitation:
    token = secrets.token_urlsafe(32)
    expires_at = now + settings.invitation_ttl
    conn.execute(
        "INSERT INTO identity.invitations "
        "(tenant_id, id, user_id, token_hash, created_by, created_at, expires_at) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (tenant_id, uuid4(), user_id, token_hash(token), created_by, now, expires_at),
    )
    return Invitation(token, expires_at)


def tenant_of(conn: Connection, token: str) -> UUID | None:
    """قبل ``tenant_scope``: مستأجر دعوة لم تُستخدم (دالة ``SECURITY DEFINER``)."""
    row = conn.execute("SELECT identity.invitation_tenant(%s)", (token_hash(token),)).fetchone()
    return row[0] if row else None


def find(conn: Connection, token: str, now: datetime) -> tuple[UUID, UUID] | None:
    """(معرّف الدعوة، المستخدم) لدعوة صالحة لم تُستخدم ولم تنتهِ؛ مقفلة حتى نهاية المعاملة."""
    row = conn.execute(
        "SELECT id, user_id FROM identity.invitations "
        "WHERE token_hash = %s AND used_at IS NULL AND expires_at > %s FOR UPDATE",
        (token_hash(token), now),
    ).fetchone()
    return (row[0], row[1]) if row else None


def consume(conn: Connection, invitation_id: UUID, now: datetime) -> None:
    conn.execute("UPDATE identity.invitations SET used_at = %s WHERE id = %s", (now, invitation_id))
