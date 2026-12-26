"""T-016-cont: رسائل Outlook MSG بـ olefile، وكاتب CFB الحتمي، والمرفقات والتداخل (C19، DS-07.R011،
CR-002)."""

from __future__ import annotations

import dataclasses
import io
import struct

import olefile
import pytest

from app.integration import cfb, outlook, sniff
from app.integration.api import FileRejected, ImportLimits, inspect
from tests import file_samples as s
from tests.unit.test_integration_import import connector, fakes, system  # noqa: F401 - مثبّتة

LIMITS = ImportLimits.from_defaults()


def limits(**over: int) -> ImportLimits:
    return dataclasses.replace(LIMITS, **over)


def code(data: bytes, name: str = "m.msg", lim: ImportLimits = LIMITS) -> str:
    with pytest.raises(FileRejected) as caught:
        inspect(data, name, lim)
    return caught.value.code


def meta(**kwargs) -> dict:
    return inspect(s.msg(**kwargs), "m.msg", LIMITS).metadata


# --- البيانات الوصفية بشكل EML ---


def test_msg_metadata_matches_the_email_shape():
    result = inspect(s.msg(attachments=[("r.pdf", s.pdf()), ("c.png", s.png())]), "m.msg", LIMITS)
    assert result.media_type == sniff.MSG
    assert result.metadata == {
        "kind": "email", "from": "planning@example.gov", "to": ["a@example.gov", "b@example.gov"],
        "cc": ["c@example.gov"], "sent_at": "2025-03-04T07:00:00+00:00",
        "subject": "تقرير الربع الأول", "message_id": "<m1@example.gov>", "attachments_count": 2,
        "has_body": True, "attachments_not_extracted": 0,
    }  # fmt: skip
    assert [(a.name, a.data) for a in result.attachments] == [
        ("r.pdf", s.pdf()),
        ("c.png", s.png()),
    ]


def test_eml_and_msg_of_the_same_message_give_the_same_metadata():
    eml = inspect(s.eml([("r.pdf", s.pdf(), "application/pdf")]), "m.eml", LIMITS).metadata
    assert meta(attachments=[("r.pdf", s.pdf())]) == eml


def test_metadata_and_bytes_are_deterministic():
    assert s.nested_msg(2) == s.nested_msg(2)
    first, second = (inspect(s.nested_msg(2), "m.msg", LIMITS) for _ in range(2))
    assert first == second
    child = first.attachments[0]
    assert inspect(child.data, child.name, LIMITS) == inspect(bytes(child.data), child.name, LIMITS)


def test_missing_fields_give_nulls_and_bcc_is_left_out():
    got = meta(subject=None, sent=None, recipients=[(3, "hidden@example.gov"), (1, "")])
    assert (got["subject"], got["sent_at"], got["to"], got["cc"]) == (None, None, [], [])


def test_sender_address_fallbacks_and_exchange_addresses():
    exchange = {("__substg1.0_0064001F",): s._u("EX"),
                ("__substg1.0_0065001F",): s._u("/O=ORG/CN=RECIPIENTS/CN=X")}  # fmt: skip
    assert meta(extra=exchange)["from"] is None
    sender = exchange | {("__substg1.0_0C1E001F",): s._u("smtp"),
                         ("__substg1.0_0C1F001F",): s._u("sender@example.gov")}  # fmt: skip
    assert meta(extra=sender)["from"] == "sender@example.gov"
    direct = {("__substg1.0_5D02001F",): s._u("x" * 400)}
    assert len(meta(extra=direct)["from"]) == 320


def _with_codepage(page: int) -> dict:
    streams = s.msg_streams(subject=None)
    props = streams[("__properties_version1.0",)]
    streams[("__properties_version1.0",)] = props + struct.pack("<HHIi4x", 3, 0x3FFD, 6, page)
    return streams


def test_ansi_strings_use_the_message_codepage():
    streams = _with_codepage(1256)
    streams[("__substg1.0_0037001E",)] = "تقرير".encode("cp1256") + b"\x00"
    assert inspect(cfb.write(streams), "m.msg", LIMITS).metadata["subject"] == "تقرير"
    unknown = _with_codepage(99999)
    unknown[("__substg1.0_0037001E",)] = b"caf\xe9"
    assert inspect(cfb.write(unknown), "m.msg", LIMITS).metadata["subject"] == "café"


def test_out_of_range_send_time_is_null():
    streams = s.msg_streams(sent=None)
    streams[("__properties_version1.0",)] += struct.pack("<HHIQ", 0x40, 0x39, 6, 2**64 - 1)
    assert inspect(cfb.write(streams), "m.msg", LIMITS).metadata["sent_at"] is None


# --- المرفقات ---


def test_reference_and_ole_attachments_are_not_followed():
    streams = s.msg_streams(attachments=[("a.pdf", s.pdf())])
    ref = "__attach_version1.0_#00000001"
    streams[(ref, "__properties_version1.0")] = s._props(8, {0x3705: s._long(2)})
    streams[(ref, "__substg1.0_3707001F")] = s._u("\\\\server\\share\\x.pdf")
    ole = "__attach_version1.0_#00000002"
    streams[(ole, "__properties_version1.0")] = s._props(8, {0x3705: s._long(6)})
    streams[(ole, "__substg1.0_3701000D", "CONTENTS")] = b"x"
    result = inspect(cfb.write(streams), "m.msg", LIMITS)
    assert [a.name for a in result.attachments] == ["a.pdf"]
    assert result.metadata["attachments_count"] == 1
    assert result.metadata["attachments_not_extracted"] == 2  # المرجع و OLE (Q-176)


def test_attachment_names_are_basenames_with_fallback():
    streams = s.msg_streams(attachments=[("..\\..\\evil/../x.pdf", s.pdf()), ("", s.png())])
    del streams[("__attach_version1.0_#00000001", "__substg1.0_3707001F")]
    streams[("__attach_version1.0_#00000001", "__properties_version1.0")] = s._props(8, {})
    names = [a.name for a in inspect(cfb.write(streams), "m.msg", LIMITS).attachments]
    assert names == ["x.pdf", "attachment-2"]


def test_too_many_attachments_reject_the_whole_message():
    data = s.msg(attachments=[(f"{i}.pdf", s.pdf()) for i in range(3)])
    assert code(data, lim=limits(max_attachments=2)) == "archive_limits"


def test_embedded_message_becomes_a_standalone_msg():
    result = inspect(s.nested_msg(1), "m.msg", LIMITS)
    (child,) = result.attachments
    assert child.name == "attachment-1.msg" and child.data.startswith(cfb.MAGIC)
    inner = inspect(child.data, child.name, LIMITS)
    assert (inner.metadata["subject"], [a.name for a in inner.attachments]) == (
        "level-0", ["chart.png"])  # fmt: skip


def test_nested_messages_extracted_up_to_the_depth_limit(fakes):  # noqa: F811
    rows, _ = fakes
    result = connector(max_nesting_depth=2).import_file(None, system(), s.nested_msg(3), "m.msg")
    chain, node = [], result
    while node.attachments:
        node = node.attachments[0]
        chain.append((node.file.depth, node.file.media_type))
    assert chain == [(1, sniff.MSG), (2, sniff.MSG)]
    assert node.skipped_beyond_depth == 1
    assert len(rows) == 3
    deep = connector(max_nesting_depth=4).import_file(None, system(), s.nested_msg(3), "m.msg")
    for _ in range(4):
        (deep,) = deep.attachments
    assert (deep.file.media_type, deep.file.depth) == ("image/png", 4)


# --- الرفض: الانتحال والتلف والحدود ---


def test_spoofed_and_foreign_containers_rejected():
    assert code(s.msg(), "m.eml") == "extension_mismatch"
    assert code(s.eml(), "m.msg") == "extension_mismatch"
    legacy_doc = cfb.write({("WordDocument",): b"x" * 100, ("1Table",): b"y"})
    assert code(legacy_doc, "a.doc") == "old_office_format"
    # Office يغلف الوثيقة الحديثة المحمية بكلمة مرور في الحاوية نفسها
    locked = cfb.write({("EncryptionInfo",): b"x" * 100, ("EncryptedPackage",): b"y"})
    assert code(locked, "a.docx") == "encrypted"
    assert code(cfb.write({("Other",): b"x"}), "a.vsd") == "unsupported_type"


@pytest.mark.parametrize(
    "data",
    [
        s.msg()[:700],
        s.msg()[:512] + b"\xff" * 2048,
        cfb.MAGIC + b"\x00" * 2000,
    ],
)
def test_corrupted_msg_rejected(data):
    assert code(data) == "malformed"


def _dir_offset(data: bytes, name: str) -> int:
    (first,) = struct.unpack_from("<I", data, 48)
    at = 512 + first * 512
    while data[at : at + 64].decode("utf-16-le").split("\0")[0] != name:
        at += 128
    return at


def test_declared_sizes_beyond_the_file_are_an_amplification():
    data = bytearray(s.msg(attachments=[("big.bin", b"\x01" * 9000)]))
    at = _dir_offset(bytes(data), "__substg1.0_37010102")
    struct.pack_into("<Q", data, at + 120, len(data) * 4)
    assert code(bytes(data)) == "archive_limits"


def test_entry_count_and_storage_depth_limited():
    assert code(s.msg(), lim=limits(max_archive_entries=5)) == "archive_limits"
    assert code(s.nested_msg(2), lim=limits(max_xml_depth=3)) == "xml_limits"


def test_library_recursion_and_read_failures_become_fixed_codes(monkeypatch):
    def deep(*_args, **_kw):
        raise RecursionError

    monkeypatch.setattr(olefile, "OleFileIO", deep)
    assert code(s.msg()) == "xml_limits"


def test_short_stream_and_unknown_paths_rejected(monkeypatch):
    container = cfb.Cfb(s.msg(), LIMITS)
    with pytest.raises(FileRejected):
        container.read(("missing",))
    monkeypatch.setattr(
        container, "streams", container.streams | {("__substg1.0_1035001F",): 10**6}
    )
    with pytest.raises(FileRejected):
        container.read(("__substg1.0_1035001F",))
    monkeypatch.setattr(container._ole, "openstream", lambda _p: (_ for _ in ()).throw(OSError()))
    with pytest.raises(FileRejected):
        container.read(("__substg1.0_0037001F",))


# --- كاتب CFB ---


def _entries(data: bytes) -> list[tuple[str, int, int, int, int, int]]:
    ole = olefile.OleFileIO(io.BytesIO(data), raise_defects=olefile.DEFECT_INCORRECT)
    return [(e.name, e.entry_type, e.color, e.sid_left, e.sid_right, e.sid_child)
            for e in ole.direntries if e is not None]  # fmt: skip


def _black_height(rows: dict[int, tuple], sid: int) -> int:
    if sid == 0xFFFFFFFF:
        return 1
    _, _, color, left, right, _ = rows[sid]
    lh, rh = _black_height(rows, left), _black_height(rows, right)
    assert lh == rh
    if color == 0:  # أحمر: ولداه أسودان
        assert all(rows[k][2] == 1 for k in (left, right) if k != 0xFFFFFFFF)
    return lh + color


@pytest.mark.parametrize("count", [1, 2, 3, 6, 7, 20])
def test_writer_sibling_trees_are_valid_red_black_trees(count):
    data = cfb.write({(f"s{i:02d}",): b"x" * i for i in range(count)})
    rows = dict(enumerate(_entries(data)))
    root_child = rows[0][5]
    assert rows[root_child][2] == 1
    _black_height(rows, root_child)


def test_writer_round_trips_through_olefile_including_difat():
    streams = {("big",): b"\x01" * 7_500_000, ("st", "small"): b"abc", ("st", "empty"): b"",
               ("mid",): b"m" * 4096}  # fmt: skip
    data = cfb.write(streams)
    ole = olefile.OleFileIO(io.BytesIO(data), raise_defects=olefile.DEFECT_INCORRECT)
    assert {tuple(p): ole.openstream(p).read() for p in ole.listdir()} == streams
    assert struct.unpack_from("<I", data, 72)[0] >= 1  # قطاعات DIFAT بعد 109 قطاع FAT


def test_writer_refuses_names_too_long_for_cfb():
    with pytest.raises(FileRejected):
        cfb.write({("x" * 32,): b""})


def test_is_message_needs_properties_and_class():
    assert outlook.is_message(cfb.Cfb(s.msg(), LIMITS))
    assert not outlook.is_message(cfb.Cfb(cfb.write({("__properties_version1.0",): b""}), LIMITS))
