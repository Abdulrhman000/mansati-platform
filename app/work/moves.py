"""انتقالات التشغيل، كل منها مرة وبحدث تدقيقه، ينفذها العامل بين خطوتين والإنسان من الواجهة
(T-421، T-437). المستدعي يقفل صف التشغيل، والقاعدة ترفض ما لا يجوز (``migrations/0080``)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from app.audit.api import Actor, append
from app.shared.contracts import load_schema
from app.shared.tenancy import Connection
from app.work import store

SYSTEM = Actor(type="system", id="work.runs")
ACTIONS = {"run.paused", "run.resumed", "run.wait_opened",
           "run.wait_answered", "run.wait_overdue"}  # fmt: skip


def wired() -> bool:
    """هل ضُمت عقود الإيقاف والانتظار؟"""
    return "waits" in load_schema("run")["properties"] and ACTIONS <= set(
        load_schema("audit-event")["properties"]["action"]["enum"]
    )


def audit(conn: Connection, run: store.Row, action: str, now: datetime, actor: Actor = SYSTEM,
          **details: Any) -> None:  # fmt: skip
    append(conn, tenant_id=run["tenant_id"], actor=actor, action=action, resource_type="run",
           resource_id=str(run["id"]), now=now,
           details={"task_id": str(run["task_id"]), **details})  # fmt: skip


def _asker(run: store.Row) -> dict[str, Any]:
    """من طلب الوقف، إن طُلب."""
    by = run["stop_requested_by"]
    return {} if by is None else {"requested_by": str(by)}


def _request(run: store.Row) -> store.Row:
    return {n: run[n] for n in ("stop_request", "stop_requested_by", "stop_requested_at")}


def request(conn: Connection, run: store.Row) -> None:
    """يكتب طلب الوقف على تشغيل تعمل خطوته؛ ينفذه العامل حين تنتهي."""
    store.update(conn, "runs", run["id"], _request(run))


def finish(conn: Connection, run: store.Row, reason: str | None, now: datetime) -> None:
    status = "succeeded" if reason is None else "failed"
    store.update(conn, "runs", run["id"], {"status": status, "reason": reason,
                                           "finished_at": now})  # fmt: skip
    audit(conn, run, "run.finished", now, status=status, reason=reason,
          started_by=str(run["started_by"]), **_asker(run))  # fmt: skip


def cancel(conn: Connection, run: store.Row, now: datetime, actor: Actor = SYSTEM) -> None:
    """نهاية بطلب إنسان. لا تمس خطوة: ما تم باقٍ، وما بقي ``pending`` لم يُنفذ."""
    store.update(conn, "runs", run["id"], {"status": "stopped", "reason": "cancelled",
                                           "finished_at": now, **_request(run)})  # fmt: skip
    audit(conn, run, "run.finished", now, actor, status="stopped", reason="cancelled",
          started_by=str(run["started_by"]), **_asker(run))  # fmt: skip


def pause(conn: Connection, run: store.Row, now: datetime, actor: Actor = SYSTEM) -> None:
    store.update(conn, "runs", run["id"], {"status": "waiting", "reason": "paused",
                                           **_request(run)})  # fmt: skip
    audit(conn, run, "run.paused", now, actor, **_asker(run))


def wait(conn: Connection, run: store.Row) -> None:
    """يقف حتى يجيب إنسان عن السؤال المفتوح."""
    store.update(conn, "runs", run["id"], {
        "status": "waiting", "reason": "person", "stop_request": None, "stop_requested_by": None,
        "stop_requested_at": None})  # fmt: skip


def proceed(conn: Connection, run: store.Row) -> int:
    """يعود إلى العمل ويعيد رقم دوره الجديد: مهام الأدوار السابقة لا تنفذ شيئاً بعده."""
    turn = int(run["turn"]) + 1
    store.update(conn, "runs", run["id"], {
        "status": "running", "reason": None, "turn": turn, "stop_request": None,
        "stop_requested_by": None, "stop_requested_at": None})  # fmt: skip
    return turn
