"""التقاط حالة الطابور عند فشل اختبار مهام (Q-191، Q-207؛ T-026b).

يُستدعى من ``pytest_runtest_makereport`` في ``tests/integration/conftest.py`` لكل اختبار فاشل في
وحدات ``test_jobs_*``، ويُلحق بتقرير الفشل ثلاثة أقسام:

1. صفوف ``audit.jobs``: النوع والحالة و ``locked_by`` والموعد والإيجار والمحاولات وآخر خطأ.
2. ``pg_locks`` مع ``pg_stat_activity`` لقاعدة الاختبار: من يمسك قفلاً، وعلى أي جدول، وحالة
   معاملته (``idle in transaction`` مثلاً)، وآخر استعلام (مقتطع).
3. خيوط Python الحية مع آخر إطارات كل منها: خيط عامل أو كاتب تُرك يعمل بعد اختباره.

كل قراءة باتصال المالك (يتجاوز RLS)؛ فشل الالتقاط نفسه يُكتب في القسم ولا يحجب تقرير الفشل.
"""

from __future__ import annotations

import sys
import threading
import traceback
from collections.abc import Callable
from typing import Any

JOBS_SQL = (
    "SELECT job_type, status, locked_by, run_at, lease_until, attempts, max_attempts,"
    " last_error, tenant_id, id, created_at FROM audit.jobs ORDER BY run_at, created_at, id"
)
LOCKS_SQL = (
    "SELECT l.pid, l.locktype, l.relation::regclass::text, l.mode, l.granted,"
    " a.state, a.application_name, a.backend_type, a.xact_start, a.state_change,"
    " left(a.query, 160)"
    " FROM pg_locks l LEFT JOIN pg_stat_activity a ON a.pid = l.pid"
    " WHERE l.pid <> pg_backend_pid()"
    " AND (l.database = (SELECT oid FROM pg_database WHERE datname = current_database())"
    " OR l.locktype IN ('transactionid', 'virtualxid', 'tuple'))"
    " ORDER BY l.pid, l.locktype"
)
ACTIVITY_SQL = (
    "SELECT pid, usename, application_name, state, xact_start, state_change, left(query, 160)"
    " FROM pg_stat_activity WHERE datname = current_database() AND pid <> pg_backend_pid()"
    " ORDER BY pid"
)
_FRAMES = 6


def _rows(connect: Callable[[], Any], query: str) -> str:
    try:
        with connect() as conn:
            rows = conn.execute(query).fetchall()
    except Exception as exc:  # التشخيص لا يحجب تقرير الفشل الأصلي
        return f"<تعذّر الالتقاط: {type(exc).__name__}: {exc}>"
    return "\n".join(repr(tuple(row)) for row in rows) or "<لا صفوف>"


def live_threads() -> str:
    frames = sys._current_frames()  # noqa: SLF001 - التشخيص وحده
    lines = []
    for thread in threading.enumerate():
        lines.append(f"{thread.name} daemon={thread.daemon} ident={thread.ident}")
        frame = frames.get(thread.ident or -1)
        if frame is not None and thread is not threading.current_thread():
            stack = traceback.format_stack(frame)[-_FRAMES:]
            lines.extend("    " + line.rstrip().replace("\n", "\n    ") for line in stack)
    return "\n".join(lines)


def capture(connect: Callable[[], Any]) -> list[tuple[str, str]]:
    """أقسام التقرير: ``(العنوان، النص)``."""
    return [
        ("Q-207 audit.jobs", _rows(connect, JOBS_SQL)),
        ("Q-207 pg_locks + pg_stat_activity", _rows(connect, LOCKS_SQL)),
        ("Q-207 pg_stat_activity", _rows(connect, ACTIVITY_SQL)),
        ("Q-207 live Python threads", live_threads()),
    ]
