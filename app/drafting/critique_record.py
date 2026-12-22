"""صفوف النقد (C7، T-112): SQL والتشفير وحدهما، داخل ``tenant_scope`` المستدعي."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields
from datetime import datetime
from typing import Any
from uuid import UUID

from app.shared.keyring import decrypt_json, encrypt_json
from app.shared.tenancy import Connection

NOTES = "drafting.critiques.content_enc"


@dataclass(frozen=True)
class CritiqueRow:
    id: UUID
    draft_id: UUID
    revision: int
    status: str
    critic_version: int
    code: str | None
    dropped_notes: int
    model_invocation_id: UUID | None
    pending_until: datetime | None
    created_at: datetime
    finished_at: datetime | None


_COLUMNS = ", ".join(f.name for f in fields(CritiqueRow))


def insert(
    conn: Connection, tenant: UUID, critique_id: UUID, draft_id: UUID, revision: int,
    version: int, now: datetime,
) -> None:  # fmt: skip
    conn.execute(
        "INSERT INTO drafting.critiques (tenant_id, id, draft_id, revision, status,"
        " critic_version, created_at) VALUES (%s, %s, %s, %s, 'requested', %s, %s)",
        (tenant, critique_id, draft_id, revision, version, now),
    )


def get(conn: Connection, critique_id: UUID, *, lock: bool = False) -> CritiqueRow | None:
    tail = " FOR UPDATE" if lock else ""
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM drafting.critiques WHERE id = %s{tail}",  # noqa: S608
        (critique_id,),
    ).fetchone()
    return None if row is None else CritiqueRow(*row)


def of_revision(conn: Connection, draft_id: UUID, revision: int) -> CritiqueRow | None:
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM drafting.critiques"  # noqa: S608
        " WHERE draft_id = %s AND revision = %s",
        (draft_id, revision),
    ).fetchone()
    return None if row is None else CritiqueRow(*row)


def update(
    conn: Connection, tenant: UUID, critique_id: UUID, values: Mapping[str, Any],
    notes: list[dict[str, Any]] | None = None,
) -> None:  # fmt: skip
    row = dict(values)
    if notes is not None:
        row["content_enc"] = encrypt_json(conn, tenant, NOTES, critique_id, {"notes": notes})
    sets = ", ".join(f"{n} = %({n})s" for n in row)
    conn.execute(f"UPDATE drafting.critiques SET {sets} WHERE id = %(id)s",  # noqa: S608
                 {**row, "id": critique_id})  # fmt: skip


def notes(conn: Connection, tenant: UUID, critique_id: UUID) -> list[dict[str, Any]]:
    row = conn.execute(
        "SELECT content_enc FROM drafting.critiques WHERE id = %s", (critique_id,)
    ).fetchone()
    if row is None or row[0] is None:
        return []
    found: list[dict[str, Any]] = decrypt_json(conn, tenant, NOTES, critique_id, row[0])["notes"]
    return found
