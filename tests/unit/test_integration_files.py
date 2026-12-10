"""T-016: فحص النوع من المحتوى، والحدود، والمحللات، والبيانات الوصفية الحتمية (C19، DS-07.R011)."""

from __future__ import annotations

import dataclasses
import hashlib
import struct
import uuid
import zipfile

import pytest

from app.integration import images, sniff
from app.integration.api import FileRejected, ImportLimits, inspect, read_tables
from app.integration.port import MESSAGES, ConnectorError
from app.shared.config import load_defaults
from app.shared.contracts import validate
from tests import file_samples as s

LIMITS = ImportLimits.from_defaults()
EXIF = s.tiff_exif()

SAMPLES = [
    ("report.pdf", s.pdf(info=s.PDF_INFO), sniff.PDF),
    ("report.docx", s.docx(), sniff.DOCX),
    ("units.xlsx", s.xlsx(), sniff.XLSX),
    ("deck.pptx", s.pptx(), sniff.PPTX),
    ("units.csv", s.csv_file(), sniff.CSV),
    ("mail.eml", s.eml([("r.pdf", s.pdf(), "application/pdf")]), sniff.EML),
    ("mail.msg", s.msg(attachments=[("r.pdf", s.pdf())]), sniff.MSG),
    ("chart.png", s.png(exif=EXIF), sniff.PNG),
    ("photo.jpg", s.jpeg(exif=EXIF), sniff.JPEG),
    ("photo.JPEG", s.jpeg(), sniff.JPEG),
    ("photo.webp", s.webp(exif=EXIF), sniff.WEBP),
]


def limits(**over: int) -> ImportLimits:
    return dataclasses.replace(LIMITS, **over)


def rejected(data: bytes, name: str, lim: ImportLimits = LIMITS) -> str:
    with pytest.raises(FileRejected) as caught:
        inspect(data, name, lim)
    assert str(caught.value) == MESSAGES[caught.value.code]
    return caught.value.code


# --- عينة لكل صيغة، والبيانات الوصفية الحتمية ---


@pytest.mark.parametrize(("name", "data", "media"), SAMPLES)
def test_one_sample_per_format_is_detected_from_content(name, data, media):
    result = inspect(data, name, LIMITS)
    assert result.media_type == media
    assert result.sha256 == hashlib.sha256(data).hexdigest()
    assert result.size_bytes == len(data)


@pytest.mark.parametrize(("name", "data", "media"), SAMPLES)
def test_metadata_is_deterministic(name, data, media):
    assert inspect(data, name, LIMITS) == inspect(bytes(data), name, LIMITS)


def evidence(media: str, metadata: dict) -> dict:
    return {
        "id": str(uuid.uuid4()), "tenant_id": str(uuid.uuid4()),
        "subcriterion_id": str(uuid.uuid4()),
        "kind": "file", "title_ar": "دليل", "status": "draft", "submitted_by": str(uuid.uuid4()),
        "created_at": "2026-12-10T00:00:00Z", "extracted_metadata": metadata,
        "file": {"sha256": "a" * 64, "media_type": media, "size_bytes": 10, "original_name": "x"},
    }  # fmt: skip


@pytest.mark.parametrize(("name", "data", "media"), SAMPLES)
def test_every_format_metadata_fits_the_evidence_contract(name, data, media):
    validate("evidence-item", evidence(media, inspect(data, name, LIMITS).metadata))


def test_image_metadata_dimensions_and_capture_date():
    assert inspect(s.png(exif=EXIF), "a.png", LIMITS).metadata == {
        "kind": "image", "width": 3, "height": 2,
        "captured_at": None}  # fmt: skip  # EXIF بلا منطقة ← null (Q-152)
    jpg = inspect(s.jpeg(exif=s.tiff_exif(offset="+04:00")), "a.jpg", LIMITS).metadata
    assert (jpg["width"], jpg["height"], jpg["captured_at"]) == (4, 5, "2025-03-04T05:06:07+04:00")
    assert inspect(s.webp_lossless(), "a.webp", LIMITS).metadata["width"] == 9
    lossy = inspect(s.webp_lossy(), "a.webp", LIMITS).metadata
    assert (lossy["width"], lossy["height"], lossy["captured_at"]) == (11, 12, None)


@pytest.mark.parametrize(
    ("tiff", "expected"),
    [
        (s.tiff_exif(offset="-05:30"), "2025-03-04T05:06:07-05:30"),
        (s.tiff_exif(offset="+99:00"), None),
        (s.tiff_exif(offset="04:00"), None),
        (s.tiff_exif(), None),
        (s.tiff_exif(offset="+00:00"), "2025-03-04T05:06:07+00:00"),
        (s.tiff_exif(stamp="not a date"), None),
        (b"XXXX" + EXIF[4:], None),
        (EXIF[:8] + struct.pack("<H", 0), None),
        (b"II*\x00" + struct.pack("<I", 9999), None),
    ],
)
def test_exif_capture_date_edge_cases(tiff, expected):
    assert images.captured_at(tiff) == expected


def test_exif_big_endian_and_inline_ascii():
    mm = b"MM\x00*" + struct.pack(">I", 8) + struct.pack(">H", 1)
    mm += struct.pack(">HHII", 0x8769, 4, 1, 26) + b"\0" * 4
    mm += struct.pack(">H", 1) + struct.pack(">HHI", 0x9003, 2, 4) + b"bad\x00" + b"\0" * 4
    assert images.captured_at(mm) is None  # قيمة قصيرة داخل المدخل، وليست تاريخاً


def test_document_metadata():
    docx = inspect(s.docx(), "a.docx", LIMITS).metadata
    assert docx == {"kind": "document", "format": "docx", "title": "تقرير الأداء",
                    "creator": "Planner", "last_modified_by": "Reviewer",
                    "created": "2025-01-02T03:04:05Z", "modified": "2025-02-03T04:05:06Z",
                    "pages": 3, "words": 120}  # fmt: skip
    xlsx = inspect(s.xlsx({"أ": [["1"]], "ب": [["2"]]}), "a.xlsx", LIMITS).metadata
    assert (xlsx["sheet_count"], xlsx["sheets"]) == (2, ["أ", "ب"])
    assert inspect(s.pptx(), "a.pptx", LIMITS).metadata["slides"] == 12
    assert inspect(s.pdf("2.0"), "a.pdf", LIMITS).metadata["pdf_version"] == "2.0"


def test_email_metadata_and_attachments():
    data = s.eml([("r.pdf", s.pdf(), "application/pdf"), ("c.png", s.png(), "image/png")])
    result = inspect(data, "m.eml", LIMITS)
    assert result.metadata == {
        "kind": "email", "from": "planning@example.gov", "to": ["a@example.gov", "b@example.gov"],
        "cc": ["c@example.gov"], "sent_at": "2025-03-04T07:00:00+00:00",
        "subject": "تقرير الربع الأول", "message_id": "<m1@example.gov>", "attachments_count": 2,
        "has_body": True, "attachments_not_extracted": 0,
    }  # fmt: skip
    names = [(a.name, a.data) for a in result.attachments]
    assert names == [("r.pdf", s.pdf()), ("c.png", s.png())]


def test_email_attached_message_is_returned_whole():
    result = inspect(s.nested_eml(1), "m.eml", LIMITS)
    (child,) = result.attachments
    assert child.name == "attachment-1.eml"
    assert inspect(child.data, child.name, LIMITS).metadata["subject"] == "level-0"


def test_email_without_date_and_odd_headers():
    raw = b"From: x@example.gov\r\nSubject: s\r\nDate: not a date\r\n\r\nbody\r\n"
    meta = inspect(raw, "m.eml", LIMITS).metadata
    assert (meta["sent_at"], meta["to"], meta["attachments_count"]) == (None, [], 0)
    unknown = b"From: x@example.gov\r\nDate: Tue, 04 Mar 2025 10:00:00 -0000\r\n\r\n"
    assert inspect(unknown, "m.eml", LIMITS).metadata["sent_at"] is None  # -0000 (Q-172)
    utc = b"From: x@example.gov\r\nDate: Tue, 04 Mar 2025 10:00:00 +0000\r\n\r\n"
    assert inspect(utc, "m.eml", LIMITS).metadata["sent_at"] == "2025-03-04T10:00:00+00:00"


def test_email_attachment_names_are_basenames():
    data = s.eml([("..\\..\\evil/../x.pdf", s.pdf(), "application/pdf")])
    assert inspect(data, "m.eml", LIMITS).attachments[0].name == "x.pdf"


def test_too_many_email_attachments_rejected():
    data = s.eml([(f"{i}.pdf", s.pdf(), "application/pdf") for i in range(3)])
    assert rejected(data, "m.eml", limits(max_attachments=2)) == "archive_limits"


def test_deep_mime_structure_rejected():
    from email import message_from_bytes, policy

    message = message_from_bytes(s.eml(), policy=policy.default)
    message.add_alternative("<p>نص</p>", subtype="html")
    message.add_attachment(s.pdf(), maintype="application", subtype="pdf", filename="r.pdf")
    deep = message.as_bytes(policy=policy.SMTP)  # mixed > alternative > نص: عمق 2
    assert inspect(deep, "m.eml", limits(max_xml_depth=2)).metadata["attachments_count"] == 1
    assert rejected(deep, "m.eml", limits(max_xml_depth=1)) == "xml_limits"


# --- الامتداد المنتحل والأنواع المرفوضة ---


@pytest.mark.parametrize(
    ("data", "name"),
    [
        (s.png(), "report.pdf"),
        (s.pdf(), "units.csv"),
        (s.docx(), "units.xlsx"),
        (s.jpeg(), "photo.png"),
        (s.csv_file(), "units.xlsx"),
        (s.pdf(), "report"),
        (s.pdf(), "report.pdf.exe"),
    ],
)
def test_spoofed_extension_is_rejected(data, name):
    assert rejected(data, name) == "extension_mismatch"


@pytest.mark.parametrize(
    ("data", "code"),
    [
        (b"MZ\x90\x00\x03" + b"\x00" * 64, "unsupported_type"),
        (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 64, "malformed"),
        (s.package({"a.txt": "x"}), "unsupported_type"),
        (s.package({"[Content_Types].xml": "<x/>", "a.txt": "x"}), "unsupported_type"),
        (b"just some words without delimiters\n", "unsupported_type"),
        (b"", "empty"),
        (b"PK\x03\x04broken", "malformed"),
    ],
)
def test_unsupported_content_is_rejected(data, code):
    assert rejected(data, "report.pdf") == code


def test_executable_renamed_to_pdf_is_rejected():
    assert rejected(b"#!/bin/sh\nrm -rf /\n", "report.pdf") == "unsupported_type"


def test_macro_workbooks_rejected():
    vba = s.docx(extra={"word/vbaProject.bin": b"\x00" * 10})
    assert rejected(vba, "a.docx") == "macro_content"
    macro = "application/vnd.ms-word.document.macroEnabled.main+xml"
    typed = s.docx(types_extra=f'<Override ContentType="{macro}"/>')
    assert rejected(typed, "a.docx") == "macro_content"


def test_encrypted_zip_entry_rejected():
    data = bytearray(s.docx())
    central = data.rfind(b"PK\x01\x02")
    while central != -1:  # علم التشفير في كل مدخل من الدليل المركزي
        data[central + 8] |= 0x1
        central = data.rfind(b"PK\x01\x02", 0, central)
    assert rejected(bytes(data), "a.docx") == "encrypted"


# --- الحدود: الحجم، وقنبلة الضغط، و XXE، والجداول ---


def test_oversized_file_rejected():
    data = s.pdf()
    assert rejected(data, "a.pdf", limits(max_file_bytes=len(data) - 1)) == "too_large"
    assert inspect(data, "a.pdf", limits(max_file_bytes=len(data))).size_bytes == len(data)


def test_compression_bomb_rejected():
    bomb = s.docx(extra={"word/media/zeros.xml": b"0" * 2_000_000})
    assert rejected(bomb, "a.docx") == "archive_bomb"


def test_declared_uncompressed_total_and_entry_count_limited():
    data = s.docx()
    assert rejected(data, "a.docx", limits(max_uncompressed_bytes=100)) == "archive_limits"
    assert rejected(data, "a.docx", limits(max_archive_entries=2)) == "archive_limits"


def test_empty_stored_parts_are_not_bombs():
    data = s.package({"[Content_Types].xml": "", "word/document.xml": "<a/>"}, zipfile.ZIP_STORED)
    assert inspect(data, "a.docx", LIMITS).metadata["title"] is None


XXE = (
    '<?xml version="1.0"?><!DOCTYPE r [<!ENTITY x SYSTEM "file:///etc/passwd">]>'
    '<cp:coreProperties xmlns:cp="urn:c" xmlns:dc="http://purl.org/dc/elements/1.1/">'
    "<dc:title>&x;</dc:title></cp:coreProperties>"
)
LAUGHS = (
    '<?xml version="1.0"?><!DOCTYPE l [<!ENTITY a "aaaaaaaaaa">'
    '<!ENTITY b "&a;&a;&a;&a;&a;&a;&a;&a;&a;&a;">]><l>&b;</l>'
)


@pytest.mark.parametrize("payload", [XXE, LAUGHS, '<!DOCTYPE r SYSTEM "http://x/d.dtd"><r/>'])
def test_xxe_and_entity_expansion_rejected(payload):
    assert rejected(s.docx(extra={"docProps/core.xml": payload}), "a.docx") == "xml_forbidden"


def test_malformed_and_too_deep_xml_rejected():
    assert rejected(s.docx(extra={"docProps/core.xml": "<a><b></a>"}), "a.docx") == "malformed"
    deep = "<a>" * 20 + "</a>" * 20
    assert rejected(s.docx(extra={"docProps/app.xml": deep}), "a.docx",
                    limits(max_xml_depth=10)) == "xml_limits"  # fmt: skip


def test_xlsx_rows_read_from_shared_and_inline_strings():
    rows = (("الرمز", "الاسم"), ("U1", "الإدارة العامة"), ("U2", "5"))
    for shared in (True, False):
        (table,) = read_tables(s.xlsx(shared=shared), "u.xlsx", LIMITS)
        assert (table.name, table.rows) == ("الوحدات", rows)


def test_xlsx_sparse_cells_fill_with_empty_strings():
    sheet = (
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'
        '<row><c r="C1"><v>7</v></c><c><v>8</v></c></row><row/></sheetData></worksheet>'
    )
    data = s.xlsx(shared=False)
    archive_parts = _parts(data) | {"xl/worksheets/sheet1.xml": sheet}
    (table,) = read_tables(s.package(archive_parts), "u.xlsx", LIMITS)
    assert table.rows == (("", "", "7", "8"), ())


def _parts(data: bytes) -> dict[str, bytes | str]:
    import io

    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def test_xlsx_bad_shared_string_index_and_missing_relation_rejected():
    parts = _parts(s.xlsx())
    bad = parts | {"xl/sharedStrings.xml": '<sst xmlns="http://schemas.openxmlformats.org/'
                   'spreadsheetml/2006/main"/>'}  # fmt: skip
    with pytest.raises(FileRejected) as caught:
        read_tables(s.package(bad), "u.xlsx", LIMITS)
    assert caught.value.code == "malformed"
    norel = parts | {"xl/_rels/workbook.xml.rels": "<Relationships/>"}
    assert rejected(s.package(norel), "u.xlsx") == "malformed"


@pytest.mark.parametrize(
    ("over", "data", "name"),
    [
        ({"max_rows": 2}, s.xlsx(), "u.xlsx"),
        ({"max_columns": 1}, s.xlsx(), "u.xlsx"),
        ({"max_cell_chars": 3}, s.xlsx(), "u.xlsx"),
        ({"max_sheets": 1}, s.xlsx({"a": [["1"]], "b": [["2"]]}), "u.xlsx"),
        ({"max_rows": 2}, s.csv_file(), "u.csv"),
        ({"max_columns": 1}, s.csv_file(), "u.csv"),
        ({"max_cell_chars": 3}, s.csv_file(), "u.csv"),
    ],
)
def test_table_limits(over, data, name):
    with pytest.raises(FileRejected) as caught:
        read_tables(data, name, limits(**over))
    assert caught.value.code == "table_limits"


def test_csv_delimiter_and_encoding():
    (table,) = read_tables(s.csv_file(delimiter=";", bom=False), "u.csv", LIMITS)
    assert table.rows[1] == ("U1", "الإدارة العامة")
    assert sniff.delimiter("a;b,c;d") == ";"
    assert sniff.delimiter("a,b;c") == ","
    rows = [["الرمز", "الاسم"], ["U1", "الإدارة العامة"]]
    cp1256 = "\r\n".join(",".join(r) for r in rows).encode("cp1256")
    (table,) = read_tables(cp1256, "u.csv", LIMITS)
    assert table.rows == tuple(tuple(r) for r in rows)
    assert inspect(cp1256, "u.csv", LIMITS).metadata == {
        "kind": "table", "format": "csv", "rows": 2, "columns": 2,
        "encoding": "windows-1256"}  # fmt: skip
    assert inspect(s.csv_file(), "u.csv", LIMITS).metadata["encoding"] == "utf-8"
    huge = b'a,"' + b"x" * 200_000 + b'"\n'
    with pytest.raises(FileRejected) as caught:
        read_tables(huge, "u.csv", LIMITS)
    assert caught.value.code == "table_limits"


def test_csv_utf8_first_then_windows_1256_deterministically():
    from app.integration.tables import decode_csv

    text = "الرمز,الاسم\r\n"
    assert decode_csv(text.encode()) == decode_csv("\ufeff".encode() + text.encode()) == text
    assert decode_csv(text.encode("cp1256")) == text
    assert decode_csv("é".encode()) == "é"  # UTF-8 صالح يُقرأ UTF-8 أولاً، لا 1256
    assert decode_csv(b"\xe9") == "é"  # و 0xE9 وحده ليس UTF-8 صالحاً، ففي 1256 هو é


def test_read_tables_only_for_tables():
    with pytest.raises(FileRejected) as caught:
        read_tables(s.pdf(), "a.pdf", LIMITS)
    assert caught.value.code == "unsupported_type"
    with pytest.raises(FileRejected):
        read_tables(b"", "a.csv", LIMITS)


# --- صور تالفة ---


@pytest.mark.parametrize(
    ("data", "name"),
    [
        (s.png()[:20], "a.png"),
        (s.png(width=0), "a.png"),
        (b"\xff\xd8\xff\xe0\x00\x01", "a.jpg"),
        (b"\xff\xd8\xff\xe0\x00\x04\x00\x00\x00\x00\x00", "a.jpg"),
        (b"\xff\xd8\xff\xd9\x00\x00", "a.jpg"),
        (b"\xff\xd8" + bytes([0xFF, 0xC0, 0x00, 0x04, 0x08, 0x00]), "a.jpg"),
        (b"RIFF\x04\x00\x00\x00WEBP", "a.webp"),
        (b"RIFF\x40\x00\x00\x00WEBPVP8X\x30\x00\x00\x00", "a.webp"),
        (b"%PDF-x", "a.pdf"),
    ],
)
def test_malformed_files_rejected(data, name):
    assert rejected(data, name) == "malformed"


def test_jpeg_padding_and_restart_markers_are_skipped():
    data = s.jpeg()
    padded = data[:2] + b"\xff\xff\xd0" + data[2:]
    assert inspect(padded, "a.jpg", LIMITS).metadata["width"] == 4


# --- الحدود من الإعدادات ---


def test_limits_come_from_defaults():
    settings = load_defaults()
    assert LIMITS.max_file_bytes == settings["connectors.file_import.max_file_bytes"].value
    assert LIMITS.max_file_bytes <= 52428800  # سقف evidence-item الصلب


def test_limits_reject_missing_and_invalid_values():
    settings = load_defaults()
    del settings["connectors.file_import.max_rows"]
    with pytest.raises(ConnectorError):
        ImportLimits.from_defaults(settings)
    with pytest.raises(ConnectorError):
        limits(max_rows=0)
    with pytest.raises(ConnectorError):
        limits(max_rows=True)
