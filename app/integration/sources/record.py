"""جدولا المصادر والجرد تحت RLS (migrations/0077، T-410).

الاسم والمجلد ومسار كل ملف مشفرة بمفتاح بيانات الجهة، والمطابقة ببصمة المسار بمفتاح مشتق منه.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

import psycopg

from app.integration.port import ConnectorError
from app.integration.sources.folder import RelPath, raw, shown
from app.shared.crypto import KeyProvider, key_provider
from app.shared.keyring import data_key, decrypt_field, encrypt_field, mac, mac_key, open_field
from app.shared.tenancy import Connection

NAME, FOLDER, CURSOR = ("integration.sources.name", "integration.sources.folder",
                        "integration.sources.scan_cursor")  # fmt: skip
PATH = "integration.source_items.path"
BUSY = ("queued", "running")
_SOURCE = """
SELECT id, name_enc, root, folder_enc, declaration_ar, declared_by, declared_at, scan_no,
       scan_status, scan_code, scan_found, scan_cursor_enc, scan_started_at, scan_finished_at
  FROM integration.sources WHERE id = %s
"""
_UNSEEN = """
SELECT id, path_enc FROM integration.source_items
 WHERE source_id = %s AND superseded_at IS NULL AND missing_at IS NULL AND last_seen_scan < %s
"""
_CLOSED = """
SELECT id, path_enc, reason FROM integration.source_items
 WHERE source_id = %s AND superseded_at IS NULL AND missing_at IS NULL AND last_seen_scan = %s
   AND state = 'unreadable'
"""
_STORED = """
SELECT coalesce(sum(size_bytes), 0) FROM (
    SELECT DISTINCT f.sha256, f.size_bytes FROM integration.source_items i
      JOIN integration.imported_files f ON f.tenant_id = i.tenant_id AND f.id = i.file_id
     WHERE i.source_id = %s) kept
"""
# الأرشيف المفتوح حاوية لا ملف: لا يُعد هنا ولا في التغطية (0084).
_COUNTS = """
SELECT s.scan_no, s.scan_found, i.state, i.reason, count(i.id) FROM integration.sources s
  LEFT JOIN integration.source_items i ON i.source_id = s.id AND i.superseded_at IS NULL
       AND i.missing_at IS NULL AND i.last_seen_scan = s.scan_no AND i.state <> 'opened'
 WHERE s.id = %s GROUP BY 1, 2, 3, 4 ORDER BY 3, 4
"""


class SourceNotFound(ConnectorError):  # noqa: N818 - اسم الحالة
    """لا مصدر بهذا المعرّف للجهة (أو هو لغيرها؛ RLS لا يفرّق بينهما)."""


@dataclass(frozen=True)
class Source:
    id: UUID
    name: str
    root: str
    folder: str
    declaration_ar: str
    declared_by: UUID
    declared_at: datetime
    scan_no: int
    scan_status: str
    scan_code: str | None
    scan_found: int
    cursor: RelPath | None
    started_at: datetime | None
    finished_at: datetime | None


@dataclass(frozen=True)
class Item:
    """الصف الحالي لمسار."""

    id: UUID
    version: int
    state: str
    reason: str
    sha256: str | None
    file_id: UUID | None


def insert(conn: Connection, tenant_id: UUID, name: str, root: str, folder: str,
           declaration_ar: str, user_id: UUID, now: datetime) -> UUID | None:  # fmt: skip
    """``None``: للجهة مصدر على المجلد نفسه."""
    source_id = uuid4()
    digest = mac(mac_key(conn, tenant_id, FOLDER), folder.encode("utf-8"))
    row = conn.execute(
        "INSERT INTO integration.sources (tenant_id, id, name_enc, root, folder_enc, folder_mac,"
        " declaration_ar, declared_by, declared_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)"
        " ON CONFLICT (tenant_id, root, folder_mac) DO NOTHING RETURNING id",
        (tenant_id, source_id, encrypt_field(conn, tenant_id, NAME, source_id, name), root,
         encrypt_field(conn, tenant_id, FOLDER, source_id, folder), digest, declaration_ar,
         user_id, now),
    ).fetchone()  # fmt: skip
    return None if row is None else source_id


def load(conn: Connection, tenant_id: UUID, source_id: UUID, lock: str = "") -> Source:
    row = conn.execute(_SOURCE + lock, (source_id,)).fetchone()
    if row is None:
        raise SourceNotFound("لا مصدر بهذا المعرّف")

    def opened(column: str, blob: bytes) -> str:
        return decrypt_field(conn, tenant_id, column, source_id, blob)

    cursor = None if row[11] is None else tuple(json.loads(opened(CURSOR, row[11])))
    return Source(
        id=row[0], name=opened(NAME, row[1]), root=row[2], folder=opened(FOLDER, row[3]),
        declaration_ar=row[4], declared_by=row[5], declared_at=row[6], scan_no=row[7],
        scan_status=row[8], scan_code=row[9], scan_found=row[10], cursor=cursor,
        started_at=row[12], finished_at=row[13],
    )  # fmt: skip


def names(conn: Connection, tenant_id: UUID, ids: Sequence[UUID]) -> dict[UUID, str]:
    """اسم كل مصدر موجود للجهة من ``ids``، وحده بلا مجلده."""
    rows = conn.execute("SELECT id, name_enc FROM integration.sources WHERE id = ANY (%s)",
                        (list(ids),)).fetchall()  # fmt: skip
    key = data_key(conn, tenant_id, key_provider())
    return {r[0]: open_field(key, tenant_id, NAME, r[0], r[1]).decode("utf-8") for r in rows}


def lock(conn: Connection, tenant_id: UUID, source_id: UUID, wait_ms: int) -> Source | None:
    """ينتظر من يكتب في المصدر الآن (دفعة جرد أو نتيجة قراءة). ``None``: لم يفرغ في المهلة."""
    before = conn.execute("SELECT current_setting('lock_timeout')").fetchone()
    set_wait = "SELECT set_config('lock_timeout', %s, true)"
    try:
        with conn.transaction():
            conn.execute(set_wait, (f"{wait_ms}ms",))
            source = load(conn, tenant_id, source_id, "FOR UPDATE")
            conn.execute(set_wait, before)
            return source
    except psycopg.errors.LockNotAvailable:
        return None


def start(conn: Connection, source: Source, user_id: UUID, now: datetime) -> int:
    conn.execute(
        "UPDATE integration.sources SET scan_no = scan_no + 1, scan_status = 'queued',"
        " scan_code = NULL, scan_found = 0, scan_cursor_enc = NULL, scan_requested_by = %s,"
        " scan_started_at = %s, scan_finished_at = NULL WHERE id = %s",
        (user_id, now, source.id),
    )
    return source.scan_no + 1


def advance(conn: Connection, tenant_id: UUID, source: Source, found: int,
            cursor: RelPath | None) -> None:  # fmt: skip
    """ما أنجزته الدفعة، في معاملتها."""
    blob = None if cursor is None else encrypt_field(conn, tenant_id, CURSOR, source.id,
                                                     json.dumps(cursor))  # fmt: skip
    conn.execute(
        "UPDATE integration.sources SET scan_status = 'running', scan_found = scan_found + %s,"
        " scan_cursor_enc = coalesce(%s, scan_cursor_enc) WHERE id = %s", (found, blob, source.id)
    )  # fmt: skip


def close(conn: Connection, source_id: UUID, scan_no: int, code: str | None,
          now: datetime) -> int | None:  # fmt: skip
    """ينهي جرداً جارياً، ويعيد ما وجده. ``None``: ليس هو الجرد الجاري."""
    row = conn.execute(
        "UPDATE integration.sources SET scan_status = %s, scan_code = %s, scan_cursor_enc = NULL,"
        " scan_finished_at = %s WHERE id = %s AND scan_no = %s"
        " AND scan_status IN ('queued', 'running') RETURNING scan_found",
        ("done" if code is None else "failed", code, now, source_id, scan_no),
    ).fetchone()
    return None if row is None else int(row[0])


# --- الجرد ---


class Paths:
    """بصمات مسارات مصدر واحد وتشفيرها، بمفتاح يُفتح مرة."""

    def __init__(self, conn: Connection, tenant_id: UUID, source_id: UUID,
                 provider: KeyProvider | None = None) -> None:  # fmt: skip
        self._conn, self._tenant, self._source = conn, tenant_id, source_id
        self._mac = mac_key(conn, tenant_id, PATH, provider)
        self._key = data_key(conn, tenant_id, provider or key_provider())

    def mac(self, path: RelPath) -> str:
        # الفاصل بايت لا يقع في اسم ملف، فلا يلتبس مساران.
        return mac(self._mac, b"\x00".join((self._source.bytes, *map(raw, path))))

    def current(self, macs: Sequence[str]) -> dict[str, Item]:
        rows = self._conn.execute(
            "SELECT path_mac, id, version, state, reason, sha256, file_id"
            " FROM integration.source_items"
            " WHERE source_id = %s AND superseded_at IS NULL AND path_mac = ANY (%s)",
            (self._source, list(macs))).fetchall()  # fmt: skip
        return {r[0]: Item(*r[1:]) for r in rows}

    def open(self, item_id: UUID, blob: bytes) -> str:
        return open_field(self._key, self._tenant, PATH, item_id, blob).decode("utf-8")

    def add(self, path: RelPath, version: int, state: str, reason: str, size: int | None,
            modified: datetime | None, sha256: str | None, file_id: UUID | None, scan_no: int,
            now: datetime, label: str | None = None, parent_id: UUID | None = None,
            name_guessed: bool = False) -> UUID:  # fmt: skip
        """``label`` المسار كما يُعرض، و ``path`` هويته: يختلفان لما في أرشيف وحده."""
        item_id = uuid4()
        self._conn.execute(
            "INSERT INTO integration.source_items (tenant_id, id, source_id, path_enc, path_mac,"
            " version, state, reason, size_bytes, modified_at, sha256, file_id, last_seen_scan,"
            " updated_at, parent_id, name_guessed) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s,"
            " %s, %s, %s, %s, %s, %s)",
            (self._tenant, item_id, self._source,
             encrypt_field(self._conn, self._tenant, PATH, item_id, label or shown(path)),
             self.mac(path),
             version, state, reason, size, modified, sha256, file_id, scan_no, now,
             parent_id, name_guessed),
        )  # fmt: skip
        return item_id

    def barred(self, path: RelPath) -> tuple[str, str] | None:
        """حالة ملف استبعده شخص وسببه من آخر جرد، و ``None`` لغيره. الأرشيف المستبعد لا يُفتح."""
        row = self._conn.execute(
            "SELECT i.state, i.reason FROM integration.source_items i"
            " JOIN integration.file_processing p ON p.id = i.id AND p.decision = 'excluded'"
            " WHERE i.source_id = %s AND i.superseded_at IS NULL AND i.path_mac = %s"
            " AND i.state IN ('rejected', 'unreadable', 'refused')",
            (self._source, self.mac(path))).fetchone()  # fmt: skip
        return None if row is None else (row[0], row[1])


class Room:
    """ما بقي من حد حفظ المصدر. المحتوى المتطابق يُحفظ مرة فيُعد مرة، والنسخ القديمة تُعد لأنها ما
    زالت محفوظة. ومرفقات الرسالة لا تزيد: حجمها ضمن حجم الرسالة."""

    def __init__(self, conn: Connection, source_id: UUID, limit: int) -> None:
        self._conn, self._source = conn, source_id
        row = conn.execute(_STORED, (source_id,)).fetchone()
        self._left = limit - int(row[0] if row else 0)

    def _held(self, sha256: str | None) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM integration.source_items WHERE source_id = %s AND sha256 = %s"
            " AND file_id IS NOT NULL LIMIT 1", (self._source, sha256)).fetchone()  # fmt: skip
        return row is not None

    def takes(self, sha256: str | None, size: int) -> bool:
        return size <= self._left or self._held(sha256)

    def add(self, sha256: str | None, size: int) -> None:
        """قبل كتابة صف الملف."""
        if not self._held(sha256):
            self._left -= size


def update(conn: Connection, item_id: UUID, state: str, reason: str, size: int | None,
           modified: datetime | None, sha256: str | None, file_id: UUID | None, scan_no: int,
           now: datetime, parent_id: UUID | None = None) -> None:  # fmt: skip
    conn.execute(
        "UPDATE integration.source_items SET state = %s, reason = %s, size_bytes = %s,"
        " modified_at = %s, sha256 = %s, file_id = %s, last_seen_scan = %s, missing_at = NULL,"
        " updated_at = %s, parent_id = %s WHERE id = %s",
        (state, reason, size, modified, sha256, file_id, scan_no, now, parent_id, item_id),
    )


def supersede(conn: Connection, item_id: UUID, now: datetime) -> None:
    conn.execute("UPDATE integration.source_items SET superseded_at = %s, updated_at = %s"
                 " WHERE id = %s", (now, now, item_id))  # fmt: skip


def unseen(conn: Connection, paths: Paths, source_id: UUID, scan_no: int) -> list[tuple[UUID, str]]:
    """الحاضر من قبل ولم يره هذا الجرد، بمساره."""
    rows = conn.execute(_UNSEEN, (source_id, scan_no)).fetchall()
    return [(r[0], paths.open(r[0], r[1])) for r in rows]


def closed(conn: Connection, paths: Paths, source_id: UUID,
           scan_no: int) -> list[tuple[str, str]]:  # fmt: skip
    """ما وجده هذا الجرد ولم يستطع فتحه، بسببه: مجلد أو أرشيف أو ملف."""
    rows = conn.execute(_CLOSED, (source_id, scan_no)).fetchall()
    return [(paths.open(r[0], r[1]), r[2]) for r in rows]


def unreachable(conn: Connection, ids: Sequence[UUID], reason: str, scan_no: int,
                now: datetime) -> None:  # fmt: skip
    conn.execute(
        "UPDATE integration.source_items SET state = 'unreadable', reason = %s,"
        " last_seen_scan = %s, updated_at = %s WHERE id = ANY (%s)",
        (reason, scan_no, now, list(ids)),
    )


def missing(conn: Connection, ids: Sequence[UUID], now: datetime) -> None:
    conn.execute("UPDATE integration.source_items SET missing_at = %s, updated_at = %s"
                 " WHERE id = ANY (%s)", (now, now, list(ids)))  # fmt: skip


def counts(conn: Connection, source_id: UUID) -> tuple[int, dict[str, dict[str, int]]]:
    """ما عدّه آخر جرد أثناء سيره، وعدد كل سبب في كل حالة من الصفوف. من استعلام واحد، فلا تقع دفعة
    بين العددين."""
    states: dict[str, dict[str, int]] = {}
    rows = conn.execute(_COUNTS, (source_id,)).fetchall()
    for _, _, state, reason, total in rows:
        if state is not None:
            states.setdefault(state, {})[reason] = total
    return (int(rows[0][1]) if rows else 0), states


def absent(conn: Connection, source_id: UUID) -> int:
    row = conn.execute("SELECT count(*) FROM integration.source_items WHERE source_id = %s"
                       " AND superseded_at IS NULL AND missing_at IS NOT NULL"
                       " AND state <> 'opened'", (source_id,)).fetchone()  # fmt: skip
    return int(row[0]) if row else 0


def archives(conn: Connection, source_id: UUID) -> int:
    """الأرشيفات المفتوحة الموجودة الآن. ما فيها معدود، وهي لا تُعد."""
    row = conn.execute("SELECT count(*) FROM integration.source_items WHERE source_id = %s"
                       " AND superseded_at IS NULL AND missing_at IS NULL AND state = 'opened'",
                       (source_id,)).fetchone()  # fmt: skip
    return int(row[0]) if row else 0


def page(conn: Connection, paths: Paths, source_id: UUID, after: int,
         limit: int) -> list[dict[str, Any]]:  # fmt: skip
    rows = conn.execute(
        "SELECT seq, id, path_enc, version, state, reason, size_bytes, modified_at, sha256,"
        " file_id, last_seen_scan, missing_at, parent_id, name_guessed"
        " FROM integration.source_items WHERE source_id = %s"
        " AND superseded_at IS NULL AND seq > %s ORDER BY seq LIMIT %s",
        (source_id, after, limit)).fetchall()  # fmt: skip
    return [{
        "seq": r[0], "id": str(r[1]), "path": paths.open(r[1], r[2]), "version": r[3],
        "state": r[4], "reason": r[5], "size_bytes": r[6],
        "modified_at": None if r[7] is None else r[7].isoformat(), "sha256": r[8],
        "file_id": None if r[9] is None else str(r[9]), "last_seen_scan": r[10],
        "missing_at": None if r[11] is None else r[11].isoformat(),
        "parent_id": None if r[12] is None else str(r[12]), "name_guessed": r[13],
    } for r in rows]  # fmt: skip
