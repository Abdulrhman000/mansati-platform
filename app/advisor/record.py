"""جداول الاستشاري (C23، T-115؛ migrations/0043): المقترحات وقراراتها وحالة الرادار.

كل الدوال على اتصال المستدعي داخل ``tenant_scope``. القاعدة تفرض ما لا تفرضه الخدمة وحدها: لا مقترح
بلا سجل قرار محركه، ولا وضع جديد بلا قرار بشري، ومقترح قائم واحد لكل موضوع.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, fields
from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from app.shared.tenancy import Connection

ACTIVE = ("open", "deferred")


class ProposalNotFound(LookupError):  # noqa: N818 - اسم الحالة
    """لا مقترح بهذا المعرّف للمستأجر."""


@dataclass(frozen=True)
class Draft:
    """مقترح قبل حفظه: ما وجده محرك، بسجل قراره. النص يُبنى عند القراءة من ``code``."""

    subject_id: UUID
    kind: str
    code: str
    lens: str
    decision_record_id: UUID
    engine_id: str
    engine_version: str
    detail: Mapping[str, Any]
    evidence_item_ids: Sequence[UUID] = ()
    framework_id: UUID | None = None
    criterion_key: str | None = None
    node_code: str | None = None
    unit_id: UUID | None = None
    severity: str | None = None
    skill_id: str | None = None
    requested_by: UUID | None = None


@dataclass(frozen=True)
class Proposal:
    id: UUID
    subject_id: UUID
    kind: str
    code: str
    skill_id: str | None
    lens: str
    status: str
    framework_id: UUID | None
    criterion_key: str | None
    node_code: str | None
    unit_id: UUID | None
    severity: str | None
    detail: dict[str, Any]
    evidence_item_ids: list[UUID]
    decision_record_id: UUID
    engine_id: str
    engine_version: str
    suggested_register: str
    situation: str
    requested_by: UUID | None
    supersedes: UUID | None
    superseded_by: UUID | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class Decision:
    proposal_id: UUID
    decision: str
    reason: str
    decided_by: UUID
    decided_at: datetime
    id: UUID = field(default_factory=uuid4)


@dataclass(frozen=True)
class Seen:
    """آخر ما رآه الرادار من موضوع: شدة آخر مقترح له ووضعه، وهل ظهر في آخر تشغيل."""

    severity: str | None
    present: bool
    proposal_id: UUID
    status: str


_NAMES = tuple(f.name for f in fields(Proposal))
_COLUMNS = ", ".join(_NAMES)
_SELECT = f"SELECT {_COLUMNS} FROM advisor.proposals"  # noqa: S608 - أسماء أعمدة ثابتة
_INSERT = (
    f"INSERT INTO advisor.proposals (tenant_id, {_COLUMNS})"  # noqa: S608
    f" VALUES (%(tenant_id)s, {', '.join(f'%({n})s' for n in _NAMES)})"
)


def _proposal(row: Sequence[Any]) -> Proposal:
    return Proposal(**dict(zip(_NAMES, row, strict=True)))


def insert(
    conn: Connection, tenant_id: UUID, d: Draft, register: str, situation: str, now: datetime,
    replaces: Proposal | None = None, supersedes: UUID | None = None,
) -> UUID:  # fmt: skip
    """``replaces`` مقترح قائم للموضوع نفسه يحل الجديد محله في المعاملة نفسها."""
    new_id = uuid4()
    if replaces is not None:
        conn.execute(
            "UPDATE advisor.proposals SET status = 'superseded', superseded_by = %s,"
            " updated_at = %s WHERE id = %s", (new_id, now, replaces.id),
        )  # fmt: skip
        supersedes = replaces.id
    conn.execute(_INSERT, {
        "tenant_id": tenant_id, "id": new_id, "subject_id": d.subject_id, "kind": d.kind,
        "code": d.code, "skill_id": d.skill_id, "lens": d.lens, "status": "open",
        "framework_id": d.framework_id, "criterion_key": d.criterion_key,
        "node_code": d.node_code, "unit_id": d.unit_id, "severity": d.severity,
        "detail": Jsonb(dict(d.detail)), "evidence_item_ids": list(d.evidence_item_ids),
        "decision_record_id": d.decision_record_id, "engine_id": d.engine_id,
        "engine_version": d.engine_version, "suggested_register": register,
        "situation": situation, "requested_by": d.requested_by, "supersedes": supersedes,
        "superseded_by": None, "created_at": now, "updated_at": now,
    })  # fmt: skip
    return new_id


def load(conn: Connection, proposal_id: UUID, *, lock: bool = False) -> Proposal:
    query = f"{_SELECT} WHERE id = %s{' FOR UPDATE' if lock else ''}"
    row = conn.execute(query, (proposal_id,)).fetchone()
    if row is None:
        raise ProposalNotFound("لا مقترح بهذا المعرّف")
    return _proposal(row)


def active(conn: Connection, subject_id: UUID) -> Proposal | None:
    row = conn.execute(
        f"{_SELECT} WHERE subject_id = %s AND status = ANY(%s) FOR UPDATE",
        (subject_id, list(ACTIVE)),
    ).fetchone()
    return None if row is None else _proposal(row)


def latest(conn: Connection, subject_id: UUID) -> Proposal | None:
    row = conn.execute(
        f"{_SELECT} WHERE subject_id = %s AND superseded_by IS NULL"
        " ORDER BY order_seq DESC LIMIT 1",
        (subject_id,),
    ).fetchone()
    return None if row is None else _proposal(row)


def search(conn: Connection, where: Mapping[str, str | UUID | None]) -> list[Proposal]:
    """``where``: مساواة على ``status`` و ``kind`` و ``lens`` و ``framework_id``؛ الغائب بلا قيد."""
    rows = conn.execute(
        f"{_SELECT} WHERE (%(status)s::text IS NULL OR status = %(status)s)"
        " AND (%(kind)s::text IS NULL OR kind = %(kind)s)"
        " AND (%(lens)s::text IS NULL OR lens = %(lens)s)"
        " AND (%(framework_id)s::uuid IS NULL OR framework_id = %(framework_id)s)"
        " ORDER BY created_at DESC, array_position(ARRAY['high', 'medium', 'low'], severity),"
        " node_code, id",
        {"status": None, "kind": None, "lens": None, "framework_id": None, **where},
    ).fetchall()
    return [_proposal(r) for r in rows]


# --- القرارات ---


def decide(conn: Connection, tenant_id: UUID, d: Decision) -> None:
    conn.execute(
        "INSERT INTO advisor.proposal_decisions (tenant_id, id, proposal_id, decision, reason,"
        " decided_by, decided_at) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (tenant_id, d.id, d.proposal_id, d.decision, d.reason, d.decided_by, d.decided_at),
    )
    conn.execute("UPDATE advisor.proposals SET status = %s, updated_at = %s WHERE id = %s",
                 (d.decision, d.decided_at, d.proposal_id))  # fmt: skip


def decisions(conn: Connection, ids: Sequence[UUID]) -> dict[UUID, list[Decision]]:
    rows = conn.execute(
        "SELECT proposal_id, decision, reason, decided_by, decided_at, id"
        " FROM advisor.proposal_decisions WHERE proposal_id = ANY(%s)"
        # القبول والرفض ختام: عند تساوي الوقت يأتيان بعد التأجيل
        " ORDER BY decided_at, decision <> 'deferred', id",
        (list(ids),),
    ).fetchall()
    out: dict[UUID, list[Decision]] = {i: [] for i in ids}
    for row in rows:
        out[row[0]].append(Decision(*row))
    return out


# --- حالة الرادار ---


def seen(conn: Connection, framework_id: UUID) -> dict[UUID, Seen]:
    rows = conn.execute(
        "SELECT s.subject_id, p.severity, s.present, s.proposal_id, p.status"
        " FROM advisor.radar_state s JOIN advisor.proposals p ON p.id = s.proposal_id"
        " WHERE s.framework_id = %s",
        (framework_id,),
    ).fetchall()
    return {r[0]: Seen(*r[1:]) for r in rows}


def observe(
    conn: Connection, tenant_id: UUID, framework_id: UUID, run_id: UUID, now: datetime,
    found: Mapping[UUID, UUID],
) -> None:  # fmt: skip
    """يثبّت ما ظهر في هذا التشغيل (الموضوع ← مقترحه)، وما لم يظهر يصير غائباً."""
    conn.execute(
        "UPDATE advisor.radar_state SET present = false, run_id = %s, seen_at = %s"
        " WHERE framework_id = %s AND present AND NOT subject_id = ANY(%s)",
        (run_id, now, framework_id, list(found)),
    )
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO advisor.radar_state (tenant_id, subject_id, framework_id,"
            " present, proposal_id, run_id, seen_at) VALUES (%s, %s, %s, true, %s, %s, %s)"
            " ON CONFLICT (tenant_id, subject_id) DO UPDATE SET"
            " framework_id = excluded.framework_id, present = true,"
            " proposal_id = excluded.proposal_id, run_id = excluded.run_id,"
            " seen_at = excluded.seen_at",
            [(tenant_id, s, framework_id, proposal, run_id, now) for s, proposal in found.items()],
        )  # fmt: skip


def presence(conn: Connection, subject_ids: Sequence[UUID]) -> dict[UUID, bool]:
    rows = conn.execute(
        "SELECT subject_id, present FROM advisor.radar_state WHERE subject_id = ANY(%s)",
        (list(subject_ids),),
    ).fetchall()
    return {r[0]: r[1] for r in rows}


MISSING_DATA = ("missing_evidence", "incomplete_results_period", "kpi_without_baseline")
"""رموز الفجوات التي معناها بيان غائب عند وحدته (إشارة الاختناق، T-209)."""


def missing_data(conn: Connection) -> dict[UUID, list[UUID]]:
    """الوحدة ← مقترحات فجوات بياناتها التي ما زالت ظاهرة في آخر تشغيل. فجوة بلا وحدة لا تدخل."""
    rows = conn.execute(
        "SELECT p.unit_id, array_agg(p.id ORDER BY p.id) FROM advisor.radar_state s"
        " JOIN advisor.proposals p ON p.tenant_id = s.tenant_id AND p.id = s.proposal_id"
        " WHERE s.present AND p.unit_id IS NOT NULL AND p.code = ANY(%s) GROUP BY p.unit_id",
        (list(MISSING_DATA),),
    ).fetchall()
    return {r[0]: list(r[1]) for r in rows}


# --- تشغيل الوكيل (بطاقة الأداء C24، T-208؛ الهجرة 0061) ---


@dataclass(frozen=True)
class AgentRun:
    id: UUID
    skill_id: str
    outcome: str
    violations: tuple[str, ...]


@dataclass(frozen=True)
class AgentProposal:
    """مقترح رفعه تشغيل للوكيل: ترتيبه من القاعدة ووضعه الآن."""

    id: UUID
    order: int
    status: str


def add_run(
    conn: Connection, tenant_id: UUID, agent_id: UUID, skill_id: str, violations: Sequence[str],
    proposal_ids: Sequence[UUID], user_id: UUID, now: datetime, *, refused: bool = False,
) -> None:  # fmt: skip
    conn.execute(
        "INSERT INTO advisor.skill_runs (tenant_id, id, agent_id, skill_id, outcome, violations,"
        " proposal_ids, run_by, run_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (tenant_id, uuid4(), agent_id, skill_id, "refused" if refused else "completed",
         list(violations), list(proposal_ids), user_id, now),
    )  # fmt: skip


def agent_history(
    conn: Connection, agent_id: UUID, first: date, last: date, *, after: int = 0
) -> tuple[list[AgentRun], list[AgentProposal]]:
    """تشغيلات الوكيل بين يومين بتوقيت الجهة، وما رفعته من مقترحات. ``after`` رقم آخر
    تشغيل لا يُحسب. لسياق يصرّح للمستخدم بنفسه."""
    window = (
        " FROM advisor.skill_runs r WHERE r.agent_id = %s AND r.seq > %s"
        " AND identity.local_day(r.tenant_id, r.run_at) BETWEEN %s AND %s"
    )
    runs = conn.execute(
        "SELECT r.id, r.skill_id, r.outcome, r.violations" + window + " ORDER BY r.seq",
        (agent_id, after, first, last),
    )
    raised = conn.execute(
        "SELECT p.id, p.order_seq, p.status FROM advisor.proposals p WHERE p.id IN"  # noqa: S608
        " (SELECT unnest(r.proposal_ids)" + window + ") ORDER BY p.order_seq",
        (agent_id, after, first, last),
    )
    return ([AgentRun(r[0], r[1], r[2], tuple(r[3])) for r in runs.fetchall()],
            [AgentProposal(*r) for r in raised.fetchall()])  # fmt: skip
