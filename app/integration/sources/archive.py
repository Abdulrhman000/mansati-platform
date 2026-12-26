"""فتح ZIP وجده الجرد: كل ملف فيه عضو بحالته ومساره داخل الأرشيف (T-413؛ DS-11.R007).

**مروران.** ``survey`` يفك الأرشيف كله مرة ولا يُبقي من محتواه شيئاً، فيُعرف قبل أول كتابة أن المجموع
ضمن الحد. ما تجاوزه يُرفض أرشيفاً كاملاً بسبب واحد، ولا يُفتح بعضه ويسقط بعضه. ثم ``Loader`` يقرأ ملفات
الدفعة وحدها. والحدود على ما فُك فعلاً لا على ما أعلنه الأرشيف، ومشتركة بينه وبين ما تداخل فيه.

**الهوية** بايتات الاسم كما في الأرشيف وترتيب تكرارها، فلا يندمج ملفان وإن تطابق اسماهما المعروضان.
والاسم المعروض للقراءة: ما لم يعلن ترميزه يُخمَّن ويوسم ``guessed``.

الأرشيف نفسه حاوية لا ملف يُقرأ: عضوه بحالة ``OPENED``. وما لم يُفتح منه ملف واحد بسببه.
"""

from __future__ import annotations

import hashlib
import io
import re
import stat
import unicodedata
import zlib
from collections import Counter
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field

from app.integration.port import FileRejected, ImportLimits
from app.integration.sources.folder import LINK, SPECIAL, RelPath
from app.integration.zip_reader import CHUNK, ZipEntry, entries, unpack

OPENED, ARCHIVE_OPENED = "opened", "archive_opened"
ARCHIVE, TOO_DEEP, UNSAFE_PATH = "archive_not_opened", "archive_too_deep", "archive_path_unsafe"
INSIDE = "/"
"""فاصل في هوية العضو لا يقع في اسم ملف على أي نظام."""
_ZIP = (b"PK\x03\x04", b"PK\x05\x06")
_OTHER = (b"Rar!\x1a\x07", b"7z\xbc\xaf\x27\x1c", b"\x1f\x8b", b"BZh", b"\xfd7zXZ\x00",
          b"\x28\xb5\x2f\xfd")  # fmt: skip
_OTHER_NAMES = (".rar", ".7z", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".zst")
_DOCUMENTS = (b"%PDF", b"\xd0\xcf\x11\xe0", b"\x89PNG", b"\xff\xd8\xff")
_KNOWN_NAMES = (".pdf", ".csv", ".eml", ".msg", ".png", ".jpg", ".jpeg", ".webp")
_ENCRYPTED, _UTF8, _REPARSE = 0x1, 0x800, 0x400
_MAX_NAME_BYTES, _SHOWN_WHEN_UNSAFE = 2048, 200
_DRIVE = re.compile(r"[A-Za-z]:")
_ARABIC_PAGES = ("cp720", "cp1256")
"""ترميز أدوات Windows العربية القديمة: صفحة DOS أولاً، فهي ما كتبه Windows نفسه."""
_BIDI = frozenset(map(chr, (*range(0x202A, 0x202F), *range(0x2066, 0x206A))))
Barred = Callable[[RelPath], "tuple[str, str] | None"]


def archive_code(data: bytes, name: str) -> str | None:
    """``OPENED``: ZIP يُفتح. رمز آخر: يُرفض به. ``None``: ليس أرشيفاً، وفحوص الاستيراد تحكم فيه.

    يُفتح ما اسمه ``.zip`` أو بلا امتداد وحده: صيغ كثيرة ZIP في أصلها، وفتحها يعدّ أجزاءها ملفات."""
    name = name.lower()
    if data.startswith(_ZIP):
        if name.endswith(_KNOWN_NAMES):
            return "extension_mismatch"
        return OPENED if name.endswith(".zip") or "." not in name else None
    if data.startswith(_OTHER) or data[257:262] == b"ustar":
        return "extension_mismatch" if name.endswith(_KNOWN_NAMES) else ARCHIVE
    if name.endswith(".zip"):  # بلا توقيع ZIP: وثيقة باسمه، أو ZIP تالف يقول القارئ ذلك
        return "extension_mismatch" if data.startswith(_DOCUMENTS) else OPENED
    return ARCHIVE if name.endswith(_OTHER_NAMES) else None


@dataclass(frozen=True, slots=True)
class Member:
    path: RelPath
    """هويته، ومنها هوية حاويته ``path[:-3]``."""
    label: str
    name: str
    guessed: bool
    state: str
    """فارغة: قُرئ، وفحوص الاستيراد تحكم فيه."""
    reason: str
    size: int | None
    sha256: str | None
    route: tuple[int, ...]
    """رقم المدخل في كل أرشيف حتى هذا."""

    @property
    def parent(self) -> RelPath:
        return self.path[:-3]


class _Exceeded(FileRejected):
    """الحد المشترك: يرفض الأرشيف الأعلى كله لا ما تداخل فيه."""


@dataclass
class _Budget:
    files: int
    size: int

    def count(self, found: int) -> None:
        self.files -= found
        if self.files < 0:
            raise _Exceeded("archive_limits")

    def take(self, size: int) -> None:
        self.size -= size
        if self.size < 0:
            raise _Exceeded("archive_limits")


def _read(data: bytes, entry: ZipEntry, limits: ImportLimits,
          take: Callable[[int], None] = lambda _: None) -> bytes:  # fmt: skip
    """محتوى المدخل كاملاً. يتوقف عند أول قطعة تتجاوز نسبة الضغط أو حجم الملف."""
    if entry.flags & _ENCRYPTED:
        raise FileRejected("encrypted")
    held, size, crc = io.BytesIO(), 0, 0
    # أول قطعة بلا نسبة: ملف صغير متكرر ليس قنبلة.
    most = max(CHUNK, entry.packed * limits.max_compression_ratio)
    for piece in unpack(data, entry):
        size += len(piece)
        take(len(piece))
        if size > most:
            raise FileRejected("archive_bomb")
        if size > limits.max_file_bytes:
            raise FileRejected("too_large")
        crc = zlib.crc32(piece, crc)
        held.write(piece)
    if (size, crc) != (entry.size, entry.crc):
        raise FileRejected("malformed")
    if not size:
        raise FileRejected("empty")
    return held.getvalue()


# --- الأسماء ---


def _arabic(text: str) -> float:
    return sum("ء" <= c <= "ي" for c in text) / len(text) if text else 0.0


def _page(raw: Sequence[bytes]) -> str:
    """ترميز أسماء الأرشيف التي لم تعلنه: ما يجعلها حروفاً عربية، وإلا ترميز ZIP الأصلي."""
    sample = b"".join(bytes(b for b in name if b > 127) for name in raw)[:CHUNK]
    best = max(_ARABIC_PAGES, key=lambda page: _arabic(sample.decode(page, "replace")))
    return best if _arabic(sample.decode(best, "replace")) > 0.6 else "cp437"


def _utf8(raw: bytes) -> str | None:
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return None


def _names(found: Sequence[ZipEntry]) -> list[tuple[str, bool]]:
    """اسم كل مدخل للقراءة، وهل خُمّن ترميزه."""
    names: list[tuple[str, bool] | None] = []
    unknown: list[bytes] = []
    for entry in found:
        raw = entry.raw_name if entry.unicode_name is None else entry.unicode_name
        raw = raw[:_MAX_NAME_BYTES]  # الأطول يُرفض، ولا يُفك ليُعرض
        declared = bool(entry.flags & _UTF8) or entry.unicode_name is not None
        text = _utf8(raw)
        if text is None and declared:
            names.append((raw.decode("utf-8", "replace"), True))
        elif text is None:
            unknown.append(raw)
            names.append(None)
        else:
            names.append((text, not declared and not raw.isascii()))
    page = _page(unknown) if unknown else ""
    rest = iter(unknown)
    return [(next(rest).decode(page, "replace"), True) if n is None else n for n in names]


def _clean(text: str) -> str:
    """بلا محارف تحكم ولا محارف تقلب اتجاه العرض فتخفي الامتداد."""
    return "".join("?" if c in _BIDI or unicodedata.category(c) in ("Cc", "Cs") else c
                   for c in text)  # fmt: skip


def _leaves(entry: ZipEntry, text: str) -> bool:
    """مسار يشير إلى خارج الأرشيف لو فُك إلى قرص. لا شيء يُفك إليه هنا، ومع ذلك يُرفض."""
    parts = text.replace("\\", "/").split("/")
    return (b"\0" in entry.raw_name or len(entry.raw_name) > _MAX_NAME_BYTES or not parts[0]
            or _DRIVE.match(text) is not None
            or any(p.startswith("..") and not p.strip(" .") for p in parts))  # fmt: skip


def _kind(entry: ZipEntry) -> str | None:
    """نوع غير الملف العادي من صفات Unix أو Windows."""
    kind = stat.S_IFMT(entry.attributes >> 16)
    if kind == stat.S_IFLNK or entry.attributes & _REPARSE:
        return LINK
    return None if kind in (0, stat.S_IFREG) else SPECIAL


# --- المرور الأول ---


@dataclass
class _Survey:
    limits: ImportLimits
    barred: Barred
    beat: Callable[[], object]
    budget: _Budget
    found: list[Member] = field(default_factory=list)

    def inside(self, data: bytes, path: RelPath, label: str, route: tuple[int, ...],
               depth: int) -> None:  # fmt: skip
        listed = entries(data, self.limits.max_archive_entries)
        self.budget.count(len(listed))
        names = _names(listed)
        if any(text == "[Content_Types].xml" for text, _ in names):
            raise FileRejected("extension_mismatch")  # وثيقة Office باسم أرشيف
        seen: Counter[bytes] = Counter()
        labels: Counter[str] = Counter()
        shown: set[str] = set()
        before = len(self.found)
        for number, (entry, (text, guessed)) in enumerate(zip(listed, names, strict=True)):
            self.beat()
            folder = text.endswith(("/", "\\"))
            if folder and not entry.size and entry.packed <= 2:
                continue  # مجلد، كما لا يُعد المجلد في الجرد
            seen[entry.raw_name] += 1
            unsafe = _leaves(entry, text)
            clean = _clean(text.replace("\\", "/"))
            if unsafe:
                clean = clean[:_SHOWN_WHEN_UNSAFE]
            else:
                clean = "/".join(p for p in clean.split("/") if p not in ("", ".")) or "?"
            shown_as = clean
            while shown_as in shown:
                labels[clean] += 1
                shown_as = f"{clean} (اسم مكرر {labels[clean] + 1})"
            shown.add(shown_as)
            digest = hashlib.sha256(entry.raw_name).hexdigest()
            refused = UNSAFE_PATH if unsafe else SPECIAL if folder else _kind(entry)
            self._member(data, entry, refused, Member(
                (*path, INSIDE, digest, str(seen[entry.raw_name])), f"{label}/{shown_as}",
                clean.rsplit("/", 1)[-1], guessed, "", "", None, None, (*route, number)),
                depth)  # fmt: skip
        if len(self.found) == before:
            raise FileRejected("empty")

    def _member(self, data: bytes, entry: ZipEntry, refused: str | None, m: Member,
                depth: int) -> None:  # fmt: skip
        if refused:
            return self._add(m, "refused", refused)
        try:
            content = _read(data, entry, self.limits, self.budget.take)
        except _Exceeded:
            raise
        except FileRejected as exc:
            return self._add(m, "rejected", exc.code)
        size, digest = len(content), hashlib.sha256(content).hexdigest()
        code = archive_code(content, m.name)
        if code != OPENED:
            return self._add(m, "rejected" if code else "", code or "", size, digest)
        barred = self.barred(m.path)
        if barred is not None:
            return self._add(m, *barred, size, digest)
        if depth >= self.limits.max_nesting_depth:
            return self._add(m, "rejected", TOO_DEEP, size, digest)
        place = len(self.found)
        self._add(m, OPENED, ARCHIVE_OPENED, size, digest)
        try:
            self.inside(content, m.path, m.label, m.route, depth + 1)
        except _Exceeded:
            raise
        except FileRejected as exc:
            del self.found[place:]
            self._add(m, "rejected", exc.code, size, digest)

    def _add(self, m: Member, state: str, reason: str, size: int | None = None,
             digest: str | None = None) -> None:  # fmt: skip
        self.found.append(Member(m.path, m.label, m.name, m.guessed, state, reason, size, digest,
                                 m.route))  # fmt: skip


def survey(data: bytes, path: RelPath, label: str, limits: ImportLimits,
           barred: Barred = lambda _: None,
           beat: Callable[[], object] = lambda: None) -> list[Member]:  # fmt: skip
    """كل ما في الأرشيف بترتيب ثابت، وكل حاوية قبل ما فيها. ``FileRejected``: لا يُفتح منه شيء.

    ``barred``: حالة أرشيف استبعده شخص، فلا يُفتح."""
    work = _Survey(limits, barred, beat,
                   _Budget(limits.max_archive_entries, limits.max_uncompressed_bytes))  # fmt: skip
    work.inside(data, path, label, (), 1)
    return work.found


class Loader:
    """محتوى الأعضاء واحداً واحداً. يُبقي مفتوحاً ما تداخل حتى العضو الحالي وحده."""

    def __init__(self, data: bytes, limits: ImportLimits) -> None:
        self._limits = limits
        self._open = [(data, entries(data, limits.max_archive_entries))]
        self._route: tuple[int, ...] = ()

    def read(self, member: Member) -> bytes:
        *above, last = member.route
        same = 0
        while same < min(len(above), len(self._route)) and above[same] == self._route[same]:
            same += 1
        del self._open[same + 1 :]
        for number in above[same:]:
            data, listed = self._open[-1]
            inner = _read(data, listed[number], self._limits)
            self._open.append((inner, entries(inner, self._limits.max_archive_entries)))
        self._route = tuple(above)
        data, listed = self._open[-1]
        return _read(data, listed[last], self._limits)
