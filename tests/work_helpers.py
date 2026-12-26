"""مشاريع ومهام مصطنعة لاختبارات T-420، بصفوف مباشرة لا بالواجهة."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from psycopg import sql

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


@dataclass(frozen=True)
class Seeded:
    id: uuid.UUID
    tasks: tuple[uuid.UUID, uuid.UUID]


def seed_project(database: Any, tenant: uuid.UUID, owner: uuid.UUID, at: datetime,
                 archived: bool = True) -> Seeded:  # fmt: skip
    """مشروع بمهمتين ملغاتين بينهما تبعية ومصدر واحد، مؤرشف في ``at`` إلا إن طُلب غيره."""
    with database.app_scope(tenant) as conn:
        project = add_project(conn, tenant, owner, at)
        first, second = (add_task(conn, tenant, project, owner, at) for _ in range(2))
        link(conn, tenant, project, second, first, owner, at)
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
