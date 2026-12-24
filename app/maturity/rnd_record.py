"""جدولا الدراسات وأثرها الصافي (migrations/0069). كل الدوال داخل ``tenant_scope`` للمستدعي."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from app.shared.tenancy import Connection


@dataclass(frozen=True)
class Study:
    id: UUID
    signal: str
    subject_key: str
    agent_id: UUID | None
    unit_id: UUID | None
    policy_version: int
    decision_record_id: UUID
    value: Decimal
    status: str
    present: bool
    opened_at: datetime


@dataclass(frozen=True)
class Assessment:
    number: int
    verdict: str
    drop_reason: str | None
    policy_version: int
    decision_record_id: UUID
    reach_record_id: UUID | None
    note_ar: str | None
    assessed_by: UUID
    assessed_at: datetime


_STUDY = (
    "SELECT id, signal, subject_key, agent_id, unit_id, policy_version, decision_record_id, value,"
    " status, present, opened_at FROM maturity.rnd_studies"
)


def study(conn: Connection, study_id: UUID, *, lock: bool = False) -> Study | None:
    query = f"{_STUDY} WHERE id = %s{' FOR UPDATE' if lock else ''}"
    row = conn.execute(query, (study_id,)).fetchone()
    return None if row is None else Study(*row)


def studies(conn: Connection, status: str | None, agent_id: UUID | None) -> list[Study]:
    """الأحدث أولاً برقمه. بلا ``status``: القائم وحده، والساقط لا يُعرض إلا بطلبه."""
    wanted = ["open", "passed"] if status is None else [status]
    rows = conn.execute(
        f"{_STUDY} WHERE status = ANY(%s) AND (%s::uuid IS NULL OR agent_id = %s)"
        " ORDER BY seq DESC",
        (wanted, agent_id, agent_id),
    )
    return [Study(*r) for r in rows.fetchall()]


def latest(conn: Connection, signal: str, key: str) -> Study | None:
    row = conn.execute(
        f"{_STUDY} WHERE signal = %s AND subject_key = %s ORDER BY seq DESC LIMIT 1", (signal, key)
    ).fetchone()
    return None if row is None else Study(*row)


def add_study(conn: Connection, tenant_id: UUID, s: Study) -> None:
    conn.execute(
        "INSERT INTO maturity.rnd_studies (tenant_id, id, signal, subject_key, agent_id, unit_id,"
        " policy_version, decision_record_id, value, status, present, opened_at)"
        " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (tenant_id, s.id, s.signal, s.subject_key, s.agent_id, s.unit_id, s.policy_version,
         s.decision_record_id, s.value, s.status, s.present, s.opened_at),
    )  # fmt: skip


def mark(conn: Connection, signal: str, keys: Collection[str], *, present: bool) -> None:
    conn.execute(
        "UPDATE maturity.rnd_studies SET present = %s"
        " WHERE signal = %s AND subject_key = ANY(%s) AND present <> %s",
        (present, signal, list(keys), present),
    )


def present_keys(conn: Connection, signal: str) -> set[str]:
    rows = conn.execute(
        "SELECT subject_key FROM maturity.rnd_studies WHERE signal = %s AND present", (signal,)
    )
    return {r[0] for r in rows.fetchall()}


def assessments(conn: Connection, study_id: UUID) -> list[Assessment]:
    rows = conn.execute(
        "SELECT number, verdict, drop_reason, policy_version, decision_record_id, reach_record_id,"
        " note_ar, assessed_by, assessed_at FROM maturity.rnd_assessments WHERE study_id = %s"
        " ORDER BY number",
        (study_id,),
    )
    return [Assessment(*r) for r in rows.fetchall()]


def add_assessment(conn: Connection, tenant_id: UUID, study_id: UUID, a: Assessment) -> None:
    conn.execute(
        "INSERT INTO maturity.rnd_assessments (tenant_id, study_id, number, verdict, drop_reason,"
        " policy_version, decision_record_id, reach_record_id, note_ar, assessed_by, assessed_at)"
        " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (tenant_id, study_id, a.number, a.verdict, a.drop_reason, a.policy_version,
         a.decision_record_id, a.reach_record_id, a.note_ar, a.assessed_by, a.assessed_at),
    )  # fmt: skip
    if a.verdict != "incomplete":
        conn.execute(
            "UPDATE maturity.rnd_studies SET status = %s WHERE id = %s", (a.verdict, study_id)
        )
