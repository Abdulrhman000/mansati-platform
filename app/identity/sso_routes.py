"""إدارة مزودي SSO للمستأجر (OIDC في T-019a، و SAML في T-019b): ``GET/POST /sso/providers``
و ``PATCH /sso/providers/{id}``.

خلف ``authorize()`` (``sso.provider.manage``، Q-42) وفي ``tenant_scope`` الفاعل: مزود مستأجر آخر
← 404. سر عميل OIDC يُكتب ولا يُقرأ؛ وشهادات SAML تُعرض بصماتها (sha256) لا نصها.
"""

from __future__ import annotations

from typing import Any, Literal
from uuid import UUID

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.identity import sso_providers
from app.identity.web import ConnDep, SubjectDep, now
from app.policy.api import PermissionDenied, denial_detail
from app.shared.tenancy import tenant_scope

router = APIRouter(prefix="/sso/providers", tags=["sso"])

_HTTPS = r"^https://[^\s]+$"


class ProviderOut(BaseModel):
    id: UUID
    name: str
    protocol: Literal["oidc", "saml"]
    allowed_domains: list[str]
    enabled: bool
    issuer: str | None = None
    client_id: str | None = None
    redirect_uri: str | None = None
    idp_entity_id: str | None = None
    sso_url: str | None = None
    idp_certificate_fingerprints: list[str] | None = None
    sp_entity_id: str | None = None
    acs_url: str | None = None
    email_attribute: str | None = None

    @classmethod
    def of(cls, p: sso_providers.Provider) -> ProviderOut:
        fields: dict[str, Any] = {
            "id": p.id,
            "name": p.name,
            "protocol": p.protocol,
            "enabled": p.enabled,
            "allowed_domains": list(p.allowed_domains),
        }
        if p.oidc is not None:
            fields |= p.oidc.__dict__
        if p.saml is not None:
            fields |= {k: v for k, v in p.saml.__dict__.items() if k != "idp_certificates"}
            fields["idp_certificate_fingerprints"] = [
                sso_providers.fingerprint(pem) for pem in p.saml.idp_certificates
            ]
        return cls.model_validate(fields)


class ProviderPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    allowed_domains: list[str] | None = Field(default=None, min_length=1, max_length=50)
    enabled: bool | None = None
    # OIDC
    issuer: str | None = Field(default=None, max_length=500, pattern=_HTTPS)
    client_id: str | None = Field(default=None, min_length=1, max_length=500)
    client_secret: str | None = Field(default=None, min_length=1, max_length=2000)
    redirect_uri: str | None = Field(default=None, max_length=500, pattern=_HTTPS)
    # SAML
    idp_entity_id: str | None = Field(default=None, min_length=1, max_length=500)
    sso_url: str | None = Field(default=None, max_length=500, pattern=_HTTPS)
    idp_certificates: list[str] | None = Field(default=None, min_length=1, max_length=5)
    sp_entity_id: str | None = Field(default=None, min_length=1, max_length=500)
    acs_url: str | None = Field(default=None, max_length=500, pattern=_HTTPS)
    email_attribute: str | None = Field(default=None, min_length=1, max_length=200)


class ProviderCreate(ProviderPatch):
    """حقول البروتوكول المطلوبة يتحقق منها ``sso_providers.create`` (وإلا 422)."""

    protocol: Literal["oidc", "saml"] = "oidc"
    name: str = Field(min_length=1, max_length=200)
    allowed_domains: list[str] = Field(min_length=1, max_length=50)
    enabled: bool = True


def _errors(exc: Exception) -> HTTPException:
    if isinstance(exc, PermissionDenied):
        return HTTPException(status.HTTP_403_FORBIDDEN, denial_detail(exc.decision))
    if isinstance(exc, sso_providers.ProviderNotFound):
        return HTTPException(status.HTTP_404_NOT_FOUND, "المزود غير موجود")
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc))


_HANDLED = (PermissionDenied, sso_providers.ProviderNotFound, ValueError)


@router.get("", response_model=list[ProviderOut], response_model_exclude_none=True)
def list_providers(subject: SubjectDep, conn: ConnDep) -> list[ProviderOut]:
    try:
        with tenant_scope(conn, subject.tenant_id):
            return [ProviderOut.of(p) for p in sso_providers.list_providers(conn, subject)]
    except _HANDLED as exc:
        raise _errors(exc) from exc


@router.post(
    "",
    response_model=ProviderOut,
    response_model_exclude_none=True,
    status_code=status.HTTP_201_CREATED,
)
def create_provider(body: ProviderCreate, subject: SubjectDep, conn: ConnDep) -> ProviderOut:
    try:
        with tenant_scope(conn, subject.tenant_id):
            created = sso_providers.create(conn, subject, **body.model_dump())
            return ProviderOut.of(created)
    except _HANDLED as exc:
        raise _errors(exc) from exc


@router.patch("/{provider_id}", response_model=ProviderOut, response_model_exclude_none=True)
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
