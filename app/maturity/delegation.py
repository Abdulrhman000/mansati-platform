"""التفويض المكتوب لـ L3 و L4: تسجيله، وسحبه، وما يحدث حين يسقط (C24، ADR-004؛ T-208، T-208-cont؛
DS-09.R013، Q-336 البند 10).

**السقوط:** انتهت مدة تفويض الوكيل، أو سُحب، أو لم يعد دليله محتسباً. يُرفع لمشرفه اقتراح تخفيض مفتوح
واحد، ولا يتغير الوكيل ولا ``execution_mode`` قبل قراره:
- يقبل: ينزل الوكيل إلى أعلى مستوى له فيه تفويض سارٍ، وإلا L2.
- يُبقي المستوى: لا يُقبل إلا ولهذا المستوى تفويض سارٍ، ويُربط الوكيل به. فلا يبقى وكيل على مستواه
  بتفويض ساقط دون اقتراح مفتوح.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from app.agents.api import AgentDefinition, list_agents, load_agent
from app.evidence.api import counted_items, require_readable
from app.identity.api import local_day
from app.maturity import record
from app.maturity.base import (
    DELEGATE,
    DELEGATED,
    LOCK,
    REJECTIONS,
    WITHDRAW,
    WITHDRAWN,
    MaturityConflict,
    MaturityInvalid,
    MaturityNotFound,
    choice,
    day_field,
    only,
    permitted,
    require_wired,
    text_field,
    utcnow,
    uuid_field,
    wired,
)
from app.maturity.record import Delegation
from app.maturity.service import DELEGATED_LEVELS, LAPSED, LEVELS, CardService, delegation_state
from app.policy.api import Resource, Subject, require
from app.shared.tenancy import Connection, tenant_scope


def covering(conn: Connection, agent_id: UUID, level: str, today: date) -> Delegation | None:
    """أحدث تفويض سارٍ للوكيل يغطي المستوى."""
    held = [d for d in record.delegations(conn, agent_id)
            if d.level >= level and delegation_state(conn, d, today) == "in_force"]  # fmt: skip
    return held[-1] if held else None


def lapse(conn: Connection, agent: AgentDefinition, today: date) -> tuple[UUID, str] | None:
    """تفويض الوكيل المنشور على L3 أو أعلى وسبب سقوطه، أو ``None``."""
    if agent.status != "deployed" or agent.maturity_level not in DELEGATED_LEVELS:
        return None
    held = next((d for d in record.delegations(conn, agent.id)
                 if str(d.id) == agent.autonomy_mandate_ref), None)  # fmt: skip
    if held is None or held.level < agent.maturity_level:
        return agent.id, "delegation_absent"
    found = delegation_state(conn, held, today)
    return None if found == "in_force" else (held.id, found)


def lapse_code(conn: Connection, agent: AgentDefinition, now: datetime | None = None) -> str | None:
    """رمز سقوط تفويض الوكيل اليوم، لمن يشغّله (T-435)، داخل ``tenant_scope``."""
    found = lapse(conn, agent, local_day(conn, agent.tenant_id, now or utcnow()))
    return None if found is None else found[1]


class DelegationService(CardService):
    def record_delegation(
        self, conn: Connection, subject: Subject, agent_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """تفويض الجهة لمستوى الوكيل: فئة العمليات، والمرجع، والمدة، ودليله المعتمد في السجل."""
        try:
            with tenant_scope(conn, subject.tenant_id):
                agent = permitted(conn, subject, DELEGATE, agent_id)
                require_wired()
                only(body, "level", "operations_ar", "reference_ar", "evidence_item_id",
                     "starts_on", "ends_on")  # fmt: skip
                made = Delegation(
                    uuid4(), agent.id, choice(body, "level", *DELEGATED_LEVELS),
                    text_field(body, "operations_ar"), text_field(body, "reference_ar", 300),
                    uuid_field(body, "evidence_item_id"), day_field(body, "starts_on"),
                    day_field(body, "ends_on"),
                )  # fmt: skip
                if made.ends_on < made.starts_on:
                    raise MaturityInvalid("ends_on", "نهاية التفويض قبل بدايته")
                item = counted_items(conn, [made.evidence_item_id])
                if not item:
                    raise MaturityConflict("evidence_not_approved", "دليل التفويض غير معتمد في سجل "
                                           "الأدلة أو موقوف احتسابه")  # fmt: skip
                require_readable(conn, subject, item.values())
                record.add_delegation(conn, subject.tenant_id, subject.user_id, self._clock(), made)
                self._audit(conn, subject, ip, DELEGATED, ("agent", agent.id), {
                    "delegation_id": str(made.id), "level": made.level,
                    "evidence_item_id": str(made.evidence_item_id),
                    "starts_on": made.starts_on.isoformat(), "ends_on": made.ends_on.isoformat(),
                })  # fmt: skip
                return self._delegation(conn, subject, made)
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, "delegation_record", ("agent", agent_id), exc)
            raise

    def withdraw_delegation(
        self, conn: Connection, subject: Subject, delegation_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """يسحب تفويضاً بسبب مكتوب، ويرفع الاقتراح لمشرف وكيل يعمل به في المعاملة نفسها."""
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                found = record.delegation(conn, delegation_id)
                if found is None:
                    require(subject, WITHDRAW, Resource("agent", subject.tenant_id))
                    raise MaturityNotFound("لا تفويض بهذا المعرّف")
                agent = permitted(conn, subject, WITHDRAW, found.agent_id, lock=True)
                require_wired(WITHDRAWN)
                only(body, "reason_ar")
                reason = text_field(body, "reason_ar")
                if found.withdrawn_at is not None:
                    raise MaturityConflict("already_withdrawn", "سُحب هذا التفويض من قبل")
                record.withdraw_delegation(conn, subject.tenant_id, found.id, reason,
                                           subject.user_id, self._clock())  # fmt: skip
                self._audit(conn, subject, ip, WITHDRAWN, ("agent", agent.id), {
                    "delegation_id": str(found.id), "level": found.level,
                    "in_use": agent.autonomy_mandate_ref == str(found.id),
                })  # fmt: skip
                self._watch(conn, subject, ip, agent)
                return self._delegation(conn, subject,
                                        record.delegation(conn, found.id) or found)  # fmt: skip
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, "delegation_withdraw",
                          ("agent_delegation", delegation_id), exc)  # fmt: skip
            raise

    def watch_delegations(self, conn: Connection, system: Subject) -> None:
        """مهمة الجدول: كل وكيل منشور على L3 أو أعلى سقط تفويضه له اقتراح مفتوح لمشرفه."""
        if not wired():
            return
        with tenant_scope(conn, system.tenant_id):
            conn.execute(LOCK, (str(system.tenant_id),))
            for agent in list_agents(conn, "deployed"):
                if agent.maturity_level in DELEGATED_LEVELS:
                    self._watch(conn, system, None, load_agent(conn, agent.id, for_update=True))

    def _watch(
        self, conn: Connection, subject: Subject, ip: str | None, agent: AgentDefinition
    ) -> None:
        if found := lapse(conn, agent, self._today(conn, subject)):
            self._raise(conn, subject, ip, agent, LAPSED, *found)

    def _covered(self, conn: Connection, subject: Subject, agent: AgentDefinition, level: str
                 ) -> Delegation | None:  # fmt: skip
        return covering(conn, agent.id, level, self._today(conn, subject))

    def _lower(self, conn: Connection, subject: Subject, agent: AgentDefinition
               ) -> tuple[str, Delegation | None]:  # fmt: skip
        """أعلى مستوى دون الحالي له تفويض سارٍ، وإلا أعلى مستوى لا يلزمه تفويض."""
        for level in reversed(LEVELS[: LEVELS.index(agent.maturity_level)]):
            if level not in DELEGATED_LEVELS:
                return level, None
            if held := self._covered(conn, subject, agent, level):
                return level, held
        return LEVELS[0], None  # pragma: no cover - L0 لا يلزمه تفويض
