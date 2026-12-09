"""مزودو OIDC لكل مستأجر (T-019a، DS-11.R004، DS-12.R004).

- كل دالة داخل ``tenant_scope`` يفتحه المستدعي (RLS)، والإدارة خلف ``authorize()``
  بإجراء ``settings.manage``.
- سر العميل مشفر بمفتاح بيانات المستأجر (T-021) ببيانات مرتبطة بالمزود؛ لا يُعاد أبداً.
- التعطيل يبطل جلسات المزود القائمة (``auth.session_revoked`` و ``method = oidc``).
- لا حدث تدقيق لتغيير الإعداد: العقد ``audit-event`` 1.3.0 لا يحوي نوعاً له (سؤال في وصف الـ PR).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from app.audit.api import append
from app.identity.users import actor_for
from app.policy.api import Resource, Subject, require
from app.shared import keyring
from app.shared.tenancy import Connection

SECRET_COLUMN = "identity.sso_providers.client_secret"  # noqa: S105 - اسم عمود لا سر
_COLUMNS = "id, name, issuer, client_id, redirect_uri, allowed_domains, enabled"
_UPDATABLE = frozenset(
    {"name", "issuer", "client_id", "client_secret_enc", "redirect_uri", "allowed_domains",
     "enabled"}
)  # fmt: skip


class ProviderNotFound(LookupError):
    """المزود غير موجود في المستأجر الحالي (ومنه مزود مستأجر آخر)."""


@dataclass(frozen=True)
class Provider:
    id: UUID
    name: str
    issuer: str
    client_id: str
    redirect_uri: str
    allowed_domains: tuple[str, ...]
    enabled: bool


def _row(row: tuple[Any, ...]) -> Provider:
    return Provider(*row[:5], tuple(row[5]), row[6])  # type: ignore[call-arg]


def _resource(subject: Subject, provider_id: UUID | None = None) -> Resource:
    return Resource("sso_provider", subject.tenant_id, str(provider_id) if provider_id else None)


def normalize_domains(domains: list[str]) -> list[str]:
    cleaned = sorted({d.strip().lower().lstrip("@") for d in domains if d.strip()})
    if not cleaned:
        raise ValueError("نطاق بريد مسموح واحد على الأقل")
    return cleaned


def _secret_blob(conn: Connection, tenant_id: UUID, provider_id: UUID, secret: str) -> bytes:
    return keyring.encrypt_field(conn, tenant_id, SECRET_COLUMN, provider_id, secret)


def client_secret(conn: Connection, tenant_id: UUID, provider_id: UUID) -> str:
    """السر مفكوكاً لتبادل الرمز وحده (T-019a)؛ لا يمر بأي استجابة API."""
    row = conn.execute(
        "SELECT client_secret_enc FROM identity.sso_providers WHERE id = %s", (provider_id,)
    ).fetchone()
    if row is None:
        raise ProviderNotFound(str(provider_id))
    return keyring.decrypt_field(conn, tenant_id, SECRET_COLUMN, provider_id, row[0])


def find(conn: Connection, provider_id: UUID) -> Provider | None:
    """للدخول (بلا فاعل بعد): المزود في المستأجر الحالي، مفعّلاً أو لا."""
    query = f"SELECT {_COLUMNS} FROM identity.sso_providers WHERE id = %s"  # noqa: S608
    row = conn.execute(query, (provider_id,)).fetchone()
    return _row(row) if row else None


def list_providers(conn: Connection, subject: Subject) -> list[Provider]:
    require(subject, "settings.manage", _resource(subject))
    query = f"SELECT {_COLUMNS} FROM identity.sso_providers ORDER BY name, id"  # noqa: S608
    return [_row(r) for r in conn.execute(query).fetchall()]


def create(
    conn: Connection,
    subject: Subject,
    *,
    name: str,
    issuer: str,
    client_id: str,
    client_secret: str,
    redirect_uri: str,
    allowed_domains: list[str],
    enabled: bool = True,
) -> Provider:
    require(subject, "settings.manage", _resource(subject))
    provider_id = uuid4()
    conn.execute(
        "INSERT INTO identity.sso_providers (tenant_id, id, name, issuer, client_id, "
        "client_secret_enc, redirect_uri, allowed_domains, enabled) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (subject.tenant_id, provider_id, name, issuer.rstrip("/"), client_id,
         _secret_blob(conn, subject.tenant_id, provider_id, client_secret), redirect_uri,
         normalize_domains(allowed_domains), enabled),
    )  # fmt: skip
    found = find(conn, provider_id)
    assert found is not None  # noqa: S101 - أُدرج للتو
    return found


def update(
    conn: Connection, subject: Subject, provider_id: UUID, changes: dict[str, Any], now: datetime
) -> Provider:
    """تعديل جزئي؛ ``enabled = false`` يعطّل الدخول بالمزود دون حذفه."""
    require(subject, "settings.manage", _resource(subject, provider_id))
    if find(conn, provider_id) is None:
        raise ProviderNotFound(str(provider_id))
    values = dict(changes)
    if "issuer" in values:
        values["issuer"] = values["issuer"].rstrip("/")
    if "allowed_domains" in values:
        values["allowed_domains"] = normalize_domains(values["allowed_domains"])
    if "client_secret" in values:
        secret = values.pop("client_secret")
        values["client_secret_enc"] = _secret_blob(conn, subject.tenant_id, provider_id, secret)
    for column, value in values.items():
        if column not in _UPDATABLE:  # اسم العمود من قائمة ثابتة، لا من العميل
            raise ValueError(f"حقل غير قابل للتعديل: {column}")
        conn.execute(
            f"UPDATE identity.sso_providers SET {column} = %s, updated_at = %s WHERE id = %s",  # noqa: S608
            (value, now, provider_id),
        )
    if values.get("enabled") is False:
        _revoke_sessions(conn, subject, provider_id, now)
    found = find(conn, provider_id)
    assert found is not None  # noqa: S101
    return found


def _revoke_sessions(conn: Connection, subject: Subject, provider_id: UUID, now: datetime) -> None:
    reason = "sso_provider_disabled"
    count = conn.execute(
        "UPDATE identity.sessions SET revoked_at = %s, revoked_reason = %s "
        "WHERE sso_provider_id = %s AND revoked_at IS NULL",
        (now, reason, provider_id),
    ).rowcount
    if count:
        append(
            conn,
            tenant_id=subject.tenant_id,
            actor=actor_for(subject),
            action="auth.session_revoked",
            resource_type="sso_provider",
            resource_id=str(provider_id),
            details={"reason": reason, "count": count, "method": "oidc"},
        )
