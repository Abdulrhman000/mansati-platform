"""جدولا الدراسات وأثرها الصافي (migrations/0069). كل الدوال داخل ``tenant_scope`` للمستدعي."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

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
    closed_by: UUID | None = None
    closed_at: datetime | None = None
    closed_reason_ar: str | None = None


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
    " status, present, opened_at, closed_by, closed_at, closed_reason_ar FROM maturity.rnd_studies"
)


def study(conn: Connection, study_id: UUID, *, lock: bool = False) -> Study | None:
    query = f"{_STUDY} WHERE id = %s{' FOR UPDATE' if lock else ''}"
    row = conn.execute(query, (study_id,)).fetchone()
    return None if row is None else Study(*row)


def studies(conn: Connection, status: str | None, agent_id: UUID | None) -> list[Study]:
    """الأحدث أولاً برقمه. بلا ``status``: القائم وحده، والساقط والمغلق لا يُعرضان إلا بالطلب."""
    wanted = ["open", "passed"] if status is None else [status]
    rows = conn.execute(
        f"{_STUDY} WHERE status = ANY(%s) AND (%s::uuid IS NULL OR agent_id = %s)"
        " ORDER BY seq DESC",
        (wanted, agent_id, agent_id),
    )
    return [Study(*r) for r in rows.fetchall()]


def studies_of(conn: Connection, agent_id: UUID) -> list[Study]:
    """كل دراسات الوكيل، ومنها الساقط والمغلق."""
    rows = conn.execute(f"{_STUDY} WHERE agent_id = %s ORDER BY seq DESC", (agent_id,))
    return [Study(*r) for r in rows.fetchall()]


def close(conn: Connection, study_id: UUID, by: UUID, now: datetime, reason: str) -> None:
    conn.execute(
        "UPDATE maturity.rnd_studies SET status = 'closed', closed_by = %s, closed_at = %s,"
        " closed_reason_ar = %s WHERE id = %s",
        (by, now, reason, study_id),
    )


def add_scan(
    conn: Connection, tenant_id: UUID, policy_version: int, trigger: str,
    signals: Mapping[str, Any], measured: Collection[UUID], now: datetime,
) -> None:  # fmt: skip
    conn.execute(
        "INSERT INTO maturity.rnd_scans (tenant_id, policy_version, triggered_by, signals,"
        " measured_agents, scanned_at) VALUES (%s,%s,%s,%s,%s,%s)",
        (tenant_id, policy_version, trigger, Jsonb(dict(signals)), sorted(measured), now),
    )


def scan_state(conn: Connection, agent_id: UUID) -> str | None:
    """لوكيل بلا دراسة: ``None`` إن قيست له إشارة فالصفر معروف، وإلا سبب أنه غير معروف."""
    row = conn.execute(
        "SELECT count(*), coalesce(bool_or(%s = ANY (measured_agents)), false)"
        " FROM maturity.rnd_scans", (agent_id,)
    ).fetchone()  # fmt: skip
    if row is None or row[0] == 0:
        return "not_scanned"
    return None if row[1] else "too_few_records"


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
