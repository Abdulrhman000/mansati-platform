"""عينات ملفات صغيرة تُولَّد في الاختبار (T-016): لا ملف ثنائي في المستودع.

كل دالة تعيد بايتات ثابتة لمدخلاتها (لا وقت ولا عشوائية)، فالعينة نفسها تعطي البصمة نفسها.
"""

from __future__ import annotations

import io
import struct
import zipfile
import zlib
from email.message import EmailMessage
from email.policy import SMTP

ZIP_TIME = (2026, 1, 1, 0, 0, 0)


def tiff_exif(stamp: str = "2025:03:04 05:06:07", offset: str | None = None) -> bytes:
    """كتلة TIFF صغيرة (little-endian): IFD0 بمؤشر Exif، و Exif IFD بـ DateTimeOriginal."""
    exif_entries = [(0x9003, stamp.encode() + b"\x00")]
    if offset is not None:
        exif_entries.append((0x9011, offset.encode() + b"\x00"))
    ifd0_at, exif_at = 8, 8 + 2 + 12 + 4
    data_at = exif_at + 2 + 12 * len(exif_entries) + 4
    ifd0 = struct.pack("<H", 1) + struct.pack("<HHII", 0x8769, 4, 1, exif_at) + b"\0" * 4
    body, blobs = struct.pack("<H", len(exif_entries)), b""
    for tag, value in exif_entries:
        body += struct.pack("<HHII", tag, 2, len(value), data_at + len(blobs))
        blobs += value
    body += b"\0" * 4
    return b"II*\x00" + struct.pack("<I", ifd0_at) + ifd0 + body + blobs


def _chunk(kind: bytes, body: bytes) -> bytes:
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def png(width: int = 3, height: int = 2, exif: bytes | None = None) -> bytes:
    ihdr = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    raw = b"".join(b"\x00" + b"\x10\x20\x30" * width for _ in range(height))
    chunks = _chunk(b"IHDR", ihdr) + (_chunk(b"eXIf", exif) if exif else b"")
    body = chunks + _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b"")
    return b"\x89PNG\r\n\x1a\n" + body


def _segment(marker: int, body: bytes) -> bytes:
    return bytes([0xFF, marker]) + struct.pack(">H", len(body) + 2) + body


def jpeg(width: int = 4, height: int = 5, exif: bytes | None = None) -> bytes:
    parts = b"\xff\xd8" + _segment(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")
    if exif is not None:
        parts += _segment(0xE1, b"Exif\x00\x00" + exif)
    sof = struct.pack(">BHHB", 8, height, width, 1) + b"\x01\x11\x00"
    return parts + _segment(0xC0, sof) + _segment(0xDA, b"\x01\x01\x00\x00\x3f\x00") + b"\xff\xd9"


def _riff(chunks: bytes) -> bytes:
    return b"RIFF" + struct.pack("<I", 4 + len(chunks)) + b"WEBP" + chunks


def _webp_chunk(kind: bytes, body: bytes) -> bytes:
    pad = b"\x00" if len(body) % 2 else b""
    return kind + struct.pack("<I", len(body)) + body + pad


def webp(width: int = 6, height: int = 7, exif: bytes | None = None) -> bytes:
    """VP8X (الأبعاد على 24 بت) مع EXIF اختياري."""
    flags = 0x08 if exif else 0
    vp8x = bytes([flags, 0, 0, 0]) + (width - 1).to_bytes(3, "little")
    vp8x += (height - 1).to_bytes(3, "little")
    chunks = _webp_chunk(b"VP8X", vp8x) + (_webp_chunk(b"EXIF", exif) if exif else b"")
    return _riff(chunks + _webp_chunk(b"VP8L", b"\x2f" + b"\x00" * 4))


def webp_lossless(width: int = 9, height: int = 10) -> bytes:
    bits = (width - 1) | ((height - 1) << 14)
    return _riff(_webp_chunk(b"VP8L", b"\x2f" + bits.to_bytes(4, "little") + b"\x00"))


def webp_lossy(width: int = 11, height: int = 12) -> bytes:
    frame = b"\x00\x00\x00\x9d\x01\x2a" + struct.pack("<HH", width, height)
    return _riff(_webp_chunk(b"VP8 ", frame))


def pdf(version: str = "1.7") -> bytes:
    return f"%PDF-{version}\n1 0 obj << /Type /Catalog >> endobj\ntrailer << >>\n%%EOF\n".encode()


def package(parts: dict[str, bytes | str], compression: int = zipfile.ZIP_DEFLATED) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression) as archive:
        for name, body in parts.items():
            info = zipfile.ZipInfo(name, ZIP_TIME)
            info.compress_type = compression
            archive.writestr(info, body)
    return buffer.getvalue()


_TYPES = (
    '<?xml version="1.0" encoding="UTF-8"?><Types xmlns='
    '"http://schemas.openxmlformats.org/package/2006/content-types">'
    '<Default Extension="xml" ContentType="application/xml"/>{extra}</Types>'
)
CORE = (
    '<?xml version="1.0"?><cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/'
    '2006/metadata/core-properties" xmlns:dc="http://purl.org/dc/elements/1.1/" '
    'xmlns:dcterms="http://purl.org/dc/terms/"><dc:title>تقرير الأداء</dc:title>'
    "<dc:creator>Planner</dc:creator><cp:lastModifiedBy>Reviewer</cp:lastModifiedBy>"
    "<dcterms:created>2025-01-02T03:04:05Z</dcterms:created>"
    "<dcterms:modified>2025-02-03T04:05:06Z</dcterms:modified></cp:coreProperties>"
)


def _app(fields: str) -> str:
    return (
        '<?xml version="1.0"?><Properties xmlns="http://schemas.openxmlformats.org/'
        f'officeDocument/2006/extended-properties">{fields}</Properties>'
    )


def docx(extra: dict[str, bytes | str] | None = None, types_extra: str = "") -> bytes:
    parts: dict[str, bytes | str] = {
        "[Content_Types].xml": _TYPES.format(extra=types_extra),
        "word/document.xml": "<w:document xmlns:w='urn:w'><w:body/></w:document>",
        "docProps/core.xml": CORE,
        "docProps/app.xml": _app("<Pages>3</Pages><Words>120</Words>"),
    }
    return package(parts | (extra or {}))


def pptx() -> bytes:
    return package({
        "[Content_Types].xml": _TYPES.format(extra=""),
        "ppt/presentation.xml": "<p:presentation xmlns:p='urn:p'/>",
        "docProps/app.xml": _app("<Slides>12</Slides>"),
    })  # fmt: skip


_MAIN = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PKG = "http://schemas.openxmlformats.org/package/2006/relationships"


def xlsx(sheets: dict[str, list[list[str]]] | None = None, shared: bool = True) -> bytes:
    sheets = sheets or {"الوحدات": [["الرمز", "الاسم"], ["U1", "الإدارة العامة"], ["U2", "5"]]}
    strings: list[str] = []
    parts: dict[str, bytes | str] = {"[Content_Types].xml": _TYPES.format(extra="")}
    book, rels = "", ""
    for index, (name, rows) in enumerate(sheets.items(), start=1):
        book += f'<sheet name="{name}" sheetId="{index}" r:id="rId{index}"/>'
        rels += f'<Relationship Id="rId{index}" Target="worksheets/sheet{index}.xml" Type="t"/>'
        xml_rows = ""
        for r, row in enumerate(rows, start=1):
            cells = ""
            for c, value in enumerate(row):
                ref = f"{chr(65 + c)}{r}"
                if value.isdigit():
                    cells += f'<c r="{ref}"><v>{value}</v></c>'
                elif shared:
                    strings.append(value)
                    cells += f'<c r="{ref}" t="s"><v>{len(strings) - 1}</v></c>'
                else:
                    cells += f'<c r="{ref}" t="inlineStr"><is><t>{value}</t></is></c>'
            xml_rows += f'<row r="{r}">{cells}</row>'
        parts[f"xl/worksheets/sheet{index}.xml"] = (
            f'<worksheet xmlns="{_MAIN}"><sheetData>{xml_rows}</sheetData></worksheet>'
        )
    parts["xl/workbook.xml"] = (
        f'<workbook xmlns="{_MAIN}" xmlns:r="{_REL}"><sheets>{book}</sheets></workbook>'
    )
    parts["xl/_rels/workbook.xml.rels"] = f'<Relationships xmlns="{_PKG}">{rels}</Relationships>'
    if shared:
        items = "".join(f"<si><t>{s}</t></si>" for s in strings)
        parts["xl/sharedStrings.xml"] = f'<sst xmlns="{_MAIN}">{items}</sst>'
    parts["docProps/core.xml"] = CORE
    return package(parts)


def csv_file(rows: list[list[str]] | None = None, delimiter: str = ",", bom: bool = True) -> bytes:
    rows = rows or [["الرمز", "الاسم"], ["U1", "الإدارة العامة"], ["U2", "التخطيط"]]
    text = "\r\n".join(delimiter.join(row) for row in rows) + "\r\n"
    return ("﻿" if bom else "").encode() + text.encode()


def eml(
    attachments: list[tuple[str, bytes, str]] | None = None,
    inner: bytes | None = None,
    subject: str = "تقرير الربع الأول",
) -> bytes:
    """إيميل بمرفقات ``(الاسم، البايتات، النوع)``، وإيميل مرفق ``inner`` (message/rfc822)."""
    message = EmailMessage()
    message["From"] = "Planning Office <planning@example.gov>"
    message["To"] = "a@example.gov, Second <b@example.gov>"
    message["Cc"] = "c@example.gov"
    message["Date"] = "Tue, 04 Mar 2025 10:00:00 +0300"
    message["Subject"] = subject
    message["Message-ID"] = "<m1@example.gov>"
    message.set_content("نص الرسالة لا يُقرأ.")
    for name, data, mime in attachments or []:
        major, minor = mime.split("/")
        message.add_attachment(data, maintype=major, subtype=minor, filename=name)
    if inner is not None:
        from email import message_from_bytes, policy

        message.add_attachment(message_from_bytes(inner, policy=policy.default))
    return message.as_bytes(policy=SMTP)


def nested_eml(levels: int) -> bytes:
    """إيميل داخل إيميل ``levels`` مرة، وأعمقها يحمل صورة PNG."""
    current = eml([("chart.png", png(), "image/png")], subject="level-0")
    for level in range(1, levels + 1):
        current = eml(inner=current, subject=f"level-{level}")
    return current
