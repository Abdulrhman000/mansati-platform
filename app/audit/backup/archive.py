"""صيغة ملف النسخة الاحتياطية (C12، T-213؛ DS-11.R011، DS-11.R014).

``MAGIC`` ثم ترويسة JSON ثم سجلات. كل سجل مضغوط ثم مشفر بـ AES-256-GCM بمفتاح يخص هذه النسخة وحدها،
والبيانات المرتبطة به بصمة الترويسة ورقمه في الملف. فتعديل بايت، أو حذف سجل، أو تبديل اثنين، أو
نقل سجل من نسخة أخرى، يفشل فتحه. وآخر سجل هو البيان ولا شيء بعده، فيُكشف القص.

**المفتاح:** لا يُخزن في الملف إلا مغلفاً بالمفتاح الرئيسي لمزود المفاتيح (``app/shared/crypto.py``).
المفتاح الرئيسي ليس في النسخة، ونسخة بلا مفتاحها الرئيسي لا تُستعاد. الترويسة وحدها مقروءة بلا مفتاح:
معرّف النسخة ووقتها واسم نسخة المفتاح الرئيسي.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import struct
import zlib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any, BinaryIO
from uuid import UUID

from app.shared.crypto import KEY_BYTES, CryptoError, KeyProvider, WrappedKey, seal, unseal

MAGIC = b"MANSATI-BACKUP\n"
FORMAT_VERSION = 1
CHUNK_BYTES = 4 * 1024 * 1024
"""أكبر حمولة لسجل واحد: خاصية في الصيغة لا إعداد، فالقارئ يرفض ما فوقها."""
_MAX_HEADER = 4096
_MAX_SEALED = CHUNK_BYTES + 64 * 1024
_LENGTH = struct.Struct(">I")
TABLE, ROWS, FILE, CONTENT = b"T", b"D", b"F", b"B"
MANIFEST_PART, MANIFEST = b"P", b"M"


class BackupError(Exception):
    """رفض أو فشل. ``code`` ثابت، والرسالة عربية بلا بيانات من القاعدة."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


def damaged(message: str = "الملف تالف أو معدَّل، ولم يُكتب شيء") -> BackupError:
    return BackupError("damaged", message)


@dataclass(frozen=True)
class Header:
    backup_id: UUID
    created_at: datetime
    wrapped: WrappedKey

    def encode(self) -> bytes:
        return json.dumps({
            "format": FORMAT_VERSION, "backup_id": str(self.backup_id),
            "created_at": self.created_at.isoformat(), "master_key_id": self.wrapped.master_key_id,
            "wrapped_key": base64.b64encode(self.wrapped.ciphertext).decode("ascii"),
        }, sort_keys=True).encode("utf-8")  # fmt: skip

    @classmethod
    def decode(cls, data: bytes) -> Header:
        try:
            raw = json.loads(data)
            version = raw["format"]
            wrapped = base64.b64decode(raw["wrapped_key"], validate=True)
            header = cls(
                UUID(raw["backup_id"]),
                datetime.fromisoformat(raw["created_at"]),
                WrappedKey(str(raw["master_key_id"]), wrapped),
            )
        except (ValueError, KeyError, TypeError) as exc:
            raise damaged() from exc
        if version != FORMAT_VERSION or header.created_at.tzinfo is None:
            raise BackupError("format", "صيغة النسخة غير معروفة لهذا الإصدار")
        return header


def _context(backup_id: UUID) -> bytes:
    return f"mansati:backup:v1|{backup_id}".encode()


class Writer:
    def __init__(self, handle: BinaryIO, provider: KeyProvider, backup_id: UUID,
                 created_at: datetime) -> None:  # fmt: skip
        self._key = secrets.token_bytes(KEY_BYTES)
        wrapped = provider.wrap(self._key, _context(backup_id))
        encoded = Header(backup_id, created_at, wrapped).encode()
        self._handle, self._index = handle, 0
        self._binding = hashlib.sha256(MAGIC + encoded).digest()
        handle.write(MAGIC + _LENGTH.pack(len(encoded)) + encoded)

    def record(self, kind: bytes, payload: bytes) -> None:
        body = kind + zlib.compress(payload, 1)
        sealed = seal(self._key, body, self._binding + _LENGTH.pack(self._index))
        self._handle.write(_LENGTH.pack(len(sealed)) + sealed)
        self._index += 1

    def json(self, kind: bytes, value: Mapping[str, Any]) -> None:
        self.record(kind, json.dumps(value, sort_keys=True).encode("ascii"))

    def manifest(self, value: Mapping[str, Any]) -> None:
        """آخر ما يُكتب. الكبير يُجزأ، والجزء الأخير وحده من نوع ``MANIFEST``."""
        data = json.dumps(value, sort_keys=True).encode("ascii")
        while len(data) > CHUNK_BYTES:
            self.record(MANIFEST_PART, data[:CHUNK_BYTES])
            data = data[CHUNK_BYTES:]
        self.record(MANIFEST, data)


def _exactly(handle: BinaryIO, size: int) -> bytes:
    data = handle.read(size)
    if len(data) != size:
        raise damaged("الملف مقصوص، ولم يُكتب شيء")
    return data


def read_header(handle: BinaryIO) -> tuple[Header, bytes]:
    """الترويسة وبصمة ربط السجلات بها. الترويسة لا تُصدَّق قبل فتح أول سجل."""
    if handle.read(len(MAGIC)) != MAGIC:
        raise BackupError("format", "هذا الملف ليس نسخة احتياطية للمنصة")
    (size,) = _LENGTH.unpack(_exactly(handle, _LENGTH.size))
    if size > _MAX_HEADER:
        raise damaged()
    encoded = _exactly(handle, size)
    return Header.decode(encoded), hashlib.sha256(MAGIC + encoded).digest()


def _open(key: bytes, sealed: bytes, aad: bytes) -> tuple[bytes, bytes]:
    try:
        body = unseal(key, sealed, aad)
        inflate = zlib.decompressobj()
        payload = inflate.decompress(body[1:], CHUNK_BYTES + 1)
    except (CryptoError, zlib.error) as exc:
        raise damaged() from exc
    if len(payload) > CHUNK_BYTES or not inflate.eof:
        raise damaged()
    return body[:1], payload


def records(handle: BinaryIO, provider: KeyProvider) -> Iterator[tuple[bytes, bytes]]:
    """السجلات بترتيبها من أول الملف. يرفع ``BackupError`` عند أول ما لا يثبت، وعند ملف بلا بيان."""
    handle.seek(0)
    header, binding = read_header(handle)
    try:
        key = provider.unwrap(header.wrapped, _context(header.backup_id))
    except CryptoError as exc:
        raise BackupError(
            "key_unavailable",
            f"المفتاح الرئيسي {header.wrapped.master_key_id} غير متاح أو ليس لهذه النسخة،"
            " وبلا مفتاحها لا تُستعاد",
        ) from exc
    index, kind = 0, b""
    while prefix := handle.read(_LENGTH.size):
        if kind == MANIFEST or len(prefix) != _LENGTH.size:
            raise damaged()
        (size,) = _LENGTH.unpack(prefix)
        if size > _MAX_SEALED:
            raise damaged()
        kind, payload = _open(key, _exactly(handle, size), binding + _LENGTH.pack(index))
        index += 1
        yield kind, payload
    if kind != MANIFEST:
        raise damaged("الملف مقصوص، ولم يُكتب شيء")
