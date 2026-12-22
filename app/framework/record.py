"""حفظ الأطر ونسخها وعقدها تحت RLS (C3؛ DS-03.R027؛ migrations/0032).

كل دالة تعمل على اتصال داخل ``tenant_scope`` المستدعي، فلا ترى إلا صفوف مستأجره. القفل على صف
النسخة (``FOR UPDATE``) يسلسل التحرير والنشر على النسخة نفسها؛ وإنشاء إطار برمزه تحت قفل استشاري
لكل مستأجر. محفزات القاعدة ترفض أي تغيير لنسخة منشورة (``restrict_violation``) ولو تجاوزها الكود.
"""

from __future__ import annotations

from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb

from app.framework.model import Draft, EvidenceRequirement, Node, WeightSource
from app.framework.rubric import Rubric
from app.shared.tenancy import Connection

LOCK = "SELECT pg_advisory_xact_lock(hashtext('framework:' || %s))"


class FrameworkNotFound(LookupError):
    """لا إطار أو نسخة أو بند بهذا المعرّف في مستأجر الفاعل."""


@dataclass(frozen=True)
class Framework:
    id: UUID
    code: str
    framework_type: str
    created_at: datetime


@dataclass(frozen=True)
class Version:
    id: UUID
    framework_id: UUID
    version_no: int
    status: str
    origin: str
    llm_assisted: bool
    name_ar: str
    name_en: str | None
    rubric: Rubric | None
    source_file_id: UUID | None
    content_sha256: str | None
    created_at: datetime
    published_at: datetime | None
    published_by: UUID | None
    editors: tuple[UUID, ...] = ()
    """من أنشأ المسودة أو استوردها أو حرّرها (Q-260، migrations/0036): لا ينشرها أحد منهم."""

    def summary(self) -> dict[str, Any]:
        return {
            "id": str(self.id), "version_no": self.version_no, "status": self.status,
            "origin": self.origin, "llm_assisted": self.llm_assisted, "name_ar": self.name_ar,
            "name_en": self.name_en, "content_sha256": self.content_sha256,
            "source_file_id": _s(self.source_file_id),
            "published_at": None if self.published_at is None else self.published_at.isoformat(),
            "published_by": _s(self.published_by),
        }  # fmt: skip


@dataclass(frozen=True)
class Stored:
    """عقدة محفوظة: معرّفها ومعرّفات متطلبات أدلتها (لعقد ``framework-criterion``)."""

    id: UUID
    version_id: UUID
    node: Node
    evidence_ids: tuple[UUID, ...]


def _s(value: UUID | None) -> str | None:
    return None if value is None else str(value)


_FRAMEWORK = "SELECT id, code, framework_type, created_at FROM framework.frameworks"
_VERSION = (
    "SELECT id, framework_id, version_no, status, origin, llm_assisted, name_ar, name_en, rubric,"
    " source_file_id, content_sha256, created_at, published_at, published_by, editors"
    " FROM framework.versions"
)
_NODE = (
    "SELECT id, version_id, code, title_ar, kind, parent_code, weight, ordinal, title_en,"
    " clause_ref, results_periods, evidence, rubric, llm_assisted, review_status,"
    " intent_ar, obligation, weight_source FROM framework.nodes"
)


def _version(row: Sequence[Any]) -> Version:
    rubric = None if row[8] is None else Rubric.from_dict(row[8])
    return Version(row[0], row[1], row[2], row[3], row[4], row[5], row[6], row[7], rubric,
                   row[9], row[10], row[11], row[12], row[13], tuple(row[14] or ()))  # fmt: skip


def _node(row: Sequence[Any]) -> Stored:
    evidence = tuple(
        EvidenceRequirement(e["description_ar"],
                            None if e["weight"] is None else Decimal(e["weight"]), e["type"],
                            e["requires_baseline"])
        for e in row[11]
    )  # fmt: skip
    node = Node(row[2], row[3], row[4], row[5], row[6], row[7], row[8], row[9],
                tuple(row[10]), evidence, None if row[12] is None else Rubric.from_dict(row[12]),
                row[13], row[14], row[15], row[16],
                None if row[17] is None else WeightSource(**row[17]))  # fmt: skip
    return Stored(row[0], row[1], node, tuple(UUID(e["id"]) for e in row[11]))


def frameworks(conn: Connection) -> list[Framework]:
    return [Framework(*r) for r in conn.execute(f"{_FRAMEWORK} ORDER BY code").fetchall()]


def framework(conn: Connection, framework_id: UUID) -> Framework:
    row = conn.execute(f"{_FRAMEWORK} WHERE id = %s", (framework_id,)).fetchone()
    if row is None:
        raise FrameworkNotFound("لا إطار بهذا المعرّف")
    return Framework(*row)


def framework_by_code(conn: Connection, code: str) -> Framework | None:
    row = conn.execute(f"{_FRAMEWORK} WHERE code = %s", (code,)).fetchone()
    return None if row is None else Framework(*row)


def insert_framework(
    conn: Connection, tenant_id: UUID, code: str, framework_type: str, by: UUID, now: datetime
) -> Framework:
    fid = uuid4()
    conn.execute(
        "INSERT INTO framework.frameworks (tenant_id, id, code, framework_type, created_by,"
        " created_at) VALUES (%s, %s, %s, %s, %s, %s)",
        (tenant_id, fid, code, framework_type, by, now),
    )
    return Framework(fid, code, framework_type, now)


def versions(conn: Connection, framework_id: UUID) -> list[Version]:
    rows = conn.execute(f"{_VERSION} WHERE framework_id = %s ORDER BY version_no", (framework_id,))
    return [_version(r) for r in rows.fetchall()]


def version(conn: Connection, framework_id: UUID, version_no: int, lock: bool = False) -> Version:
    sql = f"{_VERSION} WHERE framework_id = %s AND version_no = %s" + (
        " FOR UPDATE" if lock else ""
    )
    row = conn.execute(sql, (framework_id, version_no)).fetchone()
    if row is None:
        raise FrameworkNotFound("لا نسخة بهذا الرقم")
    return _version(row)


def draft_of(conn: Connection, framework_id: UUID, lock: bool = True) -> Version | None:
    sql = f"{_VERSION} WHERE framework_id = %s AND status = 'draft'" + (
        " FOR UPDATE" if lock else ""
    )
    row = conn.execute(sql, (framework_id,)).fetchone()
    return None if row is None else _version(row)


def insert_version(
    conn: Connection, tenant_id: UUID, framework_id: UUID, draft: Draft, origin: str,
    by: UUID, now: datetime, *, llm_assisted: bool = False, source_file_id: UUID | None = None,
) -> Version:  # fmt: skip
    row = conn.execute(
        "SELECT coalesce(max(version_no), 0) + 1 FROM framework.versions WHERE framework_id = %s",
        (framework_id,),
    ).fetchone()
    number = int(row[0]) if row else 1
    vid = uuid4()
    conn.execute(
        "INSERT INTO framework.versions (tenant_id, id, framework_id, version_no, status, origin,"
        " llm_assisted, name_ar, name_en, rubric, source_file_id, created_by, created_at,"
        " updated_at, editors)"
        " VALUES (%s, %s, %s, %s, 'draft', %s, %s, %s, %s, %s, %s, %s, %s, %s, ARRAY[%s]::uuid[])",
        (tenant_id, vid, framework_id, number, origin, llm_assisted, draft.name_ar, draft.name_en,
         _rubric(draft.rubric), source_file_id, by, now, now, by),
    )  # fmt: skip
    write_nodes(conn, tenant_id, vid, draft.nodes, now)
    return version(conn, framework_id, number)


def update_version(
    conn: Connection, tenant_id: UUID, current: Version, draft: Draft, origin: str, by: UUID,
    now: datetime, *, llm_assisted: bool = False, source_file_id: UUID | None = None,
) -> None:  # fmt: skip
    """يستبدل محتوى المسودة كله (الاسم والمسطرة والعقد)، ويضيف ``by`` إلى محرريها."""
    touch(conn, current.id, by, now)
    conn.execute(
        "UPDATE framework.versions SET name_ar = %s, name_en = %s, rubric = %s, origin = %s,"
        " llm_assisted = %s, source_file_id = %s, updated_at = %s WHERE id = %s",
        (draft.name_ar, draft.name_en, _rubric(draft.rubric), origin, llm_assisted, source_file_id,
         now, current.id),
    )  # fmt: skip
    conn.execute("DELETE FROM framework.nodes WHERE version_id = %s", (current.id,))
    write_nodes(conn, tenant_id, current.id, draft.nodes, now)


def touch(conn: Connection, version_id: UUID, by: UUID, now: datetime) -> None:
    """يضيف ``by`` إلى محرري المسودة (Q-260). القائمة تكبر ولا تنقص (محفز 0036)."""
    conn.execute(
        "UPDATE framework.versions SET editors = CASE WHEN %s = ANY (editors) THEN editors"
        " ELSE editors || %s::uuid END, updated_at = %s WHERE id = %s",
        (by, by, now, version_id),
    )


def set_rubric(conn: Connection, version_id: UUID, rubric: Rubric | None, now: datetime) -> None:
    conn.execute("UPDATE framework.versions SET rubric = %s, updated_at = %s WHERE id = %s",
                 (_rubric(rubric), now, version_id))  # fmt: skip


def publish(conn: Connection, version_id: UUID, by: UUID, digest: str, now: datetime) -> None:
    conn.execute(
        "UPDATE framework.versions SET status = 'published', published_by = %s, published_at = %s,"
        " content_sha256 = %s, updated_at = %s WHERE id = %s AND status = 'draft'",
        (by, now, digest, now, version_id),
    )


def _rubric(rubric: Rubric | None) -> Jsonb | None:
    return None if rubric is None or rubric.empty else Jsonb(rubric.as_dict())


def _evidence(node: Node, ids: Sequence[UUID] = ()) -> Jsonb:
    return Jsonb([{"id": str(ids[i] if i < len(ids) else uuid4()), **e.as_dict()}
                  for i, e in enumerate(node.evidence)])  # fmt: skip


def _values(node: Node) -> tuple[Any, ...]:
    source = None if node.weight_source is None else Jsonb(node.weight_source.as_dict())
    return (node.kind, node.title_ar, node.title_en, node.parent_code, node.weight, node.ordinal,
            node.clause_ref, list(node.results_periods), node.intent_ar,
            node.obligation, source)  # fmt: skip


_INSERT_NODE = (
    "INSERT INTO framework.nodes (tenant_id, id, version_id, code, kind, title_ar, title_en,"
    " parent_code, weight, ordinal, clause_ref, results_periods, intent_ar, obligation,"
    " weight_source, evidence, rubric, llm_assisted, review_status, created_at, updated_at)"
    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s,"
    " %s, %s)"
)


def write_nodes(
    conn: Connection, tenant_id: UUID, version_id: UUID, nodes: Sequence[Node],
    now: datetime,
) -> None:  # fmt: skip
    with conn.cursor() as cur:
        cur.executemany(
            _INSERT_NODE,
            [(tenant_id, uuid4(), version_id, n.code, *_values(n), _evidence(n),
              _rubric(n.rubric), n.llm_assisted, n.review_status, now, now) for n in nodes],
        )  # fmt: skip


def nodes(conn: Connection, version_id: UUID) -> list[Stored]:
    rows = conn.execute(f"{_NODE} WHERE version_id = %s ORDER BY ordinal, code", (version_id,))
    return [_node(r) for r in rows.fetchall()]


def places(conn: Connection, node_ids: Collection[UUID]) -> list[tuple[UUID, str, str, str]]:
    """(البند، رمز إطاره، اسم الإطار في نسخة البند، عنوان البند)."""
    return conn.execute(
        "SELECT n.id, f.code, v.name_ar, n.title_ar FROM framework.nodes n"
        " JOIN framework.versions v ON v.id = n.version_id"
        " JOIN framework.frameworks f ON f.id = v.framework_id WHERE n.id = ANY(%s)",
        (list(node_ids),),
    ).fetchall()


def node(conn: Connection, node_id: UUID) -> Stored:
    row = conn.execute(f"{_NODE} WHERE id = %s", (node_id,)).fetchone()
    if row is None:
        raise FrameworkNotFound("لا بند بهذا المعرّف")
    return _node(row)


def version_by_id(conn: Connection, version_id: UUID, lock: bool = False) -> Version:
    sql = f"{_VERSION} WHERE id = %s" + (" FOR UPDATE" if lock else "")
    row = conn.execute(sql, (version_id,)).fetchone()
    if row is None:
        raise FrameworkNotFound("لا نسخة بهذا المعرّف")
    return _version(row)


def update_node(conn: Connection, stored: Stored, new: Node, now: datetime) -> None:
    conn.execute(
        "UPDATE framework.nodes SET kind = %s, title_ar = %s, title_en = %s, parent_code = %s,"
        " weight = %s, ordinal = %s, clause_ref = %s, results_periods = %s,"
        " intent_ar = %s, obligation = %s, weight_source = %s, evidence = %s, rubric = %s,"
        " updated_at = %s WHERE id = %s",
        (*_values(new), _evidence(new, stored.evidence_ids), _rubric(new.rubric), now, stored.id),
    )


def delete_node(conn: Connection, node_id: UUID) -> None:
    conn.execute("DELETE FROM framework.nodes WHERE id = %s", (node_id,))


def accept_node(conn: Connection, node_id: UUID, by: UUID, now: datetime) -> None:
    conn.execute(
        "UPDATE framework.nodes SET review_status = 'accepted', reviewed_by = %s, reviewed_at = %s,"
        " updated_at = %s WHERE id = %s AND review_status = 'pending'",
        (by, now, now, node_id),
    )
