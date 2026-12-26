"""إضافة مصدر وطلب جرده وقراءته (C19، T-410). لا شيء هنا يلمس القرص.

**G5:** لا مصدر بلا إقرار أن ملفاته ليست من مشاريع عملاء سابقين. يُحفظ نصه وصاحبه ووقته ولا يتغير.

**التدقيق:** أحداث ``source.*`` في مقترح ``audit-event`` 1.54.0. قبل ضمها لا إضافة ولا جرد
(``contract_pending``): لا جرد بلا أثر. وكذلك الاستبعاد بحدثيه في 1.59.0 (T-411).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.audit.api import Actor, append, enqueue_job
from app.integration.file_import import CAPABILITY, CapabilityGate, audit_wired
from app.integration.port import MESSAGES, ConnectorError, ConnectorRefused
from app.integration.sources import coverage, record
from app.integration.sources.folder import (
    CANNOT_OPEN,
    CHANGED,
    FOLDER_UNREADABLE,
    LINK,
    SPECIAL,
)
from app.integration.sources.reasons import explain
from app.integration.sources.roots import Roots, SourceInvalid, folder_parts
from app.integration.sources.scan import (
    ACTIONS,
    ARCHIVE,
    CREATED,
    JOB_TYPE,
    PARSER_FAILED,
    STARTED,
    STORED,
    ScanPayload,
)
from app.policy.api import Resource, Subject, require
from app.shared.config import load_defaults
from app.shared.tenancy import Connection, tenant_scope

MANAGE, READ, RESOURCE = "source.manage", "source.read", "file_source"
DECLARATION = (
    "أقر بأن ملفات هذا المجلد ليست من مشاريع عملاء سابقين، وأن لي حق استعمالها في هذه الجهة."
)
REASONS = MESSAGES | {
    STORED: "حُفظ في المنصة",
    ARCHIVE: "ملف مضغوط لم يُفتح؛ فك ضغطه في المجلد ثم أعد الجرد",
    PARSER_FAILED: "تعذر فحص بنية الملف",
    LINK: "رابط أو نقطة إعادة توجيه، ولا تُتبع خارج المجلد",
    SPECIAL: "ليس ملفاً عادياً",
    CANNOT_OPEN: "تعذر الفتح: الملف مقفل في برنامج آخر أو لا صلاحية لقراءته",
    CHANGED: "تغيّر الملف أثناء قراءته؛ أعد الجرد",
    FOLDER_UNREADABLE: "تعذر فتح المجلد الذي يحويه",
}
EXCLUDED_EVENT, INCLUDED_EVENT = "source.file_excluded", "source.file_included"
SCAN_CODES = {
    "folder_unavailable": "المجلد غير موجود أو لا يُفتح؛ لم يُعدّ شيء مفقوداً",
    "root_not_allowed": "الجذر لم يعد في قائمة المشغّل",
    "connector_refused": "استيراد الملفات غير متاح في باقة الجهة",
    "count_mismatch": "عدد الحالات لا يساوي عدد الملفات؛ أعد الجرد",
    "job_failed": "توقف الجرد بعد عدة محاولات؛ أعد الجرد",
}


class SourceConflict(ConnectorError):  # noqa: N818 - حالة
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


class SourceService:
    def __init__(self, roots: Roots, capabilities: CapabilityGate, *,
                 clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:  # fmt: skip
        self.roots, self.capabilities, self._clock = roots, capabilities, clock
        self.lock_wait_ms = int(load_defaults()["connectors.local_folder.lock_wait_ms"].value)

    def create(self, conn: Connection, subject: Subject, name: str, root: str, folder: str,
               ip: str | None = None) -> dict[str, Any]:  # fmt: skip
        """المستدعي تحقق من أن المستخدم أقر بنص ``DECLARATION``."""
        self._allowed(subject)
        if root not in self.roots:
            raise SourceInvalid("root_not_allowed", "root", "هذا الجذر ليس في قائمة المشغّل")
        place = "/".join(folder_parts(folder))
        tenant, now = subject.tenant_id, self._clock()
        with tenant_scope(conn, tenant):
            source_id = record.insert(conn, tenant, name, root, place, DECLARATION,
                                      subject.user_id, now)  # fmt: skip
            if source_id is None:
                raise SourceConflict("source_exists", "للجهة مصدر على هذا المجلد")
            self._audit(conn, subject, ip, CREATED, source_id, now, root=root,
                        kind="local_folder", declared=True)  # fmt: skip
            return _view(record.load(conn, tenant, source_id))

    def scan(self, conn: Connection, subject: Subject, source_id: UUID,
             ip: str | None = None) -> dict[str, Any]:  # fmt: skip
        self._allowed(subject)
        tenant, now = subject.tenant_id, self._clock()
        with tenant_scope(conn, tenant):
            source = record.load(conn, tenant, source_id)
            if source.scan_status not in record.BUSY:
                source = self._lock(conn, tenant, source_id)
            if source.scan_status in record.BUSY:
                raise SourceConflict("scan_running", "جرد هذا المصدر لم يكتمل بعد")
            scan_no = record.start(conn, source, subject.user_id, now)
            self._audit(conn, subject, ip, STARTED, source_id, now, scan_no=scan_no)
            enqueue_job(conn, tenant, JOB_TYPE, ScanPayload(source_id=source_id, scan_no=scan_no),
                        now=now)  # fmt: skip
            return _view(record.load(conn, tenant, source_id))

    def items(self, conn: Connection, subject: Subject, source_id: UUID, after: int,
              limit: int) -> dict[str, Any]:  # fmt: skip
        """حال الجرد وعدد كل حالة، وصفحة من الملفات. ``counts`` يساوي مجموعها ``scan.found``."""
        require(subject, READ, Resource(RESOURCE, subject.tenant_id))
        tenant = subject.tenant_id
        with tenant_scope(conn, tenant):
            source = record.load(conn, tenant, source_id)
            rows = record.page(conn, record.Paths(conn, tenant, source_id), source_id, after, limit)
            found, counts = record.counts(conn, source_id)
            absent = record.absent(conn, source_id)
        for row in rows:
            row["reason_ar"] = REASONS[row["reason"]]
        shown = _view(source)
        shown["scan"]["found"] = found
        return {**shown, "counts": counts, "missing": absent, "items": rows,
                "next": rows[-1]["seq"] if len(rows) == limit else None}  # fmt: skip

    def coverage(self, conn: Connection, subject: Subject, source_id: UUID) -> dict[str, Any]:
        """عدد كل حالة وسبب. ``total`` مجموعها و ``inventory`` عدد الجرد، من لقطة واحدة."""
        require(subject, READ, Resource(RESOURCE, subject.tenant_id))
        with tenant_scope(conn, subject.tenant_id):
            source = record.load(conn, subject.tenant_id, source_id)
            return {**_view(source), "coverage": coverage.counts(conn, source_id)}

    def covered(self, conn: Connection, subject: Subject, source_id: UUID, state: str,
                reason: str | None, after: int, limit: int) -> dict[str, Any]:  # fmt: skip
        """صفحة من ملفات حالة."""
        require(subject, READ, Resource(RESOURCE, subject.tenant_id))
        tenant = subject.tenant_id
        with tenant_scope(conn, tenant):
            record.load(conn, tenant, source_id)
            rows = coverage.page(conn, tenant, source_id, state, reason, after, limit)
        return {"state": state, "items": rows,
                "next": rows[-1]["seq"] if len(rows) == limit else None}  # fmt: skip

    def decide(self, conn: Connection, subject: Subject, source_id: UUID, item_id: UUID,
               decision: str, reason: str, ip: str | None = None) -> dict[str, Any]:  # fmt: skip
        """يستبعد ملفاً أو يعيده. نص السبب مشفر في السجل ولا يدخل التدقيق."""
        excluding = decision == coverage.EXCLUDE
        action = EXCLUDED_EVENT if excluding else INCLUDED_EVENT
        self._allowed(subject, (EXCLUDED_EVENT, INCLUDED_EVENT))
        tenant, now = subject.tenant_id, self._clock()
        with tenant_scope(conn, tenant):
            self._lock(conn, tenant, source_id)
            before, _, last = coverage.current(conn, source_id, item_id)
            if excluding and last == coverage.EXCLUDE:
                raise SourceConflict("already_excluded", "الملف مستبعد من قبل")
            if not excluding and last != coverage.EXCLUDE:
                raise SourceConflict("not_excluded", "لم يستبعد أحد هذا الملف")
            coverage.decide(conn, tenant, item_id, decision, reason, subject.user_id, now)
            state, why, _ = coverage.current(conn, source_id, item_id)
            self._audit(conn, subject, ip, action, source_id, now, item_id=str(item_id),
                        state_before=before, state_after=state)  # fmt: skip
        return {"id": str(item_id), "state": state, "reason": why, **explain(why)}

    def _allowed(self, subject: Subject, actions: Sequence[str] = ACTIONS) -> None:
        require(subject, MANAGE, Resource(RESOURCE, subject.tenant_id))
        if not all(map(audit_wired, actions)):
            raise SourceConflict("contract_pending", "المصادر تنتظر ضم أحداث تدقيقها إلى العقد")
        decision = self.capabilities.capability_check(subject.tenant_id, CAPABILITY)
        if not decision.allowed:
            raise ConnectorRefused(decision.reason, decision.upgrade_tier)

    def _lock(self, conn: Connection, tenant: UUID, source_id: UUID) -> record.Source:
        source = record.lock(conn, tenant, source_id, self.lock_wait_ms)
        if source is None:
            raise SourceConflict("source_busy", "المنصة تعمل على ملفات هذا المصدر الآن؛"
                                 " أعد المحاولة بعد لحظات")  # fmt: skip
        return source

    @staticmethod
    def _audit(conn: Connection, subject: Subject, ip: str | None, action: str, source_id: UUID,
               now: datetime, **details: object) -> None:  # fmt: skip
        """بلا اسم المصدر ولا مجلده: قد يحملان اسم جهة أو شخص."""
        actor = Actor(type="user", id=str(subject.user_id), ip=ip)
        append(conn, tenant_id=subject.tenant_id, actor=actor, action=action,
               resource_type=RESOURCE, resource_id=str(source_id), details=details,
               now=now)  # fmt: skip


def _view(source: record.Source) -> dict[str, Any]:
    code = source.scan_code
    return {
        "id": str(source.id), "name": source.name, "root": source.root, "folder": source.folder,
        "declaration": {"text_ar": source.declaration_ar, "by": str(source.declared_by),
                        "at": source.declared_at.isoformat()},
        "scan": {
            "number": source.scan_no, "status": source.scan_status, "found": source.scan_found,
            "code": code, "message": None if code is None else SCAN_CODES[code],
            "started_at": source.started_at and source.started_at.isoformat(),
            "finished_at": source.finished_at and source.finished_at.isoformat(),
        },
    }  # fmt: skip
