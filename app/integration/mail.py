"""الإيميل المحفوظ EML: البيانات الوصفية الحتمية والمرفقات (C19، T-016؛ DS-07.R011).

الناتج يطابق شكل ``email`` في ``evidence-item.extracted_metadata`` (1.3.0): المرسل
والمستلمون (العنوان وحده بلا الاسم المعروض) والتاريخ بالتوقيت العالمي والموضوع ومعرّف الرسالة وعدد
المرفقات، و ``has_body`` (جزء نصي أو HTML غير فارغ، يُفحص وجوده ولا يُخزَّن شيء منه)، و
``attachments_not_extracted`` (Q-176). لا يُخزَّن متن الرسالة.

**التاريخ (Q-172):** بلا منطقة زمنية، ومنه ``-0000`` الذي يعني في RFC 5322 "لا معلومة عن المنطقة"،
← ``None`` كتاريخ EXIF (Q-152): لا نخترع منطقة.

**المرفقات** أجزاء MIME ورقية لها ``Content-Disposition: attachment`` أو اسم ملف، أو إيميل مرفق
(``message/rfc822``، يُعاد كاملاً ببايتاته ليُستورد إيميلاً فرعياً). البنية تُمشى بعمق محدود، ولا
يُنزل داخل الإيميل المرفق: مرفقاته تُستخرج حين يُستورد هو (حد العمق في ``file_import``). المرفق
بالمرجع (``message/external-body``، RFC 2046: مسار أو رابط خارجي) لا يُتبع أبداً ولا يُنزل داخله؛
يُعد في ``attachments_not_extracted``.
"""

from __future__ import annotations

import posixpath
from dataclasses import dataclass, field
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


_EXTERNAL = "message/external-body"


@dataclass(frozen=True)
class Attachment:
    name: str
    data: bytes


@dataclass
class _Found:
    attachments: list[Attachment] = field(default_factory=list)
    not_extracted: int = 0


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
    if moment is None or moment.tzinfo is None:  # بلا منطقة أو -0000 (Q-172)
        return None
    return moment.astimezone(UTC).isoformat()


def _has_body(message: Message) -> bool:
    """جزء المتن النصي أو HTML موجود وغير فارغ. البايتات بعد فك ترميز النقل فقط، بلا فك محارف،
    فلا يرفض محارفٌ مجهولة الإيميلَ، ولا يُعاد شيء من المتن."""
    get_body = getattr(message, "get_body", None)
    body = None if get_body is None else get_body(preferencelist=("plain", "html"))
    if body is None or body.get_content_disposition() == "attachment":
        return False
    payload = body.get_payload(decode=True)
    return isinstance(payload, bytes) and bool(payload.strip())


def _name(part: Message, index: int) -> str:
    raw = part.get_filename()
    if raw is None and part.get_content_type() == "message/rfc822":
        raw = f"attachment-{index}.eml"
    base = posixpath.basename(str(raw or "").replace("\\", "/")).strip()
    return base[:_MAX_NAME] or f"attachment-{index}"


def _collect(part: Message, depth: int, limits: ImportLimits, found: _Found) -> None:
    out = found.attachments
    if depth > limits.max_xml_depth:
        raise FileRejected("xml_limits")
    if part.get_content_type() == _EXTERNAL:
        found.not_extracted += 1  # بالمرجع: لا يُتبع ولا يُنزل داخله
    elif part.get_content_type() == "message/rfc822":
        inner = part.get_payload()
        message = inner[0] if isinstance(inner, list) and inner else None
        if not isinstance(message, Message):
            raise FileRejected("malformed")
        out.append(Attachment(_name(part, len(out) + 1), message.as_bytes(policy=policy.SMTP)))
    elif part.is_multipart():
        for child in part.get_payload():
            if not isinstance(child, Message):
                raise FileRejected("malformed")
            _collect(child, depth + 1, limits, found)
    elif depth and (part.get_content_disposition() == "attachment" or part.get_filename()):
        data = part.get_payload(decode=True)
        out.append(Attachment(_name(part, len(out) + 1), data if isinstance(data, bytes) else b""))
    if len(out) > limits.max_attachments:
        raise FileRejected("archive_limits")


def parse(data: bytes, limits: ImportLimits) -> tuple[dict[str, Any], list[Attachment]]:
    try:
        message = BytesParser(policy=policy.default).parsebytes(data)
        found = _Found()
        if message.is_multipart():
            _collect(message, 0, limits, found)
        attachments = found.attachments
        meta = {
            "kind": "email",
            "from": next(iter(_addresses(message, "from")), None),
            "to": _addresses(message, "to"),
            "cc": _addresses(message, "cc"),
            "sent_at": _sent_at(message),
            "subject": _header(message, "subject"),
            "message_id": _header(message, "message-id"),
            "attachments_count": len(attachments),
            "has_body": _has_body(message),
            "attachments_not_extracted": found.not_extracted,
        }
    except RecursionError:
        raise FileRejected("xml_limits") from None
    except (ValueError, TypeError, LookupError, AttributeError):
        raise FileRejected("malformed") from None
    return meta, attachments
