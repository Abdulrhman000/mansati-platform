"""نقاط API لإدارة المستخدمين (C1، T-006a): ``GET/POST /users`` و ``GET/PATCH /users/{id}`` والأدوار
(T-006a)، وكلمة المرور (T-006c).

- الفاعل (``Subject``) من الجلسة النشطة عبر ``current_subject`` (app/identity/web.py)، و CSRF
  مطلوب لكل طلب يغيّر حالة. لا يُقبل أي معرّف مستأجر من العميل.
- كل طلب يعمل في ``tenant_scope`` مستأجر الفاعل، فيخفي RLS بيانات غيره: مستخدم مستأجر آخر ← 404.
- الرفض من ``authorize`` ← 403، ومنه حالة الرخصة (``license_<الحالة>``، Q-59): في ``expired`` و
  ``clock_rollback`` القراءة وحدها. تغيير المستخدم كلمة مروره لنفسه خارج ``authorize`` كالدخول
  والجلسات، فلا تحجبه الرخصة (أمن الحساب).
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.identity import auth, invitations, users
from app.identity.passwords import PasswordPolicyError
from app.identity.web import ConnDep, SubjectDep, client_ip, current_subject, now
from app.policy.api import Grant, PermissionDenied, Role, Scope, ScopeKind, denial_detail
from app.shared.tenancy import tenant_scope

__all__ = ["current_subject", "router"]

router = APIRouter(prefix="/users", tags=["users"])


class GrantBody(BaseModel):
    role: Role
    scope_kind: ScopeKind = ScopeKind.TENANT
    scope_id: str = Field(default="", max_length=100)

    def to_grant(self) -> Grant:
        try:
            return Grant(self.role, Scope(self.scope_kind, self.scope_id))
        except ValueError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


class GrantOut(GrantBody):
    """المنحة كما تُعرض: ومعها صلاحية تعديل الهيكل (Q-298 البند 3). تُضبط بـ
    ``POST /users/{id}/roles/structure`` وحدها؛ منح الدور وسحبه يتجاهلان الحقل."""

    manages_structure: bool = False

    @classmethod
    def of(cls, grants: Iterable[Grant]) -> list[GrantOut]:
        out = [
            cls(
                role=g.role,
                scope_kind=g.scope.kind,
                scope_id=g.scope.id,
                manages_structure=g.manages_structure,
            )
            for g in grants
        ]
        return sorted(out, key=lambda g: (g.role.value, g.scope_kind.value, g.scope_id))


class StructureBody(GrantBody):
    """منحة الإدارة المقصودة، و ``allowed``: ``true`` يضيف صلاحية الهيكل و ``false`` يسحبها."""

    allowed: bool


class UserOut(BaseModel):
    id: UUID
    email: str
    display_name: str
    status: str
    roles: list[GrantOut]

    @classmethod
    def of(cls, user: users.User) -> UserOut:
        return cls(
            id=user.id,
            email=user.email,
            display_name=user.display_name,
            status=user.status,
            roles=GrantOut.of(user.grants),
        )


class UserCreate(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+$")
    display_name: str = Field(min_length=1, max_length=200)


class InvitationOut(BaseModel):
    token: str
    path: str
    expires_at: datetime
    purpose: invitations.Purpose
    """``invitation`` (``/invite#``) أو ``mfa_reset`` (``/mfa-reset#``)؛ به تميّز الواجهة الغرض
    (Q-37)."""

    @classmethod
    def of(cls, inv: invitations.Invitation) -> InvitationOut:
        return cls(token=inv.token, path=inv.path, expires_at=inv.expires_at, purpose=inv.purpose)


class UserInvited(UserOut):
    """المستخدم الجديد ودعوته؛ الرمز يُعاد هنا مرة واحدة ولا يُخزن بنصه (Q-17)."""

    invitation: InvitationOut


class UserPatch(BaseModel):
    display_name: str | None = Field(default=None, min_length=1, max_length=200)
    status: Literal["active", "disabled"] | None = None


class PasswordChange(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    new_password: str = Field(min_length=1, max_length=1024)


class ChangeResult(BaseModel):
    changed: bool


def _errors(exc: Exception) -> HTTPException:
    if isinstance(exc, PermissionDenied):
        return HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision))
    if isinstance(exc, users.UserNotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, "المستخدم غير موجود")
    if isinstance(exc, users.GrantNotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, "المستخدم لا يحمل هذه المنحة")
    if isinstance(exc, users.DuplicateEmail):
        return HTTPException(status.HTTP_409_CONFLICT, "البريد مستخدم في هذا المستأجر")
    if isinstance(exc, users.LastSystemAdmin):
        return HTTPException(status.HTTP_409_CONFLICT, exc.message)
    if isinstance(exc, PasswordPolicyError | ValueError):
        return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))
    raise exc  # pragma: no cover - أخطاء غير متوقعة تبقى 500


_HANDLED = (PermissionDenied, users.UserNotFound, users.DuplicateEmail, users.LastSystemAdmin,
            users.GrantNotFound, ValueError)  # fmt: skip


@router.get("", response_model=list[UserOut])
def list_users(subject: SubjectDep, conn: ConnDep) -> list[UserOut]:
    try:
        with tenant_scope(conn, subject.tenant_id):
            return [UserOut.of(u) for u in users.list_users(conn, subject)]
    except _HANDLED as exc:
        raise _errors(exc) from exc


@router.post("", response_model=UserInvited, status_code=status.HTTP_201_CREATED)
def create_user(body: UserCreate, subject: SubjectDep, conn: ConnDep) -> UserInvited:
    try:
        with tenant_scope(conn, subject.tenant_id):
            user, inv = users.create_user(
                conn, subject, email=body.email, display_name=body.display_name
            )
    except _HANDLED as exc:
        raise _errors(exc) from exc
    return UserInvited(**UserOut.of(user).model_dump(), invitation=InvitationOut.of(inv))


@router.patch("/{user_id}", response_model=UserOut)
def update_user(user_id: UUID, body: UserPatch, subject: SubjectDep, conn: ConnDep) -> UserOut:
    try:
        with tenant_scope(conn, subject.tenant_id):
            user = users.update_user(
                conn, subject, user_id, display_name=body.display_name, status=body.status
            )
    except _HANDLED as exc:
        raise _errors(exc) from exc
    return UserOut.of(user)


@router.post("/{user_id}/password", status_code=status.HTTP_204_NO_CONTENT)
def change_password(
    user_id: UUID, body: PasswordChange, request: Request, subject: SubjectDep, conn: ConnDep
) -> None:
    """المستخدم لنفسه فقط (Q-17)، بكلمة مروره الحالية. يبطل كل جلساته ومنها الحالية."""
    if user_id != subject.user_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "غير مصرح")
    try:
        auth.change_password(
            conn, subject, body.current_password, body.new_password,
            ip=client_ip(request), now=now(),
        )  # fmt: skip
    except auth.AuthFailed as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, auth.GENERIC_FAILURE) from exc
    except PasswordPolicyError as exc:
        raise _errors(exc) from exc


@router.get("/{user_id}", response_model=UserOut)
def get_user(user_id: UUID, subject: SubjectDep, conn: ConnDep) -> UserOut:
    try:
        with tenant_scope(conn, subject.tenant_id):
            return UserOut.of(users.get_user(conn, subject, user_id))
    except _HANDLED as exc:
        raise _errors(exc) from exc


@router.post("/{user_id}/roles", response_model=ChangeResult)
def assign_role(user_id: UUID, body: GrantBody, subject: SubjectDep, conn: ConnDep) -> ChangeResult:
    grant = body.to_grant()
    try:
        with tenant_scope(conn, subject.tenant_id):
            return ChangeResult(changed=users.assign_role(conn, subject, user_id, grant))
    except _HANDLED as exc:
        raise _errors(exc) from exc


@router.post("/{user_id}/roles/revoke", response_model=ChangeResult)
def revoke_role(user_id: UUID, body: GrantBody, subject: SubjectDep, conn: ConnDep) -> ChangeResult:
    grant = body.to_grant()
    try:
        with tenant_scope(conn, subject.tenant_id):
            return ChangeResult(changed=users.revoke_role(conn, subject, user_id, grant))
    except _HANDLED as exc:
        raise _errors(exc) from exc


@router.post("/{user_id}/roles/structure", response_model=ChangeResult)
def set_structure(
    user_id: UUID, body: StructureBody, subject: SubjectDep, conn: ConnDep
) -> ChangeResult:
    """صلاحية تعديل الهيكل على منحة إدارة قائمة (Q-298 البند 3)، لمدير النظام وحده."""
    grant = body.to_grant()
    try:
        with tenant_scope(conn, subject.tenant_id):
            changed = users.set_structure(conn, subject, user_id, grant, allowed=body.allowed)
    except _HANDLED as exc:
        raise _errors(exc) from exc
    return ChangeResult(changed=changed)


@router.post("/{user_id}/mfa/reset", response_model=InvitationOut)
def reset_mfa(user_id: UUID, subject: SubjectDep, conn: ConnDep) -> InvitationOut:
    """يمحو MFA ويبطل الجلسات، ويعيد رمز إعادة التسجيل مرة واحدة (Q-24، ``/auth/mfa/reenroll``)."""
    try:
        with tenant_scope(conn, subject.tenant_id):
            inv = users.reset_mfa(conn, subject, user_id)
    except _HANDLED as exc:
        raise _errors(exc) from exc
    return InvitationOut.of(inv)


@router.post("/{user_id}/invitation", response_model=InvitationOut)
def reissue_invitation(user_id: UUID, subject: SubjectDep, conn: ConnDep) -> InvitationOut:
    """إعادة إصدار الدعوة (Q-23)؛ لا يعيدها المدير لنفسه (422)."""
    try:
        with tenant_scope(conn, subject.tenant_id):
            inv = users.reissue_invitation(conn, subject, user_id)
    except _HANDLED as exc:
        raise _errors(exc) from exc
    return InvitationOut.of(inv)
