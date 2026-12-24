"""تخزين نسخ المعرفة المؤسسية (C2، T-103؛ الهجرة 0040). كل دالة داخل ``tenant_scope`` المستدعي.

المحتوى وسبب الرفض أو السحب مشفران بمفتاح المستأجر (``app/shared/keyring.py``).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from app.organization.knowledge_content import names_of
from app.shared.keyring import decrypt_field, decrypt_json, encrypt_field, encrypt_json
from app.shared.tenancy import Connection, tenant_scope

LOCK = "SELECT pg_advisory_xact_lock(hashtextextended('organization.knowledge:' || %s, 0))"
CONTENT_COLUMN = "organization.knowledge_versions.content"
REASON_COLUMN = "organization.knowledge_versions.reason"
_SELECT = (
    "SELECT id, kind, entry_id, version, status, unit_id, created_by, created_at, decided_at,"
    " approval_source, closed_at, content_enc, reason_enc FROM organization.knowledge_versions"
)


@dataclass(frozen=True)
class Version:
    id: UUID
    kind: str
    entry_id: UUID
    version: int
    status: str
    unit_id: UUID | None
    created_by: UUID
    created_at: datetime
    decided_at: datetime | None
    approval_source: str | None
    closed_at: datetime | None
    content: Mapping[str, Any]
    reason_ar: str | None


def _read(
    conn: Connection, tenant_id: UUID, where: str, params: Mapping[str, Any]
) -> list[Version]:
    rows = conn.execute(f"{_SELECT} WHERE {where}", params).fetchall()
    found = []
    for *plain, content, reason in rows:
        row_id = plain[0]
        text = decrypt_json(conn, tenant_id, CONTENT_COLUMN, row_id, content)
        why = (
            None
            if reason is None
            else decrypt_field(conn, tenant_id, REASON_COLUMN, row_id, reason)
        )
        found.append(Version(*(*plain, text, why)))
    return found


def page(
    conn: Connection, tenant_id: UUID, kind: str, status: str, limit: int, offset: int
) -> tuple[int, list[Version]]:
    params = {"kind": kind, "status": status, "limit": limit, "offset": offset}
    where = "kind = %(kind)s AND status = %(status)s"
    row = conn.execute(
        "SELECT count(*) FROM organization.knowledge_versions"
        " WHERE kind = %(kind)s AND status = %(status)s",
        params,
    ).fetchone()
    order = " ORDER BY created_at, id LIMIT %(limit)s OFFSET %(offset)s"
    return (0 if row is None else row[0]), _read(conn, tenant_id, where + order, params)


def approved(conn: Connection, tenant_id: UUID, kind: str) -> list[Version]:
    where = "kind = %(kind)s AND status = 'approved' ORDER BY created_at, id"
    return _read(conn, tenant_id, where, {"kind": kind})


def pending(conn: Connection, tenant_id: UUID) -> list[Version]:
    """المعلق من الأنواع الثلاثة، الأقدم أولاً."""
    return _read(conn, tenant_id, "status = 'pending' ORDER BY created_at, id", {})


def one(conn: Connection, tenant_id: UUID, kind: str, version_id: UUID) -> Version | None:
    where = "kind = %(kind)s AND id = %(id)s"
    return next(iter(_read(conn, tenant_id, where, {"kind": kind, "id": version_id})), None)


def newest(conn: Connection, tenant_id: UUID, kind: str, entry_id: UUID) -> Version | None:
    where = "kind = %(kind)s AND entry_id = %(entry)s ORDER BY version DESC LIMIT 1"
    return next(iter(_read(conn, tenant_id, where, {"kind": kind, "entry": entry_id})), None)


def live(conn: Connection, tenant_id: UUID, kind: str, entry_id: UUID, status: str) -> UUID | None:
    row = conn.execute(
        "SELECT id FROM organization.knowledge_versions"
        " WHERE kind = %s AND entry_id = %s AND status = %s",
        (kind, entry_id, status),
    ).fetchone()
    return None if row is None else row[0]


def person_exists(conn: Connection, person_id: UUID) -> bool:
    row = conn.execute("SELECT 1 FROM organization.people WHERE id = %s", (person_id,)).fetchone()
    return row is not None


def insert(conn: Connection, tenant_id: UUID, v: Version) -> None:
    """نسخة جديدة: الحالة ``pending`` من القاعدة، ودور التطبيق لا يُدخل حقل قرار."""
    conn.execute(
        "INSERT INTO organization.knowledge_versions (tenant_id, id, kind, entry_id, version,"
        " person_id, unit_id, content_enc, created_by, created_at)"
        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (
            tenant_id, v.id, v.kind, v.entry_id, v.version,
            v.entry_id if v.kind == "persona" else None, v.unit_id,
            encrypt_json(conn, tenant_id, CONTENT_COLUMN, v.id, v.content),
            v.created_by, v.created_at,
        ),
    )  # fmt: skip


def decide(
    conn: Connection, tenant_id: UUID, version_id: UUID, status: str, by: UUID, at: datetime,
    reason: str | None, source: str | None,
) -> None:  # fmt: skip
    conn.execute(
        "UPDATE organization.knowledge_versions SET status = %s, decided_by = %s, decided_at = %s,"
        " reason_enc = %s, approval_source = %s WHERE id = %s",
        (status, by, at, _reason(conn, tenant_id, version_id, reason), source, version_id),
    )


def close(
    conn: Connection, tenant_id: UUID, version_id: UUID, status: str, by: UUID, at: datetime,
    reason: str | None = None,
) -> None:  # fmt: skip
    """``superseded`` بنسخة أحدث، أو ``retired`` بقرار إنسان وسببه."""
    conn.execute(
        "UPDATE organization.knowledge_versions SET status = %s, closed_by = %s, closed_at = %s,"
        " reason_enc = %s WHERE id = %s",
        (status, by, at, _reason(conn, tenant_id, version_id, reason), version_id),
    )


def _reason(conn: Connection, tenant_id: UUID, row: UUID, reason: str | None) -> bytes | None:
    return None if reason is None else encrypt_field(conn, tenant_id, REASON_COLUMN, row, reason)


def approved_synonyms(conn: Connection, tenant_id: UUID) -> dict[str, str]:
    """الواجهة العامة (Q-292 البند 3): مفتاح الاسم (``facts.fold``) ← المصطلح المعتمد، من القاموس
    المعتمد وحده. الاسم كاملاً لا جزء منه، وما ليس في القاموس ليس في النتيجة."""
    with tenant_scope(conn, tenant_id):
        entries = approved(conn, tenant_id, "lexicon")
    return {key: v.content["term_ar"] for v in entries for key in names_of(v.content)}
