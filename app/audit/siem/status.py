"""حال التصدير كما يقرؤها مدير النظام والمعتمد (C10، T-210)."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Any
from uuid import UUID

from app.audit.siem.destination import OWN_ACTIONS, destination, draft
from app.shared.tenancy import Connection

ERRORS: Mapping[str, str] = {
    "dns_failed": "لم يُعثر على عنوان لاسم المضيف. راجع الاسم وخادم الأسماء",
    "address_refused": "اسم المضيف يشير إلى عنوان ممنوع: محلي، أو بيانات خادم سحابي،"
    " أو خدمة للمنصة",
    "not_internal": "التثبيت معزول، واسم المضيف يشير إلى عنوان خارج الشبكة الداخلية",
    "connect_timeout": "لم يرد المضيف على المنفذ في المهلة. راجع الشبكة والجدار الناري",
    "unreachable": "رفض المضيف الاتصال أو لا طريق إليه. راجع المنفذ وتشغيل المستقبل",
    "untrusted": "شهادة المستقبل لا تصدر عن أي شهادة ثقة حفظتموها",
    "certificate_expired": "شهادة المستقبل منتهية",
    "name_mismatch": "شهادة المستقبل لاسم آخر غير المضيف المحفوظ",
    "client_certificate_refused": "رفض المستقبل شهادة المنصة، أو طلب شهادة لم تُحفظ",
    "tls_failed": "لم يكتمل الاتصال المشفر. المستقبل يحتاج TLS 1.2 فأعلى",
    "send_failed": "انقطع الاتصال أثناء الإرسال",
    "send_timeout": "تجاوز الإرسال مهلته",
    "close_unconfirmed": "أُرسلت الدفعة ولم يؤكد المستقبل إغلاق الاتصال، فستُعاد وقد تصل مكررة",
    "internal": "خطأ داخلي في التصدير. راجع سجل العامل",
}
_STATE = (
    "SELECT version, enabled, position, failures, circuit_open, next_attempt_at, failing_since,"
    " last_delivered_at, last_error_code, last_error_at FROM audit.siem_state"
)


def _iso(moment: datetime | None) -> str | None:
    return None if moment is None else moment.isoformat()


def status(conn: Connection, tenant_id: UUID, now: datetime) -> dict[str, Any]:
    """داخل نطاق المستأجر. ``waiting`` بلا حدثي التصدير: لا يطلقان إرسالاً فلا يُعدّان تأخراً."""
    pending = draft(conn)
    found: dict[str, Any] = {"destination": None, "delivery": None,
                             "draft": None if pending is None else pending.view()}  # fmt: skip
    row = conn.execute(_STATE).fetchone()
    if row is None:
        return found
    version, enabled, position, failures, circuit, retry, since, delivered, code, failed = row
    last = conn.execute("SELECT hash FROM audit.events WHERE tenant_id = %s AND seq = %s",
                        (tenant_id, position)).fetchone()  # fmt: skip
    waiting, oldest = conn.execute(
        "SELECT count(*), min(occurred_at) FROM audit.events"
        " WHERE tenant_id = %s AND seq > %s AND action <> ALL (%s)",
        (tenant_id, position, list(OWN_ACTIONS)),
    ).fetchone() or (0, None)  # fmt: skip
    return {
        **found,
        "destination": destination(conn, version).view(),
        "delivery": {
            "enabled": enabled,
            "last_delivered_seq": position if delivered is not None else None,
            "last_delivered_hash": last[0] if last and delivered is not None else None,
            "last_delivered_at": _iso(delivered),
            "waiting_events": waiting,
            "oldest_waiting_seconds": None if oldest is None
            else max(int((now - oldest).total_seconds()), 0),
            "failing_since": _iso(since), "failures": failures, "circuit_open": circuit,
            "next_attempt_at": _iso(retry),
            "last_error": None if code is None else {
                "code": code, "message": ERRORS.get(code, ERRORS["internal"]),
                "at": _iso(failed)},
        },
    }  # fmt: skip
