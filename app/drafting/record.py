"""صفوف المسودات والادعاءات (C6، T-111): SQL والتشفير وحدهما، داخل ``tenant_scope`` المستدعي."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass, fields
from datetime import datetime
from typing import Any
from uuid import UUID

from app.shared.keyring import decrypt_json, encrypt_json
from app.shared.tenancy import Connection

CONTENT, CONTEXT = "drafting.drafts.content_enc", "drafting.drafts.context_enc"
CLAIM = "drafting.claims.content_enc"


class DraftNotFound(LookupError):  # noqa: N818 - اسم الحالة
    """لا مسودة بهذا المعرّف للمستأجر."""


@dataclass(frozen=True)
class DraftRow:
    id: UUID
    framework_id: UUID
    framework_version_id: UUID
    node_id: UUID
    node_code: str
    criterion_key: str
    status: str
    revision: int
    document_type: str
    register: str
    situation: str
    register_matrix_version: int
    market: str
    ruleset_version: str | None
    evidence_item_ids: list[UUID]
    evidence_digest: str | None
    model_invocation_id: UUID | None
    requested_by: UUID
    editors: list[UUID]
    reviewed_by: UUID | None
    reviewed_at: datetime | None
    review_decision: str | None
    invalidated_at: datetime | None
    pending_until: datetime | None
    created_at: datetime

    @property
    def authors(self) -> tuple[UUID, ...]:
        """من طلب المسودة ومن حررها: لا يبت أحدهم فيها."""
        return tuple(dict.fromkeys((self.requested_by, *self.editors)))


@dataclass(frozen=True)
class ClaimRow:
    id: UUID
    ordinal: int
    proof_degree: str | None
    decision_record_id: UUID
    evidence_item_ids: list[UUID]
    entity_wide: bool
    entity_covered: bool
    scope_unit_ids: list[UUID]
    created_at: datetime
    text: Mapping[str, str]


_COLUMNS = ", ".join(f.name for f in fields(DraftRow))
_CLAIM_COLUMNS = ", ".join(f.name for f in fields(ClaimRow) if f.name != "text")


def insert(
    conn: Connection, tenant: UUID, values: Mapping[str, Any], context: Mapping[str, Any]
) -> None:
    blob = encrypt_json(conn, tenant, CONTEXT, values["id"], context)
    row = {**values, "tenant_id": tenant, "context_enc": blob}
    names = ", ".join(row)
    marks = ", ".join(f"%({n})s" for n in row)
    conn.execute(f"INSERT INTO drafting.drafts ({names}) VALUES ({marks})", row)  # noqa: S608


def get(conn: Connection, draft_id: UUID, *, lock: bool = False) -> DraftRow:
    tail = " FOR UPDATE" if lock else ""
    row = conn.execute(
        f"SELECT {_COLUMNS} FROM drafting.drafts WHERE id = %s{tail}",  # noqa: S608
        (draft_id,),
    ).fetchone()
    if row is None:
        raise DraftNotFound("لا مسودة بهذا المعرّف")
    return DraftRow(*row)


def criteria(conn: Connection) -> list[str]:
    """المعايير التي فيها مسودات، ليقرر المستدعي ما يقرؤه الفاعل منها."""
    rows = conn.execute("SELECT DISTINCT criterion_key FROM drafting.drafts ORDER BY 1").fetchall()
    return [str(r[0]) for r in rows]


def page(
    conn: Connection, keys: Collection[str], status: str | None, framework_id: UUID | None,
    limit: int, offset: int,
) -> tuple[int, list[DraftRow]]:  # fmt: skip
    """(العدد، الصفحة) من مسودات المعايير ``keys``، الأحدث أولاً."""
    where = (
        " FROM drafting.drafts WHERE criterion_key = ANY(%s) AND (%s::text IS NULL OR status = %s)"
        " AND (%s::uuid IS NULL OR framework_id = %s)"
    )
    params = (list(keys), status, status, framework_id, framework_id)
    count = conn.execute(f"SELECT count(*){where}", params).fetchone()
    rows = conn.execute(
        f"SELECT {_COLUMNS}{where} ORDER BY created_at DESC, id LIMIT %s OFFSET %s",  # noqa: S608
        (*params, limit, offset),
    ).fetchall()
    return int(count[0]) if count else 0, [DraftRow(*r) for r in rows]


def update(
    conn: Connection, tenant: UUID, draft_id: UUID, now: datetime,
    values: Mapping[str, Any], content: Mapping[str, Any] | None = None,
) -> None:  # fmt: skip
    row = {**values, "updated_at": now}
    if content is not None:
        row["content_enc"] = encrypt_json(conn, tenant, CONTENT, draft_id, content)
    sets = ", ".join(f"{n} = %({n})s" for n in row)
    conn.execute(f"UPDATE drafting.drafts SET {sets} WHERE id = %(id)s",  # noqa: S608
                 {**row, "id": draft_id})  # fmt: skip


def _blob(conn: Connection, tenant: UUID, column: str, draft_id: UUID) -> dict[str, Any] | None:
    name = column.rsplit(".", 1)[1]
    row = conn.execute(
        f"SELECT {name} FROM drafting.drafts WHERE id = %s",  # noqa: S608 - اسم عمود ثابت
        (draft_id,),
    ).fetchone()
    if row is None or row[0] is None:
        return None
    return decrypt_json(conn, tenant, column, draft_id, row[0])


def content(conn: Connection, tenant: UUID, draft_id: UUID) -> dict[str, Any]:
    return _blob(conn, tenant, CONTENT, draft_id) or {}


def context(conn: Connection, tenant: UUID, draft_id: UUID) -> dict[str, Any]:
    return _blob(conn, tenant, CONTEXT, draft_id) or {}


def insert_claim(conn: Connection, tenant: UUID, draft_id: UUID, c: ClaimRow) -> None:
    conn.execute(
        "INSERT INTO drafting.claims (tenant_id, draft_id, id, ordinal, proof_degree,"
        " decision_record_id, evidence_item_ids, entity_wide, entity_covered, scope_unit_ids,"
        " created_at, content_enc) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (tenant, draft_id, c.id, c.ordinal, c.proof_degree, c.decision_record_id,
         c.evidence_item_ids, c.entity_wide, c.entity_covered, c.scope_unit_ids, c.created_at,
         encrypt_json(conn, tenant, CLAIM, c.id, c.text)),
    )  # fmt: skip


def claims(conn: Connection, tenant: UUID, draft_id: UUID) -> list[ClaimRow]:
    rows = conn.execute(
        f"SELECT {_CLAIM_COLUMNS}, content_enc FROM drafting.claims"  # noqa: S608
        " WHERE draft_id = %s ORDER BY ordinal",
        (draft_id,),
    ).fetchall()
    return [
        ClaimRow(*[*r[:-1], decrypt_json(conn, tenant, CLAIM, r[0], r[-1])]) for r in rows
    ]  # fmt: skip


def invalidate_all(conn: Connection, market: str | None, now: datetime) -> int:
    """يبطل كل مسودة فُحصت بسوق غير ``market`` ولم تُبطل بعد؛ يعيد عددها."""
    return conn.execute(
        "UPDATE drafting.drafts SET invalidated_at = %s, updated_at = %s"
        " WHERE invalidated_at IS NULL AND market IS DISTINCT FROM %s",
        (now, now, market),
    ).rowcount


def latest_ids(conn: Connection, version_id: UUID) -> list[UUID]:
    """أحدث مسودة لكل بند في نسخة الإطار، أياً كانت حالتها (T-113)."""
    rows = conn.execute(
        "SELECT DISTINCT ON (node_code) id FROM drafting.drafts WHERE framework_version_id = %s"
        " ORDER BY node_code, created_at DESC, id",
        (version_id,),
    ).fetchall()
    return [r[0] for r in rows]


_LIVE_CLAIMS = """
WITH latest AS (
    SELECT DISTINCT ON (node_code) id, node_code FROM drafting.drafts
     WHERE framework_id = %s AND invalidated_at IS NULL AND node_code = ANY(%s)
       AND status IN ('awaiting_review', 'changes_requested', 'approved')
     ORDER BY node_code, created_at DESC, id
)
SELECT c.id, l.node_code, c.evidence_item_ids, c.scope_unit_ids
  FROM latest l JOIN drafting.claims c ON c.draft_id = l.id
 ORDER BY l.node_code, c.ordinal
"""


def live_claims(
    conn: Connection, framework_id: UUID, codes: Collection[str]
) -> list[tuple[UUID, str, list[UUID], list[UUID]]]:
    """ادعاءات أحدث مسودة اجتازت البوابات لكل بند من ``codes``."""
    rows = conn.execute(_LIVE_CLAIMS, (framework_id, sorted(codes))).fetchall()
    return [(r[0], r[1], r[2], r[3]) for r in rows]
