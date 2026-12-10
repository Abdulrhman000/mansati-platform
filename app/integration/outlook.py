"""رسائل Outlook المحفوظة MSG: البيانات الوصفية الحتمية والمرفقات (C19، T-016-cont؛ DS-07.R011،
CR-002).

الحاوية CFB تُقرأ في ``cfb.py``. الخصائص من تيارات ``__substg1.0_<المعرّف><النوع>`` (نص يونيكود
``001F``، أو نص بصفحة ترميز الرسالة ``001E``) ومن ``__properties_version1.0`` (القيم الثابتة: العدد
والوقت). الناتج شكل ``email`` نفسه لـ EML في ``evidence-item``: المرسل (عنوان SMTP وحده؛ عنوان
Exchange الداخلي لا يُعد بريداً فيُهمل)، والمستلمون ``to`` و ``cc`` (``bcc`` لا يدخل الشكل كما في
EML)، ووقت الإرسال ``PR_CLIENT_SUBMIT_TIME`` (FILETIME بالتوقيت العالمي أصلاً)، والموضوع، ومعرّف
الرسالة، وعدد المرفقات المستخرجة، و ``has_body`` (Q-176: تيار ``PR_BODY`` نصاً أو ``PR_HTML`` غير
فارغ؛ يُفحص وجوده ولا يُخزَّن منه شيء. ``PR_RTF_COMPRESSED`` وحده لا يُعد متناً: Outlook يكتبه ولو كان
المتن فارغاً)، و ``attachments_not_extracted``. لا يُخزَّن المتن.

**المرفقات:** بالقيمة (``PR_ATTACH_METHOD`` = 1) بايتاتها كما هي، والرسالة المضمّنة (= 5) تُكتب ملف
MSG مستقلاً (``cfb.write``) ليُستورد رسالة فرعية، فالتداخل يُعد مستوىً في ``max_nesting_depth`` كما
الإيميل المرفق في EML. المرفق بالمرجع (2 إلى 4: مسار خارجي) لا يُتبع أبداً، وكائن OLE (6) لا
يُستخرج؛ كلاهما (وكل مخزن مرفق لا بيانات فيه) يُعد في ``attachments_not_extracted``. أكثر من
``max_attachments`` يرفض الرسالة كاملة (Q-157).
"""

from __future__ import annotations

import codecs
import posixpath
import struct
from datetime import UTC, datetime, timedelta
from typing import Any

from app.integration.cfb import Cfb, Path, write
from app.integration.mail import Attachment
from app.integration.port import FileRejected, ImportLimits

_PROPS = "__properties_version1.0"
_RECIP = "__recip_version1.0_#"
_ATTACH = "__attach_version1.0_#"
_NAMEID = "__nameid_version1.0"
_EMBEDDED = "__substg1.0_3701000D"
_BY_VALUE = "__substg1.0_37010102"
_CLASS = ("__substg1.0_001A001F", "__substg1.0_001A001E")
_BODY = ("__substg1.0_1000001F", "__substg1.0_1000001E", "__substg1.0_10130102",
         "__substg1.0_1013001F", "__substg1.0_1013001E")  # fmt: skip
_LONG, _TIME = 0x0003, 0x0040
_MAX_ADDRESS, _MAX_HEADER, _MAX_NAME = 320, 998, 255
_EPOCH = datetime(1601, 1, 1, tzinfo=UTC)


def is_message(cfb: Cfb) -> bool:
    return (_PROPS,) in cfb.streams and any((name,) in cfb.streams for name in _CLASS)


class _Props:
    """خصائص مخزن واحد: الرسالة (رأس 32 بايت، والمضمّنة 24) أو مستلم أو مرفق (8)."""

    def __init__(self, cfb: Cfb, prefix: Path, header: int) -> None:
        self._cfb, self._prefix = cfb, prefix
        raw = cfb.read(prefix + (_PROPS,)) if prefix + (_PROPS,) in cfb.streams else b""
        self._fixed: dict[int, tuple[int, bytes]] = {}
        for at in range(header, len(raw) - 15, 16):
            kind, pid = struct.unpack_from("<HH", raw, at)
            self._fixed[pid] = (kind, raw[at + 8 : at + 16])
        page = self.long(0x3FFD) or self.long(0x3FDE)
        try:
            self._codepage = codecs.lookup(f"cp{page}").name if page else "cp1252"
        except LookupError:
            self._codepage = "cp1252"

    def long(self, pid: int) -> int | None:
        kind, value = self._fixed.get(pid, (0, b""))
        return struct.unpack("<i", value[:4])[0] if kind == _LONG else None

    def time(self, pid: int) -> str | None:
        kind, value = self._fixed.get(pid, (0, b""))
        if kind != _TIME:
            return None
        (ticks,) = struct.unpack("<Q", value)
        try:
            return (_EPOCH + timedelta(microseconds=ticks // 10)).isoformat() if ticks else None
        except OverflowError:
            return None

    def text(self, pid: int) -> str | None:
        for suffix, codec in (("001F", "utf-16-le"), ("001E", self._codepage)):
            path = self._prefix + (f"__substg1.0_{pid:04X}{suffix}",)
            if path in self._cfb.streams:
                value = self._cfb.read(path).decode(codec, errors="replace")
                return " ".join(value.replace("\x00", " ").split()) or None
        return None

    def has_body(self) -> bool:
        """متن نصي أو HTML غير فارغ؛ لا يُعاد شيء منه."""
        for name in _BODY:
            path = self._prefix + (name,)
            if path in self._cfb.streams and self._cfb.read(path).strip(b"\x00 \t\r\n"):
                return True
        return False

    def smtp(self, address: int, fallback: int, kind: int) -> str | None:
        value = self.text(address)
        if value is None and (self.text(kind) or "").upper() == "SMTP":
            value = self.text(fallback)
        return value[:_MAX_ADDRESS] if value else None


def _name(props: _Props, index: int) -> str:
    raw = props.text(0x3707) or props.text(0x3704) or props.text(0x3001) or ""
    base = posixpath.basename(raw.replace("\\", "/")).strip()
    return base[:_MAX_NAME] or f"attachment-{index}"


def _embedded(cfb: Cfb, storage: Path) -> bytes:
    """الرسالة المضمّنة ملف MSG مستقلاً: رأس خصائصها 24 ← 32، وجدول الأسماء من الرسالة الأم."""
    streams = cfb.subtree(storage)
    props = streams.get((_PROPS,), b"")
    streams[(_PROPS,)] = props[:24] + bytes(8) + props[24:]
    for path, data in cfb.subtree((_NAMEID,)).items():
        streams.setdefault((_NAMEID, *path), data)
    return write(streams)


def _attachments(cfb: Cfb, limits: ImportLimits) -> list[Attachment]:
    names = [n for n in cfb.children(()) if n.startswith(_ATTACH)]
    if len(names) > limits.max_attachments:
        raise FileRejected("archive_limits")
    out: list[Attachment] = []
    for index, name in enumerate(names, start=1):
        props = _Props(cfb, (name,), 8)
        method = props.long(0x3705)
        if method == 5 and (name, _EMBEDDED) in cfb.storages:
            out.append(Attachment(f"attachment-{index}.msg", _embedded(cfb, (name, _EMBEDDED))))
        elif method in (1, None) and (name, _BY_VALUE) in cfb.streams:
            out.append(Attachment(_name(props, index), cfb.read((name, _BY_VALUE))))
    return out


def parse(cfb: Cfb, limits: ImportLimits) -> tuple[dict[str, Any], list[Attachment]]:
    message = _Props(cfb, (), 32)
    recipients: dict[int, list[str]] = {1: [], 2: []}
    for name in cfb.children(()):
        if name.startswith(_RECIP) and (name,) in cfb.storages:
            props = _Props(cfb, (name,), 8)
            address = props.smtp(0x39FE, 0x3003, 0x3002)
            kind = props.long(0x0C15)
            if address and kind in recipients:
                recipients[kind].append(address)
    attachments = _attachments(cfb, limits)
    storages = sum(1 for n in cfb.children(()) if n.startswith(_ATTACH))
    subject, message_id = message.text(0x0037), message.text(0x1035)
    meta = {
        "kind": "email",
        "from": message.smtp(0x5D02, 0x0065, 0x0064) or message.smtp(0x5D01, 0x0C1F, 0x0C1E),
        "to": recipients[1],
        "cc": recipients[2],
        "sent_at": message.time(0x0039),
        "subject": subject[:_MAX_HEADER] if subject else None,
        "message_id": message_id[:_MAX_HEADER] if message_id else None,
        "attachments_count": len(attachments),
        "has_body": message.has_body(),
        "attachments_not_extracted": storages - len(attachments),
    }
    return meta, attachments
