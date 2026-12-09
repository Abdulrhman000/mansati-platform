"""إدارة مزودي OIDC للمستأجر (T-019a): ``GET/POST /sso/providers`` و ``PATCH /sso/providers/{id}``.

خلف ``authorize()`` (``settings.manage``) وفي ``tenant_scope`` الفاعل: مزود مستأجر آخر ← 404.
سر العميل يُكتب ولا يُقرأ: لا يظهر في أي استجابة.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.identity import sso_providers
from app.identity.web import ConnDep, SubjectDep, now
from app.policy.api import PermissionDenied
from app.shared.tenancy import tenant_scope

router = APIRouter(prefix="/sso/providers", tags=["sso"])

_HTTPS = r"^https://[^\s]+$"


class ProviderOut(BaseModel):
    id: UUID
    name: str
    issuer: str
    client_id: str
    redirect_uri: str
    allowed_domains: list[str]
    enabled: bool

    @classmethod
    def of(cls, p: sso_providers.Provider) -> ProviderOut:
        return cls(**{**p.__dict__, "allowed_domains": list(p.allowed_domains)})


class ProviderPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    issuer: str | None = Field(default=None, max_length=500, pattern=_HTTPS)
    client_id: str | None = Field(default=None, min_length=1, max_length=500)
    client_secret: str | None = Field(default=None, min_length=1, max_length=2000)
    redirect_uri: str | None = Field(default=None, max_length=500, pattern=_HTTPS)
    allowed_domains: list[str] | None = Field(default=None, min_length=1, max_length=50)
    enabled: bool | None = None


class ProviderCreate(ProviderPatch):
    name: str = Field(min_length=1, max_length=200)
    issuer: str = Field(max_length=500, pattern=_HTTPS)
    client_id: str = Field(min_length=1, max_length=500)
    client_secret: str = Field(min_length=1, max_length=2000)
    redirect_uri: str = Field(max_length=500, pattern=_HTTPS)
    allowed_domains: list[str] = Field(min_length=1, max_length=50)
    enabled: bool = True


def _errors(exc: Exception) -> HTTPException:
    if isinstance(exc, PermissionDenied):
        return HTTPException(status.HTTP_403_FORBIDDEN, "غير مصرح")
    if isinstance(exc, sso_providers.ProviderNotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, "المزود غير موجود")
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))


_HANDLED = (PermissionDenied, sso_providers.ProviderNotFound, ValueError)


@router.get("", response_model=list[ProviderOut])
def list_providers(subject: SubjectDep, conn: ConnDep) -> list[ProviderOut]:
    try:
        with tenant_scope(conn, subject.tenant_id):
            return [ProviderOut.of(p) for p in sso_providers.list_providers(conn, subject)]
    except _HANDLED as exc:
        raise _errors(exc) from exc


@router.post("", response_model=ProviderOut, status_code=status.HTTP_201_CREATED)
def create_provider(body: ProviderCreate, subject: SubjectDep, conn: ConnDep) -> ProviderOut:
    try:
        with tenant_scope(conn, subject.tenant_id):
            return ProviderOut.of(sso_providers.create(conn, subject, **body.model_dump()))
    except _HANDLED as exc:
        raise _errors(exc) from exc


@router.patch("/{provider_id}", response_model=ProviderOut)
def update_provider(
    provider_id: UUID, body: ProviderPatch, subject: SubjectDep, conn: ConnDep
) -> ProviderOut:
    """تعديل جزئي، ومنه التعطيل (``enabled: false``)."""
    changes = body.model_dump(exclude_none=True)
    try:
        with tenant_scope(conn, subject.tenant_id):
            updated = sso_providers.update(conn, subject, provider_id, changes, now())
    except _HANDLED as exc:
        raise _errors(exc) from exc
    return ProviderOut.of(updated)
