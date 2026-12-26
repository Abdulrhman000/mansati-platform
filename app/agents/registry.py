"""سجل الوكلاء: التسجيل، ودورة الحياة، والمشرف، وتحميل الفريق (C16، S9، T-017d؛ DS-03.R015..R017،
DS-09.R001، DS-12.R005، DS-12.R014).

كل عملية خلف ``authorize()`` بحالة الرخصة، وفي ``tenant_scope`` الفاعل على اتصاله:

- **``register``** (``agent.register``): قالب من الحزمة (لا منشئ تفاعلي في V1.0) يكمله السجل
  (المعرّف والمستأجر والحالة والإصدار والوقت) ويتحقق منه بعقد ``agent-definition``، ثم: النضج
  ``L0`` (لا يتغير إلا بحدث ``PromotionApproved`` من C24)، والمشرف مستخدم **نشط من المستأجر نفسه**،
  ثم المحمّل (``check_team``). النجاح ← الحالة ``validated``.
- **``check_template``**: فحوص ``register`` نفسها بلا كتابة تعريف، لمسودة المصنع (C22، T-114): يعيد
  ``Team`` أو يرفض بالقاعدة نفسها. لا يغني عن ``register`` ولا عن ``deploy``، فكل منهما يعيدها.
- **``transition(..., "deploy")``** (``agent.manage``): من ``validated`` أو ``suspended``؛
  يعيد فحص المشرف والمحمّل
  (الاستحقاق قد تغيّر)، ثم حصة ``active_agents`` من الاستحقاق الفعلي (15 / 50 / غير محدود): الوكيل
  فوق الحد ← ``quota_exceeded`` مع أقرب باقة تسعه. قفل استشاري لكل مستأجر يمنع سباق التفعيل.
- **``suspend``** (``agent.suspend``، إجراء أمان لا تحجبه حالة الرخصة، Q-165) من ``deployed``، و
  **``suspend_supervised``** (Q-164، Q-210): تعطيل المشرف يوقف وكلاءه المنشورين في معاملة التعطيل
  نفسها **بهوية النظام** بتدقيق ``agent.suspended`` (``reason = supervisor_disabled`` ومعرّف المدير
  المعطِّل)، و **``retire``** من أي حالة غير
  ``retired`` (نهائية، لا حذف).
- **``assign_supervisor``** (``agent.supervisor.assign``): مشرف نشط من المستأجر، والإصدار +1.
- **``load_skills``** (``agent.read``): فريق وكيل منشور (``Team``) للمنسق: ``resolve_stage`` و
  ``activate`` (R3).

**التدقيق:** ``agent.supervisor_assigned`` موجود في ``audit-event`` فيُكتب عند التسجيل وكل تغيير
للمشرف. ``agent.registered`` و ``agent.deployed`` و ``agent.suspended`` و ``agent.retired`` و
``agent.load_rejected`` غير موجودة بعد: تُكتب فقط حين يضمها العقد (``audit_wired``؛ المقترح في وصف
الـ PR)، كما في T-015 و T-016.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any, Literal, Protocol
from uuid import UUID, uuid4

import psycopg

from app.agents import record
from app.agents.loader import PLATFORM_TOOLS, LoaderSettings, Team, check_team
from app.agents.manifest import LoadRejected, SkillCatalog
from app.agents.record import AgentDefinition
from app.audit.api import Actor, append
from app.policy.api import CapabilityDecision, Resource, Subject, require
from app.shared.contracts import ContractError, load_schema, validate
from app.shared.tenancy import Connection, tenant_scope

FILLED = frozenset({"id", "tenant_id", "status", "version", "created_at", "maturity_score"})
FROM = {"deploy": ("validated", "suspended"), "suspend": ("deployed",),
        "retire": ("created", "validated", "deployed", "suspended")}  # fmt: skip
TO = {"deploy": "deployed", "suspend": "suspended", "retire": "retired"}
Outcome = Literal["success", "denied", "failure"]
_LOCK = "SELECT pg_advisory_xact_lock(hashtextextended('agents.deploy:' || %s, 0))"


class CapabilityPort(Protocol):
    def capability_check(self, tenant_id: UUID, name: str) -> CapabilityDecision: ...
    def quota_check(
        self, tenant_id: UUID, kind: str, amount: int, *, used: int, subject: Subject | None = None
    ) -> CapabilityDecision: ...


class AgentRejected(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    """``kind``: ``invalid`` (422) أو ``forbidden`` (403، استحقاق أو حصة) أو ``conflict`` (409)."""

    def __init__(self, code: str, message: str, kind: str = "invalid", **extra: Any) -> None:
        super().__init__(message)
        self.code, self.message, self.kind = code, message, kind
        self.rule: str | None = extra.get("rule")
        self.skill: str | None = extra.get("skill")
        self.upgrade_tier: str | None = extra.get("upgrade_tier")
        self.limit: int | None = extra.get("limit")

    @classmethod
    def of(cls, exc: LoadRejected) -> AgentRejected:
        kind = "forbidden" if exc.rule == "entitlement" else "invalid"
        return cls(exc.code, exc.message, kind, rule=exc.rule, skill=exc.skill,
                   upgrade_tier=exc.upgrade_tier)  # fmt: skip


def audit_wired(action: str) -> bool:
    """هل يضم عقد ``audit-event`` الإجراء؟ لا كتابة لإجراء خارج العقد."""
    return action in load_schema("audit-event")["properties"]["action"]["enum"]


def utcnow() -> datetime:
    return datetime.now(UTC)


class AgentRegistry:
    def __init__(
        self,
        catalog: SkillCatalog,
        capabilities: CapabilityPort,
        settings: LoaderSettings,
        *,
        clock: Callable[[], datetime] = utcnow,
        tools: frozenset[str] = PLATFORM_TOOLS,
    ) -> None:
        self.catalog, self._caps, self._settings = catalog, capabilities, settings
        self._clock, self._tools = clock, tools

    # --- القراءة ---

    def list_agents(
        self, conn: Connection, subject: Subject, status: str | None = None
    ) -> list[AgentDefinition]:
        require(subject, "agent.read", Resource("agent", subject.tenant_id))
        with tenant_scope(conn, subject.tenant_id):
            return record.list_agents(conn, status)

    def get(self, conn: Connection, subject: Subject, agent_id: UUID) -> AgentDefinition:
        require(subject, "agent.read", Resource("agent", subject.tenant_id, str(agent_id)))
        with tenant_scope(conn, subject.tenant_id):
            return record.load(conn, agent_id)

    def load_skills(self, conn: Connection, subject: Subject, agent_id: UUID) -> Team:
        agent = self.get(conn, subject, agent_id)
        if agent.status != "deployed":
            raise AgentRejected("not_deployed", "الوكيل غير منشور", "conflict")
        return self._team(agent)

    def deployed(
        self, conn: Connection, tenant_id: UUID, agent_id: UUID
    ) -> tuple[AgentDefinition, Team]:
        """وكيل منشور وفريقه لسياق آخر صرّح للمستخدم بإجرائه (الاستشاري C23، T-115)، داخل
        ``tenant_scope``؛ ليس مساراً لعرض الوكلاء (``agent.read``)."""
        agent = record.load(conn, agent_id)
        if agent.status != "deployed" or agent.tenant_id != tenant_id:
            raise AgentRejected("not_deployed", "الوكيل غير منشور", "conflict")
        return agent, self._team(agent)

    def checked(self, conn: Connection, agent: AgentDefinition) -> Team:
        """فريق وكيل بحاله الآن، منشوراً كان أو لا، لتشغيل مهمة (T-421). داخل ``tenant_scope``،
        والمستدعي صرّح للمستخدم بإجرائه."""
        return self._check(conn, agent)

    def draft(
        self, conn: Connection, tenant_id: UUID, template: Mapping[str, Any]
    ) -> tuple[AgentDefinition, Team]:
        """مسودة بفحوص ``register`` نفسها، بلا حفظ ولا تدقيق (T-421). كـ ``checked`` في الصلاحية."""
        agent = self._build(tenant_id, template, self._clock())
        return agent, self._check(conn, agent)

    # --- التغيير ---

    def register(
        self, conn: Connection, subject: Subject, template: Mapping[str, Any], ip: str | None = None
    ) -> AgentDefinition:
        tenant_id = subject.tenant_id
        require(subject, "agent.register", Resource("agent", tenant_id))
        now = self._clock()
        agent = self._build(tenant_id, template, now)
        try:
            with self._denials(conn, subject, ip, agent.id), tenant_scope(conn, tenant_id):
                self._check(conn, agent)
                record.insert(conn, agent)
                assigned = {"supervisor_user_id": str(agent.supervisor_user_id)}
                self._audit(conn, subject, ip, "agent.supervisor_assigned", agent.id, assigned)
                registered = {"code": agent.code, "pack": agent.pack, "skills": list(agent.skills)}
                self._audit(conn, subject, ip, "agent.registered", agent.id, registered)
        except psycopg.errors.UniqueViolation as exc:
            message = "الكود المؤسسي مستخدم في المستأجر"
            raise AgentRejected("code_taken", message, "conflict") from exc
        return agent

    def check_template(
        self, conn: Connection, subject: Subject, template: Mapping[str, Any], ip: str | None = None
    ) -> Team:
        """فحوص ``register`` على مسودة المصنع بلا حفظ (``studio.design``)؛ الرفض يُدقَّق مثله."""
        require(subject, "studio.design", Resource("agent", subject.tenant_id))
        agent = self._build(subject.tenant_id, template, self._clock())
        with (self._denials(conn, subject, ip, agent.id),
              tenant_scope(conn, subject.tenant_id)):  # fmt: skip
            return self._check(conn, agent)

    @staticmethod
    def _build(tenant_id: UUID, template: Mapping[str, Any], now: datetime) -> AgentDefinition:
        if FILLED & set(template):
            raise AgentRejected("field_not_allowed", "حقول يملؤها السجل لا القالب")
        doc = {"maturity_level": "L0", **template, "id": str(uuid4()),
               "tenant_id": str(tenant_id), "status": "validated", "version": 1,
               "created_at": record.format_timestamp(now)}  # fmt: skip
        try:
            validate("agent-definition", doc)
        except ContractError as exc:
            raise AgentRejected("contract", str(exc)) from exc
        if doc["maturity_level"] != "L0":
            raise AgentRejected("maturity_not_earned", "النضج يُكتسب ببوابة الترقية لا بالقالب",
                                rule="maturity")  # fmt: skip
        return AgentDefinition.from_contract(doc, now)

    def deploy(self, conn: Connection, subject: Subject, agent_id: UUID) -> AgentDefinition:
        return self.transition(conn, subject, agent_id, "deploy")

    def suspend(self, conn: Connection, subject: Subject, agent_id: UUID) -> AgentDefinition:
        return self.transition(conn, subject, agent_id, "suspend")

    def retire(self, conn: Connection, subject: Subject, agent_id: UUID) -> AgentDefinition:
        return self.transition(conn, subject, agent_id, "retire")

    def assign_supervisor(
        self, conn: Connection, subject: Subject, agent_id: UUID, user_id: UUID,
        ip: str | None = None,
    ) -> AgentDefinition:  # fmt: skip
        require(subject, "agent.supervisor.assign",
                Resource("agent", subject.tenant_id, str(agent_id)))  # fmt: skip
        with tenant_scope(conn, subject.tenant_id):
            agent = record.load(conn, agent_id, for_update=True)
            if agent.status == "retired":
                raise AgentRejected("retired", "الوكيل متقاعد", "conflict")
            if agent.supervisor_user_id == user_id:
                return agent
            self._supervisor(conn, user_id)
            changed = agent.changed(self._clock(), supervisor_user_id=user_id,
                                    version=agent.version + 1)  # fmt: skip
            record.update(conn, changed)
            details = {"supervisor_user_id": str(user_id),
                       "previous_supervisor_user_id": str(agent.supervisor_user_id)}  # fmt: skip
            self._audit(conn, subject, ip, "agent.supervisor_assigned", agent.id, details)
        return changed

    # --- الداخل ---

    def transition(
        self, conn: Connection, subject: Subject, agent_id: UUID, step: str, ip: str | None = None
    ) -> AgentDefinition:
        """``step``: ``deploy`` أو ``suspend`` أو ``retire`` (``POST /agents/{id}/<step>``)."""
        action = "agent.suspend" if step == "suspend" else "agent.manage"
        require(subject, action, Resource("agent", subject.tenant_id, str(agent_id)))
        with self._denials(conn, subject, ip, agent_id), tenant_scope(conn, subject.tenant_id):
            if step == "deploy":
                conn.execute(_LOCK, (str(subject.tenant_id),))
            agent = record.load(conn, agent_id, for_update=True)
            if agent.status not in FROM[step]:
                message = f"لا انتقال من {agent.status} إلى {TO[step]}"
                raise AgentRejected("invalid_transition", message, "conflict")
            if step == "deploy":
                self._check(conn, agent)
                self._quota(conn, subject)
            changed = agent.changed(self._clock(), status=TO[step])
            record.update(conn, changed)
            self._audit(conn, subject, ip, f"agent.{TO[step]}", agent.id,
                        {"from": agent.status, "to": changed.status})  # fmt: skip
        return changed

    def _team(self, agent: AgentDefinition) -> Team:
        entitled = lambda name: self._caps.capability_check(agent.tenant_id, name)  # noqa: E731
        return check_team(agent.to_contract(), self.catalog, settings=self._settings,
                          entitled=entitled, tools=self._tools)  # fmt: skip

    def _check(self, conn: Connection, a: AgentDefinition) -> Team:
        self._supervisor(conn, a.supervisor_user_id)
        try:
            return self._team(a)
        except LoadRejected as exc:
            raise AgentRejected.of(exc) from exc

    @contextmanager
    def _denials(
        self, conn: Connection, subject: Subject, ip: str | None, agent_id: UUID
    ) -> Iterator[None]:
        """رفض المحمّل يُدقَّق (``agent.load_rejected``، ``denied``) في معاملة مستقلة بعد تراجع
        معاملة العملية، ثم يُرفع (كـ Q-155)."""
        try:
            yield
        except AgentRejected as exc:
            if exc.rule is not None and audit_wired("agent.load_rejected"):
                details = {"rule": exc.rule, "code": exc.code, "skill": exc.skill}
                with tenant_scope(conn, subject.tenant_id):
                    action = "agent.load_rejected"
                    self._audit(conn, subject, ip, action, agent_id, details, "denied")
            raise

    @staticmethod
    def _supervisor(conn: Connection, user_id: UUID) -> None:
        """المشرف مستخدم نشط من المستأجر نفسه: RLS يخفي مستخدمي غيره فيبدون غير موجودين."""
        row = conn.execute("SELECT status FROM identity.users WHERE id = %s", (user_id,)).fetchone()
        if row is None:
            raise AgentRejected("supervisor_unknown", "المشرف ليس مستخدماً في هذا المستأجر",
                                rule="supervisor")  # fmt: skip
        if row[0] != "active":
            raise AgentRejected("supervisor_inactive", "المشرف غير نشط", rule="supervisor")

    def _quota(self, conn: Connection, subject: Subject) -> None:
        used = record.count_deployed(conn)
        decision = self._caps.quota_check(subject.tenant_id, "active_agents", 1, used=used,
                                          subject=subject)  # fmt: skip
        if not decision.allowed:
            message = "تجاوز سقف الوكلاء النشطين في الباقة؛ رقِّ الباقة"
            raise AgentRejected(decision.reason, message, "forbidden", rule="quota",
                                upgrade_tier=decision.upgrade_tier,
                                limit=decision.limit)  # fmt: skip

    def suspend_supervised(
        self, conn: Connection, subject: Subject, supervisor_id: UUID
    ) -> list[UUID]:
        """Q-164، Q-210: على اتصال المستدعي ومعاملته (داخل ``tenant_scope``)، بهوية النظام."""
        return suspend_supervised(conn, subject, supervisor_id, now=self._clock())

    def _audit(
        self, conn: Connection, subject: Subject, ip: str | None, action: str,
        agent_id: UUID, details: Mapping[str, object], outcome: Outcome = "success",
    ) -> None:  # fmt: skip
        if not audit_wired(action):
            return
        actor = (Actor(type="system", id="agents.registry") if subject.system
                 else Actor(type="user", id=str(subject.user_id), ip=ip))  # fmt: skip
        append(conn, tenant_id=subject.tenant_id, actor=actor, action=action,
               resource_type="agent", resource_id=str(agent_id), details=details,
               outcome=outcome, now=self._clock())  # fmt: skip


SUPERVISOR_GUARD = "agents.supervisor_guard"
"""اسم مكوّن فاعل النظام في تدقيق الإيقاف الآلي (Q-210)."""


def suspend_supervised(
    conn: Connection, subject: Subject, supervisor_id: UUID, *, now: datetime | None = None
) -> list[UUID]:
    """يوقف الوكلاء المنشورين تحت إشراف ``supervisor_id`` (Q-164) في معاملة المستدعي (داخل
    ``tenant_scope``)، **بهوية النظام** (Q-210): ``subject`` هو المدير المعطِّل، ويكفيه
    ``user.update``؛ فلا يتراجع التعطيل لأنه لا يملك ``agent.suspend``. كل وكيل خلف
    ``authorize(Subject.for_system, "agent.suspend")`` ويُدقَّق ``agent.suspended`` بفاعل النظام، و
    ``disabled_by`` معرّف المدير. تعذّر القرار نفسه (فشل مغلق) يرفع ``PermissionDenied`` فيتراجع
    التعطيل كله: لا وكيل منشور بمشرف معطّل."""
    moment = now or utcnow()
    system = Subject.for_system(subject.tenant_id, subject.license_state)
    actor = Actor(type="system", id=SUPERVISOR_GUARD)
    details: dict[str, object] = {"from": "deployed", "to": "suspended",
                                  "reason": "supervisor_disabled",
                                  "disabled_by": str(subject.user_id)}  # fmt: skip
    suspended = []
    for agent in record.deployed_supervised_by(conn, supervisor_id):
        require(system, "agent.suspend", Resource("agent", subject.tenant_id, str(agent.id)))
        changed = agent.changed(moment, status="suspended")
        record.update(conn, changed)
        if audit_wired("agent.suspended"):
            append(conn, tenant_id=subject.tenant_id, actor=actor, action="agent.suspended",
                   resource_type="agent", resource_id=str(agent.id), details=details,
                   now=moment)  # fmt: skip
        suspended.append(agent.id)
    return suspended


def suspend_proposed(
    conn: Connection, subject: Subject, agent: AgentDefinition, notice_id: UUID,
    ip: str | None, now: datetime,
) -> None:  # fmt: skip
    """إيقاف قرره مشرف الوكيل على اقتراح (C24، T-208)، داخل ``tenant_scope`` المستدعي الذي تحقق من
    القرار: التنفيذ بصلاحية النظام (كـ Q-210) والتدقيق باسم المشرف."""
    system = Subject.for_system(subject.tenant_id, subject.license_state)
    require(system, "agent.suspend", Resource("agent", subject.tenant_id, str(agent.id)))
    record.update(conn, agent.changed(now, status="suspended"))
    append(conn, tenant_id=subject.tenant_id, action="agent.suspended", resource_type="agent",
           actor=Actor(type="user", id=str(subject.user_id), ip=ip), resource_id=str(agent.id),
           details={"from": agent.status, "to": "suspended", "reason": "supervisor_decision",
                    "notice_id": str(notice_id)}, now=now)  # fmt: skip
