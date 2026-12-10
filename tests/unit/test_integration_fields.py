"""T-026b: تواريخ بلا منطقة ← null (Q-172)، وسجلات المحللات (Q-174)، وحقول ``evidence-item`` 1.3.0
(Q-176) (C19، DS-07.R011، DS-11.R007)."""

from __future__ import annotations

import logging
import uuid
from email.message import EmailMessage
from email.policy import SMTP

import pytest

from app.integration import cfb, safety, sniff
from app.integration.api import FileRejected, ImportLimits, inspect
from app.shared.contracts import ContractError, validate
from tests import file_samples as s

LIMITS = ImportLimits.from_defaults()


def evidence(media: str, metadata: dict) -> dict:
    return {
        "id": str(uuid.uuid4()), "tenant_id": str(uuid.uuid4()),
        "subcriterion_id": str(uuid.uuid4()),
        "kind": "file", "title_ar": "دليل", "status": "draft", "submitted_by": str(uuid.uuid4()),
        "created_at": "2026-12-10T00:00:00Z", "extracted_metadata": metadata,
        "file": {"sha256": "a" * 64, "media_type": media, "size_bytes": 10, "original_name": "x"},
    }  # fmt: skip


# --- Q-172: تاريخ بلا منطقة ← null ---


@pytest.mark.parametrize(
    ("stamp", "expected"),
    [
        ("D:20250102030405+03'00'", "2025-01-02T03:04:05+03:00"),
        ("D:20250102030405-05'30'", "2025-01-02T03:04:05-05:30"),
        ("D:20250102030405Z", "2025-01-02T03:04:05+00:00"),
        ("D:20250102030405Z00'00'", "2025-01-02T03:04:05+00:00"),
        ("D:20250102030405", None),
        ("D:202501020304", None),
        ("D:2025", None),
        ("D:2025-01-02", None),
    ],
)
def test_pdf_dates_without_a_zone_are_null(stamp, expected):
    meta = inspect(s.pdf(info={"CreationDate": stamp, "ModDate": stamp}), "a.pdf", LIMITS).metadata
    assert (meta["created"], meta["modified"]) == (expected, expected)


@pytest.mark.parametrize(
    ("date", "expected"),
    [
        ("Tue, 04 Mar 2025 10:00:00 +0300", "2025-03-04T07:00:00+00:00"),
        ("Tue, 04 Mar 2025 10:00:00 +0000", "2025-03-04T10:00:00+00:00"),
        ("Tue, 04 Mar 2025 10:00:00 GMT", "2025-03-04T10:00:00+00:00"),
        ("Tue, 04 Mar 2025 10:00:00 -0000", None),  # RFC 5322: لا معلومة عن المنطقة
        ("Tue, 04 Mar 2025 10:00:00", None),
    ],
)
def test_eml_dates_without_a_zone_are_null(date, expected):
    raw = f"From: x@example.gov\r\nDate: {date}\r\n\r\nنص\r\n".encode()
    assert inspect(raw, "m.eml", LIMITS).metadata["sent_at"] == expected


# --- Q-176: has_body و attachments_not_extracted ---


def _eml(body: str | None, *, html: bool = False, external: bool = False) -> bytes:
    message = EmailMessage()
    message["From"] = "x@example.gov"
    message["Subject"] = "s"
    if body is not None:
        message.set_content(body, subtype="html" if html else "plain")
    message.add_attachment(s.pdf(), maintype="application", subtype="pdf", filename="r.pdf")
    if external:
        part = EmailMessage()
        part["Content-Type"] = (
            'message/external-body; access-type=URL; URL="http://x.invalid/a.pdf"'
        )
        part.set_payload([_external_inner()])
        message.attach(part)
    return message.as_bytes(policy=SMTP)


def _external_inner() -> EmailMessage:
    inner = EmailMessage()
    inner["Content-Type"] = "application/pdf"
    inner["Content-Disposition"] = 'attachment; filename="remote.pdf"'
    return inner


@pytest.mark.parametrize(
    ("data", "has_body"),
    [
        (_eml("نص الرسالة"), True),
        (_eml("<p>نص</p>", html=True), True),
        (_eml(None), False),
        (_eml("  \r\n "), False),
        (b"From: x@example.gov\r\nSubject: s\r\n\r\n", False),
        (
            b"From: x@example.gov\r\nSubject: s\r\n"
            b"Content-Type: text/plain; charset=x-unknown\r\n\r\nabc\r\n",
            True,
        ),
    ],
)
def test_eml_has_body_without_keeping_it(data, has_body):
    meta = inspect(data, "m.eml", LIMITS).metadata
    assert meta["has_body"] is has_body
    assert "نص" not in str(meta) and "abc" not in str(meta.values())


def test_eml_reference_attachment_is_counted_and_never_followed():
    result = inspect(_eml("نص", external=True), "m.eml", LIMITS)
    assert [a.name for a in result.attachments] == ["r.pdf"]
    assert (result.metadata["attachments_count"], result.metadata["attachments_not_extracted"]) == (
        1, 1)  # fmt: skip


def _body_streams(**bodies: bytes) -> dict:
    streams = s.msg_streams()
    del streams[("__substg1.0_1000001F",)]
    return streams | {(f"__substg1.0_{name}",): data for name, data in bodies.items()}


@pytest.mark.parametrize(
    ("bodies", "has_body"),
    [
        ({"1000001F": s._u("نص")}, True),
        ({"1000001E": b"text\x00"}, True),
        ({"10130102": b"<p>x</p>"}, True),
        ({}, False),
        ({"1000001F": s._u("  ")}, False),
        ({"10090102": b"rtf"}, False),  # RTF المضغوط وحده لا يُعد متناً
    ],
)
def test_msg_has_body(bodies, has_body):
    meta = inspect(cfb.write(_body_streams(**bodies)), "m.msg", LIMITS).metadata
    assert meta["has_body"] is has_body


def test_msg_attachment_storage_without_data_is_not_extracted():
    streams = s.msg_streams(attachments=[("a.pdf", s.pdf())])
    empty = "__attach_version1.0_#00000001"
    streams[(empty, "__properties_version1.0")] = s._props(8, {0x3705: s._long(1)})
    meta = inspect(cfb.write(streams), "m.msg", LIMITS).metadata
    assert (meta["attachments_count"], meta["attachments_not_extracted"]) == (1, 1)


def test_csv_encoding_is_recorded():
    assert inspect(s.csv_file(), "u.csv", LIMITS).metadata["encoding"] == "utf-8"
    assert inspect(s.csv_file(bom=False), "u.csv", LIMITS).metadata["encoding"] == "utf-8"
    cp1256 = "الرمز,الاسم\r\n".encode("cp1256")
    assert inspect(cp1256, "u.csv", LIMITS).metadata["encoding"] == "windows-1256"


# --- ملاءمة العقد لكل صيغة، بالحقول الجديدة وحالاتها الحدية ---

EDGE_SAMPLES = [
    ("a.pdf", s.pdf(info={"CreationDate": "D:20250102030405", "ModDate": "D:2025Z"}), sniff.PDF),
    ("a.pdf", s.pdf("2.0", pages=0), sniff.PDF),
    ("a.docx", s.docx(), sniff.DOCX),
    ("a.xlsx", s.xlsx(), sniff.XLSX),
    ("a.pptx", s.pptx(), sniff.PPTX),
    ("u.csv", s.csv_file(), sniff.CSV),
    ("u.csv", "أ,ب\r\n".encode("cp1256"), sniff.CSV),
    ("m.eml", _eml(None, external=True), sniff.EML),
    ("m.eml", b"From: x@example.gov\r\nDate: Tue, 04 Mar 2025 10:00:00 -0000\r\n\r\n", sniff.EML),
    ("m.msg", cfb.write(_body_streams()), sniff.MSG),
    ("m.msg", s.nested_msg(1), sniff.MSG),
    ("a.png", s.png(exif=s.tiff_exif()), sniff.PNG),
    ("a.jpg", s.jpeg(exif=s.tiff_exif(offset="+04:00")), sniff.JPEG),
    ("a.webp", s.webp(), sniff.WEBP),
]


@pytest.mark.parametrize(("name", "data", "media"), EDGE_SAMPLES)
def test_every_format_with_the_new_fields_fits_evidence_item_1_3_0(name, data, media):
    result = inspect(data, name, LIMITS)
    assert result.media_type == media
    validate("evidence-item", evidence(media, result.metadata))
    if result.metadata["kind"] == "email":
        assert {"has_body", "attachments_not_extracted"} <= result.metadata.keys()
    if result.metadata["kind"] == "table":
        assert result.metadata["encoding"] in {"utf-8", "windows-1256"}


def test_the_contract_refuses_an_unknown_encoding():
    meta = inspect(s.csv_file(), "u.csv", LIMITS).metadata | {"encoding": "latin-1"}
    with pytest.raises(ContractError):
        validate("evidence-item", evidence(sniff.CSV, meta))


# --- Q-174: سجلات pypdf و olefile بعتبة ERROR ومحصورة فيهما ---


def _broken_pdf() -> bytes:
    data = s.pdf(info={"Title": "سر-المحتوى"})
    return data[: data.rindex(b"startxref\n")] + b"startxref\n99999\n%%EOF\n"


def _leaks(records: list[logging.LogRecord]) -> list[str]:
    quiet = safety.PARSER_LOGGERS
    return [f"{r.name}:{r.levelname}" for r in records
            if r.name.split(".")[0] in quiet and r.levelno < logging.ERROR]  # fmt: skip


def test_without_the_threshold_pypdf_would_log_the_file_structure(caplog):
    pypdf_logger = logging.getLogger("pypdf")
    saved = pypdf_logger.level
    pypdf_logger.setLevel(logging.NOTSET)
    try:
        with caplog.at_level(logging.DEBUG):
            inspect(_broken_pdf(), "a.pdf", LIMITS)
    finally:
        pypdf_logger.setLevel(saved)
    assert _leaks(caplog.records)  # الاختبار التالي يقيس شيئاً حقيقياً


def test_no_parser_warning_leaks_at_info_or_warning(caplog):
    olefile_logger = logging.getLogger("olefile")
    olefile_logger.setLevel(logging.NOTSET)  # كما لو فعّل أحد olefile.enable_logging()
    safety.quiet_parser_loggers()
    assert olefile_logger.level == logging.getLogger("pypdf").level == logging.ERROR
    corrupt = [s.msg()[:512] + b"\xff" * 2048, cfb.MAGIC + b"\x00" * 2000, s.msg()[:700]]
    with caplog.at_level(logging.DEBUG):
        assert inspect(_broken_pdf(), "a.pdf", LIMITS).metadata["title"] == "سر-المحتوى"
        for data in corrupt:
            with pytest.raises(FileRejected):
                inspect(data, "m.msg", LIMITS)
        inspect(s.nested_msg(2), "m.msg", LIMITS)
    assert _leaks(caplog.records) == []
    assert "سر-المحتوى" not in caplog.text


def test_the_threshold_is_scoped_and_never_lowered():
    root, app_logger = logging.getLogger(), logging.getLogger("app.integration")
    before = (root.level, app_logger.level, logging.getLogger("pypdfx").level)
    olefile_logger = logging.getLogger("olefile")
    olefile_logger.setLevel(logging.CRITICAL + 1)  # الافتراضي في olefile: أصمت من ERROR
    safety.quiet_parser_loggers()
    assert olefile_logger.level == logging.CRITICAL + 1
    assert (root.level, app_logger.level, logging.getLogger("pypdfx").level) == before
    assert logging.getLogger("pypdf._reader").getEffectiveLevel() == logging.ERROR
