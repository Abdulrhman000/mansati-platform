"""مخزن الملفات المستوردة وسجلها تحت RLS (C19، T-016؛ DS-11.R010، DS-10.R032).

**البايتات** في ``<الجذر>/<tenant_id>/<sha256[0:2]>/<sha256>`` (02 C4، مع مجلد للمستأجر لأن التشفير
بمفتاحه): مشفرة بمفتاح بيانات المستأجر (AES-GCM، ``app/shared/keyring.py``)، والبيانات المرتبطة
المستأجر والبصمة، فنقل ملف إلى مستأجر أو بصمة أخرى يفشل فكه. المحتوى نفسه يُكتب مرة واحدة
(عنونة بالمحتوى). الكتابة ذرية: ملف مؤقت داخل ``<الجذر>/.tmp`` ثم ``os.replace``، فلا ملف مؤقت خارج
الجذر المضبوط. القراءة تتحقق من البصمة بعد الفك.

**السجل** (migrations/0024) على اتصال المستدعي وفي معاملته: الاسم الأصلي والبيانات الوصفية مشفرة.
لا يعيد أي منهما البايتات إلى سياق نموذج: ``read`` لمن يعرض الملف أو ينزّله (T-106) وحده.
"""

from __future__ import annotations

import hashlib
import os
import secrets
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any
from uuid import UUID

from app.integration.port import ConnectorError
from app.shared.crypto import CryptoError, KeyProvider, key_provider, seal, unseal
from app.shared.keyring import data_key, decrypt_field, decrypt_json, encrypt_field, encrypt_json
from app.shared.tenancy import Connection

FILES_DIR_ENV = "MANSATI_FILES_DIR"
FORMAT_V1 = b"\x01"
NAME_COLUMN = "integration.imported_files.name"
METADATA_COLUMN = "integration.imported_files.metadata"

_INSERT = """
INSERT INTO integration.imported_files (tenant_id, id, connector, sha256, media_type, size_bytes,
    name_enc, metadata_enc, parent_id, depth, imported_at)
VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
"""
_SELECT = """
SELECT tenant_id, id, connector, sha256, media_type, size_bytes, name_enc, metadata_enc,
       parent_id, depth, imported_at
  FROM integration.imported_files WHERE id = %s
"""


class ImportedFileNotFound(ConnectorError):  # noqa: N818 - اسم الحالة
    """لا ملف مستورد بهذا المعرّف للمستأجر (أو هو لمستأجر آخر؛ RLS لا يفرّق بينهما)."""


@dataclass(frozen=True)
class ImportedFile:
    id: UUID
    tenant_id: UUID
    sha256: str
    media_type: str
    size_bytes: int
    original_name: str
    metadata: Mapping[str, Any]
    parent_id: UUID | None
    depth: int
    imported_at: datetime
    connector: str = "file_import"


def _aad(tenant_id: UUID, sha256: str) -> bytes:
    return f"mansati:file:v1|{tenant_id}|{sha256}".encode()


def file_lock(conn: Connection, tenant_id: UUID, sha256: str) -> None:
    """حتى نهاية المعاملة: لا يُمحى ملف (الاحتفاظ، T-213-cont) بين وضعه وكتابة سجله."""
    conn.execute("SELECT pg_advisory_xact_lock(hashtextextended('file:' || %s || ':' || %s, 0))",
                 (str(tenant_id), sha256))  # fmt: skip


class FileStore:
    def __init__(self, root: Path, provider: KeyProvider | None = None) -> None:
        self.root = root
        self._provider = provider

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> FileStore:
        value = (os.environ if env is None else env).get(FILES_DIR_ENV, "")
        if not value:
            raise ConnectorError(f"{FILES_DIR_ENV} غير مضبوط: لا مخزن للملفات المستوردة")
        return cls(Path(value))

    def path(self, tenant_id: UUID, sha256: str) -> Path:
        return self.root / str(tenant_id) / sha256[:2] / sha256

    def _key(self, conn: Connection, tenant_id: UUID) -> bytes:
        return data_key(conn, tenant_id, self._provider or key_provider())

    def put(self, conn: Connection, tenant_id: UUID, sha256: str, data: bytes) -> None:
        file_lock(conn, tenant_id, sha256)
        target = self.path(tenant_id, sha256)
        if target.exists():
            return
        blob = FORMAT_V1 + seal(self._key(conn, tenant_id), data, _aad(tenant_id, sha256))
        staging = self.root / ".tmp"
        staging.mkdir(parents=True, exist_ok=True)
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = staging / secrets.token_hex(16)
        try:
            temporary.write_bytes(blob)
            os.replace(temporary, target)
        finally:
            temporary.unlink(missing_ok=True)

    def get(self, conn: Connection, tenant_id: UUID, sha256: str) -> bytes:
        try:
            blob = self.path(tenant_id, sha256).read_bytes()
        except FileNotFoundError:
            raise ImportedFileNotFound("محتوى الملف غير موجود في المخزن") from None
        if blob[:1] != FORMAT_V1:
            raise CryptoError("صيغة ملف مشفر غير معروفة")
        data = unseal(self._key(conn, tenant_id), blob[1:], _aad(tenant_id, sha256))
        if hashlib.sha256(data).hexdigest() != sha256:
            raise CryptoError("بصمة الملف بعد الفك لا تطابق سجله")
        return data


class AbsentFileStore(FileStore):
    """خدمة بلا مخزن محتوى: العامل يقرأ سجلات الملفات من القاعدة ولا يستورد ولا يفتح محتوى، و
    ``MANSATI_FILES_DIR`` لـ ``api`` وحده (Q-239). أي قراءة أو كتابة محتوى ترفض."""

    def __init__(self) -> None:
        super().__init__(Path())

    def put(self, conn: Connection, tenant_id: UUID, sha256: str, data: bytes) -> None:
        raise ConnectorError("هذه العملية بلا مخزن ملفات: لا يُكتب محتوى")

    def get(self, conn: Connection, tenant_id: UUID, sha256: str) -> bytes:
        raise ConnectorError("هذه العملية بلا مخزن ملفات: لا يُقرأ محتوى")


def insert(conn: Connection, record: ImportedFile) -> None:
    r = record
    name = encrypt_field(conn, r.tenant_id, NAME_COLUMN, r.id, r.original_name)
    metadata = encrypt_json(conn, r.tenant_id, METADATA_COLUMN, r.id, r.metadata)
    conn.execute(
        _INSERT,
        (r.tenant_id, r.id, r.connector, r.sha256, r.media_type, r.size_bytes, name, metadata,
         r.parent_id, r.depth, r.imported_at),
    )  # fmt: skip


def load(conn: Connection, tenant_id: UUID, file_id: UUID) -> ImportedFile:
    row = conn.execute(_SELECT, (file_id,)).fetchone()
    if row is None:
        raise ImportedFileNotFound("لا ملف مستورد بهذا المعرّف")
    return ImportedFile(
        id=row[1], tenant_id=row[0], connector=row[2], sha256=row[3], media_type=row[4],
        size_bytes=row[5],
        original_name=decrypt_field(conn, tenant_id, NAME_COLUMN, row[1], row[6]),
        metadata=decrypt_json(conn, tenant_id, METADATA_COLUMN, row[1], row[7]),
        parent_id=row[8], depth=row[9], imported_at=row[10],
    )  # fmt: skip
