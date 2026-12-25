"""يكتب تصدير الجهة مجلداً موقعاً، ثم يفحصه بالأداة التي ستفحصه بها الجهة (C12، T-213-cont).

كله من لقطة واحدة بدور التطبيق، فعزل القاعدة نفسه يمنع صفوف جهة أخرى. يُكتب باسم مؤقت، ويأخذ
اسمه بعد أن يثبت، ويُسجَّل بعدها. ما فشل لا يبقى منه شيء على القرص.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
from collections import Counter
from collections.abc import Iterable, Iterator
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from cryptography.hazmat.primitives import serialization

from app.audit.chain import GENESIS_HASH, format_timestamp
from app.audit.export import ExportSigner, stream
from app.audit.log import _ROWS, _row_to_event
from app.audit.query import head
from app.audit.tenant_exit import catalogue, store, verify_export
from app.commercial.api import sign
from app.shared import keyring, migrate
from app.shared.crypto import CryptoError, KeyProvider
from app.shared.db import DbSettings
from app.shared.tenancy import Connection, tenant_scope

FORMAT, FORMAT_VERSION = "mansati-tenant-export", 1
GUIDE = Path(__file__).with_name("guide.md")
_TENANT = "SELECT slug, name FROM identity.tenants WHERE id = %s"


class _Folder:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.files: list[dict[str, Any]] = []

    def write(self, name: str, parts: Iterable[bytes], *, lines: bool = False) -> dict[str, Any]:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        digest, size, count = hashlib.sha256(), 0, 0
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        with os.fdopen(os.open(path, flags, 0o600), "wb") as handle:
            for data in parts:
                handle.write(data)
                digest.update(data)
                size += len(data)
                count += data.count(b"\n")
        entry: dict[str, Any] = {"path": name, "sha256": digest.hexdigest(), "bytes": size}
        if lines:
            entry["lines"] = count
        self.files.append(entry)
        return entry


def raw_key(signer: ExportSigner) -> bytes:
    return signer.private_key.public_key().public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw)  # fmt: skip


def _json(value: object) -> bytes:
    return json.dumps(value, ensure_ascii=False).encode() + b"\n"


def _evidence(conn: Connection, out: _Folder, files: Path | None, provider: KeyProvider,
              tenant_id: UUID, key: bytes | None) -> dict[str, Any]:  # fmt: skip
    """الملفات الأصلية مفكوكة، كل ملف مرة، وفهرسها بأسمائها الأصلية."""
    from app.integration.api import FileStore, ImportedFileNotFound  # يستورد app.audit.api

    found: dict[str, Any] = {"count": 0, "bytes": 0, "missing": [], "damaged": []}
    known: dict[str, dict[str, Any]] = {}
    for row_id, sha256, media_type, blob in conn.execute(
        "SELECT id, sha256, media_type, name_enc FROM integration.imported_files"
        " WHERE tenant_id = %s ORDER BY sha256, id", (tenant_id,)).fetchall():  # fmt: skip
        entry = known.setdefault(sha256, {"sha256": sha256, "media_type": media_type, "names": []})
        name = catalogue.opened(key, tenant_id, f"{catalogue.FILES}.name_enc", row_id, blob)
        if name is not None and name not in entry["names"]:
            entry["names"].append(name)
    if known and files is None:
        raise store.ExitRefused("files_missing", "للجهة ملفات أدلة، ومجلد الملفات غير محدد")
    index = []
    for sha256, entry in known.items():
        assert files is not None  # noqa: S101 - فُحص أعلاه
        try:
            data = FileStore(files, provider).get(conn, tenant_id, sha256)
        except ImportedFileNotFound:
            found["missing"].append(sha256)
            continue
        except CryptoError:
            found["damaged"].append(sha256)
            continue
        found["bytes"] += out.write(verify_export.EVIDENCE + sha256, [data])["bytes"]
        found["count"] += 1
        index.append(entry)
    out.write("evidence.jsonl", map(_json, index), lines=True)
    return found


def _audit(conn: Connection, signer: ExportSigner, tenant_id: UUID,
           now: datetime) -> Iterator[bytes]:  # fmt: skip
    top = head(conn, tenant_id)
    end = top[0] if top else 0
    with conn.cursor(name="tenant_audit") as cur:
        cur.execute(_ROWS, (tenant_id, 1, end, end))
        yield from stream((_row_to_event(r) for r in cur), signer=signer, tenant_id=tenant_id,
                          from_seq=1, to_seq=end, prev_hash=GENESIS_HASH, head=top,
                          exported_at=now)  # fmt: skip


def data_key(conn: Connection, tenant_id: UUID, provider: KeyProvider) -> bytes | None:
    return keyring.stored_keys(conn, provider).get(tenant_id)


def _write(conn: Connection, out: _Folder, files: Path | None, provider: KeyProvider,
           signer: ExportSigner, found: store.Exit, tenant_id: UUID,
           now: datetime) -> dict[str, Any]:  # fmt: skip
    catalogue.fixed_formats(conn)
    named = conn.execute(_TENANT, (tenant_id,)).fetchone()
    assert named is not None  # noqa: S101 - للطلب مفتاح أجنبي إلى الجهة
    key, unreadable = data_key(conn, tenant_id, provider), Counter[str]()
    tables = []
    for table in catalogue.exported(catalogue.owned(conn)):
        rows = catalogue.rows(conn, table, tenant_id, key, unreadable)
        entry = out.write(f"tables/{table.full}.jsonl", rows, lines=True)
        tables.append({"table": table.full, "path": entry["path"], "rows": entry["lines"],
                       "sha256": entry["sha256"]})  # fmt: skip
    evidence = _evidence(conn, out, files, provider, tenant_id, key)
    out.write(verify_export.AUDIT, _audit(conn, signer, tenant_id, now), lines=True)
    out.write("README.md", [GUIDE.read_bytes()])
    out.write("verify_export.py", [Path(verify_export.__file__).read_bytes()])
    return {
        "format": FORMAT, "format_version": FORMAT_VERSION, "exit_id": str(found.id),
        "tenant": {"id": str(tenant_id), "slug": named[0], "name": named[1]},
        "exported_at": format_timestamp(now), "migration": migrate.discover()[-1].version,
        "encrypted": False, "files": out.files, "tables": tables, "evidence": evidence,
        "unreadable_fields": dict(+unreadable),
        "left_out": [{"what": k, "reason_ar": v} for k, v in
                     (catalogue.LEFT_OUT | catalogue.WITHHELD | catalogue.OUTSIDE).items()],
    }  # fmt: skip


def _seal(folder: Path, manifest: dict[str, Any], signer: ExportSigner) -> str:
    raw = json.dumps(manifest, ensure_ascii=False, indent=1).encode()
    digest = hashlib.sha256(raw).hexdigest()
    token = sign(signer.private_key, {
        "format": FORMAT, "format_version": FORMAT_VERSION, "exit_id": manifest["exit_id"],
        "tenant_id": manifest["tenant"]["id"], "manifest_sha256": digest,
        "exported_at": manifest["exported_at"]}, verify_export.EXPORT_TYPE)  # fmt: skip
    _Folder(folder).write(verify_export.MANIFEST, [raw])
    _Folder(folder).write(verify_export.SIGNATURE, [token.encode()])
    return digest


def create(
    db: DbSettings, tenant_id: UUID, exit_id: UUID, target: Path, files: Path | None,
    provider: KeyProvider, signer: ExportSigner, now: datetime,
) -> dict[str, Any]:  # fmt: skip
    """ينفذ طلب تصدير معتمداً. ``target`` مجلد لم يوجد بعد. ``db`` بدور التطبيق."""
    with db.connect() as conn, tenant_scope(conn, tenant_id):
        found = store.ready(conn, tenant_id, exit_id, store.EXPORT)
    if target.exists():
        raise store.ExitRefused("target_exists", "مجلد التصدير موجود من قبل؛ حدد اسماً جديداً")
    partial = target.with_name(target.name + ".partial")
    partial.mkdir(mode=0o700)
    try:
        with db.connect() as conn, conn.transaction():
            conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
            with tenant_scope(conn, tenant_id):
                manifest = _write(conn, _Folder(partial), files, provider, signer, found,
                                  tenant_id, now)  # fmt: skip
        digest = _seal(partial, manifest, signer)
        checked = verify_export.check(partial, raw_key(signer))
        result = {
            "manifest_sha256": digest, "rows": checked["rows"], "events": checked["events"],
            "evidence": checked["evidence"], "bytes": sum(f["bytes"] for f in manifest["files"]),
            "complete": not checked["notes"], "notes": checked["notes"], "kid": signer.kid,
            "exported_at": manifest["exported_at"],
            "tables": {t["table"]: [t["rows"], t["sha256"]] for t in manifest["tables"]},
        }  # fmt: skip
        partial.rename(target)
        try:
            with db.connect() as conn, tenant_scope(conn, tenant_id):
                store.ready(conn, tenant_id, exit_id, store.EXPORT)
                store.finish_export(conn, tenant_id, exit_id, result, now)
        except BaseException:  # تصدير بلا سجل لا يبقى
            shutil.rmtree(target, ignore_errors=True)
            raise
    except verify_export.Broken as exc:
        raise store.ExitRefused("not_verified", f"لم يثبت التصدير بعد كتابته: {exc}") from exc
    except catalogue.Unclassified as exc:
        raise store.ExitRefused("unclassified", str(exc)) from exc
    finally:
        shutil.rmtree(partial, ignore_errors=True)
    return result
