"""أرشيفات ZIP تُكتب بايتاً ببايت (T-413): ``zipfile`` لا يكتب أرشيفاً ضاراً ولا اسماً بترميز قديم."""

from __future__ import annotations

import struct
import zlib
from collections.abc import Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class Part:
    name: str | bytes
    data: bytes = b""
    method: int = 8
    flags: int = 0
    size: int | None = None
    """الحجم المعلن إن خالف الفعلي."""
    crc: int | None = None
    attributes: int = 0
    extra: bytes = b""
    packed: bytes | None = None
    """بايتات مضغوطة جاهزة بدل ضغط ``data``."""
    same_as: int | None = None
    """مدخل يشير إلى بايتات مدخل سابق: تراكب."""


def deflate(data: bytes, level: int = 6) -> bytes:
    z = zlib.compressobj(level, zlib.DEFLATED, -15)
    return z.compress(data) + z.flush()


def raw_zip(parts: Sequence[Part], count: int | None = None) -> bytes:
    body, central = bytearray(), bytearray()
    offsets: list[int] = []
    for p in parts:
        name = p.name if isinstance(p.name, bytes) else p.name.encode("utf-8")
        flags = p.flags | (0 if isinstance(p.name, bytes) or p.name.isascii() else 0x800)
        packed = p.packed
        if packed is None:
            packed = deflate(p.data) if p.method == 8 else p.data
        size = len(p.data) if p.size is None else p.size
        crc = zlib.crc32(p.data) if p.crc is None else p.crc
        offset = len(body) if p.same_as is None else offsets[p.same_as]
        offsets.append(offset)
        if p.same_as is None:
            body += struct.pack("<4s5H3L2H", b"PK\x03\x04", 20, flags, p.method, 0, 33, crc,
                                len(packed), size, len(name), len(p.extra))  # fmt: skip
            body += name + p.extra + packed
        central += struct.pack("<4s6H3L5H2L", b"PK\x01\x02", 20, 20, flags, p.method, 0, 33, crc,
                               len(packed), size, len(name), len(p.extra), 0, 0, 0, p.attributes,
                               offset) + name + p.extra  # fmt: skip
    total = len(parts) if count is None else count
    end = struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, total, total, len(central), len(body), 0)
    return bytes(body + central + end)


def files(**named: bytes) -> bytes:
    return raw_zip([Part(name, data) for name, data in named.items()])


def zeros(size: int) -> bytes:
    """``size`` صفراً مضغوطة بلا بنائها كاملة في الذاكرة."""
    z = zlib.compressobj(9, zlib.DEFLATED, -15)
    block = bytes(1 << 20)
    return b"".join(z.compress(block) for _ in range(size >> 20)) + z.flush()
