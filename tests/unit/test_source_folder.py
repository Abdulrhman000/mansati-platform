"""T-410: جذور المشغّل، والاحتواء، وترتيب السرد، على قرص النظام الذي يعمل عليه الاختبار."""

from __future__ import annotations

import os
import subprocess
import sys

import pytest

from app.integration.sources import folder as f
from app.integration.sources import roots
from app.integration.sources.scan import ARCHIVE, archive_code
from tests import file_samples as s

LIMIT = 1000
WINDOWS = sys.platform == "win32"


def write(root, *paths):
    for path in paths:
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(path.encode())


def link(at, target):
    try:
        at.symlink_to(target, target_is_directory=target.is_dir())
    except OSError:
        pytest.skip("إنشاء رابط رمزي يحتاج صلاحية على هذا الجهاز؛ junction يُختبر بلا صلاحية")


def folder_link(at, target):
    """رابط مجلد بما يتيحه النظام بلا صلاحية: junction على Windows ورابط رمزي على غيره."""
    if WINDOWS:
        subprocess.run(["cmd", "/c", "mklink", "/J", str(at), str(target)],  # noqa: S603, S607
                       check=True, capture_output=True)  # fmt: skip
    else:
        at.symlink_to(target, target_is_directory=True)


def seen(folder, after=None):
    return [("/".join(e.path), e.problem) for e in folder.walk(after)]


# --- الجذور ---


def config(tmp_path, text):
    path = tmp_path / "roots.toml"
    path.write_text(text, encoding="utf-8")
    return {roots.ROOTS_FILE_ENV: str(path)}


def test_the_operator_names_the_roots(tmp_path):
    place = (tmp_path / "docs").as_posix()
    assert roots.load({}) == {}
    found = roots.load(config(tmp_path, f'[roots.documents]\npath = "{place}"\n'))
    assert found == {"documents": tmp_path / "docs"}


@pytest.mark.parametrize("text", [
    "roots = 1", "[other]\na = 1", '[roots.a]\npath = "relative/x"', "[roots.a]\npath = 3",
    '[roots.A]\npath = "/srv/x"', '[roots.a]\npath = "/"', '[roots.a]\nfolder = "/srv/x"',
    '[roots.a]\npath = "C:/x/../y"', "not toml",
])  # fmt: skip
def test_a_bad_roots_file_stops_the_start(tmp_path, text):
    with pytest.raises(roots.SourceConfigError) as refused:
        roots.load(config(tmp_path, text))
    assert "/srv/x" not in str(refused.value)
    with pytest.raises(roots.SourceConfigError):
        roots.load({roots.ROOTS_FILE_ENV: str(tmp_path / "missing.toml")})


@pytest.mark.parametrize("value", [
    "..", "a/../b", "a/..", "/etc", "\\Windows", "C:\\x", "C:x", "\\\\server\\share", "//server/x",
    "\\\\?\\C:\\x", "a//b", ".", "a/./b", "a\x00b", "a\nb", "a.", "a /b", " ", "a:stream", "/",
    "x" * 1001, "\ud800",
])  # fmt: skip
def test_a_folder_that_leaves_its_root_is_refused(value):
    with pytest.raises(roots.SourceInvalid) as refused:
        roots.folder_parts(value)
    assert (refused.value.code, refused.value.field) == ("folder_not_allowed", "folder")


def test_a_relative_folder_is_accepted_with_either_separator():
    assert roots.folder_parts("") == ()
    assert roots.folder_parts("تقارير\\2025/") == ("تقارير", "2025") == roots.folder_parts(
        "تقارير/2025")  # fmt: skip


# --- الاحتواء ---


def test_the_order_is_stable_and_resumes_after_any_file(tmp_path):
    names = ["b.txt", "a/2.txt", "a/1.txt", "a.txt", "a/z/ملف عربي.txt", "c/x.txt", "ب.txt"]
    write(tmp_path, *names)
    with f.Folder(tmp_path, ()) as folder:
        every = [e.path for e in folder.walk()]
        assert sorted("/".join(p) for p in every) == sorted(names)
        for at, path in enumerate(every):
            assert [e.path for e in folder.walk(path)] == every[at + 1 :]
        # الموضع يبقى صالحاً ولو حُذف ملفه أو مجلده
        assert [e.path for e in folder.walk(("a", "1.txtx"))][0] == ("a", "2.txt")
        assert ("b.txt",) == [e.path for e in folder.walk(("aa", "gone"))][0]


def test_a_folder_link_is_named_and_never_entered(tmp_path):
    write(tmp_path, "root/in.txt", "outside/secret.txt")
    folder_link(tmp_path / "root" / "way out", tmp_path / "outside")
    with f.Folder(tmp_path / "root", ()) as folder:
        assert seen(folder) == [("in.txt", None), ("way out", f.LINK)]
        with pytest.raises(f.Unread) as refused:
            folder.read(("way out", "secret.txt"), LIMIT)
    assert refused.value.code == f.LINK
    with pytest.raises(f.FolderUnavailable):  # مجلد المصدر نفسه رابط
        f.Folder(tmp_path / "root", ("way out",))


def test_a_file_link_is_named_and_never_read(tmp_path):
    write(tmp_path, "root/in.txt", "secret.txt")
    link(tmp_path / "root" / "to.txt", tmp_path / "secret.txt")
    link(tmp_path / "root" / "broken.txt", tmp_path / "nothing")
    with f.Folder(tmp_path / "root", ()) as folder:
        assert seen(folder) == [("broken.txt", f.LINK), ("in.txt", None), ("to.txt", f.LINK)]
        with pytest.raises(f.Unread) as refused:
            folder.read(("to.txt",), LIMIT)
    assert refused.value.code == f.LINK


def test_a_folder_swapped_for_a_link_after_the_listing_is_not_followed(tmp_path):
    """بين السرد والفتح: المجلد نفسه صار رابطاً إلى خارج الجذر، والاسم نفسه موجود هناك."""
    write(tmp_path, "root/sub/x.txt", "outside/x.txt")
    with f.Folder(tmp_path / "root", ()) as folder:
        walk = folder.walk()
        entry = next(walk)
        (tmp_path / "root" / "sub").rename(tmp_path / "moved")
        folder_link(tmp_path / "root" / "sub", tmp_path / "outside")
        with pytest.raises(f.Unread) as refused:
            folder.read(entry.path, LIMIT)
        assert refused.value.code == f.LINK


def test_what_is_read_is_the_whole_file_or_its_size(tmp_path):
    write(tmp_path, "a.txt")
    before = sorted((p, p.stat().st_mtime_ns) for p in tmp_path.rglob("*"))
    with f.Folder(tmp_path, ()) as folder:
        found = folder.read(("a.txt",), LIMIT)
        assert (found.data, found.size) == (b"a.txt", 5) and found.modified is not None
        assert (folder.read(("a.txt",), 4).data, folder.read(("a.txt",), 4).size) == (None, 5)
        with pytest.raises(f.Gone):
            folder.read(("zz.txt",), LIMIT)
    assert sorted((p, p.stat().st_mtime_ns) for p in tmp_path.rglob("*")) == before


def test_a_file_that_changes_while_it_is_read_is_not_taken(tmp_path, monkeypatch):
    write(tmp_path, "a.txt")
    real, calls = os.fstat, []

    def grows(fd):
        found = real(fd)
        calls.append(fd)
        if len(calls) == 1:
            with (tmp_path / "a.txt").open("ab") as handle:
                handle.write(b"+")
        return found

    with f.Folder(tmp_path, ()) as folder:
        monkeypatch.setattr(f.os, "fstat", grows)
        with pytest.raises(f.Unread) as refused:
            folder.read(("a.txt",), LIMIT)
    assert refused.value.code == f.CHANGED


def test_a_folder_that_cannot_be_listed_is_one_entry(tmp_path, monkeypatch):
    write(tmp_path, "a/1.txt", "b/2.txt")
    with f.Folder(tmp_path, ()) as folder:
        real = folder._access.names

        def names(path):
            if path == ("a",):
                raise PermissionError
            return real(path)

        monkeypatch.setattr(folder._access, "names", names)
        assert seen(folder) == [("a", f.FOLDER_UNREADABLE), ("b/2.txt", None)]
        assert seen(folder, ("a",)) == [("b/2.txt", None)]


def test_a_missing_folder_is_unavailable_not_empty(tmp_path):
    write(tmp_path, "root/sub/a.txt")
    with pytest.raises(f.FolderUnavailable):
        f.Folder(tmp_path / "none", ())
    with f.Folder(tmp_path / "root", ("sub",)) as folder:
        folder.check()
        (tmp_path / "root" / "sub").rename(tmp_path / "gone")
        with pytest.raises(f.FolderUnavailable):
            folder.check()


def test_a_long_arabic_path_is_read(tmp_path):
    """أطول من 260 محرفاً في مجموعه، واسم الملف قرب حد 255 بايتاً."""
    parts = (
        ("مجلد التقارير السنوية " * 3).strip(),
        ("محاضر الاجتماعات " * 4).strip(),
        "ع" * 110 + ".txt",
    )
    with f.Folder(tmp_path, ()) as folder:
        place = tmp_path if not WINDOWS else type(tmp_path)("\\\\?\\" + str(tmp_path))
        (place / parts[0] / parts[1]).mkdir(parents=True)
        (place / parts[0] / parts[1] / parts[2]).write_bytes(b"x")
        assert [e.path for e in folder.walk()] == [parts]
        assert folder.read(parts, LIMIT).data == b"x"


@pytest.mark.skipif(WINDOWS, reason="أنبوب مسمّى واسم ليس UTF-8 على POSIX وحده")
def test_a_pipe_does_not_hang_and_a_name_that_is_not_utf8_is_kept(tmp_path):
    os.mkfifo(tmp_path / "pipe")
    with open(os.path.join(os.fsencode(tmp_path), b"\xff.txt"), "wb") as handle:
        handle.write(b"x")
    with f.Folder(tmp_path, ()) as folder:
        found = list(folder.walk())
        assert [e.problem for e in found] == [f.SPECIAL, None]
        assert f.shown(found[1].path) == "?.txt"
        assert folder.read(found[1].path, LIMIT).data == b"x"
        with pytest.raises(f.Unread) as refused:
            folder.read(("pipe",), LIMIT)
    assert refused.value.code == f.SPECIAL


# --- الأرشيف ---


@pytest.mark.parametrize(("data", "name", "code"), [
    (s.package({"a.txt": "x"}), "a.zip", ARCHIVE), (s.package({"a.txt": "x"}), "a", ARCHIVE),
    (b"Rar!\x1a\x07\x01\x00", "a.rar", ARCHIVE), (b"7z\xbc\xaf\x27\x1c", "b.bin", ARCHIVE),
    (b"\x1f\x8b\x08", "a.tgz", ARCHIVE), (b"\0" * 257 + b"ustar", "x", ARCHIVE),
    (s.docx(), "a.docx", None), (s.package({"a": "x"}), "a.docm", None),
    (s.package({"a": "x"}), "a.pdf", "extension_mismatch"), (s.png(), "a.png", None),
])  # fmt: skip
def test_an_archive_is_known_without_opening_it(data, name, code, monkeypatch):
    monkeypatch.setattr("zipfile.ZipFile", None)
    assert archive_code(data, name) == code
