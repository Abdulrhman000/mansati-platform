"""حفظ ربط المستخدم بوظيفته تحت RLS (C2، C25، T-202-cont؛ migrations/0058). على اتصال المستدعي داخل
``tenant_scope``. التاريخان داخلان، ونهاية قبل البداية ربط أُلغي قبل أن يسري."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from app.shared.tenancy import Connection

LOCK = "SELECT pg_advisory_xact_lock(hashtextextended('organization.position_holders:' || %s, 0))"
Table = Literal["position_holders", "position_endings"]


@dataclass(frozen=True)
class Holder:
    id: UUID
    position_id: UUID
    user_id: UUID
    starts_on: date
    ends_on: date | None
    status: str
    created_by: UUID
    created_at: datetime
    decided_at: datetime | None
    note_ar: str | None
    also_holds: list[str]
    """وظائفه المعتمدة الأخرى في الفترة نفسها: الجمع بين وظيفتين يظهر ولا يُخفى."""


@dataclass(frozen=True)
class Ending:
    id: UUID
    holder_id: UUID
    ends_on: date
    reason_ar: str
    status: str
    created_by: UUID
    created_at: datetime
    decided_at: datetime | None
    note_ar: str | None


_COVERS = "starts_on <= %(day)s AND coalesce(ends_on, 'infinity') >= %(day)s"
_HOLDER = (
    "SELECT h.id, h.position_id, h.user_id, h.starts_on, h.ends_on, h.status, h.created_by,"
    " h.created_at, h.decided_at, h.note_ar,"
    " ARRAY(SELECT o.position_id::text FROM organization.position_holders o"
    " WHERE o.user_id = h.user_id AND o.position_id <> h.position_id AND o.status = 'approved'"
    " AND greatest(o.starts_on, h.starts_on)"
    " <= least(coalesce(o.ends_on, 'infinity'), coalesce(h.ends_on, 'infinity'))"
    " ORDER BY 1) FROM organization.position_holders h"
)
_ENDING = (
    "SELECT id, holder_id, ends_on, reason_ar, status, created_by, created_at, decided_at, note_ar"
    " FROM organization.position_endings"
)


def holder_on(conn: Connection, position_id: UUID, day: date) -> Holder | None:
    """شاغل الوظيفة المعتمد في اليوم، أو ``None``: الوظيفة شاغرة. واحد على الأكثر بضمان القاعدة."""
    row = conn.execute(
        _HOLDER + f" WHERE h.position_id = %(position)s AND h.status = 'approved' AND {_COVERS}",
        {"position": position_id, "day": day},
    ).fetchone()
    return None if row is None else Holder(*row)


def holder(conn: Connection, holder_id: UUID) -> Holder | None:
    row = conn.execute(_HOLDER + " WHERE h.id = %s", (holder_id,)).fetchone()
    return None if row is None else Holder(*row)


def page(
    conn: Connection, status: str, position_id: UUID | None, limit: int, offset: int
) -> tuple[int, list[Holder]]:
    where = (
        " WHERE h.status = %(status)s"
        " AND (%(position)s::uuid IS NULL OR h.position_id = %(position)s)"
    )
    given = {"status": status, "position": position_id, "limit": limit, "offset": offset}
    query = "SELECT count(*) FROM organization.position_holders h" + where  # noqa: S608
    [total] = conn.execute(query, given).fetchone() or (0,)
    query = _HOLDER + where + " ORDER BY h.starts_on DESC, h.id LIMIT %(limit)s OFFSET %(offset)s"
    rows = conn.execute(query, given)
    return int(total), [Holder(*r) for r in rows.fetchall()]


def taken(
    conn: Connection, position_id: UUID, starts_on: date, ends_on: date | None
) -> tuple[date, date | None] | None:
    """فترة أول ربط معتمد للوظيفة يتقاطع مع الفترة."""
    row = conn.execute(
        "SELECT starts_on, ends_on FROM organization.position_holders WHERE position_id = %s"
        " AND status = 'approved' AND greatest(starts_on, %s)"
        " <= least(coalesce(ends_on, 'infinity'), coalesce(%s::date, 'infinity'))"
        " ORDER BY starts_on LIMIT 1",
        (position_id, starts_on, ends_on),
    ).fetchone()
    return None if row is None else (row[0], row[1])


def position_status(conn: Connection, position_id: UUID) -> str | None:
    """حالة وحدة الوظيفة، أو ``None`` إن لم تكن في المستأجر."""
    row = conn.execute(
        "SELECT u.status FROM organization.positions p JOIN organization.units u"
        " ON u.tenant_id = p.tenant_id AND u.id = p.unit_id WHERE p.id = %s", (position_id,)
    ).fetchone()  # fmt: skip
    return None if row is None else str(row[0])


def insert_holder(
    conn: Connection, tenant_id: UUID, holder_id: UUID, position_id: UUID, user_id: UUID,
    starts_on: date, ends_on: date | None, by: UUID, now: datetime,
) -> None:  # fmt: skip
    conn.execute(
        "INSERT INTO organization.position_holders (tenant_id, id, position_id, user_id, starts_on,"
        " ends_on, created_by, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
        (tenant_id, holder_id, position_id, user_id, starts_on, ends_on, by, now),
    )


def pending(conn: Connection) -> list[tuple[Holder, Ending | None]]:
    """ما ينتظر القرار، الأقدم أولاً: ربط جديد بلا إنهاء، أو إنهاء مع ربطه."""
    links = [Holder(*r) for r in conn.execute(_HOLDER + " WHERE h.status = 'pending'").fetchall()]
    ends = [Ending(*r) for r in conn.execute(_ENDING + " WHERE status = 'pending'").fetchall()]
    held = [(h, e) for e in ends if (h := holder(conn, e.holder_id)) is not None]
    return [*((h, None) for h in links), *held]


def ending(conn: Connection, ending_id: UUID) -> Ending | None:
    row = conn.execute(_ENDING + " WHERE id = %s", (ending_id,)).fetchone()
    return None if row is None else Ending(*row)


def endings(conn: Connection, holder_ids: list[UUID]) -> list[Ending]:
    rows = conn.execute(_ENDING + " WHERE holder_id = ANY(%s) ORDER BY created_at, id",
                        (holder_ids,))  # fmt: skip
    return [Ending(*r) for r in rows.fetchall()]


def insert_ending(
    conn: Connection, tenant_id: UUID, ending_id: UUID, holder_id: UUID, ends_on: date,
    reason_ar: str, by: UUID, now: datetime,
) -> None:  # fmt: skip
    conn.execute(
        "INSERT INTO organization.position_endings (tenant_id, id, holder_id, ends_on, reason_ar,"
        " created_by, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s)",
        (tenant_id, ending_id, holder_id, ends_on, reason_ar, by, now),
    )


def decide(
    conn: Connection, table: Table, row_id: UUID, status: str, by: UUID, now: datetime,
    note_ar: str | None,
) -> None:  # fmt: skip
    conn.execute(
        f"UPDATE organization.{table} SET status = %s, decided_by = %s, decided_at = %s,"  # noqa: S608
        " note_ar = %s WHERE id = %s",
        (status, by, now, note_ar, row_id),
    )
