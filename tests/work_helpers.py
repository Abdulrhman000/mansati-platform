"""مشاريع ومهام مصطنعة لاختبارات T-420، بصفوف مباشرة لا بالواجهة."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
from typing import Any

from psycopg import sql
from psycopg.types.json import Jsonb

from app.integration.sources import record as sources
from app.shared import keyring

CLOSED = ("completed", "cancelled")


def row(conn: Any, table: str, **values: Any) -> None:
    conn.execute(
        sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
            sql.Identifier("work", table),
            sql.SQL(", ").join(map(sql.Identifier, values)),
            sql.SQL(", ").join(sql.Placeholder() * len(values)),
        ),
        list(values.values()),
    )


def add_project(conn: Any, tenant: uuid.UUID, owner: uuid.UUID, at: datetime) -> uuid.UUID:
    """مشروع مفتوح بمالك واحد، داخل معاملة الجهة."""
    item = uuid.uuid4()
    name = keyring.encrypt_field(conn, tenant, "work.projects.name", item, "مشروع تجريبي")
    row(conn, "projects", tenant_id=tenant, id=item, name_enc=name, created_by=owner,
        created_at=at, updated_at=at)  # fmt: skip
    add_member(conn, tenant, item, owner, owner, at, "owner")
    return item


def add_member(conn: Any, tenant: uuid.UUID, project: uuid.UUID, user: uuid.UUID, by: uuid.UUID,
               at: datetime, role: str = "member") -> None:  # fmt: skip
    row(conn, "project_members", tenant_id=tenant, project_id=project, user_id=user, role=role,
        added_by=by, added_at=at)  # fmt: skip


def add_task(conn: Any, tenant: uuid.UUID, project: uuid.UUID, owner: uuid.UUID, at: datetime,
             **changes: Any) -> uuid.UUID:  # fmt: skip
    item = uuid.uuid4()
    title, request = (
        keyring.encrypt_field(conn, tenant, f"work.tasks.{c}", item, text)
        for c, text in (("title", "مهمة تجريبية"), ("request", "نص الطلب"))
    )
    row(conn, "tasks", **{
        "tenant_id": tenant, "id": item, "project_id": project, "title_enc": title,
        "request_enc": request, "owner_id": owner, "executor_kind": "human",
        "executor_user_id": owner, "created_by": owner, "created_at": at,
        "updated_at": at} | changes)  # fmt: skip
    return item


def link(conn: Any, tenant: uuid.UUID, project: uuid.UUID, task: uuid.UUID, on: uuid.UUID,
         by: uuid.UUID, at: datetime) -> None:  # fmt: skip
    row(conn, "task_dependencies", tenant_id=tenant, project_id=project, task_id=task,
        depends_on_id=on, created_by=by, created_at=at)  # fmt: skip


def move(conn: Any, task: uuid.UUID, to: str, by: uuid.UUID, at: datetime) -> None:
    who, when = ("closed_by", "closed_at") if to in CLOSED else ("assigned_by", "assigned_at")
    conn.execute(
        sql.SQL("UPDATE work.tasks SET status = %s, {} = %s, {} = %s WHERE id = %s").format(
            sql.Identifier(who), sql.Identifier(when)
        ),
        (to, by, at, task),
    )


def archive(conn: Any, project: uuid.UUID, by: uuid.UUID, at: datetime) -> None:
    conn.execute(
        "UPDATE work.projects SET status = 'archived', archived_by = %s, archived_at = %s"
        " WHERE id = %s",
        (by, at, project),
    )


def add_run(conn: Any, tenant: uuid.UUID, project: uuid.UUID, task: uuid.UUID, user: uuid.UUID,
            at: datetime, snapshot: uuid.UUID | None = None, needs: tuple[str, str] = ("L2", "L2"),
            **changes: Any) -> uuid.UUID:  # fmt: skip
    """تشغيل قائم بخطوتين لمهمة مكلّف بها وكيل، ولقطته جديدة إن لم تُمرر."""
    if snapshot is None:
        snapshot = uuid.uuid4()
        text = f'{{"definition": {{"name_ar": "{snapshot}"}}}}'
        row(conn, "agent_snapshots", tenant_id=tenant, id=snapshot, created_at=at,
            sha256=sha256(text.encode()).hexdigest(),
            document_enc=keyring.encrypt_field(conn, tenant, "work.agent_snapshots.document",
                                               snapshot, text))  # fmt: skip
    item = uuid.uuid4()
    row(conn, "runs", **{
        "tenant_id": tenant, "id": item, "project_id": project, "task_id": task,
        "request_id": uuid.uuid4(), "snapshot_id": snapshot, "agent_kind": "registered",
        "agent_id": uuid.uuid4(), "agent_revision": 1, "pipeline_name": "sample",
        "pipeline_version": "1.0.0", "pipeline_sha256": "0" * 64, "autonomy_requested": "L2",
        "autonomy_effective": "L2", "started_by": user, "started_at": at} | changes)  # fmt: skip
    for position, name in enumerate(("read", "write"), 1):
        row(conn, "steps", tenant_id=tenant, id=uuid.uuid4(), run_id=item, position=position,
            name=name, kind="deterministic", needs=needs[position - 1])  # fmt: skip
    return item


def add_artifact(conn: Any, tenant: uuid.UUID, run: uuid.UUID, at: datetime) -> uuid.UUID:
    """مخرج بنسخة واحدة من كتلة واحدة، تكتبه الخطوة الجارية."""
    item = uuid.uuid4()
    row(conn, "artifacts", tenant_id=tenant, id=item, run_id=run, created_at=at)
    add_version(conn, tenant, run, item, 1, [add_block(conn, tenant, item)], at)
    return item


def add_block(conn: Any, tenant: uuid.UUID, artifact: uuid.UUID, text: str = "نص الكتلة",
              block: uuid.UUID | None = None, **changes: Any) -> dict[str, str]:  # fmt: skip
    """محتوى كتلة، ومرجعه كما تذكره النسخة."""
    item, block, sha = uuid.uuid4(), block or uuid.uuid4(), sha256(text.encode()).hexdigest()
    row(conn, "artifact_blocks", **{
        "tenant_id": tenant, "artifact_id": artifact, "block_id": block, "sha256": sha,
        "id": item, "type": "paragraph", "content_enc": keyring.encrypt_field(
            conn, tenant, "work.artifact_blocks.content", item, text)} | changes)  # fmt: skip
    return {"id": str(block), "sha256": sha}


def add_version(conn: Any, tenant: uuid.UUID, run: uuid.UUID, artifact: uuid.UUID, number: int,
                blocks: list[dict[str, str]], at: datetime, **changes: Any) -> None:  # fmt: skip
    [step] = conn.execute("SELECT id FROM work.steps WHERE run_id = %s AND status = 'pending'"
                          " ORDER BY position LIMIT 1", (run,)).fetchone()  # fmt: skip
    item = uuid.uuid4()
    row(conn, "artifact_versions", **{
        "tenant_id": tenant, "artifact_id": artifact, "version": number, "id": item,
        "step_id": step, "sha256": sha256(str(blocks).encode()).hexdigest(),
        "blocks": Jsonb(blocks), "created_at": at, "title_enc": keyring.encrypt_field(
            conn, tenant, "work.artifact_versions.title", item, "عنوان")} | changes)  # fmt: skip


def end_step(conn: Any, tenant: uuid.UUID, run: uuid.UUID, position: int, at: datetime) -> None:
    [step] = conn.execute("SELECT id FROM work.steps WHERE run_id = %s AND position = %s",
                          (run, position)).fetchone()  # fmt: skip
    blob = keyring.encrypt_field(conn, tenant, "work.steps.output", step, '{"note": "ناتج"}')
    conn.execute("UPDATE work.steps SET status = 'succeeded', attempt = 1, started_at = %s,"
                 " finished_at = %s, output_enc = %s WHERE id = %s",
                 (at, at, blob, step))  # fmt: skip


def end_run(conn: Any, run: uuid.UUID, at: datetime, status: str = "succeeded",
            reason: str | None = None) -> None:  # fmt: skip
    conn.execute("UPDATE work.runs SET status = %s, reason = %s, finished_at = %s WHERE id = %s",
                 (status, reason, at, run))  # fmt: skip


@dataclass(frozen=True)
class Seeded:
    id: uuid.UUID
    tasks: tuple[uuid.UUID, uuid.UUID]


def seed_project(database: Any, tenant: uuid.UUID, owner: uuid.UUID, at: datetime,
                 archived: bool = True) -> Seeded:  # fmt: skip
    """مشروع بمهمتين ملغاتين بينهما تبعية ومصدر واحد وتشغيل منتهٍ بمخرج لأولاهما،
    مؤرشف في ``at`` إلا إن طُلب غيره."""
    with database.app_scope(tenant) as conn:
        project = add_project(conn, tenant, owner, at)
        agent = {"executor_kind": "agent", "executor_user_id": None,
                 "executor_agent_id": uuid.uuid4()}  # fmt: skip
        first = add_task(conn, tenant, project, owner, at, **agent)
        second = add_task(conn, tenant, project, owner, at)
        link(conn, tenant, project, second, first, owner, at)
        move(conn, first, "assigned", owner, at)
        run = add_run(conn, tenant, project, first, owner, at)
        add_artifact(conn, tenant, run, at)
        for position in (1, 2):
            end_step(conn, tenant, run, position, at)
        end_run(conn, run, at)
        folder = str(uuid.uuid4())  # لا معرّف المشروع: ذكره في حقل مشفر استشهاد يبقيه
        source = sources.insert(conn, tenant, "مصدر", "documents", folder, "إقرار", owner, at)
        row(conn, "project_sources", tenant_id=tenant, project_id=project, source_id=source,
            added_by=owner, added_at=at)  # fmt: skip
    if archived:
        with database.app_scope(tenant) as conn:
            for task in (first, second):
                move(conn, task, "cancelled", owner, at)
            archive(conn, project, owner, at)
    return Seeded(project, (first, second))
