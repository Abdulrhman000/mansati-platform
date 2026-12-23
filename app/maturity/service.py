"""بطاقة أداء الوكيل ودرجة نضجه (C24، T-208؛ DS-09.R005).

- ``performance`` (``agent.performance.read``، أو مشرف الوكيل): أرقام من سجل تشغيله وقرارات البشر في
  مقترحاته، ومع كل رقم سجلاته. ما لا سجل له ``value = null`` بسببه، لا صفر.
- ``score`` (``agent.score``): درجة حتمية بسجل قرار، بآخر سياسة معتمدة. هبوطها تحت أمان المستوى يرفع
  اقتراحاً للمشرف ولا يغيّر الوكيل.
- ``verify``: يعيد الحساب من السجل ويقارن البصمتين.
"""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID, uuid4

from app.advisor.api import AgentProposal, AgentRun, agent_history
from app.agents.api import AgentDefinition, AgentNotFound, load_agent
from app.engines.api import DecisionRecord, EngineBudgetExceeded
from app.identity.api import local_day
from app.maturity import record
from app.maturity.base import (
    LOCK,
    RAISED,
    READ,
    REJECTIONS,
    SCORE,
    SUPERVISE,
    Audited,
    MaturityConflict,
    MaturityNotFound,
    permitted,
    require_wired,
)
from app.maturity.policy import current
from app.maturity.record import Card, Notice, Request, StoredPolicy
from app.maturity.view import notice_view, request_view
from app.model_gateway.api import LinkedCall, linked_calls
from app.policy.api import Subject
from app.shared.tenancy import Connection, tenant_scope

ENGINE = "maturity.score"
DROP = "score_below_safety"
REVIEWS = ("accepted", "rejected")


def readable(conn: Connection, subject: Subject, agent_id: UUID) -> AgentDefinition:
    """مشرف الوكيل يقرؤه بإشرافه، وغيره بصلاحية القراءة."""
    try:
        mine = load_agent(conn, agent_id).supervisor_user_id == subject.user_id
    except AgentNotFound:
        mine = False
    return permitted(conn, subject, SUPERVISE if mine else READ, agent_id)


def window(today: date, days: int) -> tuple[date, date]:
    return today - timedelta(days=days - 1), today


class CardService(Audited):
    def performance(self, conn: Connection, subject: Subject, agent_id: UUID) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            agent = readable(conn, subject, agent_id)
            require_wired()
            policy = current(conn)
            first, last = window(local_day(conn, subject.tenant_id, self._clock()),
                                 days_of(policy, "window_days"))  # fmt: skip
            runs, raised = agent_history(conn, agent.id, first, last)
            calls = linked_calls(conn, "agent_id", agent.id, first, last)
            card = record.latest_card(conn, agent.id)
            return {
                "agent_id": str(agent.id), "window_start": first.isoformat(),
                "window_end": last.isoformat(), "identity": _identity(agent),
                "figures": _figures(runs, raised, calls), "refusal_reasons": _reasons(runs),
                "scorecard": None if card is None else self._card(conn, subject, card),
                "promotions": [self._request(conn, r) for r in record.requests(conn, agent.id)],
                "notices": [notice_view(n) for n in record.notices(conn, agent_id=agent.id)],
            }  # fmt: skip

    def score(
        self, conn: Connection, subject: Subject, agent_id: UUID, ip: str | None = None
    ) -> dict[str, Any]:
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                agent = permitted(conn, subject, SCORE, agent_id, lock=True)
                require_wired()
                if agent.status != "deployed":
                    raise MaturityConflict("not_deployed", "الدرجة لوكيل منشور وحده")
                policy, now = current(conn), self._clock()
                first, last, runs, raised = self._observed(conn, subject, agent, policy)
                old = record.latest_card(conn, agent.id)
                made = self._computed(conn, subject, agent, policy, runs, raised, old)
                value = made.output["maturity_score"]
                card = Card(uuid4(), agent.id, 1 if old is None else old.card_no + 1,
                            policy.version, first, last, made.id,
                            None if value is None else Decimal(value),
                            made.output["eligible_level"], now)  # fmt: skip
                record.add_card(conn, subject.tenant_id, subject.user_id, card)
                self._audit(conn, subject, ip, "agent.maturity_scored", ("agent", agent.id), {
                    "scorecard_id": str(card.id), "policy_version": policy.version,
                    "decision_record_id": str(made.id), "maturity_score": value,
                    "eligible_level": card.eligible_level, "missing": made.output["missing"],
                })  # fmt: skip
                if made.output["below_safety"]:
                    self._raise(conn, subject, ip, agent, DROP, card.id, DROP)
                return self._card(conn, subject, card)
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, "score", ("agent", agent_id), exc)
            raise

    def verify(self, conn: Connection, subject: Subject, agent_id: UUID) -> dict[str, Any]:
        """إعادة حساب آخر درجة من مدخلاتها المسجلة."""
        with tenant_scope(conn, subject.tenant_id):
            agent = readable(conn, subject, agent_id)
            require_wired()
            card = record.latest_card(conn, agent.id)
            if card is None:
                raise MaturityNotFound("لا درجة محسوبة لهذا الوكيل")
            again = self.hub.replay(conn, system_of(subject), card.decision_record_id)
            return {"scorecard_id": str(card.id), "reproduced": again.reproduced,
                    "input_hash": again.input_hash, "output_hash": again.output_hash}  # fmt: skip

    # --- الداخل ---

    def _observed(
        self, conn: Connection, subject: Subject, agent: AgentDefinition, policy: StoredPolicy
    ) -> tuple[date, date, list[AgentRun], list[AgentProposal]]:
        """فترة الرصد وسجلاتها. تبدأ من جديد بعد كل ترقية: كل مستوى بأدائه فيه (Q-336)."""
        first, last = window(local_day(conn, subject.tenant_id, self._clock()),
                             days_of(policy, "window_days"))  # fmt: skip
        after, counted = 0, record.last_promotion(conn, agent.id)
        if counted is not None:
            after, first = counted[0], max(first, local_day(conn, subject.tenant_id, counted[1]))
        return first, last, *agent_history(conn, agent.id, first, last, after=after)

    def _computed(
        self, conn: Connection, subject: Subject, agent: AgentDefinition, policy: StoredPolicy,
        runs: list[AgentRun], raised: list[AgentProposal], old: Card | None,
    ) -> DecisionRecord:  # fmt: skip
        inputs = {
            "agent_id": str(agent.id), "current_level": agent.maturity_level,
            "policy": policy.content,
            "runs": [{"id": str(r.id), "violations": list(r.violations)} for r in runs],
            "reviews": [{"proposal_id": str(p.id), "order": p.order, "decision": p.status}
                        for p in raised if p.status in REVIEWS],
        }  # fmt: skip
        try:
            before = None if old is None else old.decision_record_id
            return self.hub.run(conn, system_of(subject), ENGINE, inputs, triggered_by="user",
                                supersedes=before)  # fmt: skip
        except EngineBudgetExceeded as exc:
            raise MaturityConflict("too_large", "سجلات الفترة أكبر من حد المحرك؛ قصّر فترة الرصد "
                                   "في السياسة") from exc  # fmt: skip

    def _raise(
        self, conn: Connection, subject: Subject, ip: str | None, agent: AgentDefinition,
        cause: str, ref: UUID, code: str,
    ) -> None:  # fmt: skip
        """اقتراح واحد مفتوح لهبوط الدرجة، وواحد لكل مسار زال. لا يغيّر الوكيل."""
        existing = record.notices(conn, agent_id=agent.id)
        if cause == DROP and record.open_notices(existing, DROP):
            return
        demote = cause == DROP and agent.maturity_level != "L0"
        made = record.raise_notice(conn, subject.tenant_id, agent.id, cause, ref, code,
                                   agent.maturity_level, self._clock(), demote=demote)  # fmt: skip
        if made is not None:
            self._audit(conn, subject, ip, RAISED, ("agent", agent.id), {
                "notice_id": str(made), "cause": cause, "cause_ref": str(ref), "code": code,
                "proposal": "demote" if demote else "suspend",
                "supervisor_user_id": str(agent.supervisor_user_id),
            })  # fmt: skip

    def _card(self, conn: Connection, subject: Subject, card: Card) -> dict[str, Any]:
        made = self.hub.get(conn, system_of(subject), card.decision_record_id)
        links = {
            "accuracy": [r["proposal_id"] for r in made.inputs["reviews"]],
            "compliance": [r["id"] for r in made.inputs["runs"]],
        }
        links["stability"] = links["accuracy"]
        return {
            "id": str(card.id), "tenant_id": str(subject.tenant_id),
            "agent_id": str(card.agent_id), "card_no": card.card_no,
            "window_start": card.window_start.isoformat(),
            "window_end": card.window_end.isoformat(),
            "dimensions": {name: {**d, "record_ids": links.get(name, [])}
                           for name, d in made.output["dimensions"].items()},
            "policy_version": card.policy_version, "maturity_score": made.output["maturity_score"],
            "eligible_level": card.eligible_level, "missing": made.output["missing"],
            "below_safety": made.output["below_safety"],
            "decision_record_id": str(made.id), "input_hash": made.input_hash,
            "output_hash": made.output_hash, "computed_at": card.computed_at.isoformat(),
        }  # fmt: skip

    @staticmethod
    def _request(conn: Connection, r: Request) -> dict[str, Any]:
        return request_view(r, record.reviews(conn, r.id))

    @staticmethod
    def _notice(conn: Connection, notice_id: UUID) -> Notice:
        found = record.notices(conn, notice_id=notice_id)
        if not found:
            raise MaturityNotFound("لا اقتراح بهذا المعرّف")
        return found[0]


def system_of(subject: Subject) -> Subject:
    return Subject.for_system(subject.tenant_id, subject.license_state)


def days_of(policy: StoredPolicy, name: str) -> int:
    return int(Decimal(policy.content[name]["value"]))


def _identity(a: AgentDefinition) -> dict[str, Any]:
    return {
        "code": a.code, "name_ar": a.name_ar, "status": a.status, "version": a.version,
        "placement": a.placement, "supervisor_user_id": str(a.supervisor_user_id),
        "maturity_level": a.maturity_level, "autonomy_level": a.autonomy_level,
        "execution_mode": a.execution_mode,
    }  # fmt: skip


def _figures(
    runs: list[AgentRun], raised: list[AgentProposal], calls: list[LinkedCall]
) -> dict[str, Any]:
    """كل رقم عدد سجلاته نفسها. فترة بلا تشغيل لا تُقاس، فلا يظهر صفر كأنه أداء."""
    reviewed = [p for p in raised if p.status in REVIEWS]
    return {
        "runs": _figure((r.id for r in runs), bool(runs)),
        "runs_with_violations": _figure((r.id for r in runs if r.violations), bool(runs)),
        "proposals": _figure((p.id for p in raised), bool(runs)),
        "reviewed": _figure((p.id for p in reviewed), bool(raised)),
        "accepted": _figure((p.id for p in reviewed if p.status == "accepted"), bool(reviewed)),
        "service_level": _unlinked("no_time_records"),
        "tokens": _tokens(calls),
        "impact": _unlinked("not_linked"),
    }


def _figure(ids: Iterable[UUID], measured: bool) -> dict[str, Any]:
    found = [str(i) for i in ids]
    if not measured:
        return _unlinked("no_records")
    return {"value": len(found), "reason": None, "record_ids": found}


def _tokens(calls: list[LinkedCall]) -> dict[str, Any]:
    """توكنز استدعاءات الوكيل المربوطة به وحدها. ما لم يُبلغ استهلاكه يُعدّ ولا يدخل المجموع صفراً.
    ولا يُحوَّل إلى درجة كفاءة: لا معادلة لذلك في المواصفات (Q-336 البند 2)."""
    known = [c for c in calls if c.tokens is not None]
    if not known:
        found = _unlinked("usage_unknown" if calls else "not_linked")
    else:
        found = {"value": sum(c.tokens or 0 for c in known), "reason": None,
                 "record_ids": [str(c.id) for c in known]}  # fmt: skip
    silent = len(calls) - len(known)
    return {**found, "calls_without_usage": silent} if silent else found


def _unlinked(reason: str) -> dict[str, Any]:
    return {"value": None, "reason": reason, "record_ids": []}


def _reasons(runs: list[AgentRun]) -> list[dict[str, Any]]:
    codes = sorted({v for r in runs for v in r.violations})
    return [{"code": c, "run_ids": [str(r.id) for r in runs if c in r.violations]} for c in codes]
