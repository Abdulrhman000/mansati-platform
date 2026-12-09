"""المستأجرون والمستخدمون والأدوار (C1، T-006a).

كل دالة تعمل داخل ``tenant_scope`` يفتحه المستدعي (RLS)، وكل تغيير مهم يُكتب في سجل التدقيق
في المعاملة نفسها: يُحفظان معاً أو يُتراجع عنهما معاً.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import psycopg

from app.audit.api import Actor, append
from app.identity.passwords import hash_password
from app.identity.sessions import revoke_user_sessions
from app.policy.api import (
    TENANT_SCOPE,
    Grant,
    Resource,
    Role,
    Scope,
    ScopeKind,
    Subject,
    require,
)
from app.shared.tenancy import Connection, tenant_scope


class UserNotFound(LookupError):
    """المستخدم غير موجود في المستأجر الحالي (ومنه: مستخدم مستأجر آخر، فـ RLS يخفيه)."""


class DuplicateEmail(ValueError):
    """البريد مستخدم في المستأجر نفسه."""


@dataclass(frozen=True)
class User:
    id: UUID
    tenant_id: UUID
    email: str
    display_name: str
    status: str
    grants: frozenset[Grant]


def actor_for(subject: Subject) -> Actor:
    return Actor(type="user", id=str(subject.user_id))


def _user_resource(subject: Subject, user_id: UUID | None = None) -> Resource:
    return Resource("user", subject.tenant_id, str(user_id) if user_id else None)


def create_tenant(
    conn: Connection, *, slug: str, name: str, admin_email: str, admin_name: str, password: str
) -> tuple[UUID, UUID]:
    """تهيئة مستأجر بمدير نظام أول (عملية نظام، لا نقطة API؛ يستدعيها التزويد C37 لاحقاً)."""
    tenant_id, admin_id = uuid4(), uuid4()
    system = Actor(type="system", id="identity.create_tenant")
    with tenant_scope(conn, tenant_id):
        conn.execute(
            "INSERT INTO identity.tenants (id, slug, name) VALUES (%s, %s, %s)",
            (tenant_id, slug, name),
        )
        _insert_user(conn, tenant_id, admin_id, admin_email, admin_name, password)
        _insert_grant(conn, tenant_id, admin_id, Grant(Role.SYSTEM_ADMIN), granted_by=admin_id)
        append(
            conn,
            tenant_id=tenant_id,
            actor=system,
            action="user.created",
            resource_type="user",
            resource_id=str(admin_id),
        )
        append(
            conn,
            tenant_id=tenant_id,
            actor=system,
            action="user.role_assigned",
            resource_type="user",
            resource_id=str(admin_id),
            details={"role": Role.SYSTEM_ADMIN.value, "scope_kind": "tenant"},
        )
    return tenant_id, admin_id


def _insert_user(
    conn: Connection, tenant_id: UUID, user_id: UUID, email: str, name: str, password: str
) -> None:
    try:
        with conn.transaction():
            conn.execute(
                "INSERT INTO identity.users (tenant_id, id, email, display_name, password_hash) "
                "VALUES (%s, %s, %s, %s, %s)",
                (tenant_id, user_id, email.strip().lower(), name, hash_password(password)),
            )
    except psycopg.errors.UniqueViolation as exc:
        raise DuplicateEmail("البريد مستخدم في هذا المستأجر") from exc


def _insert_grant(
    conn: Connection, tenant_id: UUID, user_id: UUID, grant: Grant, *, granted_by: UUID
) -> bool:
    cur = conn.execute(
        "INSERT INTO identity.role_assignments "
        "(tenant_id, user_id, role, scope_kind, scope_id, granted_by) "
        "VALUES (%s, %s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
        (tenant_id, user_id, grant.role.value, grant.scope.kind.value, grant.scope.id, granted_by),
    )
    return cur.rowcount == 1


def _grants(conn: Connection, user_ids: list[UUID]) -> dict[UUID, set[Grant]]:
    result: dict[UUID, set[Grant]] = {user_id: set() for user_id in user_ids}
    rows = conn.execute(
        "SELECT user_id, role, scope_kind, scope_id FROM identity.role_assignments "
        "WHERE user_id = ANY(%s)",
        (user_ids,),
    ).fetchall()
    for user_id, role, kind, scope_id in rows:
        result[user_id].add(Grant(Role(role), Scope(ScopeKind(kind), scope_id)))
    return result


def _to_users(conn: Connection, rows: list[tuple[Any, ...]]) -> list[User]:
    grants = _grants(conn, [row[0] for row in rows])
    return [User(row[0], row[1], row[2], row[3], row[4], frozenset(grants[row[0]])) for row in rows]


_SELECT = "SELECT id, tenant_id, email, display_name, status FROM identity.users"


def load_grants(conn: Connection, user_id: UUID) -> frozenset[Grant]:
    """منح المستخدم الحالية من القاعدة (تبني منها الجلسة ``Subject`` في كل طلب، T-006b)."""
    return frozenset(_grants(conn, [user_id])[user_id])


def list_users(conn: Connection, subject: Subject) -> list[User]:
    require(subject, "user.read", _user_resource(subject))
    return _to_users(conn, conn.execute(_SELECT + " ORDER BY email").fetchall())


def get_user(conn: Connection, subject: Subject, user_id: UUID) -> User:
    require(subject, "user.read", _user_resource(subject, user_id))
    rows = conn.execute(_SELECT + " WHERE id = %s", (user_id,)).fetchall()
    if not rows:
        raise UserNotFound(str(user_id))
    return _to_users(conn, rows)[0]


def create_user(
    conn: Connection, subject: Subject, *, email: str, display_name: str, password: str
) -> User:
    require(subject, "user.create", _user_resource(subject))
    user_id = uuid4()
    _insert_user(conn, subject.tenant_id, user_id, email, display_name, password)
    append(
        conn,
        tenant_id=subject.tenant_id,
        actor=actor_for(subject),
        action="user.created",
        resource_type="user",
        resource_id=str(user_id),
    )
    return get_user(conn, subject, user_id)


def _require_user_exists(conn: Connection, user_id: UUID) -> None:
    if conn.execute("SELECT 1 FROM identity.users WHERE id = %s", (user_id,)).fetchone() is None:
        raise UserNotFound(str(user_id))


def assign_role(conn: Connection, subject: Subject, user_id: UUID, grant: Grant) -> bool:
    """يمنح الدور بنطاقه. يعيد ``False`` إن كان ممنوحاً من قبل (بلا حدث تدقيق مكرر)."""
    require(subject, "user.role.assign", _user_resource(subject, user_id))
    if grant.role is Role.SYSTEM_ADMIN and grant.scope != TENANT_SCOPE:
        raise ValueError("system_admin بنطاق المستأجر فقط")
    _require_user_exists(conn, user_id)
    if not _insert_grant(conn, subject.tenant_id, user_id, grant, granted_by=subject.user_id):
        return False
    append(
        conn,
        tenant_id=subject.tenant_id,
        actor=actor_for(subject),
        action="user.role_assigned",
        resource_type="user",
        resource_id=str(user_id),
        details={
            "role": grant.role.value,
            "scope_kind": grant.scope.kind.value,
            "scope_id": grant.scope.id,
        },
    )
    _revoke_on_change(conn, subject, user_id, "role_assigned")
    return True


def revoke_role(conn: Connection, subject: Subject, user_id: UUID, grant: Grant) -> bool:
    """يسحب الدور بنطاقه. يعيد ``False`` إن لم يكن ممنوحاً."""
    require(subject, "user.role.revoke", _user_resource(subject, user_id))
    _require_user_exists(conn, user_id)
    cur = conn.execute(
        "DELETE FROM identity.role_assignments "
        "WHERE user_id = %s AND role = %s AND scope_kind = %s AND scope_id = %s",
        (user_id, grant.role.value, grant.scope.kind.value, grant.scope.id),
    )
    if cur.rowcount == 0:
        return False
    append(
        conn,
        tenant_id=subject.tenant_id,
        actor=actor_for(subject),
        action="user.role_revoked",
        resource_type="user",
        resource_id=str(user_id),
        details={
            "role": grant.role.value,
            "scope_kind": grant.scope.kind.value,
            "scope_id": grant.scope.id,
        },
    )
    _revoke_on_change(conn, subject, user_id, "role_revoked")
    return True


def _revoke_on_change(conn: Connection, subject: Subject, user_id: UUID, reason: str) -> None:
    """تغيير الصلاحيات يبطل كل جلسات المستخدم (ADR-003 §4)؛ يعيد الدخول بمنحه الجديدة."""
    revoke_user_sessions(
        conn, subject.tenant_id, user_id, reason, actor_for(subject), datetime.now(UTC)
    )


def reset_mfa(conn: Connection, subject: Subject, user_id: UUID) -> None:
    """إعادة تعيين MFA بواسطة مدير: يُمحى السر ورموز الاسترداد، فيسجّل المستخدم من جديد."""
    require(subject, "user.mfa.reset", _user_resource(subject, user_id))
    _require_user_exists(conn, user_id)
    conn.execute(
        "UPDATE identity.users SET mfa_secret = NULL, mfa_enabled = false, mfa_last_step = NULL "
        "WHERE id = %s",
        (user_id,),
    )
    conn.execute("DELETE FROM identity.mfa_recovery_codes WHERE user_id = %s", (user_id,))
    append(
        conn,
        tenant_id=subject.tenant_id,
        actor=actor_for(subject),
        action="auth.mfa_reset",
        resource_type="user",
        resource_id=str(user_id),
    )
    _revoke_on_change(conn, subject, user_id, "mfa_reset")
