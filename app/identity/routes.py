"""نقاط API لإدارة المستخدمين (C1، T-006a): ``GET/POST /users`` و ``GET /users/{id}`` والأدوار.

- الفاعل (``Subject``) من الجلسة عبر ``current_subject``. الجلسات في T-006b؛ حتى ذلك الحين
  يرفض ``current_subject`` كل طلب بـ 401 (فشل مغلق)، ولا يُقبل أي معرّف مستأجر من العميل.
- كل طلب يعمل في ``tenant_scope`` مستأجر الفاعل، فيخفي RLS بيانات غيره: مستخدم مستأجر آخر ← 404.
- الرفض من ``authorize`` ← 403.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field

from app.identity import users
from app.identity.passwords import PasswordPolicyError
from app.policy.api import Grant, PermissionDenied, Role, Scope, ScopeKind, Subject
from app.shared.db import DbSettings
from app.shared.tenancy import Connection, tenant_scope

router = APIRouter(prefix="/users", tags=["users"])


def current_subject() -> Subject:
    """يُستبدل في T-006b بقراءة الجلسة. لا جلسة ← 401."""
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "يتطلب تسجيل الدخول")


def _db_settings(request: Request) -> DbSettings:
    settings: DbSettings | None = getattr(request.app.state, "db_settings", None)
    if settings is None:
        settings = DbSettings.from_env("app")
        request.app.state.db_settings = settings
    return settings


SubjectDep = Annotated[Subject, Depends(current_subject)]


def connection(request: Request, subject: SubjectDep) -> Iterator[Connection]:
    """اتصال بدور التطبيق، بعد التحقق من الفاعل. المعاملة تُفتح وتُحفظ داخل النقطة نفسها
    (``tenant_scope``)، فلا يُرسل رد نجاح قبل الحفظ."""
    with _db_settings(request).connect() as conn:
        yield conn


ConnDep = Annotated[Connection, Depends(connection)]


class GrantBody(BaseModel):
    role: Role
    scope_kind: ScopeKind = ScopeKind.TENANT
    scope_id: str = Field(default="", max_length=100)

    def to_grant(self) -> Grant:
        try:
            return Grant(self.role, Scope(self.scope_kind, self.scope_id))
        except ValueError as exc:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc


class UserOut(BaseModel):
    id: UUID
    email: str
    display_name: str
    status: str
    roles: list[GrantBody]

    @classmethod
    def of(cls, user: users.User) -> UserOut:
        roles = sorted(
            (
                GrantBody(role=g.role, scope_kind=g.scope.kind, scope_id=g.scope.id)
                for g in user.grants
            ),
            key=lambda g: (g.role.value, g.scope_kind.value, g.scope_id),
        )
        return cls(
            id=user.id,
            email=user.email,
            display_name=user.display_name,
            status=user.status,
            roles=roles,
        )


class UserCreate(BaseModel):
    email: str = Field(min_length=3, max_length=254, pattern=r"^[^@\s]+@[^@\s]+$")
    display_name: str = Field(min_length=1, max_length=200)
    password: str = Field(min_length=1, max_length=1024)


class ChangeResult(BaseModel):
    changed: bool


def _errors(exc: Exception) -> HTTPException:
    if isinstance(exc, PermissionDenied):
        return HTTPException(status.HTTP_403_FORBIDDEN, "غير مصرح")
    if isinstance(exc, users.UserNotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, "المستخدم غير موجود")
    if isinstance(exc, users.DuplicateEmail):
        return HTTPException(status.HTTP_409_CONFLICT, "البريد مستخدم في هذا المستأجر")
    if isinstance(exc, PasswordPolicyError | ValueError):
        return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))
    raise exc  # pragma: no cover - أخطاء غير متوقعة تبقى 500


_HANDLED = (PermissionDenied, users.UserNotFound, users.DuplicateEmail, ValueError)


@router.get("", response_model=list[UserOut])
def list_users(subject: SubjectDep, conn: ConnDep) -> list[UserOut]:
    try:
        with tenant_scope(conn, subject.tenant_id):
            return [UserOut.of(u) for u in users.list_users(conn, subject)]
    except _HANDLED as exc:
        raise _errors(exc) from exc


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(body: UserCreate, subject: SubjectDep, conn: ConnDep) -> UserOut:
    try:
        with tenant_scope(conn, subject.tenant_id):
            user = users.create_user(
                conn,
                subject,
                email=body.email,
                display_name=body.display_name,
                password=body.password,
            )
    except _HANDLED as exc:
        raise _errors(exc) from exc
    return UserOut.of(user)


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
