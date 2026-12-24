"""المشترك في بوابة النضج (C24، T-208): الرفض، والتدقيق خلف العقد، ومن يقرأ وكيلاً أو يقرر فيه."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import UTC, date, datetime
from typing import Any, Literal
from uuid import UUID

from app.agents.api import AgentDefinition, AgentNotFound, load_agent
from app.audit.api import Actor, append
from app.engines.api import EngineHub, v1_hub
from app.evidence.api import EvidenceNotFound
from app.organization.api import unit_path
from app.policy.api import PermissionDenied, Resource, Subject, require
from app.shared.contracts import load_schema
from app.shared.tenancy import Connection, tenant_scope

READ, SUPERVISE, SCORE = "agent.performance.read", "agent.supervise", "agent.score"
REQUEST, APPROVE = "agent.promotion.request", "agent.promotion.approve"
POLICY_MANAGE, POLICY_APPROVE = "maturity.policy.manage", "maturity.policy.approve"
DELEGATE, WITHDRAW = "maturity.delegation.record", "maturity.delegation.withdraw"
POLICY_SAVED, POLICY_APPROVED = "maturity.policy_saved", "maturity.policy_approved"
DELEGATED, REVIEWED = "maturity.delegation_recorded", "maturity.promotion_reviewed"
RAISED, DECIDED = "maturity.notice_raised", "maturity.notice_decided"
REFUSED = "maturity.write_rejected"
RND_POLICY_MANAGE, RND_POLICY_APPROVE = "rnd.policy.manage", "rnd.policy.approve"
RND_SCAN, RND_READ, RND_ASSESS = "rnd.scan.run", "rnd.study.read", "rnd.study.assess"
RND_POLICY_SAVED, RND_POLICY_APPROVED = "rnd.policy_saved", "rnd.policy_approved"
RND_SCANNED, RND_OPENED, RND_ASSESSED = "rnd.scan_run", "rnd.study_opened", "rnd.study_assessed"
RND_EVENTS = (RND_POLICY_SAVED, RND_POLICY_APPROVED, RND_SCANNED, RND_OPENED, RND_ASSESSED)
"""مقترح ``audit-event`` 1.47.0؛ البحث والتطوير كله ينتظره (T-209)."""
RND_BUILD_REQUESTED, RND_CLOSED = "rnd.build_requested", "rnd.study_closed"
RND_BUILD_EVENTS = (RND_BUILD_REQUESTED, RND_CLOSED)
"""مقترح ``audit-event`` 1.48.0؛ طلب البناء والإغلاق وأرقام الوكيل تنتظره (T-209-cont)."""
WITHDRAWN = "maturity.delegation_withdrawn"
"""مقترح ``audit-event`` 1.46.0؛ السحب وحده ينتظره (T-208-cont)."""
EVENTS = (POLICY_SAVED, POLICY_APPROVED, DELEGATED, REVIEWED, RAISED, DECIDED, REFUSED)
"""مقترح ``audit-event`` 1.42.0. بقية الأحداث (``agent.maturity_scored`` وما بعده) في العقد."""
LOCK = "SELECT pg_advisory_xact_lock(hashtextextended('maturity.gate:' || %s, 0))"
Outcome = Literal["success", "failure"]
SCHEDULED = Actor(type="system", id="maturity.schedule")
"""فاعل مهمتي الجدول (``jobs.py``)."""
RND_ACTOR = Actor(type="system", id="maturity.rnd")
"""فاعل الرصد الحتمي: المجدول، وعند نشر نسخة إطار (T-209)."""


class MaturityNotFound(LookupError):  # noqa: N818 - اسم الحالة
    """لا وكيل أو لا طلب أو لا اقتراح بهذا المعرّف للمستأجر."""


class MaturityConflict(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


class MaturityInvalid(ValueError):  # noqa: N818 - رفض بقرار لا خطأ
    def __init__(self, field: str, message: str) -> None:
        super().__init__(message)
        self.field, self.message = field, message


REJECTIONS = (PermissionDenied, MaturityInvalid, MaturityConflict, MaturityNotFound,
              AgentNotFound, EvidenceNotFound)  # fmt: skip


def utcnow() -> datetime:
    return datetime.now(UTC)


def wired(*more: str) -> bool:
    return {*EVENTS, *more} <= set(load_schema("audit-event")["properties"]["action"]["enum"])


def require_wired(*more: str) -> None:
    if not wired(*more):
        raise MaturityConflict("contract_pending", "بوابة النضج بانتظار ضم العقد المقترح")


def agent_resource(conn: Connection, subject: Subject, agent: AgentDefinition | None) -> Resource:
    """مورد الوكيل بوحدة موضعه. وكيل غير موجود بلا وحدة."""
    unit = None if agent is None else (agent.placement or {}).get("organization_unit_id")
    path = None if unit is None else unit_path(conn, UUID(str(unit)))
    return Resource("agent", subject.tenant_id, None if agent is None else str(agent.id),
                    unit_path=path)  # fmt: skip


def permitted(
    conn: Connection, subject: Subject, action: str, agent_id: UUID, *, lock: bool = False,
    author: UUID | None = None,
) -> AgentDefinition:  # fmt: skip
    """الوكيل بعد فحص الصلاحية على وحدته. من لا يملكها يلقى 403 ولو لم يكن الوكيل موجوداً."""
    try:
        agent = load_agent(conn, agent_id, for_update=lock)
    except AgentNotFound:
        require(subject, action, agent_resource(conn, subject, None))
        raise
    require(subject, action, agent_resource(conn, subject, agent),
            {} if author is None else {"submitted_by": author})  # fmt: skip
    return agent


class Audited:
    system_actor = SCHEDULED

    def __init__(
        self, hub: EngineHub | None = None, clock: Callable[[], datetime] = utcnow
    ) -> None:
        self._clock = clock
        self.hub = hub or v1_hub(clock=clock)

    def _audit(
        self, conn: Connection, subject: Subject, ip: str | None, action: str,
        resource: tuple[str, UUID | str | None], details: Mapping[str, object],
        outcome: Outcome = "success",
    ) -> None:  # fmt: skip
        actor = self.system_actor if subject.system else Actor("user", str(subject.user_id), ip=ip)
        append(conn, tenant_id=subject.tenant_id, action=action, details=details, outcome=outcome,
               actor=actor, resource_type=resource[0],
               resource_id=None if resource[1] is None else str(resource[1]),
               now=self._clock())  # fmt: skip

    def _refused(
        self, conn: Connection, subject: Subject, ip: str | None, operation: str,
        resource: tuple[str, UUID | None], exc: Exception,
    ) -> None:  # fmt: skip
        """الرفض يُدقَّق بعد التراجع: العملية والرمز، بلا شيء من الطلب (نمط Q-256)."""
        code = "not_found"
        if isinstance(exc, PermissionDenied):
            state = exc.decision.license_state
            code = "forbidden" if state is None else f"license_{state}"
        elif isinstance(exc, MaturityConflict):
            code = exc.code
        elif isinstance(exc, MaturityInvalid):
            code = "invalid_request"
        if wired():
            with tenant_scope(conn, subject.tenant_id):
                self._audit(conn, subject, ip, REFUSED, resource,
                            {"operation": operation, "code": code}, "failure")  # fmt: skip


# --- حقول الطلب ---


def only(body: Mapping[str, Any], *fields: str) -> None:
    if unknown := sorted(set(body) - set(fields)):
        raise MaturityInvalid(str(unknown[0])[:60], "حقل غير معروف في الطلب")


def text_field(body: Mapping[str, Any], field: str, limit: int = 500) -> str:
    value = body.get(field)
    if not isinstance(value, str) or not 3 <= len(value.strip()) <= limit:
        raise MaturityInvalid(field, f"نص من 3 إلى {limit} حرف")
    return value.strip()


def choice(body: Mapping[str, Any], field: str, *allowed: str) -> str:
    value = body.get(field)
    if value not in allowed:
        raise MaturityInvalid(field, f"إحدى القيم: {'، '.join(allowed)}")
    return str(value)


def uuid_field(body: Mapping[str, Any], field: str) -> UUID:
    try:
        return UUID(str(body.get(field)))
    except ValueError:
        raise MaturityInvalid(field, "معرّف UUID إلزامي") from None


def day_field(body: Mapping[str, Any], field: str) -> date:
    try:
        return date.fromisoformat(str(body.get(field)))
    except ValueError:
        raise MaturityInvalid(field, "تاريخ بصيغة 2026-01-31") from None
