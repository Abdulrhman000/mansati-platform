"""حفظ الإجراءات ونسخها تحت RLS (C25، T-201؛ migrations/0054). على اتصال المستدعي داخل
``tenant_scope``. النسخة المجمّدة يحميها محفز القاعدة، لا هذا الملف وحده."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from app.shared.tenancy import Connection
from app.zero_bureaucracy.content import VOLUME, Draft, Figure, Step
from app.zero_bureaucracy.estimates import Peer

LOCK = "SELECT pg_advisory_xact_lock(hashtextextended('zero_bureaucracy.baseline:' || %s, 0))"


@dataclass(frozen=True)
class Procedure:
    id: UUID
    code: str
    sop_id: UUID | None
    title_ar: str | None
    unit_id: UUID | None


@dataclass(frozen=True)
class Version:
    id: UUID
    procedure_id: UUID
    version: int
    status: str
    sop_digest: str | None
    editors: tuple[UUID, ...]
    updated_at: datetime
    title_ar: str | None
    unit_id: UUID | None
    content_sha256: str | None
    frozen_by: UUID | None
    frozen_at: datetime | None

    @property
    def frozen(self) -> bool:
        return self.status == "frozen"


_PROCEDURE = "SELECT id, code, sop_id, title_ar, unit_id FROM zero_bureaucracy.procedures"
_VERSION = (
    "SELECT id, procedure_id, version, status, sop_digest, editors, updated_at, title_ar, unit_id,"
    " content_sha256, frozen_by, frozen_at FROM zero_bureaucracy.procedure_versions"
)


def _version(row: tuple[Any, ...]) -> Version:
    values = list(row)
    values[5] = tuple(row[5])
    return Version(*values)


def procedures(conn: Connection, codes: Collection[str] | None = None) -> dict[str, Procedure]:
    only = None if codes is None else list(codes)
    rows = conn.execute(
        _PROCEDURE + " WHERE %s::text[] IS NULL OR code = ANY(%s::text[])", (only, only)
    )
    return {r[1]: Procedure(*r) for r in rows.fetchall()}


def procedure(conn: Connection, procedure_id: UUID) -> Procedure | None:
    row = conn.execute(_PROCEDURE + " WHERE id = %s", (procedure_id,)).fetchone()
    return None if row is None else Procedure(*row)


def versions(conn: Connection, ids: Collection[UUID]) -> dict[UUID, list[Version]]:
    """نسخ كل إجراء من الأقدم إلى الأحدث."""
    found: dict[UUID, list[Version]] = {}
    rows = conn.execute(_VERSION + " WHERE procedure_id = ANY(%s) ORDER BY version", (list(ids),))
    for row in rows.fetchall():
        found.setdefault(row[1], []).append(_version(row))
    return found


def content(conn: Connection, version_id: UUID) -> tuple[tuple[Step, ...], Figure | None]:
    figures: dict[int, dict[str, Figure]] = {}
    rows = conn.execute(
        "SELECT step_no, metric, value, basis, confidence, method, source_ar, inputs"
        " FROM zero_bureaucracy.procedure_figures WHERE version_id = %s", (version_id,)
    )  # fmt: skip
    for no, *values in rows.fetchall():
        figures.setdefault(no, {})[values[0]] = Figure(*values)
    steps = conn.execute(
        "SELECT step_no, title_ar, step_type, documents, approvals, data_fields,"
        " performer FROM zero_bureaucracy.procedure_steps WHERE version_id = %s ORDER BY step_no",
        (version_id,),
    ).fetchall()
    return tuple(
        Step(no, title, kind, _tuple(documents), _tuple(approvals), _tuple(fields),
             figures.get(no, {}), performer)
        for no, title, kind, documents, approvals, fields, performer in steps
    ), figures.get(0, {}).get(VOLUME)  # fmt: skip


def step_titles(conn: Connection, version_ids: Collection[UUID]) -> dict[tuple[UUID, int], str]:
    """أسماء خطوات نسخ مجمّدة من صورتها، بمعرّف النسخة ورقم الخطوة."""
    rows = conn.execute(
        "SELECT version_id, step_no, title_ar FROM zero_bureaucracy.procedure_steps"
        " WHERE version_id = ANY(%s)", (list(version_ids),)
    )  # fmt: skip
    return {(r[0], r[1]): r[2] for r in rows.fetchall()}


def _tuple(items: list[Any] | None) -> tuple[Any, ...] | None:
    return None if items is None else tuple(items)


def peers(conn: Connection, unit_id: UUID, exclude: UUID | None) -> list[Peer]:
    """القيم المقيسة في آخر خط أساس مجمّد لكل إجراء آخر من إجراءات الوحدة نفسها."""
    rows = conn.execute(
        "WITH latest AS (SELECT DISTINCT ON (procedure_id) id, procedure_id, unit_id"
        " FROM zero_bureaucracy.procedure_versions WHERE status = 'frozen'"
        " ORDER BY procedure_id, version DESC)"
        " SELECT s.step_type, f.metric, f.value FROM latest v"
        " JOIN zero_bureaucracy.procedure_steps s ON s.version_id = v.id"
        " JOIN zero_bureaucracy.procedure_figures f"
        " ON f.version_id = v.id AND f.step_no = s.step_no"
        " WHERE v.unit_id = %s AND v.procedure_id IS DISTINCT FROM %s"
        " AND f.basis = 'measured' AND s.step_type IS NOT NULL",
        (unit_id, exclude),
    )
    return [Peer(*r) for r in rows.fetchall()]


def save_procedure(
    conn: Connection, tenant_id: UUID, user_id: UUID, now: datetime, old: Procedure | None,
    code: str, sop_id: UUID | None, title_ar: str | None, unit_id: UUID | None,
) -> Procedure:  # fmt: skip
    if old is None:
        new = Procedure(uuid4(), code, sop_id, title_ar, unit_id)
        conn.execute(
            "INSERT INTO zero_bureaucracy.procedures (tenant_id, id, code, sop_id, title_ar,"
            " unit_id, created_by, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            (tenant_id, new.id, code, sop_id, title_ar, unit_id, user_id, now),
        )
        return new
    new = Procedure(old.id, code, sop_id, title_ar, unit_id)
    if new != old:
        conn.execute(
            "UPDATE zero_bureaucracy.procedures SET sop_id = %s, title_ar = %s, unit_id = %s"
            " WHERE id = %s", (sop_id, title_ar, unit_id, old.id)
        )  # fmt: skip
    return new


def save_draft(
    conn: Connection, tenant_id: UUID, user_id: UUID, now: datetime, procedure_id: UUID,
    latest: Version | None, draft: Draft, sop_digest: str | None, file_id: UUID | None,
) -> int:  # fmt: skip
    """يستبدل محتوى المسودة القائمة، أو يفتح نسخة تالية لآخر نسخة مجمّدة. يعيد رقم النسخة."""
    if latest is None or latest.frozen:
        version_id, number = uuid4(), 1 if latest is None else latest.version + 1
        conn.execute(
            "INSERT INTO zero_bureaucracy.procedure_versions (tenant_id, id, procedure_id,"
            " version, sop_digest, source_file_id, editors, created_at, updated_at)"
            " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            (tenant_id, version_id, procedure_id, number, sop_digest, file_id, [user_id], now, now),
        )
    else:
        version_id, number = latest.id, latest.version
        editors = list(dict.fromkeys((*latest.editors, user_id)))
        conn.execute(
            "UPDATE zero_bureaucracy.procedure_versions SET sop_digest = %s, source_file_id = %s,"
            " editors = %s, updated_at = %s WHERE id = %s",
            (sop_digest, file_id, editors, now, version_id),
        )
        for table in ("procedure_figures", "procedure_steps"):
            conn.execute(
                f"DELETE FROM zero_bureaucracy.{table} WHERE version_id = %s",  # noqa: S608
                (version_id,),
            )
    figures = [(s.step_no, f) for s in draft.steps for f in s.figures.values()]
    if draft.volume is not None:
        figures.append((0, draft.volume))
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO zero_bureaucracy.procedure_steps (tenant_id, version_id, step_no,"
            " title_ar, step_type, performer, documents, approvals, data_fields)"
            " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            [(tenant_id, version_id, s.step_no, s.title_ar, s.step_type, s.performer,
              *(None if v is None else Jsonb(list(v))
                for v in (s.documents, s.approvals, s.data_fields)))
             for s in draft.steps],
        )  # fmt: skip
        cur.executemany(
            "INSERT INTO zero_bureaucracy.procedure_figures (tenant_id, version_id, step_no,"
            " metric, value, basis, confidence, method, source_ar, inputs)"
            " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
            [(tenant_id, version_id, no, f.metric, f.value, f.basis, f.confidence, f.method,
              f.source_ar, None if f.inputs is None else Jsonb(dict(f.inputs)))
             for no, f in figures],
        )  # fmt: skip
    return number


def freeze(
    conn: Connection, version_id: UUID, titles: dict[int, str], title_ar: str, unit_id: UUID,
    digest: str, user_id: UUID, now: datetime,
) -> None:  # fmt: skip
    """صورة أسماء الخطوات من الدليل أولاً، ثم التجميد: بعده لا يقبل المحفز كتابة."""
    with conn.cursor() as cur:
        cur.executemany(
            "UPDATE zero_bureaucracy.procedure_steps SET title_ar = %s"
            " WHERE version_id = %s AND step_no = %s",
            [(title, version_id, no) for no, title in titles.items()],
        )
    conn.execute(
        "UPDATE zero_bureaucracy.procedure_versions SET status = 'frozen', title_ar = %s,"
        " unit_id = %s, content_sha256 = %s, frozen_by = %s, frozen_at = %s, updated_at = %s"
        " WHERE id = %s",
        (title_ar, unit_id, digest, user_id, now, now, version_id),
    )
