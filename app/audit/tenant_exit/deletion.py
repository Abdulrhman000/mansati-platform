"""حذف الجهة بشهادة موقعة (C12، T-213-cont؛ ADR-005، DS-11.R005، DS-12.R004). لا رجعة فيه.

أمر مشغّل بدور المالك وحده، ولا مسار HTTP يستدعيه. يرفض ما لم يكن: القرار مسجلاً، والطلب معتمداً
من شخصين، ومضت النافذة، ولا حجز قانوني قائم، والمنصة موقوفة، وتصدير مفحوص يطابق ما في القاعدة
الآن أو تنازل مكتوب.

**مرحلتان** لأن القاعدة والقرص لا تجمعهما معاملة. الأولى معاملة واحدة تحذف الصفوف ومفتاح الجهة
وتسجل العدد (``erased``)؛ بعدها لا يُفتح ملف لها ولو بقي على القرص. والثانية تمحو الملفات وتعيد عد
كل جدول ثم توقع الشهادة. إن انقطع الأمر بينهما أعده بالطلب نفسه فيكمل.

الشهادة تذكر ما عُدّ وحده، وتسمي ما بقي وما لم يُفحص.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
from psycopg import sql

from app.audit.backup.state import Table
from app.audit.chain import format_timestamp
from app.audit.export import ExportSigner
from app.audit.query import head
from app.audit.tenant_exit import catalogue, export, rules, store, verify_export
from app.commercial.api import sign
from app.shared.crypto import KeyProvider
from app.shared.db import DbSettings
from app.shared.tenancy import Connection, tenant_scope

FORMAT, FORMAT_VERSION = "mansati-deletion-certificate", 1
_OTHERS = ("SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()"
           " AND pid <> pg_backend_pid() AND backend_type = 'client backend'")  # fmt: skip
_HELD = "SELECT count(*) FROM audit.retention_holds WHERE tenant_id = %s AND released_at IS NULL"
_SUPER = "SELECT rolsuper FROM pg_roles WHERE rolname = current_user"
_KEPT_LINKS = """
SELECT DISTINCT conrelid::regclass::text, confrelid::regclass::text FROM pg_constraint
 WHERE contype = 'f' AND conrelid <> confrelid
"""
BACKUPS = ("النسخ الاحتياطية المأخوذة قبل الحذف فيها بيانات الجهة ومفتاحها مغلفاً، حتى تُحذف."
           " مدة بقائها ليست قراراً مسجلاً بعد، واستعادة إحداها تعيد الجهة")  # fmt: skip
_REMOVED = ("tables", "rows", "files", "files_absent", "bytes", "key", "erased_at")
NOT_OWNER = "دور قاعدة البيانات لا يرى كل الصفوف، فلا يثبت أنه حذفها كلها"
NOT_CHECKED = [
    "آثار الصفوف المحذوفة في صفحات قاعدة البيانات وسجل كتابتها وعلى القرص، قبل أن يُعاد استعمالها",
    "نسخ أخذها أحد خارج المنصة: تصدير سُلّم، أو ملف نُزّل، أو سجل تدقيق أُرسل إلى خادم الجهة",
    "سجلات تشغيل الخادم خارج قاعدة البيانات",
]


@dataclass(frozen=True)
class Plan:
    """ما سيُحذف وما يمنعه. العرض وحده لا يكتب شيئاً."""

    slug: str
    tables: dict[str, int]
    files: int
    bytes: int
    refusals: list[tuple[str, str]]


def _count(conn: Connection, table: Table, tenant_id: UUID) -> int:
    query = sql.SQL("SELECT count(*) FROM {} WHERE {} = %s")
    row = conn.execute(query.format(table.identifier, catalogue.owner_column(table)),
                       (tenant_id,)).fetchone()  # fmt: skip
    return int(row[0]) if row else 0


def counts(conn: Connection, tables: list[Table], tenant_id: UUID) -> dict[str, int]:
    found = {t.full: _count(conn, t, tenant_id) for t in tables}
    return {name: n for name, n in found.items() if n}


def _scalar(conn: Connection, query: str, *params: object) -> Any:
    row = conn.execute(query, params).fetchone()
    return row[0] if row else None


def folder(files: Path, tenant_id: UUID) -> Path:
    """مجلد الجهة في المخزن. رابط بدله يُرفض: محوه يتبع هدفه إلى خارج المخزن."""
    path = files / str(tenant_id)
    if path.is_symlink() or path.resolve().parent != files.resolve():
        raise store.ExitRefused("files_path", "مجلد ملفات الجهة ليس داخل المخزن مباشرة")
    return path


def _stored(files: Path, tenant_id: UUID) -> list[int]:
    return [p.stat().st_size for p in folder(files, tenant_id).rglob("*") if p.is_file()]


def _absent(conn: Connection, files: Path, tenant_id: UUID) -> int:
    """ملفات في سجلات الجهة ليست في مخزنها. غيابها كلها يعني مجلداً خاطئاً، لا جهة بلا ملفات."""
    found = conn.execute("SELECT DISTINCT sha256 FROM integration.imported_files"
                         " WHERE tenant_id = %s", (tenant_id,)).fetchall()  # fmt: skip
    root = folder(files, tenant_id)
    absent = sum(not (root / r[0][:2] / r[0]).is_file() for r in found)
    if found and absent == len(found):
        raise store.ExitRefused("files_missing", "لا ملف للجهة في هذا المجلد: قد يكون غير مخزنها")
    return absent


def _basis(conn: Connection, tenant_id: UUID, found: store.Exit, provider: KeyProvider,
           tables: list[Table]) -> dict[str, Any]:  # fmt: skip
    """التنازل، أو آخر تصدير إن طابق ما في القاعدة الآن صفاً صفاً."""
    if found.waiver_ar is not None:
        return {"kind": "waiver", "waiver_ar": found.waiver_ar}
    last = store.last_export(conn, tenant_id)
    if last is None or last.result is None:
        raise store.ExitRefused("no_export", "لا تصدير مفحوصاً ولا تنازل مكتوباً عنه")
    if not last.result["complete"]:
        raise store.ExitRefused("export_incomplete", "التصدير ناقص: أدلة أو حقول لم تُفتح")
    known, key = last.result["tables"], export.data_key(conn, tenant_id, provider)
    changed = []
    for table in (t for t in catalogue.exported(tables) if t.full not in catalogue.MOVING):
        digest, rows = hashlib.sha256(), 0
        for line in catalogue.rows(conn, table, tenant_id, key, Counter()):
            digest.update(line)
            rows += 1
        if known.get(table.full) != [rows, digest.hexdigest()]:
            changed.append(table.full)
    if changed:
        raise store.ExitRefused(
            "export_stale", f"تغيرت بيانات بعد التصدير، فيلزم تصدير جديد: {', '.join(changed[:5])}"
        )
    return {"kind": "export", "exit_id": str(last.id),
            **{k: last.result[k] for k in ("manifest_sha256", "exported_at")}}  # fmt: skip


def _refusals(conn: Connection, tenant_id: UUID, found: store.Exit, now: datetime,
              tables: list[Table]) -> list[tuple[str, str]]:  # fmt: skip
    bad = []
    window = timedelta(days=rules.current().window_days)
    assert found.approved_at is not None  # noqa: S101 - قيد الجدول
    if now < found.approved_at + window:
        bad.append(("window", f"نافذة التصدير حتى {(found.approved_at + window).isoformat()}"))
    if _scalar(conn, _HELD, tenant_id):
        bad.append(("held", "حجز قانوني قائم على بيانات الجهة"))
    if not _scalar(conn, _SUPER):
        bad.append(("role", NOT_OWNER))
    if _scalar(conn, _OTHERS):
        bad.append(("platform_running", "اتصالات أخرى بالقاعدة: أوقف api و worker أولاً"))
    gone = {t.full for t in catalogue.erased(tables)}
    links = [a for a, b in conn.execute(_KEPT_LINKS).fetchall() if a not in gone and b in gone]
    if links:
        bad.append(("kept_links", f"جدول باقٍ يشير إلى محذوف: {', '.join(links)}"))
    return bad


def _named(conn: Connection, tenant_id: UUID) -> str:
    slug = _scalar(conn, "SELECT slug FROM identity.tenants WHERE id = %s", tenant_id)
    if slug is None:
        raise store.ExitRefused("unknown_tenant", "لا جهة بهذا المعرّف")
    return str(slug)


def plan(db: DbSettings, tenant_id: UUID, exit_id: UUID, files: Path, provider: KeyProvider,
         now: datetime) -> Plan:  # fmt: skip
    with db.connect() as conn, tenant_scope(conn, tenant_id):
        slug, found = _named(conn, tenant_id), store.ready(conn, tenant_id, exit_id, store.DELETION)
        catalogue.fixed_formats(conn)
        tables = catalogue.owned(conn)
        bad = [] if found.status == "erased" else _refusals(conn, tenant_id, found, now, tables)
        if found.status != "erased":
            try:
                _absent(conn, files, tenant_id)
                _basis(conn, tenant_id, found, provider, tables)
            except store.ExitRefused as exc:
                bad.append((exc.code, exc.message))
        sizes = _stored(files, tenant_id)
        return Plan(slug, counts(conn, catalogue.erased(tables), tenant_id), len(sizes),
                    sum(sizes), bad)  # fmt: skip


def _erase(conn: Connection, tables: list[Table], tenant_id: UUID) -> dict[str, int]:
    """يحذف صفوف الجهة من كل جدول ويعيد عددها، ثم يعدها من جديد فيثبت أنها صفر.

    المشغلات موقوفة لهذه المعاملة وحدها: بعضها يمنع حذف سجل واحد، وهذا حذف الجهة كلها."""
    before = counts(conn, tables, tenant_id)
    conn.execute("SET LOCAL session_replication_role = replica")
    removed = {}
    for table in tables:
        query = sql.SQL("DELETE FROM {} WHERE {} = %s")
        done = conn.execute(query.format(table.identifier, catalogue.owner_column(table)),
                            (tenant_id,)).rowcount  # fmt: skip
        if done:
            removed[table.full] = done
    conn.execute("SET LOCAL session_replication_role = origin")
    if removed != before or counts(conn, tables, tenant_id):
        raise store.ExitRefused("count_mismatch", "ما حُذف لا يساوي ما عُدّ؛ لم يُحذف شيء")
    return removed


def _rows_phase(conn: Connection, tenant_id: UUID, exit_id: UUID, confirm: str, files: Path,
                provider: KeyProvider, now: datetime) -> None:  # fmt: skip
    if not _scalar(conn, _SUPER):
        raise store.ExitRefused("role", NOT_OWNER)
    if confirm != _named(conn, tenant_id):
        raise store.ExitRefused("not_confirmed", "اسم التأكيد لا يطابق معرّف الجهة النصي")
    found = store.ready(conn, tenant_id, exit_id, store.DELETION)
    catalogue.fixed_formats(conn)
    tables = catalogue.owned(conn)
    gone = catalogue.erased(tables)
    if found.status == "erased":  # انقطع بعد المرحلة الأولى: ما كتبه غيرنا بعدها يُحذف هنا
        if _scalar(conn, _OTHERS):
            raise store.ExitRefused("platform_running", "أوقف api و worker أولاً")
        store.erased_more(conn, tenant_id, found, _erase(conn, gone, tenant_id))
        return
    conn.execute("SET LOCAL lock_timeout = '30s'")
    conn.execute(sql.SQL("LOCK TABLE {} IN SHARE ROW EXCLUSIVE MODE").format(
        sql.SQL(", ").join(t.identifier for t in gone)))  # fmt: skip
    for code, message in _refusals(conn, tenant_id, found, now, tables):
        raise store.ExitRefused(code, message)
    absent = _absent(conn, files, tenant_id)
    basis = _basis(conn, tenant_id, found, provider, tables)
    had_key = _scalar(conn, "SELECT count(*) FROM identity.tenant_data_keys WHERE tenant_id = %s",
                      tenant_id)  # fmt: skip
    sizes = _stored(files, tenant_id)
    removed = _erase(conn, gone, tenant_id)
    result = {
        "tables": removed, "rows": sum(removed.values()), "basis": basis, "key": bool(had_key),
        "files": len(sizes), "files_absent": absent, "bytes": sum(sizes),
        "erased_at": format_timestamp(now),
    }  # fmt: skip
    store.erased(conn, tenant_id, exit_id, result, now)


def _certificate(conn: Connection, tenant_id: UUID, found: store.Exit, slug: str,
                 clock: Callable[[], datetime]) -> dict[str, Any]:  # fmt: skip
    """ما عُدّ الآن وحده. ``checked`` فحوص هذه اللحظة، لا وعد بما بعدها."""
    assert found.result is not None and found.approved_at is not None  # noqa: S101 - قيد الجدول
    tables, result = catalogue.owned(conn), found.result
    left = counts(conn, catalogue.erased(tables), tenant_id)
    if left:
        raise store.ExitRefused("rows_left", f"بقيت صفوف في: {', '.join(left)}")
    kept = counts(conn, [t for t in tables if t.full in catalogue.KEPT], tenant_id)
    top, now = head(conn, tenant_id), clock()
    if now < datetime.fromisoformat(result["erased_at"]):
        raise store.ExitRefused("clock", "ساعة الخادم رجعت إلى ما قبل الحذف؛ اضبطها ثم أعد الأمر")
    return {
        "format": FORMAT, "format_version": FORMAT_VERSION, "exit_id": str(found.id),
        "tenant": {"id": str(tenant_id), "slug": slug},
        "requested_by": str(found.requested_by), "requested_at": found.requested_at.isoformat(),
        "approved_by": str(found.approved_by), "approved_at": found.approved_at.isoformat(),
        "basis": result["basis"],
        "removed": {k: result[k] for k in _REMOVED},
        "checked": {"at": format_timestamp(now), "tables_empty": len(catalogue.erased(tables)),
                    "data_key_absent": True, "file_folder_absent": True},
        "remains": [{"what": n, "rows": kept.get(n, 0), "reason_ar": text}
                    for n, text in catalogue.KEPT.items()]
        + [{"what": "backups", "rows": None, "reason_ar": BACKUPS}],
        "audit_head": None if top is None else {"seq": top[0], "hash": top[1]},
        "not_checked": NOT_CHECKED,
    }  # fmt: skip


def run(
    db: DbSettings, tenant_id: UUID, exit_id: UUID, confirm: str, files: Path,
    provider: KeyProvider, signer: ExportSigner, clock: Callable[[], datetime],
) -> tuple[str, dict[str, Any]]:  # fmt: skip
    """ينفذ طلب حذف معتمداً ويعيد الشهادة الموقعة وحمولتها. ``db`` بدور المالك.

    ``clock`` يُقرأ مرتين: أول الحذف، وبعد إعادة العد. فوقت الفحص في الشهادة لا يسبق الفحص."""
    if not files.is_dir():  # قبل أي حذف: مجلد خاطئ يعني ملفات تبقى وشهادة تنفيها
        raise store.ExitRefused("files_missing", "مجلد ملفات المنصة غير موجود")
    try:
        with db.connect() as conn, tenant_scope(conn, tenant_id):
            _rows_phase(conn, tenant_id, exit_id, confirm, files, provider, clock())
    except psycopg.errors.LockNotAvailable as exc:
        raise store.ExitRefused("platform_running", "جدول مشغول بعمل آخر؛ لم يُحذف شيء") from exc
    path = folder(files, tenant_id)
    if path.exists():
        shutil.rmtree(path)
    if path.exists():
        raise store.ExitRefused("files_left", "بقيت ملفات للجهة؛ أعد الأمر نفسه")
    with db.connect() as conn:  # جدول المفاتيح صغير: إعادة كتابته تزيل الصف المحذوف من ملفه
        conn.execute("VACUUM FULL identity.tenant_data_keys")
        with tenant_scope(conn, tenant_id):
            found = store.ready(conn, tenant_id, exit_id, store.DELETION)
            payload = _certificate(conn, tenant_id, found, _named(conn, tenant_id), clock)
            token = sign(signer.private_key, payload, verify_export.CERTIFICATE_TYPE)
            digest = hashlib.sha256(token.encode()).hexdigest()
            store.certified(conn, tenant_id, exit_id, token, digest, payload["removed"]["files"],
                            datetime.fromisoformat(payload["checked"]["at"]))  # fmt: skip
    return token, json.loads(json.dumps(payload))
