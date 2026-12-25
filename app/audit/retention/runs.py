"""معاينة ما مضت مدته، واعتماده من غير طالبه، ثم حذفه دفعات (C12، T-213-cont).

**ما يُحذف هو ما عُوين.** المعاينة تحفظ معرّفات العناصر وبصمتها. الاعتماد يعيد حساب المجموعة عند
الوقت نفسه ويرفض إن اختلفت. وكل دفعة تعيد الفحص في معاملتها قبل الحذف، فإن تغيّر عنصر واحد (حجز،
أو استشهاد، أو مدد جديدة) توقف التشغيل كله ولزمت معاينة جديدة.

كل دفعة مهمة في الطابور ومعاملة واحدة مع حدثها ومع إدراج التالية: سقوط العامل في وسطها لا يترك أثراً،
وعاملان لا يحذفان الدفعة نفسها. ما حُذف قبل التوقف لا يعود.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

import psycopg
from psycopg.types.json import Json
from pydantic import BaseModel, ConfigDict

from app.audit.api import DeadJob, enqueue_job, register_job
from app.audit.log import Actor
from app.audit.retention import store
from app.audit.retention.citations import mentioned
from app.audit.retention.classes import CLASSES
from app.audit.retention.store import RUN, RetentionConflict
from app.shared.config import load_defaults
from app.shared.crypto import CryptoError
from app.shared.tenancy import Connection

JOB_TYPE = "audit.retention_delete"
ACTOR = Actor(type="system", id="audit.retention")
Streams = Callable[[], Mapping[str, tuple[str, ...]]]
_streams: Streams | None = None
_RUNS = ("SELECT id, policy_version, status, as_of, counts, item_count, items_sha256, requested_by,"
         " approved_at, deleted_count, batches, stop_code, finished_at"
         " FROM audit.retention_runs")  # fmt: skip


def configure(streams: Streams | None) -> None:
    """المشتركون في الأحداث وأنواعها (``app/subscribers.py``). بلا إعداد لا يُحذف حدث."""
    global _streams
    _streams = streams


class RunPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    run_id: UUID


@dataclass(frozen=True)
class Found:
    items: list[tuple[str, UUID]]
    counts: dict[str, Any]

    @property
    def sha256(self) -> str:
        return store.digest([[name, str(item)] for name, item in self.items])


def _limit(name: str) -> int:
    return int(load_defaults()[f"retention.{name}"].value)


def _undelivered(conn: Connection, ids: list[UUID]) -> set[UUID]:
    """أحداث لم يبلغها مؤشر أحد مشتركي نوعها."""
    if _streams is None:
        return set(ids)
    waiting: set[UUID] = set()
    for name, types in _streams().items():
        waiting |= {r[0] for r in conn.execute(
            "SELECT e.id FROM audit.domain_events e WHERE e.id = ANY (%s)"
            " AND e.event_type = ANY (%s) AND e.seq > coalesce("
            "(SELECT c.position FROM audit.event_cursors c WHERE c.subscriber = %s), 0)",
            (ids, list(types), name)).fetchall()}  # fmt: skip
    return waiting


def _checked(conn: Connection, tenant_id: UUID, name: str,
             aliases: Mapping[UUID, list[UUID]]) -> dict[UUID, str]:  # fmt: skip
    """سبب بقاء ما لا تعرفه القاعدة وحدها: استشهاد، أو حدث لم يصل."""
    every = {alias: item for item, names in aliases.items() for alias in names}
    kept = {every[a]: "cited" for a in mentioned(conn, tenant_id, every, CLASSES[name].own)}
    if name == "domain_events":
        kept |= dict.fromkeys(_undelivered(conn, list(aliases)), "undelivered")
    return kept


def _collect(conn: Connection, tenant_id: UUID, periods: Mapping[str, int], as_of: datetime,
             ) -> Found:  # fmt: skip
    """الأقدم أولاً حتى حد التشغيل. الأعداد كاملة إلا الاستشهاد: يُفحص لما دخل الحد، والباقي
    ``not_examined``."""
    items: list[tuple[str, UUID]] = []
    counts: dict[str, Any] = {}
    room = _limit("max_run_items")
    for name, days in periods.items():
        due = (name, as_of - timedelta(days=days))
        kept: Counter[str] = Counter(dict(conn.execute(
            "SELECT reason, count(*) FROM audit.retention_due(%s, %s) WHERE reason IS NOT NULL"
            " GROUP BY 1", due).fetchall()))  # fmt: skip
        total = conn.execute("SELECT count(*) FROM audit.retention_due(%s, %s)"
                             " WHERE reason IS NULL", due).fetchone()  # fmt: skip
        rows = conn.execute(
            "SELECT item_id, aliases FROM audit.retention_due(%s, %s) WHERE reason IS NULL"
            " ORDER BY since, item_id LIMIT %s", (*due, room)).fetchall()  # fmt: skip
        stays = _checked(conn, tenant_id, name, dict(rows))
        if name == "evidence_unapproved":
            stays |= _family(conn, [r[0] for r in rows], stays)
        chosen = [r[0] for r in rows if r[0] not in stays]
        if name == "evidence_unapproved":
            chosen = _leaves_first(conn, chosen)
        kept.update(stays.values())
        free = 0 if total is None else int(total[0])
        counts[name] = {"days": days, "delete": len(chosen), "kept": dict(sorted(kept.items())),
                        "not_examined": free - len(rows)}  # fmt: skip
        items += [(name, item) for item in chosen]
        room -= len(chosen)
    return Found(items, counts)


def _family(conn: Connection, ids: list[UUID], stays: Mapping[UUID, str]) -> dict[UUID, str]:
    """رسالة استُشهد بأحد أطرافها تبقى كلها، ومعها رسالة قطعها حد التشغيل."""
    tree = conn.execute("SELECT item_id, root_id FROM audit.retention_tree()").fetchall()
    chosen = set(ids) - set(stays)
    whole = {root for item, root in tree if item not in chosen}
    return {item: "family_kept" for item, root in tree if root in whole and item in chosen}


def _leaves_first(conn: Connection, ids: list[UUID]) -> list[UUID]:
    """المرفق قبل أصله، فلا يسبقه أصله في دفعة أخرى."""
    query = "SELECT item_id, depth FROM audit.retention_tree() WHERE item_id = ANY (%s)"
    depth: dict[UUID, int] = dict(conn.execute(query, (ids,)).fetchall())
    return sorted(ids, key=lambda item: -depth[item])


# --- المعاينة والاعتماد ---


def view(row: tuple[Any, ...]) -> dict[str, Any]:
    return {
        "id": str(row[0]), "policy_version": row[1], "status": row[2], "as_of": row[3].isoformat(),
        "counts": row[4], "item_count": row[5], "items_sha256": row[6],
        "approved_at": None if row[8] is None else row[8].isoformat(), "deleted_count": row[9],
        "batches": row[10], "stop_code": row[11],
        "finished_at": None if row[12] is None else row[12].isoformat(),
    }  # fmt: skip


def latest(conn: Connection) -> dict[str, Any] | None:
    row = conn.execute(_RUNS + " ORDER BY order_seq DESC LIMIT 1").fetchone()
    return None if row is None else view(row)


def awaiting(conn: Connection) -> tuple[dict[str, Any], UUID] | None:
    """المعاينة التي تنتظر معتمداً، وطالبها."""
    row = conn.execute(_RUNS + " WHERE status = 'previewed'").fetchone()
    return None if row is None else (view(row), row[7])


def items(conn: Connection, run_id: UUID, after: int, limit: int) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT position, class, item_id, deleted_at FROM audit.retention_items"
        " WHERE run_id = %s AND position > %s ORDER BY position LIMIT %s",
        (run_id, after, limit)).fetchall()  # fmt: skip
    return [{"position": r[0], "class": r[1], "item_id": str(r[2]),
             "deleted_at": None if r[3] is None else r[3].isoformat()} for r in rows]  # fmt: skip


def preview(conn: Connection, tenant_id: UUID, user_id: UUID, actor: Actor,
            now: datetime) -> None:  # fmt: skip
    """يحل محل معاينة سابقة لم تُعتمد. تشغيل معتمد لم يكتمل يمنعه."""
    store.require_wired()
    store.lock(conn, tenant_id)
    policy = store.current(conn)
    if policy is None or not policy.periods:
        raise RetentionConflict("no_period", "لا مدة احتفاظ معتمدة، فلا شيء يُحذف")
    open_run = conn.execute("SELECT id, status FROM audit.retention_runs"
                            " WHERE status IN ('previewed', 'approved')").fetchone()  # fmt: skip
    if open_run is not None and open_run[1] == "approved":
        raise RetentionConflict("run_in_progress", "حذف معتمد لم يكتمل بعد")
    found = _collect(conn, tenant_id, policy.periods, now)
    if open_run is not None:
        conn.execute("UPDATE audit.retention_runs SET status = 'replaced' WHERE id = %s",
                     (open_run[0],))  # fmt: skip
    run_id, size = uuid4(), len(found.items)
    conn.execute(
        "INSERT INTO audit.retention_runs (tenant_id, id, policy_version, status, as_of, counts,"
        " item_count, items_sha256, requested_by) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (tenant_id, run_id, policy.version, "previewed" if size else "empty", now,
         Json(found.counts), size, found.sha256, user_id),
    )  # fmt: skip
    with conn.cursor() as cur:
        cur.executemany(
            "INSERT INTO audit.retention_items (tenant_id, run_id, position, class, item_id)"
            " VALUES (%s, %s, %s, %s, %s)",
            [(tenant_id, run_id, n, *item) for n, item in enumerate(found.items, 1)],
        )
    store.record(conn, tenant_id, actor, store.PREVIEWED, RUN, run_id, now,
                 policy_version=policy.version, items_sha256=found.sha256,
                 counts=_per_class(found.items))  # fmt: skip


def approve(conn: Connection, tenant_id: UUID, user_id: UUID, actor: Actor, run_id: UUID,
            items_sha256: str, now: datetime) -> bool:  # fmt: skip
    """``False``: تغيّر ما عُوين، فأُغلقت المعاينة ولم يُعتمد شيء."""
    store.require_wired()
    store.lock(conn, tenant_id)
    row = conn.execute(_RUNS + " WHERE id = %s AND status = 'previewed' FOR UPDATE",
                       (run_id,)).fetchone()  # fmt: skip
    if row is None or row[6] != items_sha256:
        raise RetentionConflict("not_awaiting", "هذه ليست المعاينة التي تنتظر الاعتماد")
    policy = store.current(conn)
    same = policy is not None and policy.version == row[1] and _collect(
        conn, tenant_id, policy.periods, row[3]).sha256 == items_sha256  # fmt: skip
    if not same:
        conn.execute("UPDATE audit.retention_runs SET status = 'changed', finished_at = %s"
                     " WHERE id = %s", (now, run_id))  # fmt: skip
        store.record(conn, tenant_id, actor, store.STOPPED, RUN, run_id, now, "denied",
                     code="preview_changed", deleted=0)  # fmt: skip
        return False
    conn.execute("UPDATE audit.retention_runs SET status = 'approved', approved_by = %s,"
                 " approved_at = %s WHERE id = %s", (user_id, now, run_id))  # fmt: skip
    store.record(conn, tenant_id, actor, store.RUN_APPROVED, RUN, run_id, now,
                 items_sha256=items_sha256, items=row[5])  # fmt: skip
    enqueue_job(conn, tenant_id, JOB_TYPE, RunPayload(run_id=run_id), now=now)
    return True


# --- الحذف ---


def _per_class(rows: list[tuple[str, UUID]]) -> dict[str, int]:
    return dict(sorted(Counter(name for name, _ in rows).items()))


def _batch(conn: Connection, run_id: UUID, size: int) -> list[tuple[str, UUID]]:
    return [(r[0], r[1]) for r in conn.execute(
        "SELECT class, item_id FROM audit.retention_items WHERE run_id = %s AND deleted_at IS NULL"
        " ORDER BY position LIMIT %s", (run_id, size)).fetchall()]  # fmt: skip


def _refusal(conn: Connection, tenant_id: UUID, batch: list[tuple[str, UUID]]) -> str | None:
    """استشهاد جديد بعد الاعتماد. الأسماء البديلة تُقرأ من الجداول نفسها كما قرأتها المعاينة."""
    for name in dict.fromkeys(n for n, _ in batch):
        ids = [i for n, i in batch if n == name]
        rows = conn.execute("SELECT item_id, aliases FROM audit.retention_due(%s, 'infinity')"
                            " WHERE item_id = ANY (%s)", (name, ids)).fetchall()  # fmt: skip
        if _checked(conn, tenant_id, name, dict(rows)):
            return "items_changed"
    return None


def _stop(conn: Connection, tenant_id: UUID, run_id: UUID, code: str, now: datetime) -> None:
    row = conn.execute(
        "UPDATE audit.retention_runs SET status = 'stopped', stop_code = %s, finished_at = %s"
        " WHERE id = %s AND status = 'approved' RETURNING deleted_count, item_count",
        (code, now, run_id)).fetchone()  # fmt: skip
    if row is not None:
        store.record(conn, tenant_id, ACTOR, store.STOPPED, RUN, run_id, now, "failure",
                     code=code, deleted=row[0], remaining=row[1] - row[0])  # fmt: skip


def delete_batch(conn: Connection, tenant_id: UUID, run_id: UUID, now: datetime) -> bool:
    """دفعة واحدة. ``True`` إن بقي بعدها ما يُحذف."""
    if not store.wired():
        raise RetentionConflict("contract_pending", "الاحتفاظ ينتظر ضم أحداث تدقيقه إلى العقد")
    store.lock(conn, tenant_id)
    row = conn.execute(_RUNS + " WHERE id = %s FOR UPDATE", (run_id,)).fetchone()
    if row is None or row[2] != "approved":
        return False
    size = _limit("batch_items")
    batch = _batch(conn, run_id, size)
    try:
        code = _refusal(conn, tenant_id, batch)
    except CryptoError:  # لا نعرف ما في الحقل، فلا نحذف
        code = "unreadable_field"
    if code is None:
        try:
            with conn.transaction():
                found = conn.execute("SELECT audit.retention_delete(%s, %s, %s)",
                                     (run_id, size, now)).fetchone()  # fmt: skip
            code = None if found is None or found[0] == "ok" else str(found[0])
        except (psycopg.errors.ForeignKeyViolation, psycopg.errors.SerializationFailure):
            code = "items_changed"
    if code is not None:
        _stop(conn, tenant_id, run_id, code, now)
        return False
    after = conn.execute(_RUNS + " WHERE id = %s", (run_id,)).fetchone()
    assert after is not None  # noqa: S101 - الصف مقفل أعلاه
    store.record(conn, tenant_id, ACTOR, store.DELETED, RUN, run_id, now, batch=after[10],
                 counts=_per_class(batch), remaining=after[5] - after[9])  # fmt: skip
    return bool(after[2] == "approved")


def handle(ctx: Any, payload: RunPayload) -> None:
    if delete_batch(ctx.conn, ctx.tenant_id, payload.run_id, ctx.now):
        enqueue_job(ctx.conn, ctx.tenant_id, JOB_TYPE, payload, now=ctx.now)


def dead(job: DeadJob) -> None:
    """مهمة ماتت: يتوقف التشغيل بدل أن يبقى «جارياً»."""
    run_id = job.payload.get("run_id")
    if store.wired() and run_id is not None:
        _stop(job.conn, job.tenant_id, UUID(str(run_id)), "job_failed", job.now)


register_job(JOB_TYPE, RunPayload, handle, max_attempts=5, job_class="retention", on_dead=dead)
