"""فتح ZIP وجده الجرد: كل ملف فيه عضو بحالته ومساره داخل الأرشيف (T-413؛ DS-11.R007).

**مروران.** ``survey`` يفك الأرشيف كله مرة ولا يُبقي من محتواه شيئاً، فيُعرف قبل أول كتابة أن المجموع
ضمن الحد. ما تجاوزه يُرفض أرشيفاً كاملاً بسبب واحد، ولا يُفتح بعضه ويسقط بعضه. ثم ``members`` تقرأ
الأعضاء واحداً واحداً، من حيث وقفت الدفعة السابقة. والحدود على ما فُك فعلاً لا
على ما أعلنه الأرشيف، ومشتركة بينه وبين ما تداخل فيه.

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
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass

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
    """رقم المدخل في كل أرشيف حتى هذا، ومنه يُستأنف. لا ترتيبه في القائمة: استبعاد أرشيف داخلي بين
    دفعتين يغيّرها."""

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


# --- الأعضاء ---


@dataclass(frozen=True, slots=True)
class _Listed:
    """مدخل عُرف اسمه وهويته ولم يُقرأ محتواه."""

    number: int
    entry: ZipEntry
    key: RelPath
    shown: str
    name: str
    guessed: bool
    refused: str | None


def _listed(data: bytes, limits: ImportLimits, budget: _Budget | None) -> list[_Listed]:
    """ملفات الأرشيف بترتيبه، بلا مجلداته كما لا يُعد المجلد في الجرد."""
    found = entries(data, limits.max_archive_entries)
    if budget is not None:
        budget.count(len(found))
    names = _names(found)
    if any(text == "[Content_Types].xml" for text, _ in names):
        raise FileRejected("extension_mismatch")  # وثيقة Office باسم أرشيف
    seen: Counter[bytes] = Counter()
    repeats: Counter[str] = Counter()
    shown: set[str] = set()
    listed: list[_Listed] = []
    for number, (entry, (text, guessed)) in enumerate(zip(found, names, strict=True)):
        folder = text.endswith(("/", "\\"))
        if folder and not entry.size and entry.packed <= 2:
            continue
        seen[entry.raw_name] += 1
        unsafe = _leaves(entry, text)
        clean = _clean(text.replace("\\", "/"))
        if unsafe:
            clean = clean[:_SHOWN_WHEN_UNSAFE]
        else:
            clean = "/".join(p for p in clean.split("/") if p not in ("", ".")) or "?"
        label = clean
        while label in shown:
            repeats[clean] += 1
            label = f"{clean} (اسم مكرر {repeats[clean] + 1})"
        shown.add(label)
        key = (INSIDE, hashlib.sha256(entry.raw_name).hexdigest(), str(seen[entry.raw_name]))
        refused = UNSAFE_PATH if unsafe else SPECIAL if folder else _kind(entry)
        listed.append(_Listed(number, entry, key, label, clean.rsplit("/", 1)[-1], guessed,
                              refused))  # fmt: skip
    if not listed:
        raise FileRejected("empty")
    return listed


@dataclass(frozen=True)
class _Walk:
    limits: ImportLimits
    barred: Barred
    after: tuple[int, ...] = ()
    budget: _Budget | None = None

    def inside(self, data: bytes, listed: list[_Listed], path: RelPath, label: str,
               route: tuple[int, ...]) -> Iterator[tuple[Member, bytes | None]]:  # fmt: skip
        take = self.budget.take if self.budget else lambda _: None
        for one in listed:
            here = (*route, one.number)
            if here < self.after[: len(here)]:
                continue
            state, reason, size, digest = "", "", None, None
            content: bytes | None = None
            inner: list[_Listed] = []
            place, name = (*path, *one.key), f"{label}/{one.shown}"
            if one.refused:
                state, reason = "refused", one.refused
            else:
                try:
                    content = _read(data, one.entry, self.limits, take)
                    size, digest = len(content), hashlib.sha256(content).hexdigest()
                    state, reason, inner = self._judge(content, one.name, place, len(here))
                except _Exceeded:
                    raise
                except FileRejected as exc:
                    state, reason = "rejected", exc.code
            if here > self.after:
                member = Member(place, name, one.name, one.guessed, state, reason, size, digest,
                                here)  # fmt: skip
                yield member, None if state else content
            if content is not None and inner:
                yield from self.inside(content, inner, place, name, here)

    def _judge(self, content: bytes, name: str, path: RelPath,
               depth: int) -> tuple[str, str, list[_Listed]]:  # fmt: skip
        code = archive_code(content, name)
        if code != OPENED:
            return "rejected" if code else "", code or "", []
        barred = self.barred(path)
        if barred is not None:
            return *barred, []
        if depth >= self.limits.max_nesting_depth:
            return "rejected", TOO_DEEP, []
        return OPENED, ARCHIVE_OPENED, _listed(content, self.limits, self.budget)


def survey(data: bytes, limits: ImportLimits, beat: Callable[[], object] = lambda: None) -> None:
    """يفك الأرشيف وما تداخل فيه كله ولا يُبقي شيئاً. ``FileRejected``: يُرفض كاملاً بسبب واحد."""
    budget = _Budget(limits.max_archive_entries, limits.max_uncompressed_bytes)
    walk = _Walk(limits, lambda _: None, budget=budget)
    for _ in walk.inside(data, _listed(data, limits, budget), (), "", ()):
        beat()


def members(data: bytes, path: RelPath, label: str, limits: ImportLimits,
            barred: Barred = lambda _: None,
            after: tuple[int, ...] = ()) -> Iterator[tuple[Member, bytes | None]]:  # fmt: skip
    """أعضاء أرشيف اجتاز ``survey``، وكل حاوية قبل ما فيها، ومع ما لم يُحكم عليه محتواه.

    ``after``: موضع آخر عضو كُتب. ما قبله لا يُقرأ. و ``barred``: حالة أرشيف داخلي استبعده شخص."""
    return _Walk(limits, barred, after).inside(data, _listed(data, limits, None), path, label, ())
