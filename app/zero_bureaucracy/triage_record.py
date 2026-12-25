"""حفظ القواعد وعمليات الفرز وقراراتها تحت RLS (C25، T-202؛ migrations/0055). على اتصال المستدعي
داخل ``tenant_scope``."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from app.shared.tenancy import Connection


@dataclass(frozen=True)
class StoredRules:
    id: UUID
    version: int
    status: str
    content: Mapping[str, Any]
    content_sha256: str
    editors: tuple[UUID, ...]
    approved_at: datetime | None
    platform_version: int | None
    """نسخة المنصة التي بُنيت عليها، أو ``None`` لما حُفظ قبل 0068 أو كُتب بلا أساس."""
    updated_at: datetime

    @property
    def approved(self) -> bool:
        return self.status == "approved"


@dataclass(frozen=True)
class Run:
    id: UUID
    procedure_id: UUID
    version_id: UUID
    version: int
    ruleset_id: UUID
    ruleset_version: int
    decision_record_id: UUID
    measures: Mapping[str, Any]
    run_no: int
    run_by: UUID
    run_at: datetime


@dataclass(frozen=True)
class Decision:
    id: UUID
    run_id: UUID
    step_no: int
    path: str
    status: str
    decided_by: UUID | None
    decided_at: datetime | None
    accountable_position_id: UUID | None
    note_ar: str | None
    accountable_link_id: UUID | None
    """الربط الذي أثبت أن المعتمِد صاحب A؛ بلا قيمة لما اعتُمد قبل T-202-cont."""


_RULES = (
    "SELECT id, version, status, content, content_sha256, editors, approved_at, platform_version,"
    " updated_at FROM zero_bureaucracy.rulesets"
)
_RUN = (
    "SELECT r.id, r.procedure_id, r.version_id, v.version, r.ruleset_id, s.version,"
    " r.decision_record_id, r.measures, r.run_no, r.run_by, r.run_at"
    " FROM zero_bureaucracy.triage_runs r"
    " JOIN zero_bureaucracy.procedure_versions v ON v.id = r.version_id"
    " JOIN zero_bureaucracy.rulesets s ON s.id = r.ruleset_id"
)
_DECISION = (
    "SELECT id, run_id, step_no, path, status, decided_by, decided_at, accountable_position_id,"
    " note_ar, accountable_link_id FROM zero_bureaucracy.triage_decisions"
)


def rulesets(conn: Connection) -> list[StoredRules]:
    """نسخ القواعد من الأقدم إلى الأحدث."""
    rows = conn.execute(_RULES + " ORDER BY version").fetchall()
    return [StoredRules(r[0], r[1], r[2], r[3], r[4], tuple(r[5]), *r[6:]) for r in rows]


def save_rules(
    conn: Connection, tenant_id: UUID, user_id: UUID, now: datetime, latest: StoredRules | None,
    content: Mapping[str, Any], sha256: str, platform_version: int | None,
) -> int:  # fmt: skip
    """يستبدل المسودة، أو يفتح نسخة تالية للمعتمدة. يعيد رقم النسخة."""
    if latest is None or latest.approved:
        number = 1 if latest is None else latest.version + 1
        conn.execute(
            "INSERT INTO zero_bureaucracy.rulesets (tenant_id, id, version, content,"
            " content_sha256, editors, updated_at, platform_version)"
            " VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            (tenant_id, uuid4(), number, Jsonb(dict(content)), sha256, [user_id], now,
             platform_version),
        )  # fmt: skip
        return number
    conn.execute(
        "UPDATE zero_bureaucracy.rulesets SET content = %s, content_sha256 = %s, editors = %s,"
        " updated_at = %s, platform_version = %s WHERE id = %s",
        (Jsonb(dict(content)), sha256, list(dict.fromkeys((*latest.editors, user_id))), now,
         platform_version, latest.id),
    )  # fmt: skip
    return latest.version


def approve_rules(conn: Connection, ruleset_id: UUID, user_id: UUID, now: datetime) -> None:
    conn.execute(
        "UPDATE zero_bureaucracy.rulesets SET status = 'approved', approved_by = %s,"
        " approved_at = %s, updated_at = %s WHERE id = %s", (user_id, now, now, ruleset_id)
    )  # fmt: skip


def insert_import(
    conn: Connection, tenant_id: UUID, user_id: UUID, now: datetime, version: int, sha256: str,
    file_id: UUID, file_sha256: str, report: Mapping[str, Any],
) -> None:  # fmt: skip
    """استيراد ملف الأداة إلى المسودة ``version``. الرقم متسلسل تحت قفل المستأجر."""
    conn.execute(
        "INSERT INTO zero_bureaucracy.ruleset_imports (tenant_id, import_no, ruleset_id,"
        " content_sha256, file_id, file_sha256, report, imported_by, imported_at)"
        " SELECT %s, (SELECT coalesce(max(import_no), 0) + 1 FROM"
        " zero_bureaucracy.ruleset_imports), r.id, %s, %s, %s, %s, %s, %s"
        " FROM zero_bureaucracy.rulesets r WHERE r.version = %s",
        (tenant_id, sha256, file_id, file_sha256, Jsonb(dict(report)), user_id, now, version),
    )


def latest_import(conn: Connection, version: int) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT i.import_no, i.content_sha256, i.file_id, i.file_sha256, i.imported_at, i.report"
        " FROM zero_bureaucracy.ruleset_imports i"
        " JOIN zero_bureaucracy.rulesets r ON r.id = i.ruleset_id"
        " WHERE r.version = %s ORDER BY i.import_no DESC LIMIT 1", (version,)
    ).fetchone()  # fmt: skip
    if row is None:
        return None
    return {"import_no": row[0], "content_sha256": row[1], "file_id": str(row[2]),
            "file_sha256": row[3], "imported_at": row[4].isoformat(), **row[5]}  # fmt: skip


def latest_runs(conn: Connection, procedure_id: UUID | None = None) -> dict[UUID, Run]:
    """آخر فرز لكل إجراء."""
    rows = conn.execute(
        _RUN + " WHERE (%s::uuid IS NULL OR r.procedure_id = %s) ORDER BY r.run_no",
        (procedure_id, procedure_id),
    )
    return {r[1]: Run(*r) for r in rows.fetchall()}


def insert_run(
    conn: Connection, tenant_id: UUID, user_id: UUID, now: datetime, version_id: UUID,
    procedure_id: UUID, ruleset_id: UUID, decision_record_id: UUID, measures: Mapping[str, Any],
    run_no: int, paths: Mapping[int, str],
) -> None:  # fmt: skip
    run_id = uuid4()
    conn.execute(
        "INSERT INTO zero_bureaucracy.triage_runs (tenant_id, id, procedure_id, version_id,"
        " ruleset_id, decision_record_id, measures, run_no, run_by, run_at)"
        " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (tenant_id, run_id, procedure_id, version_id, ruleset_id, decision_record_id,
         Jsonb(dict(measures)), run_no, user_id, now),
    )  # fmt: skip
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO zero_bureaucracy.triage_decisions (tenant_id, id, run_id, step_no, path)"
            " VALUES (%s,%s,%s,%s,%s)",
            [(tenant_id, uuid4(), run_id, no, path) for no, path in paths.items()],
        )


def decisions(conn: Connection, run_id: UUID) -> list[Decision]:
    rows = conn.execute(_DECISION + " WHERE run_id = %s ORDER BY step_no", (run_id,))
    return [Decision(*r) for r in rows.fetchall()]


def pending(conn: Connection) -> dict[UUID, list[Decision]]:
    """ما لم يُحسم من مسارات كل فرز، بمعرّف الفرز وبقراءة واحدة."""
    found: dict[UUID, list[Decision]] = {}
    rows = conn.execute(_DECISION + " WHERE status = 'pending' ORDER BY run_id, step_no")
    for row in rows.fetchall():
        found.setdefault(row[1], []).append(Decision(*row))
    return found


def decision(conn: Connection, decision_id: UUID) -> tuple[Decision, Run] | None:
    row = conn.execute(_DECISION + " WHERE id = %s", (decision_id,)).fetchone()
    if row is None:
        return None
    run = conn.execute(_RUN + " WHERE r.id = %s", (row[1],)).fetchone()
    assert run is not None  # noqa: S101 - مفتاح خارجي يضمنه
    return Decision(*row), Run(*run)


def decide(
    conn: Connection, decision_id: UUID, status: str, user_id: UUID, now: datetime,
    position_id: UUID | None, link_id: UUID | None, note_ar: str | None,
) -> None:  # fmt: skip
    conn.execute(
        "UPDATE zero_bureaucracy.triage_decisions SET status = %s, decided_by = %s,"
        " decided_at = %s, accountable_position_id = %s, accountable_link_id = %s, note_ar = %s"
        " WHERE id = %s",
        (status, user_id, now, position_id, link_id, note_ar, decision_id),
    )


def latest_ranking(conn: Connection) -> tuple[int, UUID, UUID, datetime] | None:
    """رقم آخر ترتيب، ونسخة قواعده، وسجل قراره، ووقته."""
    row = conn.execute(
        "SELECT ranking_no, ruleset_id, decision_record_id, run_at"
        " FROM zero_bureaucracy.portfolio_rankings ORDER BY ranking_no DESC LIMIT 1"
    ).fetchone()
    return None if row is None else (row[0], row[1], row[2], row[3])


def insert_ranking(
    conn: Connection, tenant_id: UUID, number: int, ruleset_id: UUID, record_id: UUID,
    user_id: UUID, now: datetime,
) -> None:  # fmt: skip
    conn.execute(
        "INSERT INTO zero_bureaucracy.portfolio_rankings (tenant_id, ranking_no, ruleset_id,"
        " decision_record_id, run_by, run_at) VALUES (%s,%s,%s,%s,%s,%s)",
        (tenant_id, number, ruleset_id, record_id, user_id, now),
    )
