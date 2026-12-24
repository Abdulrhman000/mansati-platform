"""جداول المصنع ``studio.*`` (هجرة 0042، T-114): قراءة وكتابة فقط، داخل ``tenant_scope`` المستدعي.
القواعد في الخدمة، ومفروضة مرة ثانية بمحفزات القاعدة."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from app.shared.tenancy import Connection

_SELECT = (
    "SELECT id, source, domain, status, body, proposal, editors, revision, seal, created_by,"
    " created_at, updated_at, submitted_by, submitted_at, deployed_by, deployed_at, agent_ids"
    " FROM studio.builds"
)
_ONE = _SELECT + " WHERE id = %s"


class BuildNotFound(LookupError):  # noqa: N818 - اسم الحالة
    """لا مسودة فرقة بهذا المعرّف في المستأجر."""


@dataclass(frozen=True)
class Build:
    id: UUID
    source: str
    domain: str
    status: str
    body: dict[str, Any]
    proposal: dict[str, Any] | None
    editors: tuple[UUID, ...]
    revision: int
    seal: str | None
    created_by: UUID
    created_at: datetime
    updated_at: datetime
    submitted_by: UUID | None = None
    submitted_at: datetime | None = None
    deployed_by: UUID | None = None
    deployed_at: datetime | None = None
    agent_ids: dict[str, str] | None = None

    @property
    def supervisors(self) -> set[UUID]:
        return {UUID(m["supervisor_user_id"]) for m in self.body["members"]}


@dataclass(frozen=True)
class Approval:
    kind: str
    decision: str
    reason: str | None
    decided_by: UUID
    decided_at: datetime


def insert(conn: Connection, tenant_id: UUID, b: Build) -> None:
    conn.execute(
        "INSERT INTO studio.builds (tenant_id, id, source, domain, status, body, editors,"
        " created_by, created_at, updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (tenant_id, b.id, b.source, b.domain, b.status, Jsonb(b.body), list(b.editors),
         b.created_by, b.created_at, b.updated_at),
    )  # fmt: skip


def link_spec(conn: Connection, tenant_id: UUID, build_id: UUID, decision_id: UUID) -> None:
    conn.execute(
        "INSERT INTO studio.agent_specs (tenant_id, build_id, decision_id) VALUES (%s, %s, %s)",
        (tenant_id, build_id, decision_id),
    )


def link_study(conn: Connection, tenant_id: UUID, build_id: UUID, study_id: UUID) -> None:
    conn.execute(
        "INSERT INTO studio.study_links (tenant_id, build_id, study_id) VALUES (%s, %s, %s)",
        (tenant_id, build_id, study_id),
    )


def study_passed(conn: Connection, tenant_id: UUID, study_id: UUID) -> bool:
    """قاعدة 0070 نفسها، فلا يختلف الكود والقاعدة."""
    row = conn.execute("SELECT studio.study_passed(%s, %s)", (tenant_id, study_id)).fetchone()
    return row is not None and bool(row[0])


def study_people(conn: Connection, tenant_id: UUID, build_id: UUID) -> list[UUID]:
    """من طلب البناء ومن أدخل أرقام الأثر. فارغة لمسودة ليست من دراسة."""
    row = conn.execute("SELECT studio.study_people(%s, %s)", (tenant_id, build_id)).fetchone()
    return [] if row is None else list(row[0])


def handoff_effective(conn: Connection, tenant_id: UUID, decision_id: UUID) -> bool:
    row = conn.execute("SELECT studio.handoff_effective(%s, %s)",
                       (tenant_id, decision_id)).fetchone()  # fmt: skip
    return row is not None and bool(row[0])


def load(conn: Connection, build_id: UUID, *, for_update: bool = False) -> Build:
    query = _ONE + (" FOR UPDATE" if for_update else "")
    row = conn.execute(query, (build_id,)).fetchone()
    if row is None:
        raise BuildNotFound("لا مسودة فرقة بهذا المعرّف")
    return _build(row)


def member_of(conn: Connection, agent_id: UUID) -> dict[str, Any] | None:
    """عضو الخطة المنشورة الذي صار هذا الوكيل؛ ``None`` لوكيل لم ينشره المصنع."""
    held = plan_of(conn, agent_id)
    return None if held is None else held[2]


def plan_of(conn: Connection, agent_id: UUID) -> tuple[str, dict[str, Any], dict[str, Any]] | None:
    """مجال الخطة المنشورة ونصها والعضو الذي صار هذا الوكيل."""
    row = conn.execute(
        "SELECT b.domain, b.body, e.key FROM studio.builds b, jsonb_each_text(b.agent_ids) e"
        " WHERE b.status = 'deployed' AND e.value = %s",
        (str(agent_id),),
    ).fetchone()
    if row is None:
        return None
    member = next((m for m in row[1]["members"] if m["key"] == row[2]), None)
    return None if member is None else (row[0], row[1], member)


def framework_of(conn: Connection, agent_id: UUID) -> UUID | None:
    """إطار الخطة المنشورة التي صار عضو منها هذا الوكيل؛ ``None``: خطة هدف بلا إطار."""
    row = conn.execute(
        "SELECT b.body #>> '{framework,framework_id}'"
        " FROM studio.builds b, jsonb_each_text(b.agent_ids) e"
        " WHERE b.status = 'deployed' AND e.value = %s",
        (str(agent_id),),
    ).fetchone()
    return None if row is None or row[0] is None else UUID(row[0])


def recent(conn: Connection, limit: int) -> list[Build]:
    rows = conn.execute(_SELECT + " ORDER BY updated_at DESC, id LIMIT %s", (limit,)).fetchall()
    return [_build(r) for r in rows]


def submitted(conn: Connection) -> list[Build]:
    rows = conn.execute(_SELECT + " WHERE status = 'submitted' ORDER BY submitted_at, id")
    return [_build(r) for r in rows.fetchall()]


def _build(row: Any) -> Build:
    values = list(row)
    values[6] = tuple(values[6])
    return Build(*values)


def save(conn: Connection, b: Build) -> None:
    conn.execute(
        "UPDATE studio.builds SET domain = %s, status = %s, body = %s, proposal = %s, editors = %s,"
        " revision = %s, seal = %s, updated_at = %s, submitted_by = %s, submitted_at = %s,"
        " deployed_by = %s, deployed_at = %s, agent_ids = %s WHERE id = %s",
        (b.domain, b.status, Jsonb(b.body), None if b.proposal is None else Jsonb(b.proposal),
         list(b.editors), b.revision, b.seal, b.updated_at, b.submitted_by, b.submitted_at,
         b.deployed_by, b.deployed_at, None if b.agent_ids is None else Jsonb(b.agent_ids), b.id),
    )  # fmt: skip


def approvals(conn: Connection, b: Build) -> list[Approval]:
    """قرارات المراجعة الحالية وحدها: قرار على مراجعة سابقة لا يسري."""
    rows = conn.execute(
        "SELECT kind, decision, reason, decided_by, decided_at FROM studio.approvals"
        " WHERE build_id = %s AND revision = %s ORDER BY decided_at, id",
        (b.id, b.revision),
    ).fetchall()
    return [Approval(*r) for r in rows]


def approve(
    conn: Connection, tenant_id: UUID, b: Build, kind: str, decision: str, reason: str | None,
    by: UUID, now: datetime,
) -> None:  # fmt: skip
    conn.execute(
        "INSERT INTO studio.approvals (tenant_id, id, build_id, revision, seal, kind, decision,"
        " reason, decided_by, decided_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (tenant_id, uuid4(), b.id, b.revision, b.seal, kind, decision, reason, by, now),
    )


@dataclass(frozen=True)
class Origin:
    """الخطة المنشورة التي خرج منها الوكيل: نتيجة تشغيلها الجاف، وقرار الفرز إن كانت من مسار."""

    build_id: UUID
    agent_id: UUID
    within_targets: bool
    decision_id: UUID | None


def origins(
    conn: Connection, *, agent_id: UUID | None = None, procedure_id: UUID | None = None
) -> list[Origin]:
    """لبوابة النضج (C24، T-208): أصل وكيل، أو وكلاء كل مسارات إجراء."""
    rows = conn.execute(
        "SELECT b.id, a.value::uuid, b.body #> '{dry_run,within_targets}' = 'true'::jsonb,"
        " coalesce(s.decision_id, (b.body #>> '{study,decision_id}')::uuid)"
        " FROM studio.builds b CROSS JOIN LATERAL jsonb_each_text(b.agent_ids) a"
        " LEFT JOIN studio.agent_specs s ON s.tenant_id = b.tenant_id AND s.build_id = b.id"
        " WHERE b.status = 'deployed' AND (a.value = %s OR coalesce("
        "b.body #>> '{spec,procedure_id}', b.body #>> '{study,procedure_id}') = %s)"
        " ORDER BY a.value",
        (None if agent_id is None else str(agent_id),
         None if procedure_id is None else str(procedure_id)),
    )  # fmt: skip
    return [Origin(r[0], r[1], bool(r[2]), r[3]) for r in rows.fetchall()]


@dataclass(frozen=True)
class StudyBuild:
    """مسودة دراسة: ``raised`` قُدمت للاعتماد مرة على الأقل، و ``agent_ids`` بعد النشر."""

    study_id: UUID
    build_id: UUID
    status: str
    raised: bool
    agent_ids: tuple[UUID, ...]
    deployed_at: datetime | None


@dataclass(frozen=True)
class Replacement:
    """وكيل قائم بُني له بديل من دراسة، ومعرّفات ما نُشر بديلاً عنه."""

    agent_id: UUID
    by: tuple[UUID, ...]


def replacement(conn: Connection, build_id: UUID) -> Replacement | None:
    """``None``: مسودة لم تُنشر، أو ليست من دراسة على وكيل. ``conn`` داخل ``tenant_scope``."""
    row = conn.execute(
        "SELECT body #>> '{study,from_agent_id}', agent_ids FROM studio.builds"
        " WHERE id = %s AND status = 'deployed' AND source = 'rnd_study'", (build_id,)
    ).fetchone()  # fmt: skip
    if row is None or row[0] is None:
        return None
    return Replacement(UUID(row[0]), tuple(UUID(i) for i in row[1].values()))


def study_builds(conn: Connection, study_ids: Collection[UUID]) -> dict[UUID, StudyBuild]:
    """مسودة كل دراسة طُلب بناؤها (C24، T-209-cont). ``conn`` داخل ``tenant_scope``."""
    rows = conn.execute(
        "SELECT l.study_id, b.id, b.status, b.revision > 0, b.agent_ids, b.deployed_at"
        " FROM studio.study_links l JOIN studio.builds b"
        " ON b.tenant_id = l.tenant_id AND b.id = l.build_id WHERE l.study_id = ANY(%s)",
        (list(study_ids),),
    ).fetchall()
    return {r[0]: StudyBuild(r[0], r[1], r[2], r[3],
                             tuple(UUID(i) for i in (r[4] or {}).values()), r[5])
            for r in rows}  # fmt: skip
