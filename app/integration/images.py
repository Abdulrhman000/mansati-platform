"""البيانات الوصفية الحتمية للصور PNG و JPEG و WEBP (C19، T-016؛ DS-07.R011).

من البايتات وحدها، بلا فك للبكسلات (فلا قنبلة بكسلات) ولا OCR (V1.2): الأبعاد من الترويسة، وتاريخ
الالتقاط من EXIF ``DateTimeOriginal`` إن وُجد. الناتج يطابق شكل ``image`` في
``evidence-item.extracted_metadata``.

**المنطقة الزمنية:** EXIF يحمل التاريخ بلا منطقة؛ تُؤخذ من ``OffsetTimeOriginal`` إن وُجد وصلح، وإلا
فالتاريخ ``None`` (Q-152: لا نخترع منطقة، فوقت بلا منطقة ليس لحظة يُعتمد عليها). تاريخ غير صالح
يُهمل (``None``) ولا يرفض الصورة.
"""

from __future__ import annotations

import re
import struct
from datetime import datetime, timedelta, timezone
from typing import Any

from app.integration.port import FileRejected

_EXIF_IFD = 0x8769
_DATE_ORIGINAL = 0x9003
_OFFSET_ORIGINAL = 0x9011
_ASCII = 2
_MAX_IFD_ENTRIES = 512
_SOF = frozenset({0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF})
_OFFSET = re.compile(r"^([+-])(\d{2}):(\d{2})$")


def _metadata(width: int, height: int, exif: bytes | None) -> dict[str, Any]:
    if width < 1 or height < 1:
        raise FileRejected("malformed")
    return {"kind": "image", "width": width, "height": height,
            "captured_at": captured_at(exif) if exif else None}  # fmt: skip


def png(data: bytes) -> dict[str, Any]:
    if len(data) < 33 or data[12:16] != b"IHDR":
        raise FileRejected("malformed")
    width, height = struct.unpack(">II", data[16:24])
    exif, pos = None, 8
    while pos + 8 <= len(data):
        (length,), kind = struct.unpack(">I", data[pos : pos + 4]), data[pos + 4 : pos + 8]
        body = data[pos + 8 : pos + 8 + length]
        if kind == b"eXIf":
            exif = body
        if kind == b"IEND":
            break
        pos += 12 + length
    return _metadata(width, height, exif)


def jpeg(data: bytes) -> dict[str, Any]:
    pos, exif = 2, None
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            raise FileRejected("malformed")
        marker = data[pos + 1]
        if marker == 0xFF:  # حشو
            pos += 1
            continue
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7:
            pos += 2
            continue
        (length,) = struct.unpack(">H", data[pos + 2 : pos + 4])
        body = data[pos + 4 : pos + 2 + length]
        if length < 2 or len(body) != length - 2:
            raise FileRejected("malformed")
        if marker == 0xE1 and body.startswith(b"Exif\x00\x00") and exif is None:
            exif = body[6:]
        if marker in _SOF:
            if len(body) < 5:
                raise FileRejected("malformed")
            height, width = struct.unpack(">HH", body[1:5])
            return _metadata(width, height, exif)
        if marker in (0xDA, 0xD9):  # بداية المسح أو النهاية قبل إطار
            break
        pos += 2 + length
    raise FileRejected("malformed")


def webp(data: bytes) -> dict[str, Any]:
    pos, size, exif = 12, None, None
    end = min(len(data), 8 + struct.unpack("<I", data[4:8])[0]) if len(data) >= 12 else 0
    while pos + 8 <= end:
        kind, (length,) = data[pos : pos + 4], struct.unpack("<I", data[pos + 4 : pos + 8])
        body = data[pos + 8 : pos + 8 + length]
        if len(body) != length:
            raise FileRejected("malformed")
        if kind == b"VP8X" and length >= 10:
            size = (int.from_bytes(body[4:7], "little") + 1,
                    int.from_bytes(body[7:10], "little") + 1)  # fmt: skip
        elif kind == b"VP8 " and size is None and length >= 10 and body[3:6] == b"\x9d\x01\x2a":
            w, h = struct.unpack("<HH", body[6:10])
            size = (w & 0x3FFF, h & 0x3FFF)
        elif kind == b"VP8L" and size is None and length >= 5 and body[0] == 0x2F:
            bits = int.from_bytes(body[1:5], "little")
            size = ((bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1)
        elif kind == b"EXIF":
            exif = body[6:] if body.startswith(b"Exif\x00\x00") else body
        pos += 8 + length + (length & 1)
    if size is None:
        raise FileRejected("malformed")
    return _metadata(size[0], size[1], exif)


def _ifd(tiff: bytes, offset: int, order: str) -> dict[int, tuple[int, int, bytes]]:
    """مدخلات IFD: الوسم ← (النوع، العدد، القيمة أو إزاحتها بأربع بايتات)."""
    if offset < 8 or offset + 2 > len(tiff):
        return {}
    (count,) = struct.unpack(order + "H", tiff[offset : offset + 2])
    entries = {}
    for i in range(min(count, _MAX_IFD_ENTRIES)):
        at = offset + 2 + 12 * i
        if at + 12 > len(tiff):
            break
        tag, kind, n = struct.unpack(order + "HHI", tiff[at : at + 8])
        entries[tag] = (kind, n, tiff[at + 8 : at + 12])
    return entries


def _ascii(tiff: bytes, entry: tuple[int, int, bytes] | None, order: str) -> str | None:
    if entry is None or entry[0] != _ASCII or not 1 <= entry[1] <= 64:
        return None
    kind, n, raw = entry
    if n <= 4:
        value = raw[:n]
    else:
        (at,) = struct.unpack(order + "I", raw)
        value = tiff[at : at + n]
    return value.split(b"\x00", 1)[0].decode("ascii", errors="replace").strip()


def captured_at(tiff: bytes) -> str | None:
    """``DateTimeOriginal`` من كتلة TIFF/EXIF بصيغة RFC 3339، أو ``None``."""
    if tiff[:4] not in (b"II*\x00", b"MM\x00*"):
        return None
    order = "<" if tiff[:2] == b"II" else ">"
    (first,) = struct.unpack(order + "I", tiff[4:8])
    pointer = _ifd(tiff, first, order).get(_EXIF_IFD)
    if pointer is None:
        return None
    (exif_at,) = struct.unpack(order + "I", pointer[2])
    exif = _ifd(tiff, exif_at, order)
    stamp = _ascii(tiff, exif.get(_DATE_ORIGINAL), order)
    offset = _ascii(tiff, exif.get(_OFFSET_ORIGINAL), order)
    try:
        moment = datetime.strptime(stamp or "", "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return None
    match = _OFFSET.match(offset or "")
    if match is None:
        return None
    delta = timedelta(hours=int(match[2]), minutes=int(match[3]))
    if delta >= timedelta(hours=15):
        return None
    return moment.replace(tzinfo=timezone(delta if match[1] == "+" else -delta)).isoformat()
