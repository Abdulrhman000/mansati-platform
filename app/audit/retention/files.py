"""محو ملفات زال آخر سجل لها (C12، T-213-cont).

حذف السجلات في العامل، ومجلد الملفات ليس مركّباً فيه. فيبقى الملف المشفر حتى يمحوه هذا الأمر، ويظهر
عدده في ``files_waiting``. لا يُقال إن الملف حُذف قبل ذلك.

ملف رُفع من جديد بالمحتوى نفسه له سجل جديد، فيبقى. ``FileStore.put`` يأخذ القفل نفسه، فلا يُمحى ملف
بين وضعه وكتابة سجله.
"""

from __future__ import annotations

from datetime import datetime
from typing import TYPE_CHECKING
from uuid import UUID

from app.audit.log import Actor
from app.audit.retention import store
from app.shared.db import DbSettings
from app.shared.tenancy import Connection, tenant_scope

if TYPE_CHECKING:
    from app.integration.api import FileStore

ACTOR = Actor(type="system", id="audit.retention")


def waiting(conn: Connection) -> int:
    row = conn.execute("SELECT count(*) FROM audit.retention_files").fetchone()
    return int(row[0]) if row else 0


def _held(conn: Connection) -> bool:
    """حجز على كل بيانات الجهة أو على فئة ملفات كلها يوقف المحو أيضاً."""
    row = conn.execute(
        "SELECT 1 FROM audit.retention_holds WHERE released_at IS NULL AND item_id IS NULL"
        " AND (class IS NULL OR class IN ('evidence_unapproved', 'source_files'))"
    ).fetchone()
    return row is not None


def _sweep(conn: Connection, files: FileStore, tenant_id: UUID, now: datetime) -> tuple[int, int]:
    from app.integration.api import file_lock  # يستورد app.audit.api

    store.lock(conn, tenant_id)
    if _held(conn):
        return 0, 0
    removed = kept = 0
    runs: set[str] = set()
    rows = conn.execute("SELECT sha256, run_id FROM audit.retention_files ORDER BY 1").fetchall()
    for sha256, run_id in rows:
        file_lock(conn, tenant_id, sha256)
        used = conn.execute("SELECT 1 FROM integration.imported_files WHERE sha256 = %s LIMIT 1",
                            (sha256,)).fetchone()  # fmt: skip
        if used is None:
            files.path(tenant_id, sha256).unlink(missing_ok=True)
            removed += 1
            runs.add(str(run_id))
        else:
            kept += 1
        conn.execute("DELETE FROM audit.retention_files WHERE sha256 = %s", (sha256,))
    if removed:
        store.record(conn, tenant_id, ACTOR, store.FILES_REMOVED, store.RUN, max(runs), now,
                     removed=removed, runs=sorted(runs))  # fmt: skip
    return removed, kept


def sweep(db: DbSettings, files: FileStore, now: datetime) -> tuple[int, int]:
    """يمحو ما ينتظر لكل جهة، ويعيد عدد ما مُحي وعدد ما بقي لأن له سجلاً جديداً. إعادته آمنة."""
    removed = kept = 0
    with db.connect() as conn:
        rows = conn.execute("SELECT * FROM audit.retention_file_tenants()").fetchall()
        for tenant_id in (UUID(str(row[0])) for row in rows):
            with tenant_scope(conn, tenant_id):
                found = _sweep(conn, files, tenant_id, now)
            removed, kept = removed + found[0], kept + found[1]
    return removed, kept
