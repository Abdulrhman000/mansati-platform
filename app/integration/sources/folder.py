"""قراءة مجلد المصدر: للقراءة وحدها، ولا شيء خارجه (T-410؛ DS-11.R007).

**الاحتواء.** المسار يُفتح أولاً ثم يُفحص ما فُتح فعلاً، فلا فرصة لتبديله بين الفحص والفتح:

- Linux: كل جزء يُفتح نسبةً إلى مقبض المجلد الذي قبله وبلا اتباع رابط (``O_NOFOLLOW``).
- Windows: المقبض المفتوح يُسأل عن مساره النهائي، ويلزم أن يطابق المسار المطلوب.

الرابط الرمزي و junction وكل نقطة إعادة توجيه لا تُتبع، وتُذكر في الجرد. ومنها ملف سحابي غير محفوظ
محلياً على Windows.

**الترتيب** ببايتات الاسم، فموضع آخر ملف يكفي للاستئناف. ما لا يُفتح يُذكر بسببه ولا يُسقط صامتاً.
"""

from __future__ import annotations

import os
import stat
import sys
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

RelPath = tuple[str, ...]
LINK, SPECIAL = "link", "special_file"
FOLDER_UNREADABLE, CANNOT_OPEN, CHANGED = ("folder_unreadable", "cannot_open",
                                           "changed_while_reading")  # fmt: skip


class FolderUnavailable(Exception):  # noqa: N818 - حالة
    """المجلد نفسه غير موجود أو لا يُفتح. لا يُستنتج منه أن ملفاته زالت."""


class Gone(Exception):  # noqa: N818 - حالة
    """زال بين سرد المجلد وفتحه."""


class Unread(Exception):  # noqa: N818 - حالة
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class Entry:
    path: RelPath
    problem: str | None = None
    """``LINK`` أو ``SPECIAL`` أو ``FOLDER_UNREADABLE``. وبلا مشكلة هو ملف عادي لم يُفتح بعد."""


@dataclass(frozen=True)
class Content:
    size: int
    modified: datetime | None
    data: bytes | None
    """``None``: أكبر من الحد فلم يُقرأ."""


def raw(name: str) -> bytes:
    """بايتات الاسم كما هي، ولو كان في النظام اسم ليس UTF-8 صالحاً."""
    return name.encode("utf-8", "surrogatepass")


def shown(path: RelPath) -> str:
    """المسار النسبي للعرض والحفظ. محرف لا يُكتب بـ UTF-8 يصير علامة استفهام."""
    return "/".join(path).encode("utf-8", "replace").decode("utf-8")


if sys.platform == "win32":
    import ctypes
    import msvcrt
    from ctypes import wintypes

    _final_path = ctypes.WinDLL("kernel32", use_last_error=True).GetFinalPathNameByHandleW
    _final_path.argtypes = (wintypes.HANDLE, wintypes.LPWSTR, wintypes.DWORD, wintypes.DWORD)
    _final_path.restype = wintypes.DWORD
    _LONG = "\\\\?\\"

    def _plain(path: str) -> str:
        if path.startswith(_LONG + "UNC\\"):
            path = "\\\\" + path[len(_LONG) + 4 :]
        return os.path.normcase(path.removeprefix(_LONG))

    def _extended(path: str) -> str:
        """بلا حد 260 محرفاً، وبلا تفسير لأسماء الأجهزة."""
        if path.startswith(_LONG):
            return path
        return f"{_LONG}UNC{path[1:]}" if path.startswith("\\\\") else _LONG + path

    def _opened_path(fd: int) -> str:
        buffer = ctypes.create_unicode_buffer(32768)
        size = _final_path(msvcrt.get_osfhandle(fd), buffer, len(buffer), 0)
        if not 0 < size < len(buffer):
            raise OSError("لا مسار نهائي للمقبض")
        return buffer.value

    class _Access:
        def __init__(self, root: Path, sub: RelPath) -> None:
            self._base = os.path.join(_extended(os.path.realpath(root, strict=True)), *sub)
            self._same(self._base)

        def _path(self, path: RelPath) -> str:
            return os.path.join(self._base, *path)

        @staticmethod
        def _same(path: str) -> None:
            if _plain(os.path.realpath(path, strict=True)) != _plain(path):
                raise Unread(LINK)

        def names(self, path: RelPath) -> list[tuple[str, str]]:
            place = self._path(path)
            self._same(place)
            found = []
            with os.scandir(place) as entries:
                for entry in entries:
                    info = entry.stat(follow_symlinks=False)
                    link = info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
                    kind = "folder" if stat.S_ISDIR(info.st_mode) else "file"
                    found.append((entry.name, LINK if link else kind))
            self._same(place)  # مجلد بُدّل برابط أثناء السرد
            return found

        def open(self, path: RelPath) -> int:
            place = self._path(path)
            fd = os.open(place, os.O_RDONLY | os.O_BINARY | os.O_NOINHERIT)
            try:
                if _plain(_opened_path(fd)) != _plain(place):
                    raise Unread(LINK)
            except BaseException:
                os.close(fd)
                raise
            return fd

        def close(self) -> None:
            """لا مقبض يبقى مفتوحاً."""

else:
    import errno

    _FOLDER = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    # O_NONBLOCK: أنبوب مسمّى لا يعلّق العامل.
    _FILE = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC

    def _at(name: str, flags: int, parent: int) -> int:
        try:
            return os.open(name, flags, dir_fd=parent)
        except OSError as exc:  # الرابط: ELOOP، ومع O_DIRECTORY قد يكون ENOTDIR
            if exc.errno in (errno.ELOOP, errno.ENOTDIR):
                raise Unread(LINK) from None
            raise

    class _Access:
        def __init__(self, root: Path, sub: RelPath) -> None:
            self._base = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC)
            try:
                opened = self._folder(sub)
            finally:
                os.close(self._base)
            self._base = opened

        def _folder(self, path: RelPath) -> int:
            """مقبض جديد لمجلد تحت الأصل، جزءاً جزءاً. على المستدعي إغلاقه."""
            fd = os.dup(self._base)
            for name in path:
                try:
                    inner = _at(name, _FOLDER, fd)
                finally:
                    os.close(fd)
                fd = inner
            return fd

        def names(self, path: RelPath) -> list[tuple[str, str]]:
            fd = self._folder(path)
            try:
                with os.scandir(fd) as entries:
                    return [(e.name, LINK if e.is_symlink()
                             else "folder" if e.is_dir(follow_symlinks=False)
                             else "file" if e.is_file(follow_symlinks=False) else SPECIAL)
                            for e in entries]  # fmt: skip
            finally:
                os.close(fd)

        def open(self, path: RelPath) -> int:
            parent = self._folder(path[:-1])
            try:
                return _at(path[-1], _FILE, parent)
            finally:
                os.close(parent)

        def close(self) -> None:
            os.close(self._base)


class Folder:
    """مجلد المصدر مفتوحاً للقراءة. ``sub`` من ``roots.folder_parts``."""

    def __init__(self, root: Path, sub: RelPath) -> None:
        self._root, self._sub = root, sub
        try:
            self._access = _Access(root, sub)
        except (OSError, Unread) as exc:
            raise FolderUnavailable from exc

    def __enter__(self) -> Folder:
        return self

    def __exit__(self, *exc: object) -> None:
        self._access.close()

    def check(self) -> None:
        """يفتح المجلد من جديد ويسرده: مقبض قديم لمجلد زال يُسرد فارغاً بلا خطأ."""
        with Folder(self._root, self._sub) as again:
            again._inside(())

    def walk(self, after: RelPath | None = None) -> Iterator[Entry]:
        """كل ما بعد ``after`` بترتيب ثابت."""
        place = None if after is None else tuple(raw(n) for n in after)
        stack = [iter(self._inside(()))]
        while stack:
            found = next(stack[-1], None)
            if found is None:
                stack.pop()
                continue
            path, kind = found
            key = tuple(raw(n) for n in path)
            if place is not None and key <= place[: len(key)]:
                if kind != "folder" or key != place[: len(key)] or len(place) == len(key):
                    continue
            if kind != "folder":
                yield Entry(path, None if kind == "file" else kind)
                continue
            try:
                stack.append(iter(self._inside(path)))
            except FileNotFoundError:
                continue
            except Unread as exc:
                yield Entry(path, exc.code)
            except OSError:
                yield Entry(path, FOLDER_UNREADABLE)

    def _inside(self, path: RelPath) -> list[tuple[RelPath, str]]:
        try:
            names = sorted(self._access.names(path), key=lambda found: raw(found[0]))
        except (OSError, Unread) as exc:
            if path:
                raise
            raise FolderUnavailable from exc
        return [((*path, name), kind) for name, kind in names]

    def read(self, path: RelPath, limit: int) -> Content:
        """محتوى ملف كاملاً، أو حجمه وحده إن زاد على ``limit``."""
        try:
            fd = self._access.open(path)
        except FileNotFoundError:
            raise Gone from None
        except OSError:
            raise Unread(CANNOT_OPEN) from None
        try:
            before = os.fstat(fd)
            if not stat.S_ISREG(before.st_mode):  # قبل ``fdopen``: يرفض المجلد بخطأ آخر
                raise Unread(SPECIAL)
            if before.st_size > limit:
                return Content(before.st_size, _time(before.st_mtime), None)
            with os.fdopen(fd, "rb", closefd=False) as handle:
                data = handle.read(limit + 1)
            after = os.fstat(fd)
        except OSError:
            raise Unread(CANNOT_OPEN) from None
        finally:
            os.close(fd)
        if (before.st_size, before.st_mtime_ns) != (len(data), after.st_mtime_ns):
            raise Unread(CHANGED)
        return Content(len(data), _time(before.st_mtime), data)


def _time(seconds: float) -> datetime | None:
    try:
        return datetime.fromtimestamp(seconds, UTC)
    except (OverflowError, OSError, ValueError):
        return None
