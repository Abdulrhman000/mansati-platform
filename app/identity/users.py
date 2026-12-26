"""المستأجرون والمستخدمون والأدوار (C1، T-006a).

كل دالة تعمل داخل ``tenant_scope`` يفتحه المستدعي (RLS)، وكل تغيير مهم يُكتب في سجل التدقيق
في المعاملة نفسها: يُحفظان معاً أو يُتراجع عنهما معاً.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import psycopg

from app.agents.api import suspend_supervised
from app.audit.api import Actor, append
from app.identity import invitations
from app.identity.invitations import Invitation
from app.identity.sessions import revoke_user_sessions
from app.identity.settings import identity_settings
from app.identity.tenant_settings import check_market
from app.policy.api import (
    TENANT_SCOPE,
    Grant,
    Resource,
    Role,
    Scope,
    ScopeKind,
    Subject,
    authorize,
    require,
)
from app.shared.tenancy import Connection, tenant_scope


class UserNotFound(LookupError):
    """المستخدم غير موجود في المستأجر الحالي (ومنه: مستخدم مستأجر آخر، فـ RLS يخفيه)."""


class GrantNotFound(LookupError):
    """المستخدم لا يحمل هذه المنحة، فلا تُضاف إليها صلاحية الهيكل ولا تُسحب منها."""


class DuplicateEmail(ValueError):
    """البريد مستخدم في المستأجر نفسه."""


class LastSystemAdmin(Exception):  # noqa: N818 - رفض بقاعدة لا خطأ
    """سحب ``system_admin`` أو تعطيل صاحبه يترك المستأجر بلا مدير نظام نشط (Q-212) ← 409."""

    message = ("لا يمكن سحب دور مدير النظام من آخر مدير نشط في الجهة أو تعطيله؛ "
               "امنح الدور لمستخدم آخر أولاً")  # fmt: skip

    def __init__(self) -> None:
        super().__init__(self.message)


# قفل استشاري لكل مستأجر يأخذه كل سحب لـ system_admin وكل تعطيل، في معاملة المستدعي: العمليتان
# المتزامنتان تتسلسلان، والثانية ترى ما ثبّتته الأولى (READ COMMITTED: لكل استعلام لقطة جديدة).
_ADMIN_LOCK = "SELECT pg_advisory_xact_lock(hashtextextended('identity.system_admin:' || %s, 0))"
# «مدير نظام نشط» (Q-219): حساب ``active``، ومنحة ``system_admin`` على المستأجر، ودعوة مقبولة:
# كلمة مرور مضبوطة أو هوية SSO مربوطة. الدعوة المعلقة لا تدخل، فلا تكون هي «المدير الآخر».
_ADMINS = (
    "SELECT count(*) FILTER (WHERE u.id <> %(id)s), coalesce(bool_or(u.id = %(id)s), false) "
    "FROM identity.users u JOIN identity.role_assignments r ON r.user_id = u.id "
    "WHERE u.status = 'active' AND r.role = 'system_admin' AND r.scope_kind = 'tenant' "
    "AND (u.password_hash IS NOT NULL "
    "OR EXISTS (SELECT 1 FROM identity.sso_identities s WHERE s.user_id = u.id)) "
    # Q-223: ربط SSO رُفض دخوله (بلا MFA) يُبقي الدعوة مفتوحة؛ الدخول الناجح يبطلها (revoke_open)
    "AND NOT EXISTS (SELECT 1 FROM identity.invitations i WHERE i.user_id = u.id "
    "AND i.purpose = 'invitation' AND i.used_at IS NULL AND i.revoked_at IS NULL)"
)


def _keep_an_admin(conn: Connection, tenant_id: UUID, user_id: UUID) -> None:
    """Q-212، Q-219: يرفض إن كان ``user_id`` مدير نظام نشطاً ولا مدير نشط غيره. يُستدعى قبل التغيير،
    تحت القفل، فلا يمر سحبان أو تعطيلان متزامنان لآخر مديرَين معاً."""
    conn.execute(_ADMIN_LOCK, (str(tenant_id),))
    row = conn.execute(_ADMINS, {"id": user_id}).fetchone()
    others, counted = row if row is not None else (0, False)
    if counted and others == 0:
        raise LastSystemAdmin


STRUCTURE_PERMISSION = "org.manage"
"""``details.permission`` في حدثي منح الدور وسحبه: الحدث عن صلاحية الهيكل وحدها، لا عن المنحة."""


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


class DuplicateTenant(ValueError):
    """الرمز المختصر للمستأجر مستخدم."""


@dataclass(frozen=True)
class NewTenant:
    tenant_id: UUID
    admin_id: UUID
    invitation: Invitation


def create_tenant(
    conn: Connection, *, slug: str, name: str, admin_email: str, admin_name: str, market: str
) -> NewTenant:
    """مستأجر ومدير نظام أول بدعوة (Q-14، Q-17)؛ عملية نظام يستدعيها ``bootstrap`` لا نقطة API.

    ``market`` (``ae`` أو ``sa``) إلزامي بلا قيمة افتراضية (Q-242): سوق بوابة النص يُضبط هنا عند
    التأهيل، ويحمله حدث ``tenant.created``."""
    market = check_market(market)
    tenant_id, admin_id = uuid4(), uuid4()
    system = Actor(type="system", id="identity.bootstrap")
    with tenant_scope(conn, tenant_id):
        try:
            with conn.transaction():
                conn.execute(
                    "INSERT INTO identity.tenants (id, slug, name, market) VALUES (%s, %s, %s, %s)",
                    (tenant_id, slug, name, market),
                )
        except psycopg.errors.UniqueViolation as exc:
            raise DuplicateTenant(slug) from exc
        _insert_user(conn, tenant_id, admin_id, admin_email, admin_name)
        _insert_grant(conn, tenant_id, admin_id, Grant(Role.SYSTEM_ADMIN), granted_by=admin_id)
        for action, rtype, rid, details in (
            ("tenant.created", "tenant", tenant_id, {"market": market}),
            ("user.created", "user", admin_id, None),
        ):
            append(
                conn,
                tenant_id=tenant_id,
                actor=system,
                action=action,
                resource_type=rtype,
                resource_id=str(rid),
                details=details,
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
        invitation = invitations.issue(
            conn, tenant_id, admin_id, system, None, identity_settings(), datetime.now(UTC)
        )
    return NewTenant(tenant_id, admin_id, invitation)


def _insert_user(conn: Connection, tenant_id: UUID, user_id: UUID, email: str, name: str) -> None:
    """بلا كلمة مرور: يعيّنها المستخدم نفسه عند قبول الدعوة (Q-17)."""
    try:
        with conn.transaction():
            conn.execute(
                "INSERT INTO identity.users (tenant_id, id, email, display_name) "
                "VALUES (%s, %s, %s, %s)",
                (tenant_id, user_id, email.strip().lower(), name),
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
        "SELECT user_id, role, scope_kind, scope_id, manages_structure "
        "FROM identity.role_assignments "
        "WHERE user_id = ANY(%s)",
        (user_ids,),
    ).fetchall()
    for user_id, role, kind, scope_id, structure in rows:
        result[user_id].add(Grant(Role(role), Scope(ScopeKind(kind), scope_id), structure))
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


def display_names(conn: Connection, user_ids: Collection[UUID]) -> dict[UUID, str]:
    """أسماء العرض وحدها لسياق آخر صرّح لقارئه (كُتّاب المسودة، T-117)، داخل ``tenant_scope``.
    بلا بريد ولا دور؛ والمعرّف غير الموجود لا يرد."""
    rows = conn.execute(
        "SELECT id, display_name FROM identity.users WHERE id = ANY(%s)", (list(user_ids),)
    ).fetchall()
    return {r[0]: str(r[1]) for r in rows}


def active_by_email(conn: Connection, email: str) -> tuple[UUID, str] | None:
    """المعرّف واسم العرض لحساب نشط ببريده كاملاً، لسياق صرّح لمن يبحث وداخل ``tenant_scope``
    (إضافة عضو إلى مشروع، T-430). المعطل والمجهول سواء."""
    row = conn.execute(
        "SELECT id, display_name FROM identity.users WHERE email = %s AND status = 'active'",
        (email.strip().lower(),),
    ).fetchone()
    return None if row is None else (row[0], str(row[1]))


def permitted_names(
    conn: Connection, reader: Subject, action: str, resource: Resource
) -> list[tuple[UUID, str]]:
    """المعرّف واسم العرض وحدهما للنشطين الذين تقبل ``authorize`` منهم ``action`` على ``resource``
    بمنحهم الحالية (اختيار المشرف، T-211-studio). بلا بريد ولا دور، ولسياق صرّح لقارئه وداخل
    ``tenant_scope``. من لهم المنح نفسها قرارهم واحد، فيُسأل عنه مرة."""
    rows = conn.execute(
        "SELECT id, display_name FROM identity.users WHERE status = 'active'"
        " ORDER BY display_name, id"
    ).fetchall()
    grants = _grants(conn, [r[0] for r in rows])
    allowed: dict[frozenset[Grant], bool] = {}
    found = []
    for user_id, name in rows:
        held = frozenset(grants[user_id])
        if held not in allowed:
            person = Subject(user_id, reader.tenant_id, held, reader.license_state)
            allowed[held] = authorize(person, action, resource).allowed
        if allowed[held]:
            found.append((user_id, str(name)))
    return found


def user_status(conn: Connection, user_id: UUID) -> str | None:
    """``active`` أو ``disabled``، أو ``None`` لمن ليس في المستأجر؛ لسياق آخر داخل ``tenant_scope``
    (ربط المستخدم بوظيفته، T-202-cont)."""
    row = conn.execute("SELECT status FROM identity.users WHERE id = %s", (user_id,)).fetchone()
    return None if row is None else str(row[0])


def get_user(conn: Connection, subject: Subject, user_id: UUID) -> User:
    require(subject, "user.read", _user_resource(subject, user_id))
    rows = conn.execute(_SELECT + " WHERE id = %s", (user_id,)).fetchall()
    if not rows:
        raise UserNotFound(str(user_id))
    return _to_users(conn, rows)[0]


def create_user(
    conn: Connection, subject: Subject, *, email: str, display_name: str
) -> tuple[User, Invitation]:
    """مستخدم جديد بدعوة (Q-17): رمزها يُعاد للمدير مرة واحدة."""
    require(subject, "user.create", _user_resource(subject))
    user_id = uuid4()
    _insert_user(conn, subject.tenant_id, user_id, email, display_name)
    append(
        conn,
        tenant_id=subject.tenant_id,
        actor=actor_for(subject),
        action="user.created",
        resource_type="user",
        resource_id=str(user_id),
    )
    invitation = _issue(conn, subject, user_id, invitations.INVITATION)
    return get_user(conn, subject, user_id), invitation


def _unit_status(conn: Connection, unit_id: UUID) -> str | None:
    """Q-250: الوحدة من الرسم المؤسسي عبر واجهته العامة، لا من جداوله. الاستيراد داخل الدالة لأن
    ``app.organization`` يستورد ``app.identity.api``."""
    from app.organization.api import unit_status

    return unit_status(conn, unit_id)


def _check_department(conn: Connection, grant: Grant) -> None:
    """منحة نطاق الإدارة لوحدة موجودة في المستأجر (Q-250) ونشطة (Q-257، T-101-cont2): الوحدة
    المنحلة لا تُمنح إدارتها."""
    if grant.scope.kind is not ScopeKind.DEPARTMENT:
        return
    status = _unit_status(conn, UUID(grant.scope.id))
    if status is None:
        raise ValueError("نطاق الإدارة لوحدة غير موجودة في هذا المستأجر")
    if status == "inactive":
        raise ValueError("نطاق الإدارة لوحدة غير نشطة")


def _require_user_exists(conn: Connection, user_id: UUID) -> None:
    if conn.execute("SELECT 1 FROM identity.users WHERE id = %s", (user_id,)).fetchone() is None:
        raise UserNotFound(str(user_id))


def assign_role(conn: Connection, subject: Subject, user_id: UUID, grant: Grant) -> bool:
    """يمنح الدور بنطاقه، بلا صلاحية الهيكل أبداً (``set_structure``). يعيد ``False`` إن كان
    ممنوحاً من قبل (بلا حدث تدقيق مكرر)."""
    require(subject, "user.role.assign", _user_resource(subject, user_id))
    if grant.role is Role.SYSTEM_ADMIN and grant.scope != TENANT_SCOPE:
        raise ValueError("system_admin بنطاق المستأجر فقط")
    _require_user_exists(conn, user_id)
    _check_department(conn, grant)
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
    revoke_sessions(conn, subject, user_id, "role_assigned")
    return True


def revoke_role(conn: Connection, subject: Subject, user_id: UUID, grant: Grant) -> bool:
    """يسحب الدور بنطاقه. يعيد ``False`` إن لم يكن ممنوحاً. سحب ``system_admin`` من آخر مدير نشط
    يُرفض (``LastSystemAdmin``، Q-212)."""
    require(subject, "user.role.revoke", _user_resource(subject, user_id))
    _require_user_exists(conn, user_id)
    if grant.role is Role.SYSTEM_ADMIN:
        _keep_an_admin(conn, subject.tenant_id, user_id)
    row = conn.execute(
        "DELETE FROM identity.role_assignments "
        "WHERE user_id = %s AND role = %s AND scope_kind = %s AND scope_id = %s "
        "RETURNING manages_structure",
        (user_id, grant.role.value, grant.scope.kind.value, grant.scope.id),
    ).fetchone()
    if row is None:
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
            **({"manages_structure": True} if row[0] else {}),  # سُحبت معها صلاحية الهيكل
        },
    )
    revoke_sessions(conn, subject, user_id, "role_revoked")
    return True


def set_structure(
    conn: Connection, subject: Subject, user_id: UUID, grant: Grant, *, allowed: bool
) -> bool:
    """يضيف صلاحية تعديل الهيكل (``org.manage``) إلى منحة إدارة قائمة أو يسحبها منها (Q-298
    البند 3). لمدير النظام وحده بإجراءي منح الدور وسحبه، ولا تُضاف على وحدة غير نشطة (Q-257).
    يعيد ``False`` بلا تدقيق إن لم يتغير شيء؛ والمنحة نفسها باقية في الحالين."""
    action = "user.role.assign" if allowed else "user.role.revoke"
    require(subject, action, _user_resource(subject, user_id))
    grant = Grant(grant.role, grant.scope, manages_structure=True)  # يرفض غير نطاق الإدارة
    _require_user_exists(conn, user_id)
    if allowed:
        _check_department(conn, grant)
    key = (user_id, grant.role.value, grant.scope.kind.value, grant.scope.id)
    where = "WHERE user_id = %s AND role = %s AND scope_kind = %s AND scope_id = %s"
    cur = conn.execute(
        f"UPDATE identity.role_assignments SET manages_structure = %s {where} "  # noqa: S608
        "AND manages_structure <> %s",
        (allowed, *key, allowed),
    )
    if cur.rowcount == 0:
        held = conn.execute(f"SELECT 1 FROM identity.role_assignments {where}", key)  # noqa: S608
        if held.fetchone() is None:
            raise GrantNotFound(str(user_id))
        return False
    append(
        conn,
        tenant_id=subject.tenant_id,
        actor=actor_for(subject),
        action="user.role_assigned" if allowed else "user.role_revoked",
        resource_type="user",
        resource_id=str(user_id),
        details={
            "role": grant.role.value,
            "scope_kind": grant.scope.kind.value,
            "scope_id": grant.scope.id,
            "permission": STRUCTURE_PERMISSION,
        },
    )
    revoke_sessions(conn, subject, user_id, "role_assigned" if allowed else "role_revoked")
    return True


def revoke_sessions(
    conn: Connection, subject: Subject, user_id: UUID, reason: str, now: datetime | None = None
) -> None:
    """تغيير الصلاحيات أو كلمة المرور أو الحالة يبطل كل جلسات المستخدم (ADR-003 §4)."""
    revoke_user_sessions(
        conn, subject.tenant_id, user_id, reason, actor_for(subject), now or datetime.now(UTC)
    )


def _issue(
    conn: Connection, subject: Subject, user_id: UUID, purpose: invitations.Purpose
) -> Invitation:
    return invitations.issue(
        conn, subject.tenant_id, user_id, actor_for(subject), subject.user_id,
        identity_settings(), datetime.now(UTC), purpose,
    )  # fmt: skip


def _clear_mfa(conn: Connection, user_id: UUID) -> None:
    conn.execute(
        "UPDATE identity.users SET mfa_secret_enc = NULL, mfa_enabled = false, "
        "mfa_last_step = NULL WHERE id = %s",
        (user_id,),
    )
    conn.execute("DELETE FROM identity.mfa_recovery_codes WHERE user_id = %s", (user_id,))


def _password_set(conn: Connection, user_id: UUID) -> bool:
    found = conn.execute("SELECT password_hash FROM identity.users WHERE id = %s", (user_id,))
    row = found.fetchone()
    if row is None:
        raise UserNotFound(str(user_id))
    return row[0] is not None


def reset_mfa(conn: Connection, subject: Subject, user_id: UUID) -> Invitation:
    """إعادة تعيين MFA (Q-24): يُمحى السر ورموز الاسترداد وتُبطل الجلسات، ويصدر رمز إعادة تسجيل
    (``mfa_reset``). من لم يقبل دعوته لا كلمة مرور له، فتُعاد دعوته بدل ذلك (``ValueError``)."""
    require(subject, "user.mfa.reset", _user_resource(subject, user_id))
    if not _password_set(conn, user_id):
        raise ValueError("المستخدم لم يقبل دعوته بعد؛ أعد إصدار الدعوة")
    _clear_mfa(conn, user_id)
    append(
        conn,
        tenant_id=subject.tenant_id,
        actor=actor_for(subject),
        action="auth.mfa_reset",
        resource_type="user",
        resource_id=str(user_id),
    )
    revoke_sessions(conn, subject, user_id, "mfa_reset")
    return _issue(conn, subject, user_id, invitations.MFA_RESET)


def reissue_invitation(conn: Connection, subject: Subject, user_id: UUID) -> Invitation:
    """إعادة إصدار الدعوة (Q-23) في معاملة المستدعي: تُمحى كلمة المرور و MFA، وتُبطل الجلسات والرموز
    السابقة، ثم دعوة جديدة. لا يعيد المدير إصدار دعوته لنفسه."""
    require(subject, "user.invitation.issue", _user_resource(subject, user_id))
    if user_id == subject.user_id:
        raise ValueError("لا يعيد المستخدم إصدار دعوته بنفسه")
    _require_user_exists(conn, user_id)
    _keep_an_admin(conn, subject.tenant_id, user_id)  # Q-224: تُسقطه من العدّ فتأخذ القفل نفسه
    _clear_mfa(conn, user_id)
    conn.execute(
        "UPDATE identity.users SET password_hash = NULL, failed_attempts = 0, locked_until = NULL "
        "WHERE id = %s",
        (user_id,),
    )
    revoke_sessions(conn, subject, user_id, "invitation_reissued")
    return _issue(conn, subject, user_id, invitations.INVITATION)


def update_user(
    conn: Connection,
    subject: Subject,
    user_id: UUID,
    *,
    display_name: str | None = None,
    status: str | None = None,
) -> User:
    """تعديل الاسم أو الحالة. التعطيل يبطل الجلسات (``user.disabled``) ويوقف الوكلاء المنشورين تحت
    إشرافه في المعاملة نفسها بهوية النظام (Q-164، Q-210، ``agent.suspended``)؛ لا يعطّل المدير
    نفسه، ولا يُعطَّل آخر مدير نظام نشط (``LastSystemAdmin``، Q-212). إعادة التمكين لا تعيد نشر
    الوكلاء الموقوفين: إعادة النشر قرار بشري صريح (``agent.manage``)."""
    require(subject, "user.update", _user_resource(subject, user_id))
    current = get_user(conn, subject, user_id)
    if status == "disabled" and user_id == subject.user_id:
        raise ValueError("لا يعطّل المستخدم حسابه بنفسه")
    changes = {
        key: value
        for key, value in (("display_name", display_name), ("status", status))
        if value is not None and value != getattr(current, key)
    }
    if not changes:
        return current
    if changes.get("status") == "disabled":
        _keep_an_admin(conn, subject.tenant_id, user_id)
    conn.execute(
        "UPDATE identity.users SET display_name = coalesce(%s, display_name), "
        "status = coalesce(%s, status) WHERE id = %s",
        (changes.get("display_name"), changes.get("status"), user_id),
    )
    disabled = changes.get("status") == "disabled"
    append(
        conn,
        tenant_id=subject.tenant_id,
        actor=actor_for(subject),
        action="user.disabled" if disabled else "user.updated",
        resource_type="user",
        resource_id=str(user_id),
        details={"fields": sorted(changes)},
    )
    if disabled:
        revoke_sessions(conn, subject, user_id, "disabled")
        suspend_supervised(conn, subject, user_id)
    return get_user(conn, subject, user_id)
