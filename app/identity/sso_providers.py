"""مزودو SSO لكل مستأجر: OIDC (T-019a) و SAML 2.0 (T-019b)؛ DS-11.R004، DS-12.R004.

- كل دالة داخل ``tenant_scope`` يفتحه المستدعي (RLS)، والإدارة خلف ``authorize()`` بإجراء
  ``sso.provider.manage`` (Q-42)، والقراءة بـ ``sso.provider.read`` فتبقى عند انتهاء الرخصة.
- سر عميل OIDC مشفر بمفتاح بيانات المستأجر (T-021) ببيانات مرتبطة بالمزود؛ لا يُعاد أبداً.
  شهادات توقيع SAML عامة، تُخزن PEM بعد التحقق منها، وتُعرض بصماتها (sha256) لا نصها.
- الإنشاء والتعديل والتعطيل تُكتب في التدقيق (Q-49): ``sso.provider_created`` و ``_updated``
  و ``_disabled``، و ``details`` أسماء الحقول المتغيرة وحدها، بلا سر ولا شهادة.
- التعطيل يبطل جلسات المزود القائمة (``auth.session_revoked`` و ``method`` بروتوكوله).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization

from app.audit.api import append
from app.identity.users import actor_for
from app.policy.api import Resource, Subject, require
from app.shared import keyring
from app.shared.tenancy import Connection

ACTION = "sso.provider.manage"
READ_ACTION = "sso.provider.read"
SECRET_COLUMN = "identity.sso_providers.client_secret"  # noqa: S105 - اسم عمود لا سر
OIDC, SAML = "oidc", "saml"
_OIDC_FIELDS = ("issuer", "client_id", "redirect_uri")
_SAML_FIELDS = ("idp_entity_id", "sso_url", "idp_certificates", "sp_entity_id", "acs_url",
                "email_attribute")  # fmt: skip
_REQUIRED = {OIDC: (*_OIDC_FIELDS, "client_secret"), SAML: _SAML_FIELDS[:-1]}
_COLUMNS = ", ".join(("id", "name", "protocol", "allowed_domains", "enabled", *_OIDC_FIELDS,
                      *_SAML_FIELDS))  # fmt: skip
_UPDATABLE = {
    OIDC: frozenset({"name", "allowed_domains", "enabled", "client_secret", *_OIDC_FIELDS}),
    SAML: frozenset({"name", "allowed_domains", "enabled", *_SAML_FIELDS}),
}


class ProviderNotFound(LookupError):
    """المزود غير موجود في المستأجر الحالي (ومنه مزود مستأجر آخر)."""


@dataclass(frozen=True)
class OidcConfig:
    issuer: str
    client_id: str
    redirect_uri: str


@dataclass(frozen=True)
class SamlConfig:
    idp_entity_id: str
    sso_url: str
    idp_certificates: tuple[str, ...]
    sp_entity_id: str
    acs_url: str
    email_attribute: str | None


@dataclass(frozen=True)
class Provider:
    id: UUID
    name: str
    protocol: str
    allowed_domains: tuple[str, ...]
    enabled: bool
    oidc: OidcConfig | None = None
    saml: SamlConfig | None = None


def _row(row: tuple[Any, ...]) -> Provider:
    provider_id, name, protocol, domains, enabled = row[:5]
    issuer, client_id, redirect_uri, entity, sso_url, certs, sp, acs, mail = row[5:]
    return Provider(
        provider_id, name, protocol, tuple(domains), enabled,
        OidcConfig(issuer, client_id, redirect_uri) if protocol == OIDC else None,
        SamlConfig(entity, sso_url, tuple(certs), sp, acs, mail) if protocol == SAML else None,
    )  # fmt: skip


def _resource(subject: Subject, provider_id: UUID | None = None) -> Resource:
    return Resource("sso_provider", subject.tenant_id, str(provider_id) if provider_id else None)


def normalize_domains(domains: list[str]) -> list[str]:
    cleaned = sorted({d.strip().lower().lstrip("@") for d in domains if d.strip()})
    if not cleaned:
        raise ValueError("نطاق بريد مسموح واحد على الأقل")
    return cleaned


def normalize_certificates(pems: list[str]) -> list[str]:
    """كل عنصر شهادة X.509 واحدة بصيغة PEM؛ تُعاد مُوحّدة بلا تكرار."""
    normalized: list[str] = []
    for pem in pems:
        try:
            certs = x509.load_pem_x509_certificates(pem.strip().encode())
        except ValueError as exc:
            raise ValueError("شهادة توقيع غير صالحة (PEM)") from exc
        if len(certs) != 1:
            raise ValueError("كل عنصر شهادة واحدة")
        value = certs[0].public_bytes(serialization.Encoding.PEM).decode()
        if value not in normalized:
            normalized.append(value)
    if not normalized:
        raise ValueError("شهادة توقيع واحدة على الأقل")
    return normalized


def fingerprint(pem: str) -> str:
    return x509.load_pem_x509_certificate(pem.encode()).fingerprint(hashes.SHA256()).hex()


def _secret_blob(conn: Connection, tenant_id: UUID, provider_id: UUID, secret: str) -> bytes:
    return keyring.encrypt_field(conn, tenant_id, SECRET_COLUMN, provider_id, secret)


def client_secret(conn: Connection, tenant_id: UUID, provider_id: UUID) -> str:
    """السر مفكوكاً لتبادل الرمز وحده (T-019a)؛ لا يمر بأي استجابة API."""
    row = conn.execute(
        "SELECT client_secret_enc FROM identity.sso_providers WHERE id = %s", (provider_id,)
    ).fetchone()
    if row is None or row[0] is None:
        raise ProviderNotFound(str(provider_id))
    return keyring.decrypt_field(conn, tenant_id, SECRET_COLUMN, provider_id, row[0])


def find(conn: Connection, provider_id: UUID) -> Provider | None:
    """للدخول (بلا فاعل بعد): المزود في المستأجر الحالي، مفعّلاً أو لا."""
    query = f"SELECT {_COLUMNS} FROM identity.sso_providers WHERE id = %s"  # noqa: S608
    row = conn.execute(query, (provider_id,)).fetchone()
    return _row(row) if row else None


def list_providers(conn: Connection, subject: Subject) -> list[Provider]:
    require(subject, READ_ACTION, _resource(subject))
    query = f"SELECT {_COLUMNS} FROM identity.sso_providers ORDER BY name, id"  # noqa: S608
    return [_row(r) for r in conn.execute(query).fetchall()]


def _normalize(values: dict[str, Any]) -> dict[str, Any]:
    out = dict(values)
    if out.get("issuer") is not None:
        out["issuer"] = out["issuer"].rstrip("/")
    if "allowed_domains" in out:
        out["allowed_domains"] = normalize_domains(out["allowed_domains"])
    if "idp_certificates" in out:
        out["idp_certificates"] = normalize_certificates(out["idp_certificates"])
    return out


def _audit(
    conn: Connection, subject: Subject, action: str, provider_id: UUID, fields: list[str]
) -> None:
    append(
        conn,
        tenant_id=subject.tenant_id,
        actor=actor_for(subject),
        action=action,
        resource_type="sso_provider",
        resource_id=str(provider_id),
        details={"fields": sorted(fields)},  # أسماء الحقول وحدها (Q-49)
    )


def create(
    conn: Connection,
    subject: Subject,
    *,
    name: str,
    allowed_domains: list[str],
    protocol: str = OIDC,
    enabled: bool = True,
    **config: Any,
) -> Provider:
    """``config``: حقول البروتوكول (``issuer`` و ``client_id`` و ``client_secret``
    و ``redirect_uri`` لـ OIDC؛ و ``idp_entity_id`` و ``sso_url`` و ``idp_certificates``
    و ``sp_entity_id`` و ``acs_url`` و ``email_attribute`` لـ SAML)."""
    require(subject, ACTION, _resource(subject))
    if protocol not in _UPDATABLE:
        raise ValueError(f"بروتوكول غير معروف: {protocol}")
    config = {k: v for k, v in config.items() if v is not None}
    allowed = _UPDATABLE[protocol] - {"name", "allowed_domains", "enabled"}
    if extra := set(config) - allowed:
        raise ValueError(f"حقول لا تخص {protocol}: {', '.join(sorted(extra))}")
    if missing := [f for f in _REQUIRED[protocol] if f not in config]:
        raise ValueError(f"حقول ناقصة: {', '.join(missing)}")
    provider_id = uuid4()
    values = _normalize({"name": name, "allowed_domains": allowed_domains, "enabled": enabled,
                         **config})  # fmt: skip
    fields = sorted(values)
    if "client_secret" in values:
        secret = values.pop("client_secret")
        values["client_secret_enc"] = _secret_blob(conn, subject.tenant_id, provider_id, secret)
    columns = ["tenant_id", "id", "protocol", *values]  # أسماء من قوائم ثابتة، لا من العميل
    conn.execute(
        f"INSERT INTO identity.sso_providers ({', '.join(columns)}) "  # noqa: S608
        f"VALUES ({', '.join(['%s'] * len(columns))})",
        (subject.tenant_id, provider_id, protocol, *values.values()),
    )
    _audit(conn, subject, "sso.provider_created", provider_id, fields)
    found = find(conn, provider_id)
    assert found is not None  # noqa: S101 - أُدرج للتو
    return found


def _current(provider: Provider, field: str) -> Any:
    if field in ("name", "allowed_domains", "enabled"):
        value = getattr(provider, field)
    else:
        value = getattr(provider.oidc or provider.saml, field, None)
    return list(value) if isinstance(value, tuple) else value


def update(
    conn: Connection, subject: Subject, provider_id: UUID, changes: dict[str, Any], now: datetime
) -> Provider:
    """تعديل جزئي؛ ``enabled = false`` يعطّل الدخول بالمزود دون حذفه. البروتوكول لا يتغير."""
    require(subject, ACTION, _resource(subject, provider_id))
    provider = find(conn, provider_id)
    if provider is None:
        raise ProviderNotFound(str(provider_id))
    if extra := set(changes) - _UPDATABLE[provider.protocol]:  # من قائمة ثابتة، لا من العميل
        raise ValueError(f"حقل غير قابل للتعديل: {', '.join(sorted(extra))}")
    values = {
        field: value
        for field, value in _normalize(changes).items()
        if field == "client_secret" or value != _current(provider, field)
    }
    if not values:
        return provider
    fields = sorted(values)
    if "client_secret" in values:
        secret = values.pop("client_secret")
        values["client_secret_enc"] = _secret_blob(conn, subject.tenant_id, provider_id, secret)
    assignments = ", ".join(f"{column} = %s" for column in values)
    conn.execute(
        f"UPDATE identity.sso_providers SET {assignments}, updated_at = %s WHERE id = %s",  # noqa: S608
        (*values.values(), now, provider_id),
    )
    disabled = values.get("enabled") is False
    action = "sso.provider_disabled" if disabled else "sso.provider_updated"
    _audit(conn, subject, action, provider_id, fields)
    if disabled:
        _revoke_sessions(conn, subject, provider, now)
    found = find(conn, provider_id)
    assert found is not None  # noqa: S101
    return found


def _revoke_sessions(conn: Connection, subject: Subject, provider: Provider, now: datetime) -> None:
    reason = "sso_provider_disabled"
    count = conn.execute(
        "UPDATE identity.sessions SET revoked_at = %s, revoked_reason = %s "
        "WHERE sso_provider_id = %s AND revoked_at IS NULL",
        (now, reason, provider.id),
    ).rowcount
    if count:
        append(
            conn,
            tenant_id=subject.tenant_id,
            actor=actor_for(subject),
            action="auth.session_revoked",
            resource_type="sso_provider",
            resource_id=str(provider.id),
            details={"reason": reason, "count": count, "method": provider.protocol},
        )
