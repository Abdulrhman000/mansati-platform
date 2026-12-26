"""صفوف المشروع والمهمة وفك نصوصها (T-420). كل استدعاء داخل ``tenant_scope``.

لا صلاحية هنا ولا عدّ إجمالي: ``service.py`` يقرر من يرى، والقاعدة تفرض الحالات والتبعيات
(``migrations/0076_work.sql``).
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from psycopg import sql
from psycopg.rows import dict_row

from app.shared import keyring
from app.shared.contracts import load_schema
from app.shared.crypto import key_provider
from app.shared.tenancy import Connection
from app.work import levels

Row = dict[str, Any]
TEXT_COLUMNS = frozenset(
    {"work.projects.name", "work.projects.goal", "work.tasks.title", "work.tasks.request",
     "work.tasks.goal", "work.agent_snapshots.document", "work.steps.output",
     "work.run_waits.question", "work.run_waits.answer",
     "work.artifact_versions.title", "work.artifact_blocks.content"}
)  # fmt: skip
"""النصوص المشفرة بأسماء بياناتها المرتبطة (AAD)."""

_PROJECT = """SELECT p.*, m.role AS my_role FROM work.projects p JOIN work.project_members m
 ON m.tenant_id = p.tenant_id AND m.project_id = p.id AND m.user_id = %s AND m.removed_at IS NULL"""
_LISTED = """SELECT tenant_id, id, project_id, status, title_enc, owner_id, executor_kind,
 executor_user_id, executor_agent_id, created_by, created_at, updated_at, assigned_by, assigned_at,
 closed_by, closed_at FROM work.tasks WHERE project_id = %s"""
_MINE = """SELECT t.tenant_id, t.id, t.project_id, t.status, t.title_enc, t.owner_id,
 t.executor_kind, t.executor_user_id, t.executor_agent_id, t.created_by, t.created_at, t.updated_at,
 t.assigned_by, t.assigned_at, t.closed_by, t.closed_at, p.name_enc, m.role AS my_role
 FROM work.tasks t JOIN work.projects p ON p.tenant_id = t.tenant_id AND p.id = t.project_id
 JOIN work.project_members m ON m.tenant_id = t.tenant_id AND m.project_id = t.project_id
 AND m.user_id = %s AND m.removed_at IS NULL
 WHERE t.status IN ('created', 'assigned') AND (t.executor_user_id = %s
 OR (t.status = 'created' AND %s IN (t.created_by, t.owner_id)))
 AND (%s::bigint IS NULL OR t.seq < %s) ORDER BY t.seq DESC LIMIT %s"""

_BARS = """WITH held AS (
 SELECT t.tenant_id, t.id, t.project_id, t.seq, CASE WHEN t.status = 'completed' THEN 'done'
 WHEN t.status = 'assigned' THEN CASE WHEN t.executor_user_id = %s THEN 'wait' ELSE 'moving' END
 WHEN t.owner_id = %s THEN 'wait' ELSE 'idle' END AS carrier
 FROM work.tasks t WHERE t.project_id = ANY(%s) AND t.status <> 'cancelled'),
ranked AS (
 SELECT h.*, row_number() OVER (PARTITION BY project_id ORDER BY
 array_position(ARRAY['wait', 'moving', 'idle', 'done'], carrier), seq DESC) AS pick,
 count(*) FILTER (WHERE carrier = 'done') OVER p AS done,
 count(*) FILTER (WHERE carrier = 'moving') OVER p AS moving,
 count(*) FILTER (WHERE carrier = 'wait') OVER p AS wait,
 count(*) FILTER (WHERE carrier = 'idle') OVER p AS idle
 FROM held h WINDOW p AS (PARTITION BY project_id))
SELECT r.project_id, r.id, r.carrier, r.done, r.moving, r.wait, r.idle, t.title_enc
 FROM ranked r JOIN work.tasks t ON t.tenant_id = r.tenant_id AND t.id = r.id WHERE r.pick <= %s
 ORDER BY array_position(ARRAY['done', 'moving', 'wait', 'idle'], r.carrier), r.seq"""
"""شريط كل مشروع: يحتفظ عند الضيق بما ينتظر القارئ ثم ما عند غيره ثم غير المكلَّف به ثم المغلق، الأحدث
قبل غيره، ويعرضه بترتيب الشريط من الأقدم. الملغاة خارجه. قاعدته الواحدة لـ«اليوم» وصفحة المشروع."""
CARRIERS = ("done", "moving", "wait", "idle")


def _rows(conn: Connection, query: str, params: Sequence[Any]) -> list[Row]:
    with conn.cursor(row_factory=dict_row) as cur:
        return cur.execute(query, params).fetchall()


def _iso(value: datetime | None) -> str | None:
    return None if value is None else value.isoformat()


def _id(value: UUID | None) -> str | None:
    return None if value is None else str(value)


# --- الدور في المشروع ---


def project_role(conn: Connection, project: UUID, user: UUID) -> str | None:
    """``owner`` أو ``member`` لعضو نشط، و ``None`` لغيره ولمشروع لا وجود له."""
    row = conn.execute(
        "SELECT role FROM work.project_members WHERE project_id = %s AND user_id = %s"
        " AND removed_at IS NULL", (project, user)).fetchone()  # fmt: skip
    return None if row is None else str(row[0])


def task_place(conn: Connection, task: UUID, user: UUID) -> tuple[UUID, str] | None:
    """مشروع المهمة وأقوى دور للمستخدم عليها، أو ``None`` لغير العضو ولمهمة لا وجود لها."""
    row = conn.execute(
        "SELECT t.project_id, CASE WHEN m.role = 'owner' THEN 'owner'"
        " WHEN t.owner_id = m.user_id THEN 'task_owner' ELSE m.role END"
        " FROM work.tasks t JOIN work.project_members m ON m.tenant_id = t.tenant_id"
        " AND m.project_id = t.project_id AND m.removed_at IS NULL"
        " WHERE t.id = %s AND m.user_id = %s", (task, user)).fetchone()  # fmt: skip
    return None if row is None else (row[0], str(row[1]))


def lock_project(conn: Connection, tenant: UUID, project: UUID) -> None:
    """يقفل المشروع لهذه الكتابة، ويرفض المؤرشف (``project_not_open``)."""
    conn.execute("SELECT work.touch_project(%s, %s)", (tenant, project))


def hold_project(conn: Connection, project: UUID) -> None:
    """قفل بلا شرط الفتح: لتعديل المشروع نفسه، ومنه إعادة فتحه."""
    conn.execute("SELECT 1 FROM work.projects WHERE id = %s FOR UPDATE", (project,))


# --- القراءة ---


class Reader:
    """يفك نصوص صفوف كثيرة بمفتاح واحد."""

    def __init__(self, conn: Connection, tenant: UUID) -> None:
        self.tenant, self.key = tenant, keyring.data_key(conn, tenant, key_provider())

    def text(self, table: str, row: Row, column: str) -> str | None:
        blob = row[f"{column}_enc"]
        if blob is None:
            return None
        label = f"work.{table}.{column}"
        return keyring.open_field(self.key, self.tenant, label, row["id"], blob).decode("utf-8")

    def project(self, row: Row) -> dict[str, Any]:
        return {
            "id": str(row["id"]), "tenant_id": str(self.tenant), "status": row["status"],
            "name": self.text("projects", row, "name"), "goal": self.text("projects", row, "goal"),
            "my_role": row["my_role"], "created_by": str(row["created_by"]),
            "created_at": _iso(row["created_at"]), "updated_at": _iso(row["updated_at"]),
            "archived_by": _id(row["archived_by"]), "archived_at": _iso(row["archived_at"]),
        }  # fmt: skip

    def task(self, row: Row) -> dict[str, Any]:
        return {
            "id": str(row["id"]), "tenant_id": str(self.tenant),
            "project_id": str(row["project_id"]), "status": row["status"],
            "title": self.text("tasks", row, "title"), "owner_id": str(row["owner_id"]),
            "executor": {"kind": row["executor_kind"], "user_id": _id(row["executor_user_id"]),
                         "agent_id": _id(row["executor_agent_id"])},
            "created_by": str(row["created_by"]), "created_at": _iso(row["created_at"]),
            "updated_at": _iso(row["updated_at"]), "assigned_by": _id(row["assigned_by"]),
            "assigned_at": _iso(row["assigned_at"]), "closed_by": _id(row["closed_by"]),
            "closed_at": _iso(row["closed_at"]),
        }  # fmt: skip


def project(conn: Connection, tenant: UUID, item: UUID, user: UUID) -> dict[str, Any]:
    [row] = _rows(conn, _PROJECT + " WHERE p.id = %s", (user, item))
    return Reader(conn, tenant).project(row) | {
        "members": [{"user_id": str(m["user_id"]), "role": m["role"],
                     "added_at": _iso(m["added_at"])} for m in members(conn, item)]}  # fmt: skip


def members(conn: Connection, item: UUID) -> list[Row]:
    """الأعضاء النشطون بترتيب انضمامهم."""
    return _rows(conn, "SELECT user_id, role, added_at FROM work.project_members"
                 " WHERE project_id = %s AND removed_at IS NULL ORDER BY added_at, user_id",
                 (item,))  # fmt: skip


def projects(
    conn: Connection, tenant: UUID, user: UUID, after: int | None, size: int
) -> list[dict[str, Any]]:
    """مشاريع العضو، الأحدث أولاً."""
    found = _rows(conn, _PROJECT + " WHERE (%s::bigint IS NULL OR p.seq < %s)"
                  " ORDER BY p.seq DESC LIMIT %s", (user, after, after, size))  # fmt: skip
    reader = Reader(conn, tenant)
    return [reader.project(r) for r in found]


def project_position(conn: Connection, item: UUID, user: UUID) -> int | None:
    """موضع مشروع في قائمة العضو؛ الرقم لا يخرج من الخادم لأنه يكشف كم أنشأ غيره."""
    found = _rows(conn, _PROJECT + " WHERE p.id = %s", (user, item))
    return found[0]["seq"] if found else None


def task_position(conn: Connection, item: UUID, project_id: UUID) -> int | None:
    row = conn.execute("SELECT seq FROM work.tasks WHERE id = %s AND project_id = %s",
                       (item, project_id)).fetchone()  # fmt: skip
    return None if row is None else int(row[0])


def tasks(
    conn: Connection, tenant: UUID, project_id: UUID, after: int | None, size: int
) -> list[dict[str, Any]]:
    """مهام المشروع بلا نص الطلب والهدف والتبعيات، الأحدث أولاً."""
    found = _rows(conn, _LISTED + " AND (%s::bigint IS NULL OR seq < %s) ORDER BY seq DESC"
                  " LIMIT %s", (project_id, after, after, size))  # fmt: skip
    reader = Reader(conn, tenant)
    return [reader.task(r) for r in found]


def my_tasks(
    conn: Connection, tenant: UUID, user: UUID, after: int | None, size: int
) -> list[dict[str, Any]]:
    """مهام القارئ المفتوحة عبر مشاريعه، ومع كل منها اسم مشروعها ودوره فيه (``tasks_open``)."""
    found = _rows(conn, _MINE, (user, user, user, after, after, size))
    reader = Reader(conn, tenant)
    return [{"task": reader.task(r), "project": {
                "id": str(r["project_id"]), "my_role": r["my_role"],
                "name": reader.text("projects", r | {"id": r["project_id"]}, "name")}}
            for r in found]  # fmt: skip


def open_projects(conn: Connection, user: UUID, after: int | None, size: int) -> list[Row]:
    return _rows(conn, _PROJECT + " WHERE p.status = 'active'"
                 " AND (%s::bigint IS NULL OR p.seq < %s) ORDER BY p.seq DESC LIMIT %s",
                 (user, after, after, size))  # fmt: skip


def bars(
    conn: Connection, tenant: UUID, user: UUID, wanted: Sequence[UUID], segments: int
) -> dict[UUID, dict[str, Any]]:
    """شريط كل مشروع في ``wanted`` باستعلام واحد. من يستدعيه تحقق من عضوية القارئ فيها."""
    found: dict[UUID, dict[str, Any]] = {
        p: {"counts": dict.fromkeys(CARRIERS, 0), "tasks": []} for p in wanted
    }
    reader = Reader(conn, tenant)
    for r in _rows(conn, _BARS, (user, user, list(wanted), segments)):
        bar = found[r["project_id"]]
        bar["counts"] = {c: r[c] for c in CARRIERS}
        bar["tasks"].append({"id": str(r["id"]), "title": reader.text("tasks", r, "title"),
                             "carrier": r["carrier"]})  # fmt: skip
    return found


def project_heads(conn: Connection, tenant: UUID, rows: Sequence[Row]) -> list[dict[str, Any]]:
    """المعرّف والاسم والدور من صفوف ``open_projects``، بلا الهدف."""
    reader = Reader(conn, tenant)
    return [{"id": str(r["id"]), "name": reader.text("projects", r, "name"),
             "my_role": r["my_role"]} for r in rows]  # fmt: skip


def my_task_position(conn: Connection, item: UUID, user: UUID) -> int | None:
    """موضع مهمة في مشروع للقارئ، ولو أُغلقت بين صفحتين."""
    place = task_place(conn, item, user)
    return None if place is None else task_position(conn, item, place[0])


def task_row(conn: Connection, item: UUID) -> Row:
    return _rows(conn, "SELECT * FROM work.tasks WHERE id = %s", (item,))[0]


def depends_on(conn: Connection, item: UUID) -> set[UUID]:
    return {r[0] for r in conn.execute(
        "SELECT depends_on_id FROM work.task_dependencies WHERE task_id = %s",
        (item,)).fetchall()}  # fmt: skip


def task(conn: Connection, tenant: UUID, item: UUID) -> dict[str, Any]:
    row, reader = task_row(conn, item), Reader(conn, tenant)
    return reader.task(row) | {
        "request": reader.text("tasks", row, "request"),
        "goal": reader.text("tasks", row, "goal"),
        "depends_on": sorted(map(str, depends_on(conn, item)))}  # fmt: skip


# --- التشغيل (T-421) ---


def task_texts(conn: Connection, tenant: UUID, item: UUID) -> dict[str, str | None]:
    row, reader = task_row(conn, item), Reader(conn, tenant)
    return {n: reader.text("tasks", row, n) for n in ("title", "request", "goal")}


def snapshot_id(conn: Connection, sha256: str) -> UUID | None:
    row = conn.execute("SELECT id FROM work.agent_snapshots WHERE sha256 = %s",
                       (sha256,)).fetchone()  # fmt: skip
    return None if row is None else row[0]


def snapshot(conn: Connection, tenant: UUID, item: UUID) -> tuple[str, dict[str, Any]]:
    """بصمة اللقطة ونصها كاملاً."""
    [row] = _rows(conn, "SELECT id, sha256, document_enc FROM work.agent_snapshots WHERE id = %s",
                  (item,))  # fmt: skip
    text = Reader(conn, tenant).text("agent_snapshots", row, "document")
    return row["sha256"], json.loads(text or "null")


def run_place(conn: Connection, run: UUID, user: UUID) -> str | None:
    """دور المستخدم على مهمة التشغيل، و ``starter`` لعضو بدأه ولا يملك المشروع ولا المهمة."""
    row = conn.execute("SELECT task_id, started_by FROM work.runs WHERE id = %s",
                       (run,)).fetchone()  # fmt: skip
    place = None if row is None else task_place(conn, row[0], user)
    if row is None or place is None:
        return None
    return "starter" if place[1] == "member" and row[1] == user else place[1]


def run_row(conn: Connection, item: UUID) -> Row | None:
    found = _rows(conn, "SELECT * FROM work.runs WHERE id = %s", (item,))
    return found[0] if found else None


def hold_run(conn: Connection, item: UUID) -> Row:
    """يقفل صف التشغيل حتى آخر المعاملة ويعيده كما هو بعد القفل. ``NO KEY`` كي لا ينتظر الإيقافُ
    خطوةً كتبت صفاً يشير إلى تشغيلها."""
    return _rows(conn, "SELECT * FROM work.runs WHERE id = %s FOR NO KEY UPDATE", (item,))[0]


def hold_step(conn: Connection, item: UUID) -> None:
    """قفل الخطوة طوال تنفيذها: به يُعرف أنها تعمل، ويزول وحده إن مات العامل."""
    conn.execute("SELECT 1 FROM work.steps WHERE id = %s FOR UPDATE", (item,))


def idle_step(conn: Connection, run: UUID) -> bool:
    """هل لا تعمل الخطوة التالية الآن؟ إن صح بقيت مقفلة، فلا تبدأ حتى تنتهي هذه المعاملة."""
    return conn.execute(
        "SELECT 1 FROM work.steps WHERE id = (SELECT id FROM work.steps WHERE run_id = %s"
        " AND status = 'pending' ORDER BY position LIMIT 1) FOR UPDATE SKIP LOCKED",
        (run,)).fetchone() is not None  # fmt: skip


def next_step(conn: Connection, run: UUID) -> UUID:
    [row] = conn.execute("SELECT id FROM work.steps WHERE run_id = %s AND status = 'pending'"
                         " ORDER BY position LIMIT 1", (run,)).fetchall()  # fmt: skip
    return row[0]  # type: ignore[no-any-return]


def run_of_request(conn: Connection, task: UUID, request: UUID) -> Row | None:
    found = _rows(conn, "SELECT * FROM work.runs WHERE task_id = %s AND request_id = %s",
                  (task, request))  # fmt: skip
    return found[0] if found else None


def has_active_run(conn: Connection, task: UUID) -> bool:
    return conn.execute("SELECT 1 FROM work.runs WHERE task_id = %s"
                        " AND status IN ('running', 'waiting')", (task,)
                        ).fetchone() is not None  # fmt: skip


def step_rows(conn: Connection, run: UUID) -> list[Row]:
    return _rows(conn, "SELECT * FROM work.steps WHERE run_id = %s ORDER BY position", (run,))


def step_data(conn: Connection, tenant: UUID, row: Row) -> dict[str, Any] | None:
    """ما حفظته الخطوة مشفراً عندها، إن وُجد."""
    text = Reader(conn, tenant).text("steps", row, "output")
    return None if text is None else json.loads(text)


# --- انتظار إنسان (T-437) ---


def wait_rows(conn: Connection, run: UUID) -> list[Row]:
    return _rows(conn, "SELECT * FROM work.run_waits WHERE run_id = %s ORDER BY seq", (run,))


def wait_row(conn: Connection, item: UUID) -> Row | None:
    found = _rows(conn, "SELECT * FROM work.run_waits WHERE id = %s", (item,))
    return found[0] if found else None


def answers(conn: Connection, tenant: UUID, step: UUID) -> dict[str, str]:
    """أجوبة أسئلة الخطوة بأسمائها."""
    reader = Reader(conn, tenant)
    return {r["key"]: reader.text("run_waits", r, "answer") or "" for r in _rows(
        conn, "SELECT * FROM work.run_waits WHERE step_id = %s AND answered_at IS NOT NULL",
        (step,))}  # fmt: skip


def _control(conn: Connection, tenant: UUID, row: Row) -> dict[str, Any]:
    """طلب الوقف والأسئلة، منذ ``run`` 1.1.0."""
    if "waits" not in load_schema("run")["properties"]:
        return {}
    found = wait_rows(conn, row["id"])
    reader = Reader(conn, tenant) if found else None
    return {
        "stop_request": None if row["stop_request"] is None else {
            "kind": row["stop_request"], "by": str(row["stop_requested_by"]),
            "at": _iso(row["stop_requested_at"])},
        "waits": [{
            "id": str(w["id"]), "step_id": str(w["step_id"]), "key": w["key"],
            "question": reader.text("run_waits", w, "question"), "for_user": _id(w["for_user"]),
            "asked_at": _iso(w["asked_at"]), "remind_at": _iso(w["remind_at"]),
            "reminded_at": _iso(w["reminded_at"]),
            "answer": reader.text("run_waits", w, "answer"),
            "answered_by": _id(w["answered_by"]), "answered_at": _iso(w["answered_at"]),
        } for w in found if reader],
    }  # fmt: skip


def run(conn: Connection, tenant: UUID, row: Row) -> dict[str, Any]:
    """التشغيل بعقد ``run``: النسخ المثبتة بأرقامها وبصماتها، بلا نص الميثاق والتعليمات."""
    sha, doc = snapshot(conn, tenant, row["snapshot_id"])
    return {
        "id": str(row["id"]), "tenant_id": str(tenant), "project_id": str(row["project_id"]),
        "task_id": str(row["task_id"]), "status": row["status"], "reason": row["reason"],
        "agent": {"kind": row["agent_kind"], "id": str(row["agent_id"]),
                  "member": row["agent_member"], "revision": row["agent_revision"],
                  "name": doc["definition"]["name_ar"]},
        "snapshot": {
            "id": str(row["snapshot_id"]), "sha256": sha,
            "skills": [{n: s[n] for n in ("id", "version", "sha256")} for s in doc["skills"]],
            "models": doc["models"], "engines": doc["engines"],
            "policy_bundle": doc["policy_bundle"]},
        "pipeline": doc["pipeline"],
        "autonomy": _autonomy(row),
        "started_by": str(row["started_by"]), "started_at": _iso(row["started_at"]),
        "finished_at": _iso(row["finished_at"]),
        "steps": [_step(tenant, row, s) for s in step_rows(conn, row["id"])],
        **_control(conn, tenant, row),
    }  # fmt: skip


def _autonomy(row: Row) -> dict[str, str]:
    """المستوى المطلوب والمستعمل، ومعناه منذ ``run`` 1.2.0."""
    level = row["autonomy_effective"]
    found = {"requested": row["autonomy_requested"], "effective": level}
    known = load_schema("run")["properties"]["autonomy"]["properties"]
    return found | ({"meaning_ar": levels.MEANING[level]} if "meaning_ar" in known else {})


def _step(tenant: UUID, run: Row, row: Row) -> dict[str, Any]:
    known = load_schema("run-step")["properties"]
    return {
        "id": str(row["id"]), "tenant_id": str(tenant), "run_id": str(run["id"]),
        "snapshot_id": str(run["snapshot_id"]), "agent_revision": run["agent_revision"],
        "position": row["position"], "name": row["name"], "kind": row["kind"],
        "status": row["status"], "reason": row["reason"], "attempt": row["attempt"],
        "inputs": row["inputs"], "outputs": row["outputs"], "started_at": _iso(row["started_at"]),
        "finished_at": _iso(row["finished_at"]),
    } | ({"needs": row["needs"]} if "needs" in known else {})  # fmt: skip


# --- المخرج ونسخه (T-426) ---

_VERSION = """SELECT v.*, s.run_id, r.project_id, r.task_id FROM work.artifact_versions v
 JOIN work.steps s ON s.tenant_id = v.tenant_id AND s.id = v.step_id
 JOIN work.runs r ON r.tenant_id = s.tenant_id AND r.id = s.run_id"""


def artifact_row(conn: Connection, item: UUID) -> Row | None:
    found = _rows(conn, "SELECT * FROM work.artifacts WHERE id = %s", (item,))
    return found[0] if found else None


def latest_version(conn: Connection, artifact: UUID) -> int:
    """رقم أحدث نسخة، أو صفر."""
    [row] = conn.execute("SELECT coalesce(max(version), 0) FROM work.artifact_versions"
                         " WHERE artifact_id = %s", (artifact,)).fetchall()  # fmt: skip
    return int(row[0])


def version_row(conn: Connection, artifact: UUID, version: int) -> Row | None:
    found = _rows(conn, _VERSION + " WHERE v.artifact_id = %s AND v.version = %s",
                  (artifact, version))  # fmt: skip
    return found[0] if found else None


def version_of_key(conn: Connection, key: UUID) -> Row | None:
    found = _rows(conn, "SELECT artifact_id, sha256 FROM work.artifact_versions WHERE id = %s",
                  (key,))  # fmt: skip
    return found[0] if found else None


def version_position(conn: Connection, artifact: UUID, item: UUID) -> int | None:
    row = conn.execute("SELECT version FROM work.artifact_versions WHERE artifact_id = %s"
                       " AND id = %s", (artifact, item)).fetchone()  # fmt: skip
    return None if row is None else int(row[0])


def version_rows(conn: Connection, artifact: UUID, after: int | None, size: int) -> list[Row]:
    return _rows(conn, _VERSION + " WHERE v.artifact_id = %s"
                 " AND (%s::integer IS NULL OR v.version < %s) ORDER BY v.version DESC LIMIT %s",
                 (artifact, after, after, size))  # fmt: skip


def has_block(conn: Connection, artifact: UUID, block: UUID, sha256: str) -> bool:
    return conn.execute("SELECT 1 FROM work.artifact_blocks WHERE artifact_id = %s"
                        " AND block_id = %s AND sha256 = %s", (artifact, block, sha256)
                        ).fetchone() is not None  # fmt: skip


def block_rows(conn: Connection, artifact: UUID, version: int) -> list[Row]:
    """محتويات كتل النسخة، بلا ترتيب: ترتيبها في صف النسخة."""
    return _rows(conn, "SELECT b.id, b.block_id, b.sha256, b.content_enc"
                 " FROM work.artifact_versions v, jsonb_array_elements(v.blocks) e"
                 " JOIN work.artifact_blocks b ON b.block_id = (e ->> 'id')::uuid"
                 " AND b.sha256 = e ->> 'sha256'"
                 " WHERE v.artifact_id = %s AND v.version = %s AND e ->> 'change' <> 'dropped'"
                 " AND b.tenant_id = v.tenant_id AND b.artifact_id = v.artifact_id",
                 (artifact, version))  # fmt: skip


# --- الكتابة ---


def sealed(conn: Connection, tenant: UUID, table: str, item: UUID, texts: Mapping[str, str | None],
           ) -> Row:  # fmt: skip
    """النصوص بأسماء أعمدتها المشفرة."""
    return {f"{name}_enc": None if text is None else keyring.encrypt_field(
                conn, tenant, f"work.{table}.{name}", item, text)
            for name, text in texts.items()}  # fmt: skip


def insert(conn: Connection, table: str, values: Row, *, unless_exists: bool = False) -> None:
    conn.execute(
        sql.SQL("INSERT INTO {} ({}) VALUES ({}) {}").format(
            sql.Identifier("work", table),
            sql.SQL(", ").join(map(sql.Identifier, values)),
            sql.SQL(", ").join(sql.Placeholder() * len(values)),
            sql.SQL("ON CONFLICT DO NOTHING" if unless_exists else ""),
        ),
        list(values.values()),
    )


def update(conn: Connection, table: str, item: UUID, values: Row) -> None:
    conn.execute(
        sql.SQL("UPDATE {} SET {} WHERE id = %s").format(
            sql.Identifier("work", table),
            sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in values),
        ),
        [*values.values(), item],
    )


def drop_dependency(conn: Connection, item: UUID, on: UUID) -> None:
    conn.execute("SELECT work.drop_dependency(%s, %s)", (item, on))


def source_links(conn: Connection, project_id: UUID) -> list[Row]:
    return _rows(conn, "SELECT source_id, added_by, added_at FROM work.project_sources"
                 " WHERE project_id = %s ORDER BY added_at, source_id", (project_id,))  # fmt: skip


def drop_source(conn: Connection, project_id: UUID, source: UUID) -> bool:
    row = conn.execute("SELECT work.drop_project_source(%s, %s)", (project_id, source)).fetchone()
    return bool(row and row[0])


def member_row(conn: Connection, project_id: UUID, user: UUID) -> Row | None:
    found = _rows(conn, "SELECT role, removed_at FROM work.project_members WHERE project_id = %s"
                  " AND user_id = %s", (project_id, user))  # fmt: skip
    return found[0] if found else None


def set_member(conn: Connection, project_id: UUID, user: UUID, values: Row) -> None:
    conn.execute(
        sql.SQL("UPDATE work.project_members SET {} WHERE project_id = %s AND user_id = %s").format(
            sql.SQL(", ").join(sql.SQL("{} = %s").format(sql.Identifier(c)) for c in values)
        ),
        [*values.values(), project_id, user],
    )
