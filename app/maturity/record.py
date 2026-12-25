"""جداول بوابة النضج (migrations/0061). كل الدوال داخل ``tenant_scope`` للمستدعي، والقاعدة تفرض شروط
الترقية ولو تجاوز أحد الخدمة."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from app.shared.tenancy import Connection


@dataclass(frozen=True)
class StoredPolicy:
    version: int
    status: str
    content: dict[str, Any]
    content_sha256: str
    editors: tuple[UUID, ...]
    approved_at: datetime | None
    updated_at: datetime


@dataclass(frozen=True)
class Card:
    id: UUID
    agent_id: UUID
    card_no: int
    policy_version: int
    window_start: date
    window_end: date
    decision_record_id: UUID
    score: Decimal | None
    eligible_level: str | None
    computed_at: datetime


@dataclass(frozen=True)
class Delegation:
    id: UUID
    agent_id: UUID
    level: str
    operations_ar: str
    reference_ar: str
    evidence_item_id: UUID
    starts_on: date
    ends_on: date
    withdrawn_at: datetime | None = None
    withdrawn_by: UUID | None = None
    withdrawn_reason_ar: str | None = None


@dataclass(frozen=True)
class Request:
    id: UUID
    agent_id: UUID
    agent_version: int
    from_level: str
    to_level: str
    scorecard_id: UUID
    build_id: UUID
    delegation_id: UUID | None
    reason_ar: str
    status: str
    requested_by: UUID
    requested_at: datetime


@dataclass(frozen=True)
class Review:
    kind: str
    decision: str
    reason_ar: str | None
    decided_by: UUID
    decided_at: datetime


@dataclass(frozen=True)
class Notice:
    id: UUID
    agent_id: UUID
    cause: str
    cause_ref: UUID
    detail_code: str
    proposal: str
    from_level: str
    status: str
    raised_at: datetime
    decided_by: UUID | None
    reason_ar: str | None


PolicyTable = Literal["maturity.policies", "maturity.rnd_policies"]
POLICIES: PolicyTable = "maturity.policies"
RND_POLICIES: PolicyTable = "maturity.rnd_policies"
"""جدولان بالبنية والحراسة نفسها: أوزان النضج، وعتبات البحث والتطوير (0069)."""


def policies(conn: Connection, table: PolicyTable = POLICIES) -> list[StoredPolicy]:
    rows = conn.execute(
        "SELECT version, status, content, content_sha256, editors, approved_at,"  # noqa: S608
        f" updated_at FROM {table} ORDER BY version"
    ).fetchall()
    return [StoredPolicy(r[0], r[1], r[2], r[3], tuple(r[4]), r[5], r[6]) for r in rows]


def save_policy(
    conn: Connection, tenant_id: UUID, user_id: UUID, now: datetime, latest: StoredPolicy | None,
    content: Mapping[str, Any], sha256: str, table: PolicyTable = POLICIES,
) -> int:  # fmt: skip
    """يستبدل المسودة، أو يفتح نسخة تالية للمعتمدة. يعيد رقم النسخة."""
    if latest is None or latest.status == "approved":
        number = 1 if latest is None else latest.version + 1
        conn.execute(
            f"INSERT INTO {table} (tenant_id, version, content, content_sha256, editors,"  # noqa: S608
            " updated_at) VALUES (%s,%s,%s,%s,%s,%s)",
            (tenant_id, number, Jsonb(dict(content)), sha256, [user_id], now),
        )
        return number
    conn.execute(
        f"UPDATE {table} SET content = %s, content_sha256 = %s, editors = %s,"  # noqa: S608
        " updated_at = %s WHERE version = %s",
        (Jsonb(dict(content)), sha256, list(dict.fromkeys((*latest.editors, user_id))), now,
         latest.version),
    )  # fmt: skip
    return latest.version


def approve_policy(
    conn: Connection, version: int, user_id: UUID, now: datetime, table: PolicyTable = POLICIES
) -> None:
    conn.execute(
        f"UPDATE {table} SET status = 'approved', approved_by = %s, approved_at = %s"  # noqa: S608
        " WHERE version = %s",
        (user_id, now, version),
    )


_CARD = (
    "SELECT id, agent_id, card_no, policy_version, window_start, window_end, decision_record_id,"
    " maturity_score, eligible_level, computed_at FROM maturity.scorecards"
)
_DELEGATION = (
    "SELECT d.id, d.agent_id, d.level, d.operations_ar, d.reference_ar, d.evidence_item_id,"
    " d.starts_on, d.ends_on, w.withdrawn_at, w.withdrawn_by, w.reason_ar"
    " FROM maturity.delegations d LEFT JOIN maturity.delegation_withdrawals w"
    " ON w.tenant_id = d.tenant_id AND w.delegation_id = d.id"
)
_REQUEST = (
    "SELECT id, agent_id, agent_version, from_level, to_level, scorecard_id, build_id,"
    " delegation_id, reason_ar, status, requested_by, requested_at FROM maturity.promotion_requests"
)
_NOTICE = (
    "SELECT id, agent_id, cause, cause_ref, detail_code, proposal, from_level, status, raised_at,"
    " decided_by, reason_ar FROM maturity.notices"
)


def latest_card(conn: Connection, agent_id: UUID) -> Card | None:
    row = conn.execute(f"{_CARD} WHERE agent_id = %s ORDER BY card_no DESC LIMIT 1", (agent_id,))
    found = row.fetchone()
    return None if found is None else Card(*found)


def add_card(conn: Connection, tenant_id: UUID, user_id: UUID | None, c: Card) -> None:
    conn.execute(
        "INSERT INTO maturity.scorecards (tenant_id, id, agent_id, card_no, policy_version,"
        " window_start, window_end, decision_record_id, maturity_score, eligible_level,"
        " computed_by, computed_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (tenant_id, c.id, c.agent_id, c.card_no, c.policy_version, c.window_start, c.window_end,
         c.decision_record_id, c.score, c.eligible_level, user_id, c.computed_at),
    )  # fmt: skip


def add_delegation(
    conn: Connection, tenant_id: UUID, user_id: UUID, now: datetime, d: Delegation
) -> None:
    conn.execute(
        "INSERT INTO maturity.delegations (tenant_id, id, agent_id, level, operations_ar,"
        " reference_ar, evidence_item_id, starts_on, ends_on, recorded_by, recorded_at)"
        " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (tenant_id, d.id, d.agent_id, d.level, d.operations_ar, d.reference_ar, d.evidence_item_id,
         d.starts_on, d.ends_on, user_id, now),
    )  # fmt: skip


def delegations(conn: Connection, agent_id: UUID) -> list[Delegation]:
    rows = conn.execute(f"{_DELEGATION} WHERE d.agent_id = %s ORDER BY d.seq", (agent_id,))
    return [Delegation(*r) for r in rows.fetchall()]


def delegation(conn: Connection, delegation_id: UUID) -> Delegation | None:
    row = conn.execute(f"{_DELEGATION} WHERE d.id = %s", (delegation_id,)).fetchone()
    return None if row is None else Delegation(*row)


def withdraw_delegation(
    conn: Connection, tenant_id: UUID, delegation_id: UUID, reason: str, by: UUID, now: datetime
) -> None:
    conn.execute(
        "INSERT INTO maturity.delegation_withdrawals (tenant_id, delegation_id, reason_ar,"
        " withdrawn_by, withdrawn_at) VALUES (%s,%s,%s,%s,%s)",
        (tenant_id, delegation_id, reason, by, now),
    )


def add_request(conn: Connection, tenant_id: UUID, r: Request) -> None:
    conn.execute(
        "INSERT INTO maturity.promotion_requests (tenant_id, id, agent_id, agent_version,"
        " from_level, to_level, scorecard_id, build_id, delegation_id, reason_ar, status,"
        " requested_by, requested_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (tenant_id, r.id, r.agent_id, r.agent_version, r.from_level, r.to_level, r.scorecard_id,
         r.build_id, r.delegation_id, r.reason_ar, r.status, r.requested_by, r.requested_at),
    )  # fmt: skip


def request(conn: Connection, request_id: UUID) -> Request | None:
    row = conn.execute(f"{_REQUEST} WHERE id = %s", (request_id,)).fetchone()
    return None if row is None else Request(*row)


def requests(conn: Connection, agent_id: UUID | None = None) -> list[Request]:
    """طلبات وكيل كلها، أو المعلق منها عند الجميع."""
    where = "status = 'pending'" if agent_id is None else "agent_id = %s"
    args = () if agent_id is None else (agent_id,)
    rows = conn.execute(f"{_REQUEST} WHERE {where} ORDER BY seq", args)  # noqa: S608
    return [Request(*r) for r in rows.fetchall()]


def last_promotion(conn: Connection, agent_id: UUID) -> tuple[int, datetime] | None:
    """آخر تشغيل احتُسب في آخر ترقية معتمدة، ووقت اعتمادها."""
    row = conn.execute(
        "SELECT r.runs_through, (SELECT max(d.decided_at) FROM maturity.promotion_decisions d"
        " WHERE d.tenant_id = r.tenant_id AND d.request_id = r.id)"
        " FROM maturity.promotion_requests r WHERE r.agent_id = %s AND r.status = 'approved'"
        " ORDER BY r.seq DESC LIMIT 1",
        (agent_id,),
    ).fetchone()
    return None if row is None else (row[0], row[1])


def finish_request(conn: Connection, request_id: UUID, status: str) -> None:
    conn.execute("UPDATE maturity.promotion_requests SET status = %s WHERE id = %s",
                 (status, request_id))  # fmt: skip


def add_review(conn: Connection, tenant_id: UUID, request_id: UUID, r: Review) -> None:
    conn.execute(
        "INSERT INTO maturity.promotion_decisions (tenant_id, request_id, kind, decision,"
        " reason_ar, decided_by, decided_at) VALUES (%s,%s,%s,%s,%s,%s,%s)",
        (tenant_id, request_id, r.kind, r.decision, r.reason_ar, r.decided_by, r.decided_at),
    )


def reviews(conn: Connection, request_id: UUID) -> list[Review]:
    rows = conn.execute(
        "SELECT kind, decision, reason_ar, decided_by, decided_at FROM maturity.promotion_decisions"
        " WHERE request_id = %s ORDER BY kind",
        (request_id,),
    )
    return [Review(*r) for r in rows.fetchall()]


def raise_notice(
    conn: Connection, tenant_id: UUID, agent_id: UUID, cause: str, cause_ref: UUID, code: str,
    level: str, now: datetime, *, demote: bool,
) -> UUID | None:  # fmt: skip
    """``None`` إن كان الاقتراح نفسه قائماً، أو محسوماً من قبل لغير سقوط التفويض (0067)."""
    row = conn.execute(
        "INSERT INTO maturity.notices (tenant_id, id, agent_id, cause, cause_ref, detail_code,"
        " proposal, from_level, raised_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)"
        " ON CONFLICT DO NOTHING RETURNING id",
        (tenant_id, uuid4(), agent_id, cause, cause_ref, code, "demote" if demote else "suspend",
         level, now),
    ).fetchone()  # fmt: skip
    return None if row is None else row[0]


def notices(
    conn: Connection, *, agent_id: UUID | None = None, notice_id: UUID | None = None
) -> list[Notice]:
    """اقتراح بمعرّفه، أو اقتراحات وكيل كلها، أو المفتوح منها عند الجميع."""
    where, args = "status = 'open'", ()
    if notice_id is not None or agent_id is not None:
        where = "id = %s" if notice_id is not None else "agent_id = %s"
        args = (notice_id or agent_id,)  # type: ignore[assignment]
    rows = conn.execute(f"{_NOTICE} WHERE {where} ORDER BY seq", args)  # noqa: S608
    return [Notice(*r) for r in rows.fetchall()]


def decide_notice(
    conn: Connection, notice_id: UUID, status: str, version: int, user_id: UUID, now: datetime,
    reason: str,
) -> None:  # fmt: skip
    conn.execute(
        "UPDATE maturity.notices SET status = %s, agent_version = %s, decided_by = %s,"
        " decided_at = %s, reason_ar = %s WHERE id = %s",
        (status, version, user_id, now, reason, notice_id),
    )


def open_notices(found: Sequence[Notice], cause: str | None = None) -> list[Notice]:
    return [n for n in found if n.status == "open" and cause in (None, n.cause)]
