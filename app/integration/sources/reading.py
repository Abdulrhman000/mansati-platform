"""قراءة دفعة من المجلد ومن الأرشيف الذي فيه، قبل أي كتابة (C19، T-410 و T-413).

**المؤشر** مسار آخر ملف قُرئ. وفي وسط أرشيف يزيد عليه بصمته وموضع آخر عضو، فالدفعة التالية تفتحه
من جديد وتكمل. وإن تغيّر بين دفعتين فهو «تغيّر أثناء قراءته»، ولا يُخلط محتوى نسختين منه.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field, replace
from datetime import datetime

from app.integration.port import FileRejected, ImportLimits
from app.integration.sources.archive import (
    ARCHIVE_OPENED,
    INSIDE,
    OPENED,
    Barred,
    Member,
    archive_code,
    members,
    survey,
)
from app.integration.sources.folder import (
    CHANGED,
    FOLDER_UNREADABLE,
    LINK,
    SPECIAL,
    Content,
    Entry,
    Folder,
    Gone,
    RelPath,
    Unread,
    shown,
)
from app.shared.config import load_defaults


@dataclass(frozen=True)
class ScanLimits:
    batch_files: int
    batch_bytes: int
    stored_bytes: int = 2**63 - 1
    """ما يُحفظ من ملفات المصدر الواحد."""

    @classmethod
    def from_defaults(cls) -> ScanLimits:
        found = load_defaults()
        return cls(*(int(found[f"connectors.local_folder.{name}"].value)
                     for name in ("batch_files", "batch_bytes", "max_stored_bytes")))  # fmt: skip


@dataclass(frozen=True)
class Found:
    path: RelPath
    state: str = ""
    """فارغة: ملف قُرئ ولم يُحكم عليه بعد."""
    reason: str = ""
    size: int | None = None
    modified: datetime | None = None
    sha256: str | None = None
    data: bytes | None = None
    member: Member | None = None
    """عضو أرشيف: اسمه المعروض وحاويته. و ``None`` لملف في المجلد نفسه."""

    @property
    def label(self) -> str:
        return shown(self.path) if self.member is None else self.member.label

    @property
    def name(self) -> str:
        return shown(self.path[-1:]) if self.member is None else self.member.name

    @property
    def parent(self) -> RelPath | None:
        return None if self.member is None else self.member.parent

    @property
    def guessed(self) -> bool:
        return self.member is not None and self.member.guessed


def judge(entry: Entry, folder: Folder, max_bytes: int) -> Found | None:
    """``None``: زال قبل فتحه، فليس مما وُجد. ``OPENED`` ومعه محتواه: ZIP لم يُفتح بعد."""
    path = entry.path
    if entry.problem is not None:
        state = "unreadable" if entry.problem == FOLDER_UNREADABLE else "refused"
        return Found(path, state, entry.problem)
    try:
        content: Content = folder.read(path, max_bytes)
    except Gone:
        return None
    except Unread as exc:
        refused = exc.code in (LINK, SPECIAL)
        return Found(path, "refused" if refused else "unreadable", exc.code)
    size, modified, data = content.size, content.modified, content.data
    if data is None:
        return Found(path, "rejected", "too_large", size, modified)
    digest = hashlib.sha256(data).hexdigest()
    code = "empty" if not data else archive_code(data, shown(path[-1:]))
    if code == OPENED:
        return Found(path, OPENED, ARCHIVE_OPENED, size, modified, digest, data)
    if code is not None:
        return Found(path, "rejected", code, size, modified, digest)
    return Found(path, "", "", size, modified, digest, data)


@dataclass
class _Batch:
    limits: ScanLimits
    found: list[Found] = field(default_factory=list)
    held: int = 0

    def add(self, found: Found) -> bool:
        """``True``: امتلأت."""
        self.found.append(found)
        self.held += len(found.data or b"")
        return (len(self.found) >= self.limits.batch_files
                or self.held >= self.limits.batch_bytes)  # fmt: skip


def _place(cursor: RelPath | None) -> tuple[RelPath | None, str | None, tuple[int, ...]]:
    """مسار آخر ملف، وبصمة الأرشيف الذي لم يكتمل وموضع آخر عضو كُتب منه."""
    if cursor is None or INSIDE not in cursor:
        return cursor, None, ()
    at = cursor.index(INSIDE)
    return cursor[:at], cursor[at + 1], tuple(map(int, cursor[at + 2 :]))


def gather(folder: Folder, cursor: RelPath | None, limits: ImportLimits, batch_limits: ScanLimits,
           barred: Barred,
           beat: Callable[[], object]) -> tuple[list[Found], RelPath | None]:  # fmt: skip
    """ملفات الدفعة ومؤشر ما بعدها، أو ``None`` إن انتهى المجلد."""
    batch = _Batch(batch_limits)
    place, digest, start = _place(cursor)

    def rest() -> Iterator[Entry]:
        if digest is not None and place is not None:
            yield Entry(place)
        yield from folder.walk(place)

    for entry in rest():
        found = judge(entry, folder, limits.max_file_bytes)
        beat()
        resumed, digest = digest, None
        if found is None:
            continue
        if resumed is not None and found.sha256 != resumed and found.state != "unreadable":
            found = Found(found.path, "unreadable", CHANGED, found.size, found.modified)
        if found.state != OPENED:
            if batch.add(found):
                return batch.found, found.path
            continue
        stay = barred(found.path)
        if stay is not None:
            if batch.add(replace(found, state=stay[0], reason=stay[1], data=None)):
                return batch.found, found.path
            continue
        data, mark = found.data or b"", (*found.path, INSIDE, found.sha256 or "")
        if resumed is None:
            try:
                survey(data, limits, beat)
            except FileRejected as exc:
                if batch.add(replace(found, state="rejected", reason=exc.code, data=None)):
                    return batch.found, found.path
                continue
            if batch.add(replace(found, data=None)):
                return batch.found, mark
        for m, content in members(data, found.path, found.label, limits, barred,
                                  start if resumed is not None else ()):  # fmt: skip
            beat()
            if batch.add(Found(m.path, m.state, m.reason, m.size, None, m.sha256, content, m)):
                return batch.found, (*mark, *map(str, m.route))
    return batch.found, None
