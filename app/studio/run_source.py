"""وكيل المهمة كما هو الآن، للقطة التشغيل (C22؛ T-421). يحقق ``AgentSource`` لسياق ``work``.

المرجع وكيل مسجل، أو مسودة فرقة لم تُنشر بمعرّفها: المسودة تُؤخذ بنصها ولا تحتاج صفاً في السجل،
وفحوصها فحوص التسجيل نفسها. ومسودة نُشرت تعني الوكيل الذي صار إليه عضوها.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping, Sequence
from functools import cache
from typing import Any
from uuid import UUID

from app.agents.api import (
    AgentDefinition,
    AgentNotFound,
    AgentRegistry,
    AgentRejected,
    Team,
    load_agent,
)
from app.drafting.api import engine_versions
from app.model_gateway.api import RoutingConfig, RoutingConfigError, load_routing
from app.policy.api import BUNDLE_REVISION, Resource, Subject, authorize
from app.shared.tenancy import Connection
from app.studio import record
from app.studio.base import StudioBase
from app.studio.plan import START_LEVEL
from app.studio.record import Build, BuildNotFound
from app.work.api import AgentRefused, Capture, digest

IDENTITY = ("id", "tenant_id", "status", "version", "created_at", "maturity_score")
"""حقول تعرّف صف الوكيل أو تاريخه لا عمله: خارج اللقطة كي يشترك تعريفان متطابقان في واحدة. والمرجع
والمراجعة في صف التشغيل."""
RUNNABLE = ("validated", "deployed")
DRAFT_CODE = "TMP-000"
DELEGATED = ("L3", "L4")
"""مستويات لا يبلغها وكيل بلا تفويض مكتوب من الجهة (ADR-004)."""
Lapse = Callable[[Connection, AgentDefinition], str | None]
"""رمز سقوط تفويض الوكيل، من ``maturity``. يُمرر عند التهيئة: ``maturity`` يستورد ``studio``."""


_versions = cache(engine_versions)


@cache
def _routing() -> RoutingConfig:
    return load_routing(os.environ.get("MANSATI_ENVIRONMENT", ""))


class StudioAgents:
    def __init__(
        self, registry: AgentRegistry, routing: Callable[[], RoutingConfig] = _routing,
        lapse: Lapse | None = None,
    ) -> None:  # fmt: skip
        self._registry, self._routing, self._lapse = registry, routing, lapse

    def capture(
        self, conn: Connection, subject: Subject, agent_id: UUID, member: str | None,
        task_types: Sequence[str],
    ) -> Capture:  # fmt: skip
        build, key, registered = self._resolve(conn, subject, agent_id, member)
        if registered is not None and registered.status not in RUNNABLE:
            raise AgentRefused(f"agent_{registered.status}", "الوكيل موقوف أو متقاعد")
        agent, team = self._team(conn, subject, build, key, registered)
        draft = registered is None
        if draft and build:
            charter = build.body.get("charter")
        else:
            plan = record.plan_of(conn, agent.id)
            charter = None if plan is None else plan[1].get("charter")
        return Capture(
            kind="draft" if draft else "registered",
            agent_id=agent_id if draft else agent.id, member=key if draft else None,
            revision=build.revision if draft and build else agent.version,
            autonomy=agent.autonomy_level,
            ceiling=self._ceiling(conn, agent, team),
            parts={"definition": _definition(agent, draft), "charter": charter,
                   "skills": _skills(team), "models": self._models(task_types),
                   "engines": _engines(team), "policy_bundle": BUNDLE_REVISION},
        )  # fmt: skip

    def stopped(
        self, conn: Connection, subject: Subject, kind: str, agent_id: UUID, member: str | None
    ) -> str | None:
        try:
            _, _, agent = self._resolve(conn, subject, agent_id, member)
        except AgentRefused as exc:
            # عضو حُذف من المسودة بعد البدء: التشغيل على لقطته، والمسودة نفسها قائمة.
            return None if exc.code == "unknown_member" else exc.code
        if agent is None or agent.status in RUNNABLE:
            return None
        return f"agent_{agent.status}"

    def ceiling(
        self, conn: Connection, subject: Subject, kind: str, agent_id: UUID, member: str | None
    ) -> str:
        try:
            found = self._resolve(conn, subject, agent_id, member)
        except AgentRefused as exc:
            if exc.code == "unknown_member":  # حُذف من المسودة بعد البدء، ولا مستوى له يُقرأ
                return START_LEVEL
            raise
        return self._ceiling(conn, *self._team(conn, subject, *found))

    def _team(
        self, conn: Connection, subject: Subject, build: Build | None, key: str | None,
        registered: AgentDefinition | None,
    ) -> tuple[AgentDefinition, Team]:  # fmt: skip
        """الوكيل أو عضو المسودة وفريقه، بفحوص التسجيل نفسها."""
        try:
            if registered is not None:
                return registered, self._registry.checked(conn, registered)
            assert build is not None and key is not None  # noqa: S101 - من _resolve
            [chosen] = [m for m in build.body["members"] if m["key"] == key]
            template = StudioBase._template(build, chosen, DRAFT_CODE)
            return self._registry.draft(conn, subject.tenant_id, template)
        except AgentRejected as exc:
            raise AgentRefused(exc.code, exc.message) from exc

    def _ceiling(self, conn: Connection, agent: AgentDefinition, team: Team) -> str:
        """أدنى سقوف الوكيل كما حسبها المحمّل لكل مهارة. ومن قام مستواه على تفويض ساقط لا يعمل حتى
        يقرر مشرفه، ولو طُلب منه مستوى أدنى: مستواه نفسه معلق."""
        if agent.maturity_level in DELEGATED:
            code = "delegation_unknown" if self._lapse is None else self._lapse(conn, agent)
            if code is not None:
                raise AgentRefused(code, "التفويض المكتوب لمستوى الوكيل غير سارٍ، فلا يعمل حتى"
                                   " يقرر مشرفه مستواه")  # fmt: skip
        return min(team.effective_autonomy(s.id) for s in team.skills)

    def _resolve(
        self, conn: Connection, subject: Subject, agent_id: UUID, member: str | None
    ) -> tuple[Build | None, str | None, AgentDefinition | None]:
        """وكيل مسجل، أو مسودة ومفتاح عضوها."""
        try:
            return None, None, load_agent(conn, agent_id)
        except AgentNotFound:
            pass
        try:
            build = record.load(conn, agent_id)
        except BuildNotFound as exc:
            raise AgentRefused("unknown_agent", "لا وكيل ولا مسودة بهذا المعرّف") from exc
        resource = Resource("agent_build", subject.tenant_id, str(agent_id))
        if not authorize(subject, "studio.read", resource).allowed:
            raise AgentRefused("draft_not_readable", "ليس لك الاطلاع على مسودة الوكيل")
        keys = [m["key"] for m in build.body["members"]]
        key = keys[0] if member is None and len(keys) == 1 else member
        if key is None or key not in keys:
            raise AgentRefused("unknown_member", "حدد عضواً من المسودة لينفذ المهمة")
        if build.agent_ids is None:
            return build, key, None
        return build, key, load_agent(conn, UUID(build.agent_ids[key]))

    def _models(self, task_types: Sequence[str]) -> list[dict[str, Any]] | None:
        """سلسلة النماذج لكل نوع مهمة وما يغير ناتجها. العنوان والتكلفة لا يغيرانه."""
        if not task_types:
            return []
        try:
            routing = self._routing()
            routes = [routing.route(t) for t in task_types]
        except RoutingConfigError:
            return None
        return [{
            "task_type": r.task_type, "reasoning_effort": r.reasoning_effort,
            "arabic_drafting": r.arabic_drafting, "timeout_seconds": r.timeout_seconds,
            "chain": [{
                "adapter": e.adapter, "model": e.model,
                "adapter_class": str(routing.adapters[e.adapter].adapter_class),
                "g2_certified": routing.model(e).g2_certified,
                "supports_reasoning_effort": routing.model(e).supports_reasoning_effort,
            } for e in r.fallback_chain]} for r in routes]  # fmt: skip


def _definition(agent: AgentDefinition, draft: bool) -> Mapping[str, Any]:
    found = {k: v for k, v in agent.to_contract().items() if k not in IDENTITY}
    return found | {"code": None} if draft else found  # كود المسودة مؤقت


def _skills(team: Team) -> list[dict[str, Any]] | None:
    """``None`` إن كانت مهارة بلا ملفها: بصمة بلا مصدر لا تثبت شيئاً."""
    if not team.skills or not all(s.document for s in team.skills):
        return None
    return [{"id": s.id, "version": s.version, "sha256": digest(s.document),
             "manifest": dict(s.document)} for s in team.skills]  # fmt: skip


def _engines(team: Team) -> list[dict[str, str]] | None:
    """إصدارات محركات المنصة كلها: المهارة ``llm_assisted`` قد تقرأ ناتج أي منها."""
    known = _versions()
    if any(s.engine_ref and s.engine_ref not in known for s in team.skills):
        return None
    return [{"id": name, "version": known[name]} for name in sorted(known)]
