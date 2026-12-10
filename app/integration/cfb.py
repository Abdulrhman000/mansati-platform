"""حاوية CFB (OLE) لرسائل Outlook MSG: قراءة آمنة بـ ``olefile``، وكاتب حتمي صغير (C19، T-016-cont؛
DS-07.R011، DS-11.R007، CR-002).

**القراءة** من الذاكرة دائماً (``BytesIO``: olefile يعامل البايتات الأقصر من 1536 اسمَ ملف على القرص)،
وبصرامة ``DEFECT_INCORRECT``: أي خلل بنيوي (حلقة في FAT، مدخل مُشار إليه مرتين، تيار أقصر من المعلن،
فهرس خارج المدى) يرفض الملف بـ ``malformed``. وقبل قراءة أي تيار: عدد المدخلات
(``max_archive_entries``)، وعمق المخازن (``max_xml_depth``)، ومجموع الأحجام المعلنة للتيارات لا
يتجاوز حجم الملف نفسه، فالملف السليم يخزن كل بايت مرة واحدة، وتيارات تتشارك القطاعات تضخيم
(``archive_limits``). شجرة المدخلات يبنيها olefile بالاستدعاء الذاتي:
``RecursionError`` ← ``xml_limits``.

**الكتابة** (``write``): CFB الإصدار 3 (قطاع 512، وقطاع صغير 64 تحت 4096 بايت)، لاستخراج رسالة مضمّنة
(مخزن داخل MSG) ملفاً مستقلاً يُستورد ملفاً فرعياً. بلا طوابع زمنية ولا معرّف صنف، والمدخلات بترتيب
CFB (الطول ثم الاسم بحروف كبيرة) في شجرة متوازنة صالحة اللون، فالمحتوى نفسه يعطي البايتات نفسها.
"""

from __future__ import annotations

import io
import struct
from collections.abc import Mapping
from dataclasses import dataclass, field

import olefile  # type: ignore[import-untyped]  # الحزمة بلا أنواع، ولا stubs مقفلة لها

from app.integration.port import FileRejected, ImportLimits
from app.integration.safety import quiet_parser_loggers

quiet_parser_loggers()  # Q-174: olefile لا يسجل بنية ملف غير موثوق تحت ERROR

Path = tuple[str, ...]
MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_FREE, _END, _FAT, _DIF, _NONE = 0xFFFFFFFF, 0xFFFFFFFE, 0xFFFFFFFD, 0xFFFFFFFC, 0xFFFFFFFF
_SECTOR, _MINI, _CUTOFF, _HEAD_FATS = 512, 64, 4096, 109
_STORAGE, _STREAM, _ROOT = 1, 2, 5


class Cfb:
    """تيارات الحاوية وأحجامها بعد التحقق من الحدود؛ ``read`` بالمسار وحده."""

    def __init__(self, data: bytes, limits: ImportLimits) -> None:
        try:
            self._ole = olefile.OleFileIO(io.BytesIO(data), raise_defects=olefile.DEFECT_INCORRECT)
            paths = [tuple(p) for p in self._ole.listdir(streams=True, storages=True)]
            kinds = {p: self._ole.get_type(list(p)) for p in paths}
            sizes = {p: self._ole.get_size(list(p)) for p in paths if kinds[p] == _STREAM}
        except RecursionError:
            raise FileRejected("xml_limits") from None
        except Exception:  # حد المكتبة مع ملف غير موثوق: رفض ثابت بلا نص الخطأ
            raise FileRejected("malformed") from None
        if len(paths) > limits.max_archive_entries or sum(sizes.values()) > len(data):
            raise FileRejected("archive_limits")
        if max(map(len, paths), default=0) > limits.max_xml_depth:
            raise FileRejected("xml_limits")
        self.streams = sizes
        self.storages = {p for p in paths if kinds[p] == _STORAGE}

    def children(self, prefix: Path) -> list[str]:
        found = {p[len(prefix)] for p in [*self.streams, *self.storages]
                 if len(p) > len(prefix) and p[: len(prefix)] == prefix}  # fmt: skip
        return sorted(found)

    def read(self, path: Path) -> bytes:
        size = self.streams.get(path)
        if size is None:
            raise FileRejected("malformed")
        try:
            data = self._ole.openstream(list(path)).read(size + 1)
        except Exception:  # كما في البناء
            raise FileRejected("malformed") from None
        if len(data) != size:
            raise FileRejected("malformed")
        return bytes(data)

    def subtree(self, prefix: Path) -> dict[Path, bytes]:
        """تيارات المخزن ``prefix`` بمسارات نسبية إليه."""
        return {p[len(prefix) :]: self.read(p) for p in sorted(self.streams)
                if len(p) > len(prefix) and p[: len(prefix)] == prefix}  # fmt: skip


@dataclass
class _Entry:
    name: str
    kind: int
    data: bytes = b""
    kids: list[_Entry] = field(default_factory=list)
    sid: int = 0
    left: int = _NONE
    right: int = _NONE
    child: int = _NONE
    red: bool = False
    start: int = _END


def _key(entry: _Entry) -> tuple[int, str]:
    return len(entry.name), entry.name.upper()


def _tree(nodes: list[_Entry], depth: int, red_depth: int) -> int:
    """شجرة بحث متوازنة من القائمة المرتبة؛ المستوى الأخير الناقص أحمر، فالارتفاع الأسود واحد."""
    if not nodes:
        return _NONE
    mid = len(nodes) // 2
    node = nodes[mid]
    node.red = depth == red_depth
    node.left = _tree(nodes[:mid], depth + 1, red_depth)
    node.right = _tree(nodes[mid + 1 :], depth + 1, red_depth)
    return node.sid


def _direntry(e: _Entry | None, size: int = 0) -> bytes:
    if e is None:
        return struct.pack("<66xBBIII36xIQ", 0, 0, _NONE, _NONE, _NONE, 0, 0)
    name = (e.name + "\0").encode("utf-16-le")
    if len(name) > 64:
        raise FileRejected("malformed")
    start = 0 if e.kind == _STORAGE else e.start
    return struct.pack("<64sHBBIII16sIQQIQ", name, len(name), e.kind, 0 if e.red else 1,
                       e.left, e.right, e.child, bytes(16), 0, 0, 0, start, size)  # fmt: skip


def _build(streams: Mapping[Path, bytes]) -> list[_Entry]:
    root = _Entry("Root Entry", _ROOT)
    for path, data in sorted(streams.items()):
        node = root
        for part in path[:-1]:
            found = next((k for k in node.kids if k.name == part), None)
            if found is None:
                found = _Entry(part, _STORAGE)
                node.kids.append(found)
            node = found
        node.kids.append(_Entry(path[-1], _STREAM, data))
    order = [root]
    for entry in order:  # عرضي بترتيب ثابت؛ القائمة تكبر أثناء المشي
        entry.kids.sort(key=_key)
        order.extend(entry.kids)
    for sid, entry in enumerate(order):
        entry.sid = sid
    for entry in order:
        full = (len(entry.kids) + 1).bit_length() - 1
        entry.child = _tree(entry.kids, 0, full)
    return order


def write(streams: Mapping[Path, bytes]) -> bytes:
    order = _build(streams)
    fat: list[int] = []
    body = bytearray()

    def place(blob: bytes) -> int:
        if not blob:
            return _END
        start, count = len(fat), -(-len(blob) // _SECTOR)
        fat.extend([*range(start + 1, start + count), _END])
        body.extend(blob.ljust(count * _SECTOR, b"\0"))
        return start

    small = [e for e in order if e.kind == _STREAM and len(e.data) < _CUTOFF]
    mini, minifat = bytearray(), list[int]()
    for entry in small:
        if entry.data:
            entry.start, count = len(minifat), -(-len(entry.data) // _MINI)
            minifat.extend([*range(entry.start + 1, entry.start + count), _END])
            mini.extend(entry.data.ljust(count * _MINI, b"\0"))
    dir_start = place(bytes(128 * (len(order) + -len(order) % 4)))  # يُملأ بعد معرفة البدايات
    minifat_blob = struct.pack(f"<{len(minifat)}I", *minifat) if minifat else b""
    minifat_blob += struct.pack("<I", _FREE) * (-len(minifat) % (_SECTOR // 4))
    minifat_start = place(minifat_blob)
    order[0].start = place(bytes(mini))
    for entry in order:
        if entry.kind == _STREAM and len(entry.data) >= _CUTOFF:
            entry.start = place(entry.data)
    directory = b"".join(_direntry(e, len(mini) if e.kind == _ROOT else len(e.data)) for e in order)
    directory += _direntry(None) * (-len(order) % 4)
    body[: len(directory)] = directory
    return _finish(fat, body, dir_start, minifat_start, len(minifat_blob) // _SECTOR)


def _finish(
    fat: list[int], body: bytearray, dir_start: int, minifat_start: int, n_mini: int
) -> bytes:
    content, n_fat, n_dif = len(fat), 0, 0
    while True:
        n_dif = max(0, -(-(n_fat - _HEAD_FATS) // 127))
        need = -(-(content + n_fat + n_dif) // 128)
        if need <= n_fat:
            break
        n_fat = need
    fats = list(range(content, content + n_fat))
    difs = list(range(content + n_fat, content + n_fat + n_dif))
    fat.extend([_FAT] * n_fat + [_DIF] * n_dif)
    fat.extend([_FREE] * (n_fat * 128 - len(fat)))
    body.extend(struct.pack(f"<{len(fat)}I", *fat))
    rest = fats[_HEAD_FATS:]
    for k in range(n_dif):
        chunk = rest[k * 127 : (k + 1) * 127]
        chunk += [_FREE] * (127 - len(chunk))
        body.extend(struct.pack("<128I", *chunk, difs[k + 1] if k + 1 < n_dif else _END))
    head = fats[:_HEAD_FATS] + [_FREE] * (_HEAD_FATS - min(n_fat, _HEAD_FATS))
    header = struct.pack("<8s16sHHHHH6sIIIIIIIII", MAGIC, bytes(16), 0x3E, 3, 0xFFFE, 9, 6,
                         bytes(6), 0, n_fat, dir_start, 0, _CUTOFF, minifat_start, n_mini,
                         difs[0] if difs else _END, n_dif)  # fmt: skip
    return header + struct.pack(f"<{_HEAD_FATS}I", *head) + bytes(body)
