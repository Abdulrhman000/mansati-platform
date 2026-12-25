"""المشترك في دفتر القياس (C31، T-205): حالات الرفض، والتدقيق خلف العقد، ومورد القيد بوحداته،
وفحص حقول الطلب."""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any, Literal, LiteralString
from uuid import UUID

from app.audit.api import Actor, append
from app.evidence.api import CountedItem, counted_items, require_readable
from app.organization.api import unit_path
from app.policy.api import PermissionDenied, Resource, Subject, Verdict, require
from app.shared.contracts import load_schema
from app.shared.tenancy import Connection, tenant_scope

ENTRY, REFERENCE = "roi_entry", "roi_reference"
READ, MANAGE, APPROVE = "roi.read", "roi.entry.manage", "roi.entry.approve"
REF_MANAGE, REF_APPROVE = "roi.reference.manage", "roi.reference.approve"
REF_SAVED, REF_APPROVED, REF_REJECTED = (
    "roi.reference_saved", "roi.reference_approved", "roi.reference_rejected")  # fmt: skip
LINKED, RECORDED = "roi.evidence_linked", "roi.entry_recorded"
APPROVED, REJECTED, WITHDRAWN = (
    "roi.entry_approved", "roi.entry_rejected", "roi.entry_withdrawn")  # fmt: skip
REFUSED = "roi.write_rejected"
SERIES_LINKED = "roi.series_linked"
SERIES_DECIDED = {"approved": "roi.series_approved", "rejected": "roi.series_rejected",
                  "withdrawn": "roi.series_withdrawn"}  # fmt: skip
SERIES_EVENTS = (SERIES_LINKED, *SERIES_DECIDED.values())
"""مقترح ``audit-event`` 1.40.0 (T-205-cont)؛ ربط السلاسل وحده ينتظره."""
EVENTS = (REF_SAVED, REF_APPROVED, REF_REJECTED, LINKED, RECORDED, APPROVED, REJECTED, WITHDRAWN,
          REFUSED)  # fmt: skip
LOCK = "SELECT pg_advisory_xact_lock(hashtextextended('measurement.ledger:' || %s, 0))"
Outcome = Literal["success", "failure"]


class RoiNotFound(LookupError):  # noqa: N818 - اسم الحالة
    """لا قيد أو لا مرجع أو لا إجراء بهذا المعرّف للمستأجر."""


class RoiConflict(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    def __init__(self, code: str, message: str, items: Iterable[str] = ()) -> None:
        super().__init__(message)
        self.code, self.message, self.items = code, message, list(items)


class RoiInvalid(ValueError):  # noqa: N818 - رفض بقرار لا خطأ
    def __init__(self, field: str, message: str, code: str = "invalid_request") -> None:
        super().__init__(message)
        self.field, self.message, self.code = field, message, code


REJECTIONS = (PermissionDenied, RoiInvalid, RoiConflict, RoiNotFound)


def utcnow() -> datetime:
    return datetime.now(UTC)


def require_wired(events: tuple[str, ...] = EVENTS) -> None:
    """لا قراءة ولا كتابة قبل ضم أحداث التدقيق ``events`` إلى العقد."""
    if not set(events) <= set(load_schema("audit-event")["properties"]["action"]["enum"]):
        raise RoiConflict("contract_pending", "دفتر القياس بانتظار ضم العقد المقترح")


class Audited:
    _clock: Callable[[], datetime]

    def _audit(
        self, conn: Connection, subject: Subject, ip: str | None, action: str, resource: str,
        resource_id: UUID | None, details: Mapping[str, object], outcome: Outcome = "success",
    ) -> None:  # fmt: skip
        append(conn, tenant_id=subject.tenant_id, action=action, details=details, outcome=outcome,
               actor=Actor(type="user", id=str(subject.user_id), ip=ip), resource_type=resource,
               resource_id=None if resource_id is None else str(resource_id),
               now=self._clock())  # fmt: skip

    def _refused(
        self, conn: Connection, subject: Subject, ip: str | None, operation: str, resource: str,
        resource_id: UUID | None, exc: Exception,
    ) -> None:  # fmt: skip
        """الرفض يُدقَّق بعد التراجع: العملية والرمز، بلا شيء من الطلب (نمط Q-256)."""
        code = "not_found"
        if isinstance(exc, PermissionDenied):
            state = exc.decision.license_state
            code = "forbidden" if state is None else f"license_{state}"
        elif isinstance(exc, (RoiConflict, RoiInvalid)):
            code = exc.code
        if REFUSED in load_schema("audit-event")["properties"]["action"]["enum"]:
            with tenant_scope(conn, subject.tenant_id):
                self._audit(conn, subject, ip, REFUSED, resource, resource_id,
                            {"operation": operation, "code": code}, "failure")  # fmt: skip


def require_units(
    conn: Connection, subject: Subject, action: str, units: Collection[UUID],
    entry_id: UUID | None = None, author: UUID | None = None,
) -> None:  # fmt: skip
    """الإجراء على كل وحدة يمسها القيد. بلا وحدة: منحة المستأجر وحدها."""
    context = {} if author is None else {"submitted_by": author}
    targets: list[UUID | None] = [*sorted(units, key=str)] or [None]
    for unit in targets:
        path = None if unit is None else unit_path(conn, unit)
        require(subject, action, Resource(ENTRY, subject.tenant_id,
                                          None if entry_id is None else str(entry_id),
                                          unit_path=path), context)  # fmt: skip


def verdict(
    conn: Connection, subject: Subject, units: Collection[UUID], author: UUID, *, reads: bool = True
) -> Verdict:
    """هل يقرر الفاعل قيد هذه الوحدات أو ربطها الآن؟ بشروط ``require_units`` نفسها (T-211)."""
    try:
        for action in (READ, APPROVE) if reads else (APPROVE,):
            require_units(conn, subject, action, units)
    except PermissionDenied:
        return "no"
    try:
        require_units(conn, subject, APPROVE, units, author=author)
    except PermissionDenied:
        return "own"
    return "yes"


def cited(conn: Connection, subject: Subject, ids: Iterable[UUID]) -> dict[UUID, CountedItem]:
    """كل الأدلة محتسبة الآن ويقرؤها الفاعل، أو رفض يسمي ما ليس كذلك."""
    wanted = set(ids)
    found = counted_items(conn, wanted)
    if missing := sorted(map(str, wanted - set(found))):
        raise RoiConflict("evidence_not_approved", "دليل غير معتمد أو موقوف احتسابه؛ لا رقم بلا "
                          "دليل معتمد", missing)  # fmt: skip
    require_readable(conn, subject, found.values())
    return found


def when(at: datetime | None) -> str | None:
    return None if at is None else at.isoformat()


def decide_row(
    conn: Connection, table: LiteralString, row_id: UUID, status: str, by: UUID, now: datetime,
    note: str | None,
) -> None:  # fmt: skip
    """قرار صف معلق أو سحب صف معتمد، في جدول حالاته ``pending`` إلى ``withdrawn``."""
    prefix: LiteralString = "withdrawn" if status == "withdrawn" else "decided"
    column: LiteralString = "withdrawn_note_ar" if status == "withdrawn" else "note_ar"
    conn.execute(
        f"UPDATE measurement.{table} SET status = %s, {prefix}_by = %s,"  # noqa: S608
        f" {prefix}_at = %s, {column} = %s WHERE id = %s",
        (status, by, now, note, row_id),
    )


# --- حقول الطلب ---


def only(body: Mapping[str, Any], *fields: str) -> None:
    if unknown := sorted(set(body) - set(fields)):
        raise RoiInvalid(str(unknown[0])[:60], "حقل غير معروف في الطلب")


def uuid_field(body: Mapping[str, Any], field: str) -> UUID:
    try:
        return UUID(str(body.get(field)))
    except ValueError:
        raise RoiInvalid(field, "معرّف UUID إلزامي") from None


def text_field(body: Mapping[str, Any], field: str, limit: int) -> str:
    value = body.get(field)
    if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit:
        raise RoiInvalid(field, f"نص من 1 إلى {limit} حرف")
    return value.strip()


def note_field(body: Mapping[str, Any], *, needed: bool) -> str | None:
    if body.get("note_ar") is None and not needed:
        return None
    return text_field(body, "note_ar", 300)


def date_field(body: Mapping[str, Any], field: str) -> date:
    try:
        return date.fromisoformat(str(body.get(field)))
    except ValueError:
        raise RoiInvalid(field, "تاريخ بصيغة 2026-01-31") from None


def decimal_field(body: Mapping[str, Any], field: str, places: int) -> Decimal:
    """رقم موجب كما كُتب، بلا تقريب: خانات أكثر من المسموح تُرفض."""
    raw = body.get(field)
    try:
        value = Decimal(str(raw))
    except InvalidOperation:
        value = Decimal("NaN")
    if isinstance(raw, bool) or not value.is_finite() or not 0 <= value < 10**15:
        raise RoiInvalid(field, "رقم غير سالب")
    if value != round(value, places):
        raise RoiInvalid(field, f"بـ {places} خانات عشرية على الأكثر")
    return value
