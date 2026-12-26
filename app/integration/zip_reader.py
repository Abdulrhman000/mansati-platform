"""فهرس ZIP غير موثوق وفك مداخله في الذاكرة (C19، T-413؛ DS-11.R007).

لماذا ليس ``zipfile``: يبني كائناً لكل مدخل قبل أن يُسأل عن عددها، ويقص الناتج عند الحجم المعلن فيبدو
الملف الأطول سليماً، ولا يعطي بايتات الاسم الأصلية. هنا العدد يُحد أثناء القراءة، والناتج قطع صغيرة
يحكم من يستهلكها متى يتوقف، ولا حجم معلن يُصدَّق.

الفهرس المركزي وحده مصدر المداخل. وما لا يتسق معه يُرفض: عدد غير المعلن، ومداخل متراكبة، ومدخل خارج
الملف. ولا شيء هنا يكتب على القرص.
"""

from __future__ import annotations

import struct
import zlib
from collections.abc import Iterator
from dataclasses import dataclass

from app.integration.port import FileRejected

CHUNK = 65536
STORED, DEFLATED = 0, 8
_END, _END64, _LOCATOR64 = (struct.Struct(f) for f in ("<4s4H2LH", "<4sQ2H2L4Q", "<4sLQL"))
_CENTRAL, _LOCAL = struct.Struct("<4s6H3L5H2L"), struct.Struct("<4s5H3L2H")
_MAX_COMMENT = 65535
_ZIP64, _UNICODE_NAME = 0x0001, 0x7075
_FULL16, _FULL32 = 0xFFFF, 0xFFFFFFFF


@dataclass(frozen=True, slots=True)
class ZipEntry:
    raw_name: bytes
    unicode_name: bytes | None
    """الاسم بـ UTF-8 من الحقل الإضافي، إن طابق بصمة الاسم الأصلي."""
    flags: int
    method: int
    crc: int
    size: int
    """المعلن. يُقابَل بما قُرئ ولا يُبنى عليه."""
    attributes: int
    start: int
    end: int
    """موضع البايتات المضغوطة. ``-1``: ترويسة المدخل تالفة أو خارج الملف."""

    @property
    def packed(self) -> int:
        return self.end - self.start


def _malformed() -> FileRejected:
    return FileRejected("malformed")


def _directory(data: bytes) -> tuple[int, int, int]:
    """عدد المداخل المعلن، وبداية الفهرس، ونهايته."""
    floor = max(0, len(data) - _END.size - _MAX_COMMENT)
    at = data.rfind(b"PK\x05\x06", floor)
    while at >= 0:
        if at + _END.size <= len(data):
            _, disk, first, here, total, size, offset, comment = _END.unpack_from(data, at)
            if at + _END.size + comment <= len(data):
                break
        at = data.rfind(b"PK\x05\x06", floor, at)
    else:
        raise _malformed()
    if _FULL16 in (here, total) or _FULL32 in (size, offset):
        try:
            mark, _, place, _ = _LOCATOR64.unpack_from(data, at - _LOCATOR64.size)
            sign, _, _, _, disk, first, here, total, size, offset = _END64.unpack_from(data, place)
        except struct.error:
            raise _malformed() from None
        if (mark, sign) != (b"PK\x06\x07", b"PK\x06\x06"):
            raise _malformed()
    if disk or first or here != total or offset + size > at:
        raise _malformed()
    return total, offset, offset + size


def _extras(block: bytes) -> dict[int, bytes]:
    found: dict[int, bytes] = {}
    at = 0
    while at + 4 <= len(block):
        tag, size = struct.unpack_from("<HH", block, at)
        found.setdefault(tag, block[at + 4 : at + 4 + size])
        at += 4 + size
    return found


def _wide(extra: bytes, values: tuple[int, int, int]) -> tuple[int, int, int]:
    """الحجمان والموضع من حقل ZIP64 حيث كتبت الترويسة أنها هناك."""
    at, found = 0, []
    for value in values:
        if value == _FULL32 and at + 8 <= len(extra):
            (value,) = struct.unpack_from("<Q", extra, at)
            at += 8
        found.append(value)
    return found[0], found[1], found[2]


def _unicode_name(extra: bytes | None, raw: bytes) -> bytes | None:
    if extra is None or len(extra) < 6 or extra[0] != 1:
        return None
    return extra[5:] if struct.unpack_from("<L", extra, 1)[0] == zlib.crc32(raw) else None


def _place(data: bytes, offset: int, packed: int, limit: int) -> tuple[int, int]:
    if offset + _LOCAL.size > limit:
        return -1, -1
    header = _LOCAL.unpack_from(data, offset)
    start = offset + _LOCAL.size + header[-2] + header[-1]
    if header[0] != b"PK\x03\x04" or start + packed > limit:
        return -1, -1
    return start, start + packed


def entries(data: bytes, limit: int) -> list[ZipEntry]:
    """مداخل الفهرس بترتيبها. أكثر من ``limit`` ← ``archive_limits`` قبل أن تُبنى."""
    total, at, stop = _directory(data)
    begin = at
    if total > limit:
        raise FileRejected("archive_limits")
    found: list[ZipEntry] = []
    spans: list[tuple[int, int]] = []
    while at < stop:
        if len(found) == total or at + _CENTRAL.size > stop:
            raise _malformed()
        (sign, _, _, flags, method, _, _, crc, packed, size, name, extra, comment, _, _,
         attributes, offset) = _CENTRAL.unpack_from(data, at)  # fmt: skip
        after = at + _CENTRAL.size + name + extra + comment
        if sign != b"PK\x01\x02" or after > stop:
            raise _malformed()
        at += _CENTRAL.size
        raw = data[at : at + name]
        more = _extras(data[at + name : at + name + extra])
        size, packed, offset = _wide(more.get(_ZIP64, b""), (size, packed, offset))
        start, end = _place(data, offset, packed, begin)
        if start >= 0:
            spans.append((offset, end))
        found.append(ZipEntry(raw, _unicode_name(more.get(_UNICODE_NAME), raw), flags, method, crc,
                              size, attributes, start, end))  # fmt: skip
        at = after
    if len(found) != total:
        raise _malformed()
    spans.sort()
    if any(end > following for (_, end), (following, _) in zip(spans, spans[1:], strict=False)):
        raise FileRejected("archive_unsafe")
    return found


def unpack(data: bytes, entry: ZipEntry) -> Iterator[bytes]:
    """محتوى المدخل قطعاً لا تزيد الواحدة على ``CHUNK``. غير التخزين و Deflate يُرفض: قاموس LZMA
    وحده يطلب من الذاكرة ما يشاء."""
    if entry.start < 0:
        raise _malformed()
    body = memoryview(data)[entry.start : entry.end]
    if entry.method == STORED:
        for at in range(0, len(body), CHUNK):
            yield bytes(body[at : at + CHUNK])
        return
    if entry.method != DEFLATED:
        raise FileRejected("archive_method")
    if not body:
        return
    stream = zlib.decompressobj(-zlib.MAX_WBITS)
    for at in range(0, len(body), CHUNK):
        piece: bytes | memoryview = body[at : at + CHUNK]
        while True:
            try:
                out = stream.decompress(piece, CHUNK)
            except zlib.error:
                raise _malformed() from None
            if out:
                yield out
            if stream.eof:
                if stream.unused_data or at + CHUNK < len(body):
                    raise _malformed()
                return
            piece = stream.unconsumed_tail
            if not piece and len(out) < CHUNK:
                break
    raise _malformed()
