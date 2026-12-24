"""رسالة الحدث: ترويسة RFC 5424 وجسم CEF (C10، T-210؛ DS-11.R013، CR-003 §1).

**التأطير** بعدّ البايتات (RFC 5425 §4.3)، فلا يصنع محتوى الحدث رسالة ثانية. وداخل الرسالة:
- في ترويسة CEF تُهرَّب ``\\`` و ``|``، وفي الامتداد ``\\`` و ``=``.
- محارف التحكم وفواصل الأسطر ومحارف اتجاه النص تُستبدل، والطويل يُقص، ويُذكر الحقل في
  ``mansatiCut``.

**ما تحمله الرسالة:** الحقول المعتادة للبحث، و ``mansatiEvent``: الحدث كاملاً بصيغته الحتمية، ومنه
يعيد المستقبل حساب التجزئة (``check.py``). محارف التحكم فيه مكتوبة بترميز JSON، فلا يضيع منها شيء.

**ما لا تحمله:** إن تجاوزت الرسالة ``max_message_bytes`` حُذف ``mansatiEvent`` وحده، وقالت الرسالة
ذلك بـ ``mansatiCut=event`` وحجمه في ``mansatiEventBytes``. عندها يبقى الرابط بالسابق، ولا يُعاد حساب
تجزئة هذا الحدث من الرسالة؛ نصه في التصدير الموقّع. الترويسة بلا اسم مضيف (``-``)، وبلا BOM: قارئات
CEF تتوقع ``CEF:`` أول الجسم.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from datetime import datetime
from ipaddress import IPv4Address, ip_address
from typing import Any

from app.audit.chain import canonical_json

FACILITY = 13
"""log audit (RFC 5424 §6.2.1)."""
SYSLOG_SEVERITY = {"success": 6, "denied": 4, "failure": 3}
CEF_SEVERITY = {"success": 3, "denied": 6, "failure": 7}
"""درجة CEF من 0 إلى 10 لكل نتيجة [افتراض]."""
MAX_VALUE_CHARS = 255
FORMAT_VERSION = "1"
_BIDI = "\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069"
_UNSAFE = re.compile(f"[\x00-\x1f\x7f-\x9f\u2028\u2029\ufeff{_BIDI}]")


def _header(value: str) -> str:
    return _UNSAFE.sub(" ", value).replace("\\", "\\\\").replace("|", "\\|")


def _escape(value: str) -> str:
    return value.replace("\\", "\\\\").replace("=", "\\=")


def event_text(event: Mapping[str, Any]) -> str:
    """الحدث بصيغته الحتمية في سطر واحد: محارف التحكم لا تقع إلا داخل نص، فتُكتب بترميز JSON."""
    text = canonical_json(dict(event)).decode("utf-8")
    return _UNSAFE.sub(lambda m: f"\\u{ord(m[0]):04x}", text)


def _source(ip: str) -> list[tuple[str, str]]:
    try:
        address = ip_address(ip)
    except ValueError:
        return []
    if isinstance(address, IPv4Address):
        return [("src", str(address))]
    return [("c6a2Label", "sourceAddress"), ("c6a2", str(address))]


def _fields(event: Mapping[str, Any]) -> list[tuple[str, str]]:
    actor, resource = event["actor"], event["resource"]
    moment = datetime.fromisoformat(event["occurred_at"])
    return [
        ("rt", str(int(moment.timestamp() * 1000))), ("externalId", event["id"]),
        ("act", event["action"]), ("outcome", event["outcome"]), ("suid", actor["id"]),
        *_source(actor.get("ip") or ""),
        ("cn1Label", "chainSeq"), ("cn1", str(event["seq"])),
        ("cs1Label", "chainPrevHash"), ("cs1", event["prev_hash"]),
        ("cs2Label", "chainHash"), ("cs2", event["hash"]),
        ("cs3Label", "tenantId"), ("cs3", event["tenant_id"]),
        ("cs4Label", "actorType"), ("cs4", actor["type"]),
        ("cs5Label", "resource"), ("cs5", f"{resource['type']}:{resource.get('id') or ''}"),
        ("cs6Label", "agentId"), ("cs6", actor.get("agent_id") or ""),
    ]  # fmt: skip


def message(event: Mapping[str, Any], max_bytes: int) -> bytes:
    """رسالة syslog واحدة بلا إطارها، ولا تتجاوز ``max_bytes``."""
    cut: list[str] = []
    parts: list[str] = []
    for name, value in _fields(event):
        shown = _UNSAFE.sub("\ufffd", value.replace("\r", " ").replace("\n", " "))[:MAX_VALUE_CHARS]
        if shown != value:
            cut.append(name)
        parts.append(f"{name}={_escape(shown)}")
    outcome = str(event["outcome"])
    pri = FACILITY * 8 + SYSLOG_SEVERITY[outcome]
    action = _header(str(event["action"]))
    head = (f"<{pri}>1 {event['occurred_at']} - mansati - audit - "
            f"CEF:0|MANSATI|audit|{FORMAT_VERSION}|{action}|{action}|{CEF_SEVERITY[outcome]}|"
            + " ".join(parts))  # fmt: skip
    text = event_text(event)
    note = f" mansatiCut={','.join(cut)}" if cut else ""
    whole = f"{head}{note} mansatiEvent={_escape(text)}".encode()
    if len(whole) <= max_bytes:
        return whole
    size = len(canonical_json(dict(event)))
    return f"{head} mansatiCut={','.join([*cut, 'event'])} mansatiEventBytes={size}".encode()


def frame(body: bytes) -> bytes:
    """إطار RFC 5425: الطول بالبايت، ثم مسافة، ثم الرسالة."""
    return b"%d %s" % (len(body), body)
