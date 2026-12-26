"""فتح ZIP غير موثوق بلا قاعدة (T-413): الحدود، والأسماء، والهوية، وذروة الذاكرة."""

from __future__ import annotations

import ast
import struct
import tracemalloc
import zipfile
import zlib
from pathlib import Path

import pytest

import app.integration
from app.integration.file_import import inspect
from app.integration.port import MESSAGES, FileRejected, ImportLimits
from app.integration.sources import folder, reasons
from app.integration.sources.archive import archive_code, members, survey
from app.integration.zip_reader import entries, unpack
from tests import file_samples as s
from tests.archive_samples import Part, deflate, files, raw_zip, zeros

LIMITS = ImportLimits.from_defaults()
MB = 1 << 20
CSV = s.csv_file()


def small(**changes):
    values = {n: getattr(LIMITS, n) for n in LIMITS.__dataclass_fields__}
    return ImportLimits(**values | changes)


def read(data, limits=LIMITS, **kw):
    """المروران كما في الجرد: كل عضو ومحتواه إن لم يُحكم عليه."""
    survey(data, limits)
    return members(data, ("a.zip",), "a.zip", limits, **kw)


def opened(data, limits=LIMITS, **kw):
    return [m for m, _ in read(data, limits, **kw)]


def told(data, limits=LIMITS):
    return {m.label.removeprefix("a.zip/"): (m.state, m.reason) for m in opened(data, limits)}


def refused(data, limits=LIMITS):
    with pytest.raises(FileRejected) as caught:
        opened(data, limits)
    return caught.value.code


READ = ("", "")


# --- ما يُفتح ---


def test_every_file_is_a_member_and_reads_back_byte_for_byte():
    inner = files(**{"c.csv": CSV})
    data = raw_zip([
        Part("تقارير/"), Part("تقارير/أول.csv", CSV), Part("inner.zip", inner),
        Part("z.png", s.png(), 0),
    ])  # fmt: skip
    found = opened(data)
    assert [(m.label, m.state, m.reason, m.name) for m in found] == [
        ("a.zip/تقارير/أول.csv", "", "", "أول.csv"),
        ("a.zip/inner.zip", "opened", "archive_opened", "inner.zip"),
        ("a.zip/inner.zip/c.csv", "", "", "c.csv"), ("a.zip/z.png", "", "", "z.png")]  # fmt: skip
    assert found[2].parent == found[1].path and found[1].parent == ("a.zip",)
    assert [content for _, content in read(data)] == [CSV, None, CSV, s.png()]
    # ومن بعد كل عضو، ومنه أرشيف كُتب صفه ولم يُكتب ما فيه
    for n, m in enumerate(found):
        assert opened(data, after=m.route) == found[n + 1 :]


def test_archives_of_the_standard_library_open(tmp_path):
    for method in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
        assert told(s.package({"a.csv": CSV, "ملف.csv": "x,y"}, method)) == {
            "a.csv": READ, "ملف.csv": READ}  # fmt: skip
    large = b"".join(b"%d,%d\n" % (n, n * n) for n in range(50_000))
    place = tmp_path / "s.zip"  # حجمه بعد محتواه، وحقول ZIP64 كما يكتبها الضغط المتدفق
    with zipfile.ZipFile(place, "w", zipfile.ZIP_DEFLATED) as z:
        with z.open("b.csv", "w", force_zip64=True) as handle:
            handle.write(large)
        z.comment = b"PK\x05\x06 in a comment"
    [member] = opened(place.read_bytes())
    assert (member.state, member.size) == ("", len(large))
    data = files(**{"a.csv": CSV})
    end = struct.unpack("<4s4H2LH", data[-22:])
    wide = struct.pack("<4sQ2H2L4Q", b"PK\x06\x06", 44, 45, 45, 0, 0, 1, 1, end[5], end[6])
    where = struct.pack("<4sLQL", b"PK\x06\x07", 0, len(data) - 22, 1)
    tail = struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, 0xFFFF, 0xFFFF, 2**32 - 1, 2**32 - 1, 0)
    assert told(data[:-22] + wide + where + tail) == {"a.csv": READ}


@pytest.mark.parametrize(("data", "name", "code"), [
    (files(a=b"x"), "a.zip", "opened"), (files(a=b"x"), "A.ZIP", "opened"),
    (files(a=b"x"), "نسخة", "opened"), (files(a=b"x"), "a.odt", None),
    (files(a=b"x"), "a.xlsb", None), (files(a=b"x"), "a.docm", None), (s.docx(), "a.docx", None),
    (files(a=b"x"), "a.pdf", "extension_mismatch"), (s.pdf(), "a.zip", "extension_mismatch"),
    (b"\0" * 900, "a.zip", "opened"), (b"Rar!\x1a\x07\x01\x00", "a.rar", "archive_not_opened"),
    (b"Rar!\x1a\x07\x01\x00", "a.zip", "archive_not_opened"),
    (b"7z\xbc\xaf\x27\x1c", "b.bin", "archive_not_opened"),
    (b"7z\xbc\xaf\x27\x1c", "b.pdf", "extension_mismatch"),
    (b"\x1f\x8b\x08", "a.tgz", "archive_not_opened"), (b"x", "a.7z", "archive_not_opened"),
    (b"\0" * 257 + b"ustar", "x", "archive_not_opened"), (s.png(), "a.png", None),
])  # fmt: skip
def test_what_is_opened_and_what_is_named(data, name, code):
    assert archive_code(data, name) == code


# --- ما يُرفض كله ---


@pytest.mark.parametrize(("data", "code"), [
    (b"\0" * 900, "malformed"), (files(a=CSV)[:-30], "malformed"),
    (files(a=CSV)[40:], "malformed"), (raw_zip([]), "empty"), (raw_zip([Part("d/")]), "empty"),
    (raw_zip([Part("a", b"x")], count=2), "malformed"),
    (raw_zip([Part("a", b"x"), Part("hidden", b"y")], count=1), "malformed"),
    (s.docx(), "extension_mismatch"),
    (raw_zip([Part("a", CSV), Part("b", CSV, same_as=0)]), "archive_unsafe"),
    (raw_zip([Part(f"{n}", b"x") for n in range(5001)]), "archive_limits"),
])  # fmt: skip
def test_an_archive_that_is_refused_whole_has_one_reason(data, code):
    assert refused(data) == code


def test_the_limits_are_shared_with_what_is_nested():
    """مجموع المفكوك والمداخل للأرشيف الأعلى كله: توزيعها على أرشيفات داخلية لا يزيدها."""
    inner = files(a=bytes(range(256)) * 40, b=bytes(range(256)) * 41)  # نحو 20 كيلوبايت
    data = raw_zip([Part("1.zip", inner), Part("2.zip", inner)])
    assert len(opened(data)) == 6
    assert refused(data, small(max_uncompressed_bytes=30_000)) == "archive_limits"
    assert refused(data, small(max_archive_entries=5)) == "archive_limits"
    assert len(opened(data, small(max_archive_entries=6))) == 6


# --- ملف واحد لا يوقف غيره ---


def test_a_bad_entry_costs_itself_alone():
    broken = bytearray(deflate(CSV * 50))
    broken[10] ^= 0xFF
    link = 0o120777 << 16
    data = raw_zip([
        Part("good.csv", CSV), Part("bomb.csv", size=20 * MB, crc=0, packed=zeros(20 * MB)),
        Part("damaged.csv", CSV * 50, packed=bytes(broken)), Part("crc.csv", CSV, crc=1),
        Part("shorter.csv", CSV, size=5), Part("longer.csv", CSV, size=10**9),
        Part("cut.csv", CSV * 50, packed=deflate(CSV * 50)[:-9]),
        Part("more.csv", CSV, packed=deflate(CSV) + b"hidden"),
        Part("locked.csv", CSV, flags=1), Part("lzma.csv", CSV, method=14, packed=b"x"),
        Part("link", b"../../etc/passwd", attributes=link),
        Part("junction", b"x", attributes=0x400),
        Part("pipe", attributes=0o010600 << 16), Part("empty.csv"), Part("folder/", b"content"),
        Part("old.rar", b"Rar!\x1a\x07\x01\x00"), Part("bad.zip", files(a=CSV)[:-30]),
        Part("void.zip", raw_zip([])), Part("word.zip", s.docx()), Part("last.csv", CSV),
    ])  # fmt: skip
    assert told(data) == {
        "good.csv": READ, "bomb.csv": ("rejected", "archive_bomb"),
        "damaged.csv": ("rejected", "malformed"), "crc.csv": ("rejected", "malformed"),
        "shorter.csv": ("rejected", "malformed"), "longer.csv": ("rejected", "malformed"),
        "cut.csv": ("rejected", "malformed"), "more.csv": ("rejected", "malformed"),
        "locked.csv": ("rejected", "encrypted"), "lzma.csv": ("rejected", "archive_method"),
        "link": ("refused", "link"), "junction": ("refused", "link"),
        "pipe": ("refused", "special_file"), "empty.csv": ("rejected", "empty"),
        "folder": ("refused", "special_file"), "old.rar": ("rejected", "archive_not_opened"),
        "bad.zip": ("rejected", "malformed"), "void.zip": ("rejected", "empty"),
        "word.zip": ("rejected", "extension_mismatch"), "last.csv": READ}  # fmt: skip


def test_a_broken_local_header_costs_its_file():
    data = bytearray(raw_zip([Part("a.csv", CSV), Part("b.csv", CSV)]))
    data[0:4] = b"XXXX"
    assert told(bytes(data)) == {"a.csv": ("rejected", "malformed"), "b.csv": READ}


def test_a_file_over_the_size_limit_stops_there():
    data = raw_zip([Part("big.csv", s.pdf() * 200), Part("a.csv", CSV)])
    assert told(data, small(max_file_bytes=70_000))["big.csv"][1] in ("too_large", "archive_bomb")
    data = raw_zip([Part("big.csv", s.pdf() * 200, 0), Part("a.csv", CSV)])
    assert told(data, small(max_file_bytes=70_000)) == {
        "big.csv": ("rejected", "too_large"), "a.csv": READ}  # fmt: skip


def test_nesting_stops_at_the_setting():
    data = files(**{"deep.csv": CSV})
    for _ in range(4):
        data = files(**{"n.zip": data, "x.csv": CSV})
    found = told(data)
    assert found["n.zip/n.zip/n.zip"] == ("rejected", "archive_too_deep")
    assert found["n.zip/n.zip"] == ("opened", "archive_opened")
    assert found["n.zip/n.zip/x.csv"] == READ and len(found) == 6
    assert told(data, small(max_nesting_depth=1)) == {
        "n.zip": ("rejected", "archive_too_deep"), "x.csv": READ}  # fmt: skip


def test_an_archive_a_person_excluded_is_not_opened():
    data = files(**{"n.zip": files(a=CSV), "x.csv": CSV})
    [inner, _, _] = opened(data)
    found = opened(data, barred=lambda path: ("rejected", "x") if path == inner.path else None)
    assert [(m.state, m.reason) for m in found] == [("rejected", "x"), READ]


# --- الأسماء ---


@pytest.mark.parametrize("name", [
    "../a.csv", "x/../../a.csv", "/etc/passwd", "\\\\server\\a.csv", "C:\\a.csv", "c:a.csv",
    "x\\..\\a.csv", "x/.. /a.csv", "..", "a\0.csv", "", "ط" * 1100,
])  # fmt: skip
def test_a_path_that_leaves_the_archive_is_refused_and_still_listed(name):
    [bad, good] = opened(raw_zip([Part(name, CSV), Part("a.csv", CSV)]))
    assert (bad.state, bad.reason) == ("refused", "archive_path_unsafe")
    assert (good.state, good.label) == ("", "a.zip/a.csv")
    assert len(bad.label) < 220 and "\0" not in bad.label


def test_names_that_repeat_or_look_alike_stay_apart():
    parts = ["a.csv", "a.csv", "A.CSV", "./a.csv", "x//a.csv", "x/a.csv", "a.csv (اسم مكرر 2)"]
    found = opened(raw_zip([Part(n, str(k).encode()) for k, n in enumerate(parts)]))
    assert len({m.path for m in found}) == len({m.label for m in found}) == len(parts)
    assert [m.name for m in found[:4]] == ["a.csv", "a.csv", "A.CSV", "a.csv"]  # بلا لاحقة العرض
    assert found[1].label == "a.zip/a.csv (اسم مكرر 2)"
    # الهوية نفسها في نسخة أخرى من الأرشيف ولو تغير ترتيبه
    again = opened(raw_zip([Part("new.csv", b"n"), Part("A.CSV", b"2")]))
    assert again[1].path == found[2].path


@pytest.mark.parametrize("page", ["cp720", "cp1256"])
@pytest.mark.parametrize(
    "name", ["تقرير الأداء 2025.csv", "خطة/مؤشرات الربع الأول.csv", "لجنة.csv"]
)
def test_arabic_names_of_old_windows_tools_are_readable_and_marked(page, name):
    [member, plain] = opened(raw_zip([Part(name.encode(page), CSV), Part("b.csv", CSV)]))
    assert (member.label, member.guessed, plain.guessed) == (f"a.zip/{name}", True, False)


def test_a_declared_name_is_not_a_guess_and_an_undeclared_one_is():
    raw = "ملف.csv".encode("cp720")
    extra = b"\x01" + struct.pack("<L", zlib.crc32(raw)) + "ملف.csv".encode()
    wrong = b"\x01" + struct.pack("<L", 1) + "آخر.csv".encode()
    tag = lambda body: struct.pack("<HH", 0x7075, len(body)) + body  # noqa: E731
    cases = [
        (Part("ملف.csv", CSV), "ملف.csv", False),
        (Part(raw, CSV, extra=tag(extra)), "ملف.csv", False),
        (Part(raw, CSV, extra=tag(wrong)), "ملف.csv", True),
        (Part("ملف.csv".encode(), CSV), "ملف.csv", True),
        (Part(b"\xff\xfe.csv", CSV, flags=0x800), "\ufffd\ufffd.csv", True),
        (Part(b"caf\x82.csv", CSV), "café.csv", True),
        (Part("a\u202evsc.exe", CSV), "a?vsc.exe", False),
    ]  # fmt: skip
    for part, label, guessed in cases:
        [member] = opened(raw_zip([part]))
        assert (member.label, member.guessed) == (f"a.zip/{label}", guessed)


def test_two_names_no_one_can_read_are_two_files():
    found = opened(raw_zip([Part(b"\xff\x01.csv", b"1", flags=0x800),
                            Part(b"\xfe\x01.csv", b"2", flags=0x800)]))  # fmt: skip
    assert len({m.path for m in found}) == len({m.label for m in found}) == 2


# --- الذاكرة ---


def _directory_bomb() -> bytes:
    """مليون مدخل يشير إلى الملف نفسه، والعدد المعلن 1."""
    row = raw_zip([Part("a", b"x")])
    central = row[row.index(b"PK\x01\x02") : -22]
    head = row[: row.index(b"PK\x01\x02")]
    many = central * 900_000
    return head + many + struct.pack("<4s4H2LH", b"PK\x05\x06", 0, 0, 1, 1, len(many), len(head), 0)


def _quine_like() -> bytes:
    data = raw_zip([Part(f"{n}.csv", size=40 * MB, crc=0, packed=zeros(40 * MB)) for n in range(9)])
    for _ in range(3):
        data = raw_zip([Part(f"{n}.zip", data) for n in range(9)])
    return data


HOSTILE = {
    "bomb": lambda: raw_zip([Part("a.csv", size=1, crc=0, packed=zeros(1024 * MB))]),
    "many bombs": lambda: raw_zip([
        Part(f"{n}.csv", size=1, crc=0, packed=zeros(300 * MB)) for n in range(40)]),
    "nested bombs": _quine_like, "directory": _directory_bomb,
    "long names": lambda: raw_zip([Part("ط" * 32000, b"x", 0) for _ in range(380)]),
    "one large file": lambda: raw_zip([Part("a.csv", bytes(range(256)) * 4 * 48 * 1024, 0)]),
}  # fmt: skip


@pytest.mark.parametrize("case", HOSTILE)
def test_a_hostile_archive_costs_bounded_memory(case, record_property):
    """معيار القبول 2. الذروة فوق حجم الأرشيف نفسه: ملف واحد بحده لا أكثر."""
    data = HOSTILE[case]()
    assert len(data) <= LIMITS.max_file_bytes
    tracemalloc.start()
    try:
        try:
            result = {m.reason for m in opened(data)}
        except FileRejected as exc:
            result = {exc.code}
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    record_property("peak_mb", round(peak / MB, 1))
    print(case, "archive", round(len(data) / MB, 1), "MB, peak", round(peak / MB, 1), "MB", result)
    assert peak < LIMITS.max_file_bytes * 1.5, (case, peak)
    assert result <= {"archive_bomb", "too_large", "archive_limits", "malformed", "archive_opened",
                      "archive_path_unsafe", ""}  # fmt: skip


def test_the_deepest_nesting_holds_one_archive_a_level():
    """أكبر ما يُحمل معاً: أرشيف بحد الملف في كل مستوى، ومجموعها ضمن حد المفكوك."""
    data = raw_zip([Part("a.bin", bytes(range(256)) * 4 * 45 * 1024, 0)])
    for _ in range(2):
        data = raw_zip([Part("n.zip", data, 0)])
    tracemalloc.start()
    *_, (_, content) = read(data)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    print("nested", round(len(data) / MB, 1), "MB, peak", round(peak / MB, 1), "MB")
    assert len(content) == 45 * MB and peak < LIMITS.max_uncompressed_bytes


def test_an_office_file_with_a_million_parts_is_refused_before_they_are_listed():
    data = _directory_bomb()
    tracemalloc.start()
    with pytest.raises(FileRejected) as caught:
        inspect(data, "a.docx", LIMITS)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert caught.value.code == "archive_limits" and peak < 5 * MB


def test_no_piece_is_larger_than_the_chunk():
    data = raw_zip([Part("a", size=1, crc=0, packed=zeros(8 * MB)), Part("b", b"y" * 200_000, 0)])
    for entry in entries(data, 9):
        sizes = [len(piece) for piece in unpack(data, entry)]
        assert max(sizes) <= 65536 and sum(sizes) in (8 * MB, 200_000)


# --- الأسباب ---


def test_the_table_of_reasons_is_total():
    """كل رمز رفض مكتوب في الموصل له نص عربي وخطوة يستطيعها المستخدم، ولا نص لرمز لا يصدر."""
    written = set()
    for path in Path(app.integration.__path__[0]).rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.args
                    and node.func.id in ("FileRejected", "_Exceeded")):  # fmt: skip
                codes = (n for n in ast.walk(node.args[0]) if isinstance(n, ast.Constant))
                written |= {n.value for n in codes if isinstance(n.value, str)}
    assert written and written <= set(MESSAGES)
    scan = {folder.LINK, folder.SPECIAL, folder.CANNOT_OPEN, folder.CHANGED,
            folder.FOLDER_UNREADABLE, "archive_not_opened", "archive_too_deep",
            "archive_path_unsafe", reasons.ARCHIVE_UNREADABLE, reasons.PARSER_FAILED,
            reasons.STORAGE_FULL}  # fmt: skip
    for code in set(MESSAGES) | scan:
        text, action = reasons.REASONS[code]
        assert reasons.said(code) == text
        assert any("ء" <= c <= "ي" for c in text) and action.strip()
        assert action != "لا يلزمك شيء", code
    other = {"all_pages_read", "some_pages_unread", "no_text_found", "content_unreadable",
             "attempts_exhausted", "not_extracted_yet", "attempt_died", "new_extractor_version",
             "same_content", "excluded_by_person", "missing_from_source"}  # fmt: skip
    assert set(reasons.REASONS) == set(MESSAGES) | scan | other
