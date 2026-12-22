"""T-016-cont: بيانات PDF الوصفية بـ pypdf وحدودها (C19، DS-07.R011، CR-002)."""

from __future__ import annotations

import dataclasses
import hashlib
import io

import pytest
from pypdf import PdfWriter

from app.integration import pdf
from app.integration.api import FileRejected, ImportLimits, inspect
from tests import file_samples as s

LIMITS = ImportLimits.from_defaults()


def limits(**over: int) -> ImportLimits:
    return dataclasses.replace(LIMITS, **over)


def code(data: bytes, lim: ImportLimits = LIMITS, name: str = "a.pdf") -> str:
    with pytest.raises(FileRejected) as caught:
        inspect(data, name, lim)
    return caught.value.code


def test_pages_and_document_properties():
    assert inspect(s.pdf(info=s.PDF_INFO), "a.pdf", LIMITS).metadata == {
        "kind": "document", "format": "pdf", "pdf_version": "1.7", "pages": 2,
        "title": "تقرير الأداء", "creator": "Planner",
        "created": "2025-01-02T03:04:05+03:00", "modified": None,  # بلا منطقة (Q-172)
    }  # fmt: skip


def test_missing_info_bad_dates_and_odd_text_give_nulls():
    meta = inspect(s.pdf("2.0", pages=0), "a.pdf", LIMITS).metadata
    assert (meta["pdf_version"], meta["pages"], meta["title"], meta["created"]) == (
        "2.0",
        0,
        None,
        None,
    )
    odd = s.pdf(info={"Title": "  أ\x00ب \n ج ", "CreationDate": "D:notadate", "Author": "x" * 400})
    meta = inspect(odd, "a.pdf", LIMITS).metadata
    assert (meta["title"], meta["created"], len(meta["creator"])) == ("أب ج", None, 300)


def test_creator_application_is_not_the_author():
    meta = inspect(s.pdf(info={"Creator": "Writer"}), "a.pdf", LIMITS).metadata
    assert meta["creator"] is None


def test_metadata_is_deterministic():
    data = s.pdf(info=s.PDF_INFO)
    assert inspect(data, "a.pdf", LIMITS) == inspect(bytes(data), "a.pdf", LIMITS)


def test_encrypted_pdf_rejected_before_any_decryption(monkeypatch):
    def never(*_args):
        raise AssertionError("لا محاولة فك")

    monkeypatch.setattr("pypdf._encryption.Encryption.verify", never)
    assert code(s.pdf(encrypt=True)) == "encrypted"


@pytest.mark.parametrize("user_password", ["", "secret"])
def test_really_encrypted_pdf_rejected(user_password):
    writer = PdfWriter()
    writer.add_blank_page(100, 100)
    writer.encrypt(user_password, "owner", algorithm="RC4-128")
    out = io.BytesIO()
    writer.write(out)
    assert code(out.getvalue()) == "encrypted"


def test_page_limit_from_declared_count_and_from_the_tree():
    assert code(s.pdf(pages=3), limits(max_pdf_pages=2)) == "page_limits"
    assert code(s.pdf(pages=1, count=10**9), limits(max_pdf_pages=2)) == "page_limits"
    assert code(s.pdf(pages=3, count=1), limits(max_pdf_pages=2)) == "page_limits"
    assert code(s.pdf(pages=5, count=1), limits(max_pdf_pages=2)) == "pdf_limits"
    assert inspect(s.pdf(pages=2), "a.pdf", limits(max_pdf_pages=2)).metadata["pages"] == 2


def test_decompression_bomb_bounded_by_uncompressed_limit():
    bomb = s.pdf_xref_stream_bomb()
    assert code(bomb, limits(max_uncompressed_bytes=100_000)) == "pdf_limits"
    assert code(bomb, limits(max_uncompressed_bytes=1_000)) == "pdf_limits"


def test_javascript_links_and_embedded_files_are_never_touched():
    js = "<< /S /JavaScript /JS (app.alert(1)) >>"
    files = "<< /Names [(x.exe) << /Type /Filespec /F (x.exe) >>] >>"
    uri = "<< /S /URI /URI (http://198.51.100.1/x) >>"
    first = 2 + 2 + 1
    data = s.pdf(
        catalog_extra=f"/OpenAction {first} 0 R /AA << /WC {first + 2} 0 R >> "
        f"/Names << /EmbeddedFiles {first + 1} 0 R >> ",
        extra_objects=(js, files, uri),
    )
    result = inspect(data, "a.pdf", LIMITS)
    assert set(result.metadata) == {"kind", "format", "pdf_version", "pages", "title", "creator",
                                    "created", "modified"}  # fmt: skip
    assert result.attachments == ()


@pytest.mark.parametrize(
    "data",
    [
        s.pdf()[:40],
        b"%PDF-1.7\n" + b"\x00garbage" * 50,
        s.pdf().replace(b"/Pages 2 0 R", b"/Pages 99 0 R"),
        s.pdf().replace(b"/Kids [3 0 R 4 0 R]", b"/Kids [2 0 R]"),
    ],
)
def test_corrupted_pdf_rejected_with_fixed_code(data):
    assert code(data) == "malformed"


def test_spoofed_pdf_names_rejected():
    assert code(s.pdf(), name="a.docx") == "extension_mismatch"
    assert code(s.docx(), name="a.pdf") == "extension_mismatch"


def test_limit_detection_follows_wrapped_causes():
    inner = RecursionError()
    outer = ValueError()
    outer.__cause__ = inner
    assert pdf._limited(outer)
    assert not pdf._limited(ValueError())


# --- T-120: فراغ ASCII قبل التوقيع ---


@pytest.mark.parametrize("lead", [b"\n", b"\r\n", b" \t\r\n\f\v", b"\n" * 16])
def test_ascii_whitespace_before_the_signature_is_accepted(lead):
    plain, data = s.pdf(info=s.PDF_INFO), lead + s.pdf(info=s.PDF_INFO)
    got = inspect(data, "a.pdf", LIMITS)
    assert got.metadata == inspect(plain, "a.pdf", LIMITS).metadata
    assert got.sha256 == hashlib.sha256(data).hexdigest()  # على البايتات كما وصلت


@pytest.mark.parametrize("lead", [b"\n" * 17, b"\x00", b"x", b"\n<html>", b"\xef\xbb\xbf", b"\xa0"])
def test_anything_else_before_the_signature_is_refused(lead):
    assert code(lead + s.pdf()) == "unsupported_type"
