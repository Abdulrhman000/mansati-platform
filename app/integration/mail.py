"""الإيميل المحفوظ EML: البيانات الوصفية الحتمية والمرفقات (C19، T-016؛ DS-07.R011).

الناتج يطابق شكل ``email`` في ``evidence-item.extracted_metadata``: المرسل والمستلمون (العنوان
وحده بلا الاسم المعروض) والتاريخ بالتوقيت العالمي والموضوع ومعرّف الرسالة وعدد
المرفقات. لا يُقرأ متن الرسالة.

**المرفقات** أجزاء MIME ورقية لها ``Content-Disposition: attachment`` أو اسم ملف، أو إيميل مرفق
(``message/rfc822``، يُعاد كاملاً ببايتاته ليُستورد إيميلاً فرعياً). البنية تُمشى بعمق محدود، ولا
يُنزل داخل الإيميل المرفق: مرفقاته تُستخرج حين يُستورد هو (حد العمق في ``file_import``).
"""

from __future__ import annotations

import posixpath
from dataclasses import dataclass
from datetime import UTC
from email import policy
from email.message import Message
from email.parser import BytesParser
from email.utils import getaddresses, parsedate_to_datetime
from typing import Any

from app.integration.port import FileRejected, ImportLimits

_MAX_ADDRESS = 320
_MAX_HEADER = 998
_MAX_NAME = 255


@dataclass(frozen=True)
class Attachment:
    name: str
    data: bytes


def _header(message: Message, name: str) -> str | None:
    value = message.get(name)
    if value is None:
        return None
    return " ".join(str(value).split())[:_MAX_HEADER] or None


def _addresses(message: Message, name: str) -> list[str]:
    values = [str(v) for v in message.get_all(name, [])]
    return [addr[:_MAX_ADDRESS] for _, addr in getaddresses(values) if addr]


def _sent_at(message: Message) -> str | None:
    value = _header(message, "date")
    try:
        moment = parsedate_to_datetime(value) if value else None
    except (TypeError, ValueError, IndexError):
        return None
    if moment is None:
        return None
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return moment.astimezone(UTC).isoformat()


def _name(part: Message, index: int) -> str:
    raw = part.get_filename()
    if raw is None and part.get_content_type() == "message/rfc822":
        raw = f"attachment-{index}.eml"
    base = posixpath.basename(str(raw or "").replace("\\", "/")).strip()
    return base[:_MAX_NAME] or f"attachment-{index}"


def _collect(part: Message, depth: int, limits: ImportLimits, out: list[Attachment]) -> None:
    if depth > limits.max_xml_depth:
        raise FileRejected("xml_limits")
    if part.get_content_type() == "message/rfc822":
        inner = part.get_payload()
        message = inner[0] if isinstance(inner, list) and inner else None
        if not isinstance(message, Message):
            raise FileRejected("malformed")
        out.append(Attachment(_name(part, len(out) + 1), message.as_bytes(policy=policy.SMTP)))
    elif part.is_multipart():
        for child in part.get_payload():
            if not isinstance(child, Message):
                raise FileRejected("malformed")
            _collect(child, depth + 1, limits, out)
    elif depth and (part.get_content_disposition() == "attachment" or part.get_filename()):
        data = part.get_payload(decode=True)
        out.append(Attachment(_name(part, len(out) + 1), data if isinstance(data, bytes) else b""))
    if len(out) > limits.max_attachments:
        raise FileRejected("archive_limits")


def parse(data: bytes, limits: ImportLimits) -> tuple[dict[str, Any], list[Attachment]]:
    try:
        message = BytesParser(policy=policy.default).parsebytes(data)
        attachments: list[Attachment] = []
        if message.is_multipart():
            _collect(message, 0, limits, attachments)
        meta = {
            "kind": "email",
            "from": next(iter(_addresses(message, "from")), None),
            "to": _addresses(message, "to"),
            "cc": _addresses(message, "cc"),
            "sent_at": _sent_at(message),
            "subject": _header(message, "subject"),
            "message_id": _header(message, "message-id"),
            "attachments_count": len(attachments),
        }
    except RecursionError:
        raise FileRejected("xml_limits") from None
    except (ValueError, TypeError, LookupError, AttributeError):
        raise FileRejected("malformed") from None
    return meta, attachments
