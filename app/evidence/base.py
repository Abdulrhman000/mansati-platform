"""أساس خدمة سجل الأدلة (C4، T-106): الإعدادات، والمورد للقرار، والتدقيق.

**المورد** ``Resource("evidence", المستأجر، المعرّف، criterion_key، unit_path)``: منحة نطاق
المعيار تغطي أدلة معيارها (``<رمز الإطار>:<رمز المعيار>``، Q-262)، ومنحة نطاق الإدارة تغطي
أدلة وحدتها وما تحتها حين يحمل الدليل وحدة (``unit_id``)، ومنحة المستأجر كل شيء. لا عبور بين
مستأجرين (RLS و ``authorize``).

**التدقيق:** في العقد ``evidence.submitted`` و ``evidence.approved`` و ``evidence.rejected`` و
``evidence.metadata_extracted`` و ``kpi.updated`` فتُكتب دائماً في معاملة التغيير. المقترحة
(``.pr/``) ``evidence.created`` و ``evidence.personal_read`` تُكتب حين يضمها العقد (``audit_wired``)؛
أما ``evidence.locked`` و ``evidence.replaced`` فشرط للفعل نفسه: لا قفل ولا إحلال بلا حدث مُدقَّق
(X-11)، فيُرفضان (409) حتى يضمهما العقد. وكذلك ``evidence.unlocked`` و ``evidence.review_confirmed``،
و ``evidence.carried`` شرط لاشتراك النقل نفسه (T-106-cont، ``app.evidence.carry``).
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

import psycopg

from app.audit.api import Actor, append
from app.evidence.index import IndexSettings
from app.evidence.model import EvidenceConflict
from app.evidence.record import Item
from app.integration.api import FileImport
from app.organization.api import unit_path
from app.policy.api import Resource, Subject
from app.shared.config import Setting, load_defaults
from app.shared.contracts import load_schema
from app.shared.tenancy import Connection, tenant_scope

RESOURCE = "evidence"
CREATED, METADATA = "evidence.created", "evidence.metadata_extracted"
SUBMITTED, APPROVED, REJECTED = "evidence.submitted", "evidence.approved", "evidence.rejected"
LOCKED_ACTION, REPLACED, PERSONAL_READ_ACTION = (
    "evidence.locked",
    "evidence.replaced",
    "evidence.personal_read",
)
UNLOCKED, CARRIED, REVIEWED = (
    "evidence.unlocked",
    "evidence.carried",
    "evidence.review_confirmed",
)
KPI_UPDATED = "kpi.updated"
PERSONAL_READ = "evidence.personal.read"
CONTRACT_MAX_BYTES = 52428800


def audit_wired(action: str) -> bool:
    """هل يضم عقد ``audit-event`` الإجراء؟ لا كتابة لإجراء خارج العقد."""
    return action in load_schema("audit-event")["properties"]["action"]["enum"]


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class EvidenceSettings:
    max_bytes: int
    default_limit: int
    max_limit: int
    max_reported_errors: int
    index: IndexSettings

    def __post_init__(self) -> None:
        if not 1 <= self.max_bytes <= CONTRACT_MAX_BYTES:
            raise ValueError("evidence.file.max_bytes بين 1 وسقف العقد (50 MiB)")
        if min(self.default_limit, self.max_limit, self.max_reported_errors) < 1 or (
            self.default_limit > self.max_limit
        ):
            raise ValueError("إعدادات الأدلة evidence.* يجب أن تكون موجبة ومتسقة")

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> EvidenceSettings:
        s = load_defaults() if settings is None else settings
        return cls(
            int(s["evidence.file.max_bytes"].value),
            int(s["evidence.list.default_limit"].value),
            int(s["evidence.list.max_limit"].value),
            int(s["evidence.kpi.import.max_reported_errors"].value),
            IndexSettings.from_defaults(s),
        )


_BUSY = EvidenceConflict(
    "framework_busy", "تزامن الحفظ مع نقل الأدلة إلى نسخة إطار منشورة للتو؛ أعد المحاولة"
)
_RESTRICTED = EvidenceConflict(
    "state_refused", "رفضت القاعدة التغيير: الدليل مقفل أو حالته لا تسمح أو مصدره غير معتمد"
)


@contextmanager
def guarded(conn: Connection, tenant_id: UUID) -> Iterator[Connection]:
    """``tenant_scope`` يترجم رفض محفزات 0034 إلى تعارض (الكود يفحص قبلها؛ هذا حزام ثانٍ)."""
    try:
        with tenant_scope(conn, tenant_id):
            yield conn
    except psycopg.errors.RestrictViolation as exc:
        raise _RESTRICTED from exc
    except psycopg.errors.DeadlockDetected as exc:  # قفل الإطار مع قفل سلسلة التدقيق (Q-289)
        raise _BUSY from exc


class Base:
    def __init__(
        self,
        files: FileImport,
        settings: EvidenceSettings,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self.files, self.settings, self._clock = files, settings, clock

    @staticmethod
    def _resource(
        conn: Connection,
        subject: Subject,
        key: str | None,
        unit_id: UUID | None,
        item_id: UUID | None = None,
    ) -> Resource:
        path = None if unit_id is None else unit_path(conn, unit_id)
        return Resource(
            RESOURCE,
            subject.tenant_id,
            None if item_id is None else str(item_id),
            criterion_id=key,
            unit_path=path,
        )

    def _item_resource(self, conn: Connection, subject: Subject, item: Item) -> Resource:
        return self._resource(conn, subject, item.criterion_key, item.unit_id, item.id)

    def _audit(
        self,
        conn: Connection,
        subject: Subject,
        ip: str | None,
        action: str,
        resource_id: UUID | None,
        details: Mapping[str, object],
        now: datetime,
        resource_type: str = RESOURCE,
    ) -> None:
        if not audit_wired(action):
            return
        actor = Actor(type="user", id=str(subject.user_id), ip=ip)
        append(
            conn,
            tenant_id=subject.tenant_id,
            actor=actor,
            action=action,
            resource_type=resource_type,
            resource_id=None if resource_id is None else str(resource_id),
            details=details,
            now=now,
        )
