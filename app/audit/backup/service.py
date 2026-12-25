"""إنشاء النسخة وفحصها واستعادتها (C12، T-213؛ ADR-005، DS-11.R014، A10).

**النسخ** لقطة واحدة للقاعدة كلها (``REPEATABLE READ``) بلا إيقاف المنصة، ومعها ملفات الأدلة التي
تشير إليها اللقطة. تُكتب مشفرة مباشرة: لا نص صريح على القرص. وتُقرأ من جديد كاملة قبل أن تأخذ
اسمها النهائي، فلا يبقى ملف نصف مكتوب باسم نسخة.

**الاستعادة** إلى قاعدة فارغة ومجلد فارغ، ولا خيار يسمح بغيرهما. يُفتح الملف كله أولاً ويُتحقق منه، ثم:
الهجرات نفسها، فالبيانات، فالفحص، في معاملة واحدة. أي فشل يعيد القاعدة فارغة.

بعد البيانات المستعادة تُنهى كل جلسات الدخول: جلسة أُلغيت بعد أخذ النسخة تعود فيها فعالة.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from collections import Counter
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, BinaryIO
from uuid import UUID, uuid4

from psycopg import sql

from app.audit.backup import archive as ar
from app.audit.backup import state
from app.audit.backup.archive import BackupError
from app.audit.log import Actor, append
from app.shared import migrate
from app.shared.config import Setting
from app.shared.contracts import load_schema
from app.shared.crypto import CryptoError, KeyProvider
from app.shared.db import DbSettings
from app.shared.tenancy import Connection, tenant_scope

SUFFIX = ".mbak"
CREATED, RESTORED = "backup.created", "backup.restored"
ACTOR = Actor(type="system", id="audit.backup")
STAGING = ".restoring"
_FILES = "SELECT DISTINCT tenant_id, sha256 FROM integration.imported_files ORDER BY 1, 2"
_END_SESSIONS = (
    "UPDATE identity.sessions SET revoked_at = %s, revoked_reason = 'backup_restored'"
    " WHERE revoked_at IS NULL RETURNING tenant_id"
)


@dataclass(frozen=True)
class Report:
    backup_id: UUID
    created_at: datetime
    size_bytes: int
    manifest: dict[str, Any]
    path: Path
    audited: bool = False
    sessions_ended: int = 0

    @property
    def rows(self) -> int:
        return sum(rows for rows, _ in self.manifest["tables"].values())

    @property
    def migration(self) -> str:
        return str(self.manifest["migrations"][-1][0])

    @property
    def warnings(self) -> list[str]:
        """ما ينقص النسخة أو كان مختلاً في أصلها."""
        files = self.manifest["files"]
        found = state.warnings(self.manifest["facts"])
        for name, label in (
            ("missing", "ملفات غير موجودة في المخزن"),
            ("damaged", "ملفات لا تُفتح"),
        ):
            if files[name]:
                found.append(f"{label}: {len(files[name])}")
        return found


def wired(action: str) -> bool:
    return action in load_schema("audit-event")["properties"]["action"]["enum"]


def _audit(conn: Connection, action: str, now: datetime,
           ended: Mapping[UUID, int] | None = None, **details: object) -> bool:  # fmt: skip
    """حدث في سلسلة كل جهة. ``False`` إن لم يُضم الحدث إلى العقد بعد.

    النسخة للخادم كله، فلا يحمل الحدث عدداً يجمع الجهات: ``ended`` جلسات كل جهة وحدها."""
    if not wired(action):
        return False
    for tenant_id in state.tenants(conn):
        own = {} if ended is None else {"sessions_ended": ended.get(tenant_id, 0)}
        with tenant_scope(conn, tenant_id):
            append(conn, tenant_id=tenant_id, actor=ACTOR, action=action, resource_type="backup",
                   resource_id=str(details["backup_id"]), details={**details, **own},
                   now=now)  # fmt: skip
    return True


# --- النسخ ---


def _file_state(conn: Connection, root: Path, provider: KeyProvider, tenant_id: UUID,
                sha256: str) -> str | None:  # fmt: skip
    """``None`` إن كان الملف موجوداً ويُفتح، وإلا ``missing`` أو ``damaged``."""
    from app.integration.api import FileStore, ImportedFileNotFound  # يستورد app.audit.api

    try:
        FileStore(root, provider).get(conn, tenant_id, sha256)
    except ImportedFileNotFound:
        return "missing"
    except CryptoError:
        return "damaged"
    return None


def _relative(tenant_id: str, sha256: str) -> Path:
    return Path(tenant_id) / sha256[:2] / sha256


def _write_files(conn: Connection, out: ar.Writer, root: Path | None,
                 provider: KeyProvider) -> dict[str, Any]:  # fmt: skip
    found: dict[str, Any] = {"count": 0, "bytes": 0, "missing": [], "damaged": []}
    rows = conn.execute(_FILES).fetchall()
    if rows and root is None:
        raise BackupError("files_missing", "في القاعدة ملفات أدلة، ومجلد الملفات غير محدد")
    for tenant_id, sha256 in rows:
        assert root is not None  # noqa: S101 - فُحص أعلاه
        problem = _file_state(conn, root, provider, tenant_id, sha256)
        if problem is not None:
            found[problem].append([str(tenant_id), sha256])
        if problem == "missing":
            continue
        path = root / _relative(str(tenant_id), sha256)
        size = path.stat().st_size
        out.json(ar.FILE, {"tenant_id": str(tenant_id), "sha256": sha256, "size": size})
        with path.open("rb") as handle:
            while data := handle.read(ar.CHUNK_BYTES):
                out.record(ar.CONTENT, data)
        found["count"] += 1
        found["bytes"] += size
    return found


def _write_table(conn: Connection, out: ar.Writer, table: state.Table) -> list[Any]:
    out.json(ar.TABLE, {"table": table.full})
    found, buffer = state.RowDigest(), bytearray()
    for data in state.copy_out(conn, table):
        found.feed(data)
        buffer += data
        while len(buffer) >= ar.CHUNK_BYTES:
            out.record(ar.ROWS, bytes(buffer[: ar.CHUNK_BYTES]))
            del buffer[: ar.CHUNK_BYTES]
    if buffer:
        out.record(ar.ROWS, bytes(buffer))
    return found.result


def _snapshot(conn: Connection, out: ar.Writer, root: Path | None, provider: KeyProvider) -> None:
    state.fixed_formats(conn)
    found = state.tables(conn)
    rows = {t.full: _write_table(conn, out, t) for t in found}
    out.manifest({
        "migrations": [list(r) for r in conn.execute(
            "SELECT version, checksum FROM public.schema_migrations ORDER BY version").fetchall()],
        "schema": {t.full: [t.isolated, *t.definition] for t in found},
        "files": _write_files(conn, out, root, provider),
        "facts": state.inspect(conn, found, provider),
        "tables": rows, "sequences": state.sequences(conn),
    })  # fmt: skip


def create(db: DbSettings, directory: Path, files: Path | None, provider: KeyProvider,
           now: datetime) -> Report:  # fmt: skip
    """نسخة كاملة في ``directory``. الملف يأخذ اسمه بعد أن يُقرأ كاملاً ويثبت."""
    backup_id = uuid4()
    final = directory / f"mansati-{now:%Y%m%dT%H%M%SZ}-{backup_id.hex[:8]}{SUFFIX}"
    partial = final.with_suffix(".partial")
    descriptor = os.open(partial, os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0),
                         0o600)  # fmt: skip
    try:
        with os.fdopen(descriptor, "w+b") as handle, db.connect() as conn:
            with conn.transaction():
                conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
                _snapshot(conn, ar.Writer(handle, provider, backup_id, now), files, provider)
            handle.flush()
            os.fsync(handle.fileno())
            report = check(handle, final, provider)
        os.replace(partial, final)
    finally:
        partial.unlink(missing_ok=True)
    with db.connect() as conn, conn.transaction():
        audited = _audit(conn, CREATED, now, backup_id=str(backup_id), sha256=_sha256(final),
                         migration=report.migration)  # fmt: skip
    return Report(**{**vars(report), "audited": audited})


def _sha256(path: Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


# --- الفحص ---


def _parts(handle: BinaryIO, provider: KeyProvider) -> Iterator[tuple[bytes, Any]]:
    """السجلات بحمولاتها مفكوكة: ``TABLE`` و ``FILE`` و ``MANIFEST`` قواميس، وغيرها بايتات."""
    held = bytearray()
    for kind, payload in ar.records(handle, provider):
        if kind == ar.MANIFEST_PART:
            held += payload
        elif kind == ar.MANIFEST:
            yield kind, json.loads(held + payload)
        else:
            yield kind, json.loads(payload) if kind in (ar.TABLE, ar.FILE) else payload


def check(handle: BinaryIO, path: Path, provider: KeyProvider) -> Report:
    """يفتح كل سجل ويطابق أعداد البيان وبصماته، بلا قاعدة وبلا كتابة."""
    handle.seek(0)
    header, _ = ar.read_header(handle)
    tables: dict[str, state.RowDigest] = {}
    current, manifest, files = state.RowDigest(), None, 0
    for kind, value in _parts(handle, provider):
        if kind == ar.TABLE:
            current = tables[value["table"]] = state.RowDigest()
        elif kind == ar.ROWS:
            current.feed(value)
        elif kind == ar.FILE:
            files += 1
        elif kind == ar.MANIFEST:
            manifest = value
    if manifest is None or files != manifest["files"]["count"] or manifest["tables"] != {
        name: found.result for name, found in tables.items()}:  # fmt: skip
        raise ar.damaged()
    return Report(header.backup_id, header.created_at, os.fstat(handle.fileno()).st_size, manifest,
                  path)  # fmt: skip


def _dated(directory: Path, provider: KeyProvider) -> tuple[list[tuple[Path, ar.Header]], int]:
    """النسخ من الأقدم إلى الأحدث، وعدد ما لا يُفتح. الوقت من ترويسة أثبتها فتح أول سجل، لا من اسم
    الملف. فحص سريع؛ سلامة الملف كله لـ ``check``."""
    found, unreadable = [], 0
    for path in directory.glob(f"*{SUFFIX}"):
        with path.open("rb") as handle:
            try:
                header, _ = ar.read_header(handle)
                next(ar.records(handle, provider))
            except BackupError:
                unreadable += 1
            else:
                found.append((path, header))
    return sorted(found, key=lambda f: f[1].created_at), unreadable


def newest(directory: Path, provider: KeyProvider) -> tuple[ar.Header | None, int]:
    """أحدث نسخة في المجلد، وعدد ما لا يُفتح فيه."""
    found, unreadable = _dated(directory, provider)
    return (found[-1][1] if found else None), unreadable


@dataclass(frozen=True)
class Pruned:
    expired: int
    deleted: int
    kept_newest: bool
    unreadable: int
    refusal: str | None


def prune(directory: Path, provider: KeyProvider, days: Setting, now: datetime, *, apply: bool,
          held: Callable[[], bool]) -> Pruned:  # fmt: skip
    """النسخ التي مضت مدتها. ``apply`` يحذفها، ولا يحذف شيئاً ما لم تكن المدة قراراً مسجلاً في
    الإعداد، أو مع حجز قانوني قائم لأي جهة: قد تكون النسخة آخر أثر لما حُذف قبله.

    أحدث نسخة تبقى دائماً، وتُفحص كاملة قبل حذف ما هو أقدم منها. وما لا يُفتح لا يُحذف ولا يُحسب."""
    found, unreadable = _dated(directory, provider)
    limit = now - timedelta(days=days.value)
    expired = [path for path, header in found if header.created_at < limit]
    newest_too = bool(found) and found[-1][0] in expired
    if newest_too:
        expired.remove(found[-1][0])
    refusal = None
    if days.status != "قرار":
        refusal = "مدة النسخ ليست قراراً مسجلاً بعد"
    elif apply and expired and held():
        refusal = "حجز قانوني قائم"
    if apply and expired and refusal is None:
        with found[-1][0].open("rb") as handle:
            check(handle, found[-1][0], provider)
        for path in expired:
            path.unlink()
    deleted = len(expired) if apply and refusal is None else 0
    return Pruned(len(expired), deleted, newest_too, unreadable, refusal)


def any_hold(db: DbSettings) -> bool:
    with db.connect() as conn:
        query = "SELECT EXISTS (SELECT 1 FROM audit.retention_holds WHERE released_at IS NULL)"
        row = conn.execute(query).fetchone()
    return row is None or bool(row[0])


# --- الاستعادة ---


def _migrations(manifest: dict[str, Any]) -> list[migrate.Migration]:
    known = migrate.discover()[: len(manifest["migrations"])]
    if [[m.version, m.checksum] for m in known] != manifest["migrations"]:
        raise BackupError("migrations", "النسخة من إصدار لا يعرف هذا الكود هجراته؛ استعد بإصدارها")
    return known


def _load(conn: Connection, handle: BinaryIO, provider: KeyProvider, tables: list[state.Table],
          staging: Path) -> None:  # fmt: skip
    """يكتب الصفوف والملفات. المشغلات والمفاتيح الأجنبية موقوفة: الصفوف كما كانت في أصل سليم."""
    by_name = {t.full: t for t in tables}
    conn.execute("SET LOCAL session_replication_role = replica")
    names = sql.SQL(", ").join(t.identifier for t in tables)
    conn.execute(sql.SQL("TRUNCATE {}").format(names))  # صفوف أدرجتها الهجرات نفسها
    parts = _parts(handle, provider)
    kind, value = next(parts)
    while kind == ar.TABLE:
        with conn.cursor() as cur, cur.copy(by_name[value["table"]].copy("in")) as copy:
            for kind, value in parts:  # noqa: B007, PLW2901 - أول سجل ليس صفوفاً يُعالج خارجاً
                if kind != ar.ROWS:
                    break
                copy.write(value)
    target: BinaryIO | None = None
    try:
        while True:
            if target is not None and kind != ar.CONTENT:
                target.close()
                target = None
            if kind == ar.FILE:
                path = staging / _relative(str(UUID(value["tenant_id"])), _hex(value["sha256"]))
                path.parent.mkdir(parents=True, exist_ok=True)
                target = path.open("xb")
            elif kind == ar.CONTENT and target is not None:
                target.write(value)
            elif kind == ar.MANIFEST:
                break
            kind, value = next(parts)
    finally:
        if target is not None:
            target.close()
    conn.execute("SET LOCAL session_replication_role = origin")


def _hex(value: str) -> str:
    return bytes.fromhex(value).hex()


def _verify(conn: Connection, manifest: dict[str, Any], tables: list[state.Table], staging: Path,
            provider: KeyProvider) -> None:  # fmt: skip
    """ما عاد يساوي ما أُخذ: كل صف، وكل سلسلة، وكل حقل مشفر، وكل ملف، والعزل بدور التطبيق."""
    differ = [t.full for t in tables if state.digest(conn, t) != manifest["tables"][t.full]]
    if differ:
        raise BackupError("rows_differ", f"جداول لا تطابق النسخة: {', '.join(differ)}")
    if state.inspect(conn, tables, provider) != manifest["facts"]:
        raise BackupError("facts_differ", "سلسلة التدقيق أو الحقول المشفرة لا تُقرأ كما كانت")
    open_tables = state.leaks(conn, tables)
    if open_tables:
        raise BackupError("isolation", f"العزل بين الجهات لا يعمل في: {', '.join(open_tables)}")
    found: dict[str, list[list[str]]] = {"missing": [], "damaged": []}
    for tenant_id, sha256 in conn.execute(_FILES).fetchall():
        problem = _file_state(conn, staging, provider, tenant_id, sha256)
        if problem is not None:
            found[problem].append([str(tenant_id), sha256])
    if any(found[name] != manifest["files"][name] for name in found):
        raise BackupError("files_differ", "ملفات أدلة لا تُقرأ كما كانت")


def _empty_directory(files: Path) -> None:
    if files.exists() and (not files.is_dir() or any(files.iterdir())):
        raise BackupError("files_not_empty", "مجلد الملفات ليس فارغاً؛ الاستعادة إلى مجلد جديد فقط")
    files.mkdir(parents=True, exist_ok=True)


def restore(db: DbSettings, path: Path, files: Path, provider: KeyProvider,
            now: datetime) -> Report:  # fmt: skip
    """يستعيد إلى قاعدة فارغة ومجلد فارغ. لا يكتب شيئاً قبل أن يثبت الملف كله."""
    with path.open("rb") as handle:
        report = check(handle, path, provider)
        manifest = report.manifest
        migrations = _migrations(manifest)
        with db.connect() as conn:
            if state.object_count(conn):
                raise BackupError("database_not_empty",
                                  "القاعدة ليست فارغة؛ الاستعادة إلى قاعدة جديدة فقط")  # fmt: skip
            _empty_directory(files)
            staging, moved = files / STAGING, []
            staging.mkdir()
            try:
                with conn.transaction():
                    migrate.apply(conn, migrations)
                    state.fixed_formats(conn)
                    tables = state.tables(conn)
                    if {t.full: [t.isolated, *t.definition] for t in tables} != manifest["schema"]:
                        raise BackupError("schema", "جداول النسخة تخالف ما تنشئه هجراتها")
                    _load(conn, handle, provider, tables, staging)
                    state.set_sequences(conn, manifest["sequences"])
                    _verify(conn, manifest, tables, staging, provider)
                    rows = conn.execute(_END_SESSIONS, (now,)).fetchall()
                    ended = Counter(UUID(str(r[0])) for r in rows)
                    audited = _audit(conn, RESTORED, now, ended, backup_id=str(report.backup_id),
                                     backup_created_at=report.created_at.isoformat(),
                                     migration=report.migration)  # fmt: skip
                    for item in list(staging.iterdir()):
                        moved.append(item.rename(files / item.name))
            except BaseException:
                for item in moved:
                    shutil.rmtree(item, ignore_errors=True)
                raise
            finally:
                shutil.rmtree(staging, ignore_errors=True)
            conn.execute("ANALYZE")
    return Report(**{**vars(report), "audited": audited, "sessions_ended": ended.total()})
