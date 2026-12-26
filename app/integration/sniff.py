"""فحص نوع الملف من محتواه لا من امتداده (C19، T-016؛ DS-07.R011، 02 C4).

توقيع PDF يُقبل بعد فراغ ASCII لا يتجاوز 16 بايتاً (T-120)، والبصمة على البايتات كما وصلت.
الترتيب حتمي: التواقيع الثنائية أولاً (PDF و PNG و JPEG و WEBP و ZIP و OLE)، ثم النص (EML ثم CSV).
حزمة ZIP تُصنف من أجزائها (``[Content_Types].xml`` والجزء الرئيسي)؛ وZIP عام أو ماكرو يُرفض.
النوع المكتشف يُقابَل بامتداد الاسم الأصلي: امتداد لا يخص النوع ← ``extension_mismatch``. فالاسم لا
يقرر النوع أبداً، لكن انتحاله يُرفض.

**OLE** (``D0CF11E0``): حاوية CFB تُفتح بحدودها (``cfb.py``)، وهي MSG إن حمل جذرها خصائص الرسالة
وصنفها (T-016-cont، CR-002). وDOC و XLS و PPT القديمة ``old_office_format``، ووثيقة حديثة بكلمة مرور
``encrypted`` لأن Office يغلفها في OLE (T-413)، وغير ذلك ``unsupported_type``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.integration import outlook
from app.integration.cfb import MAGIC as _OLE
from app.integration.cfb import Cfb
from app.integration.pdf import is_pdf
from app.integration.port import FileRejected, ImportLimits
from app.integration.safety import Archive

PDF = "application/pdf"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
PPTX = "application/vnd.openxmlformats-officedocument.presentationml.presentation"
CSV = "text/csv"
EML = "message/rfc822"
MSG = "application/vnd.ms-outlook"
PNG = "image/png"
JPEG = "image/jpeg"
WEBP = "image/webp"

EXTENSIONS: dict[str, tuple[str, ...]] = {
    PDF: (".pdf",),
    DOCX: (".docx",),
    XLSX: (".xlsx",),
    PPTX: (".pptx",),
    CSV: (".csv",),
    EML: (".eml",),
    MSG: (".msg",),
    PNG: (".png",),
    JPEG: (".jpg", ".jpeg"),
    WEBP: (".webp",),
}
_OOXML_MAIN = (("word/document.xml", DOCX), ("xl/workbook.xml", XLSX),
               ("ppt/presentation.xml", PPTX))  # fmt: skip
_OLD_OFFICE = {"worddocument", "workbook", "book", "powerpoint document"}
_HEADER = re.compile(rb"^[!-9;-~]+:")  # اسم ترويسة RFC 5322: محارف مرئية بلا النقطتين
_EML_ANCHORS = (b"date", b"message-id", b"subject", b"to")
_DELIMITERS = (",", ";", "\t")
_HEADER_SCAN = 65536


@dataclass(frozen=True)
class Detected:
    media_type: str
    archive: Archive | None = None
    """حزمة OOXML مفتوحة ومتحقق من حدودها، كي لا تُفتح مرتين."""
    cfb: Cfb | None = None
    """حاوية MSG مفتوحة ومتحقق من حدودها."""


def detect(data: bytes, limits: ImportLimits) -> Detected:
    if not data:
        raise FileRejected("empty")
    if is_pdf(data):
        return Detected(PDF)
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return Detected(PNG)
    if data.startswith(b"\xff\xd8\xff"):
        return Detected(JPEG)
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return Detected(WEBP)
    if data.startswith(b"PK\x03\x04"):
        return _ooxml(data, limits)
    if data.startswith(_OLE):
        cfb = Cfb(data, limits)
        return Detected(MSG, cfb=cfb) if outlook.is_message(cfb) else _ole(cfb)
    if b"\x00" in data[:_HEADER_SCAN]:
        raise FileRejected("unsupported_type")
    if _looks_like_email(data):
        return Detected(EML)
    return Detected(CSV) if _looks_like_csv(data) else _unsupported()


def _unsupported() -> Detected:
    raise FileRejected("unsupported_type")


def _ole(cfb: Cfb) -> Detected:
    roots = {path[0].lower() for path in cfb.streams if len(path) == 1}
    if "encryptedpackage" in roots:
        raise FileRejected("encrypted")
    raise FileRejected("old_office_format" if roots & _OLD_OFFICE else "unsupported_type")


def _ooxml(data: bytes, limits: ImportLimits) -> Detected:
    archive = Archive(data, limits)
    names = archive.names()
    if any(name.lower().endswith("vbaproject.bin") for name in names):
        raise FileRejected("macro_content")
    if "[Content_Types].xml" not in archive:
        raise FileRejected("unsupported_type")
    found = [media for part, media in _OOXML_MAIN if part in archive]
    if len(found) != 1:
        raise FileRejected("unsupported_type")
    return Detected(found[0], archive)


def _looks_like_email(data: bytes) -> bool:
    """ترويسات RFC 5322 من السطر الأول حتى السطر الفارغ، وفيها ``From`` ومرساة أخرى."""
    head = data[:_HEADER_SCAN].replace(b"\r\n", b"\n").split(b"\n\n", 1)[0]
    lines = head.split(b"\n")
    if not lines or not _HEADER.match(lines[0]):
        return False
    names = set()
    for line in lines:
        if line[:1] in (b" ", b"\t"):
            continue  # سطر ترويسة مطوي
        if not _HEADER.match(line):
            return False
        names.add(line.split(b":", 1)[0].strip().lower())
    return b"from" in names and any(anchor in names for anchor in _EML_ANCHORS)


def _looks_like_csv(data: bytes) -> bool:
    try:
        text = data[:_HEADER_SCAN].decode("utf-8-sig")
    except UnicodeDecodeError:
        # قد يقطع الحد محرفاً متعدد البايتات؛ الملف كاملاً يُفحص عند التحليل.
        text = data[:_HEADER_SCAN].decode("utf-8-sig", errors="ignore")
    first = text.splitlines()[0] if text.strip() else ""
    return any(d in first for d in _DELIMITERS)


def delimiter(first_line: str) -> str:
    """الفاصل الأكثر تكراراً في السطر الأول؛ التعادل بالترتيب الثابت (فاصلة، منقوطة، جدولة)."""
    return max(_DELIMITERS, key=lambda d: (first_line.count(d), -_DELIMITERS.index(d)))


def check_extension(media_type: str, original_name: str) -> None:
    name = original_name.strip().lower()
    if not name.endswith(EXTENSIONS[media_type]):
        raise FileRejected("extension_mismatch")
