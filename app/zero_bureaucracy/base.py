"""المشترك بين خدمات تصفير البيروقراطية (C25): حالات الرفض، والتدقيق خلف العقد، ومورد الإجراء
بوحدته."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

from app.audit.api import Actor, append
from app.integration.api import FileRejected
from app.organization.api import SopOutline, sop_outlines, unit_path
from app.policy.api import PermissionDenied, Resource, Subject
from app.shared.contracts import list_contracts, load_schema
from app.shared.tenancy import Connection, tenant_scope
from app.zero_bureaucracy import record
from app.zero_bureaucracy.record import Procedure
from app.zero_bureaucracy.view import CONTRACT, text_or_none

RESOURCE = "zb_procedure"
READ, MANAGE, FREEZE = "zb.procedure.read", "zb.procedure.manage", "zb.baseline.freeze"
SAVED, FROZEN, REJECTED = "zb.procedure_saved", "zb.baseline_frozen", "zb.write_rejected"
Outcome = Literal["success", "failure"]


class ProcedureNotFound(LookupError):  # noqa: N818 - اسم الحالة
    """لا إجراء أو لا نسخة بهذا المعرّف للمستأجر."""


class ZbConflict(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


class ZbInvalid(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    """الطلب أو الملف مرفوض كاملاً: أول الأخطاء بمواضعها، وعددها كلها."""

    def __init__(self, errors: list[dict[str, Any]], limit: int) -> None:
        self.total, self.errors = len(errors), errors[:limit]
        self.message = f"مرفوض ولم يُحفظ منه شيء: {self.total} خطأ"
        super().__init__(self.message)


def utcnow() -> datetime:
    return datetime.now(UTC)


class Audited:
    """التدقيق بساعة الخدمة: الحدث لا يُكتب إلا إن ضمه العقد."""

    _clock: Callable[[], datetime]

    def _rejected(
        self, conn: Connection, subject: Subject, ip: str | None, operation: str,
        procedure_id: UUID | None, exc: Exception,
    ) -> None:  # fmt: skip
        """الرفض يُدقَّق بعد التراجع: العملية والرمز وعدد الأخطاء، بلا شيء من الطلب (نمط Q-256)."""
        code, errors = "not_found", 0
        if isinstance(exc, PermissionDenied):
            state = exc.decision.license_state
            code = "forbidden" if state is None else f"license_{state}"
        elif isinstance(exc, ZbInvalid):
            code, errors = "invalid_request", exc.total
        elif isinstance(exc, (ZbConflict, FileRejected)):
            code = exc.code
        with tenant_scope(conn, subject.tenant_id):
            self._audit(conn, subject, ip, REJECTED, procedure_id,
                        {"operation": operation, "code": code, "errors": errors},
                        "failure")  # fmt: skip

    def _audit(
        self, conn: Connection, subject: Subject, ip: str | None, action: str,
        procedure_id: UUID | None, details: Mapping[str, object], outcome: Outcome = "success",
    ) -> None:  # fmt: skip
        if not audited(action):
            return
        append(conn, tenant_id=subject.tenant_id, action=action, details=details, outcome=outcome,
               actor=Actor(type="user", id=str(subject.user_id), ip=ip), resource_type=RESOURCE,
               resource_id=text_or_none(procedure_id), now=self._clock())  # fmt: skip


REJECTIONS = (PermissionDenied, ZbInvalid, ZbConflict, ProcedureNotFound)


def find(conn: Connection, procedure_id: UUID) -> tuple[Procedure | None, SopOutline | None]:
    row = record.procedure(conn, procedure_id)
    return row, None if row is None else sop_outlines(conn, [row.code]).get(row.code)


def resource_of(
    conn: Connection, subject: Subject, row: Procedure | None, sop: SopOutline | None
) -> Resource:
    """بوحدة الإجراء الآن. إجراء غير موجود بلا وحدة، فمنحة الإدارة تلقى 403 لا 404."""
    unit = None if row is None else row.unit_id
    if row is not None and row.sop_id is not None and sop is not None:
        unit = sop.unit_id
    path = None if unit is None else unit_path(conn, unit)
    return Resource(RESOURCE, subject.tenant_id, text_or_none(None if row is None else row.id),
                    unit_path=path)  # fmt: skip


def audited(action: str) -> bool:
    return action in load_schema("audit-event")["properties"]["action"]["enum"]


def require_wired(*actions: str) -> None:
    """لا كتابة ولا قراءة قبل ضم العقد وأحداثه."""
    needed = actions or (SAVED, FROZEN)
    if CONTRACT not in list_contracts() or not all(map(audited, (*needed, REJECTED))):
        raise ZbConflict("contract_pending", "تصفير البيروقراطية بانتظار ضم العقود المقترحة")
