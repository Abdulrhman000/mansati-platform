"""بطاقة أداء الوكيل ودرجة نضجه (C24، T-208؛ DS-09.R005).

- ``performance`` (``agent.performance.read``، أو مشرف الوكيل): أرقام من سجل تشغيله وقرارات البشر في
  مقترحاته، ومع كل رقم سجلاته. ما لا سجل له ``value = null`` بسببه، لا صفر.
- ``score`` (``agent.score``): درجة حتمية بسجل قرار، بآخر سياسة معتمدة. هبوطها تحت أمان المستوى يرفع
  اقتراحاً للمشرف ولا يغيّر الوكيل.
- ``score_all`` (مهمة الجدول، T-208-cont): الدرجة نفسها لكل وكيل منشور تغيّرت سجلاته أو قدمت درجته.
- ``verify``: يعيد الحساب من السجل ويقارن البصمتين.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID, uuid4

from app.advisor.api import AgentProposal, AgentRun, agent_history
from app.agents.api import AgentDefinition, AgentNotFound, list_agents, load_agent
from app.engines.api import DecisionRecord, EngineBudgetExceeded
from app.evidence.api import counted_items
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
    wired,
)
from app.maturity.policy import current
from app.maturity.record import Card, Delegation, Notice, Request, StoredPolicy
from app.maturity.view import delegation_view, notice_view, request_view
from app.measurement.api import AgentSaving, agent_savings
from app.model_gateway.api import LinkedCall, linked_calls
from app.policy.api import Subject
from app.shared.tenancy import Connection, tenant_scope

ENGINE = "maturity.score"
DROP = "score_below_safety"
LAPSED = "delegation_lapsed"
REVIEWS = ("accepted", "rejected")
LEVELS = ("L0", "L1", "L2", "L3", "L4")
DELEGATED_LEVELS = ("L3", "L4")


def readable(conn: Connection, subject: Subject, agent_id: UUID) -> AgentDefinition:
    """مشرف الوكيل يقرؤه بإشرافه، وغيره بصلاحية القراءة."""
    try:
        mine = load_agent(conn, agent_id).supervisor_user_id == subject.user_id
    except AgentNotFound:
        mine = False
    return permitted(conn, subject, SUPERVISE if mine else READ, agent_id)


@dataclass(frozen=True)
class Observed:
    first: date
    last: date
    runs: list[AgentRun]
    raised: list[AgentProposal]


def _inputs(agent: AgentDefinition, policy: StoredPolicy, seen: Observed) -> dict[str, Any]:
    """مدخلات ``maturity.score``. لا أثر ولا كفاءة: لا معادلة معتمدة تحولهما إلى درجة (Q-337)."""
    return {
        "agent_id": str(agent.id), "current_level": agent.maturity_level,
        "policy": policy.content,
        "runs": [{"id": str(r.id), "violations": list(r.violations)} for r in seen.runs],
        "reviews": [{"proposal_id": str(p.id), "order": p.order, "decision": p.status}
                    for p in seen.raised if p.status in REVIEWS],
    }  # fmt: skip


def window(today: date, days: int) -> tuple[date, date]:
    return today - timedelta(days=days - 1), today


def delegation_state(conn: Connection, d: Delegation, today: date) -> str:
    """``in_force``، أو سبب أنه لا يسري اليوم."""
    if d.withdrawn_at is not None:
        return "delegation_withdrawn"
    if today > d.ends_on:
        return "delegation_expired"
    if today < d.starts_on:
        return "delegation_not_started"
    if not counted_items(conn, [d.evidence_item_id]):
        return "delegation_evidence_lapsed"
    return "in_force"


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
            saved = agent_savings(conn, subject, self.hub, agent.id, first, last)
            card = record.latest_card(conn, agent.id)
            return {
                "agent_id": str(agent.id), "window_start": first.isoformat(),
                "window_end": last.isoformat(), "identity": _identity(agent),
                "figures": _figures(runs, raised, calls, saved), "refusal_reasons": _reasons(runs),
                "scorecard": None if card is None else self._card(conn, subject, card),
                "delegations": self._delegations(conn, subject, agent),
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
                policy = current(conn)
                seen = self._observed(conn, subject, agent, policy)
                card = self._scored(conn, subject, ip, agent, policy, seen, "user")
                return self._card(conn, subject, card)
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, "score", ("agent", agent_id), exc)
            raise

    def score_all(
        self, conn: Connection, system: Subject, beat: Callable[[], object] = lambda: None
    ) -> None:
        """درجة كل وكيل منشور بآخر سياسة معتمدة للجهة. لا بطاقة جديدة ما دامت المدخلات هي نفسها ولم
        تنته صلاحية الدرجة. ووكيل له طلب ترقية معلق تبقى درجته التي قرأها الموافقون حتى يُحسم الطلب
        أو تنتهي صلاحيتها، إلا إن هبط أداؤه تحت أمان مستواه فيُحسب وينبَّه مشرفه. ومن تعذّر حسابه
        يُدقَّق ولا يوقف غيره."""
        if not wired():
            return
        with tenant_scope(conn, system.tenant_id):
            conn.execute(LOCK, (str(system.tenant_id),))
            policy = current(conn)
            waiting = {r.agent_id for r in record.requests(conn)}
            for found in list_agents(conn, "deployed"):
                beat()
                try:
                    with conn.transaction():
                        agent = load_agent(conn, found.id, for_update=True)
                        self._refresh(conn, system, agent, policy, agent.id in waiting)
                except MaturityConflict as exc:
                    self._refused(conn, system, None, "score_scheduled", ("agent", found.id), exc)

    def _refresh(
        self, conn: Connection, system: Subject, agent: AgentDefinition, policy: StoredPolicy,
        waiting: bool,
    ) -> None:  # fmt: skip
        seen, old = self._observed(conn, system, agent, policy), record.latest_card(conn, agent.id)
        valid = timedelta(days=days_of(policy, "valid_days"))
        if (old is not None and old.policy_version == policy.version
                and seen.last - old.window_end <= valid):  # fmt: skip
            before, engine = (
                self.hub.get(conn, system, old.decision_record_id),
                self.hub.engine(ENGINE),
            )
            now = engine.inputs_model.model_validate(_inputs(agent, policy, seen))
            if now.model_dump(mode="json") == dict(before.inputs):
                return
            if waiting and not engine.compute(now, None).output.below_safety:
                return
        self._scored(conn, system, None, agent, policy, seen, "schedule")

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

    def _scored(
        self, conn: Connection, subject: Subject, ip: str | None, agent: AgentDefinition,
        policy: StoredPolicy, seen: Observed, triggered_by: Literal["user", "schedule"],
    ) -> Card:  # fmt: skip
        old = record.latest_card(conn, agent.id)
        made = self._computed(conn, subject, _inputs(agent, policy, seen), old, triggered_by)
        value = made.output["maturity_score"]
        card = Card(uuid4(), agent.id, 1 if old is None else old.card_no + 1,
                    policy.version, seen.first, seen.last, made.id,
                    None if value is None else Decimal(value),
                    made.output["eligible_level"], self._clock())  # fmt: skip
        record.add_card(conn, subject.tenant_id, None if subject.system else subject.user_id, card)
        self._audit(conn, subject, ip, "agent.maturity_scored", ("agent", agent.id), {
            "scorecard_id": str(card.id), "policy_version": policy.version,
            "decision_record_id": str(made.id), "maturity_score": value,
            "eligible_level": card.eligible_level, "missing": made.output["missing"],
        })  # fmt: skip
        if made.output["below_safety"]:
            self._raise(conn, subject, ip, agent, DROP, card.id, DROP)
        return card

    def _observed(
        self, conn: Connection, subject: Subject, agent: AgentDefinition, policy: StoredPolicy
    ) -> Observed:
        """فترة الرصد وسجلاتها. تبدأ من جديد بعد كل ترقية: كل مستوى بأدائه فيه (Q-336)."""
        first, last = window(local_day(conn, subject.tenant_id, self._clock()),
                             days_of(policy, "window_days"))  # fmt: skip
        after, counted = 0, record.last_promotion(conn, agent.id)
        if counted is not None:
            after, first = counted[0], max(first, local_day(conn, subject.tenant_id, counted[1]))
        return Observed(first, last, *agent_history(conn, agent.id, first, last, after=after))

    def _computed(
        self, conn: Connection, subject: Subject, inputs: dict[str, Any], old: Card | None,
        triggered_by: Literal["user", "schedule"],
    ) -> DecisionRecord:  # fmt: skip
        try:
            before = None if old is None else old.decision_record_id
            return self.hub.run(conn, system_of(subject), ENGINE, inputs,
                                triggered_by=triggered_by, supersedes=before)  # fmt: skip
        except EngineBudgetExceeded as exc:
            raise MaturityConflict("too_large", "سجلات الفترة أكبر من حد المحرك؛ قصّر فترة الرصد "
                                   "في السياسة") from exc  # fmt: skip

    def _raise(
        self, conn: Connection, subject: Subject, ip: str | None, agent: AgentDefinition,
        cause: str, ref: UUID, code: str,
    ) -> None:  # fmt: skip
        """اقتراح واحد مفتوح لهبوط الدرجة، وواحد لسقوط التفويض، وواحد لكل مسار زال. لا يغيّر
        الوكيل."""
        existing = record.notices(conn, agent_id=agent.id)
        if cause in (DROP, LAPSED) and record.open_notices(existing, cause):
            return
        demote = cause in (DROP, LAPSED) and agent.maturity_level != "L0"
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

    def _delegations(
        self, conn: Connection, subject: Subject, agent: AgentDefinition
    ) -> list[dict[str, Any]]:
        return [self._delegation(conn, subject, d) for d in record.delegations(conn, agent.id)]

    def _delegation(self, conn: Connection, subject: Subject, d: Delegation) -> dict[str, Any]:
        return delegation_view(d, delegation_state(conn, d, self._today(conn, subject)))

    def _today(self, conn: Connection, subject: Subject) -> date:
        return local_day(conn, subject.tenant_id, self._clock())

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
    runs: list[AgentRun],
    raised: list[AgentProposal],
    calls: list[LinkedCall],
    saved: list[AgentSaving] | None,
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
        "impact": _impact(saved),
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


def _impact(saved: list[AgentSaving] | None) -> dict[str, Any]:
    """حصة الوكيل المعتمدة من وفر مقيس، بالساعات، ومعها مبلغها حيث للوفر مبلغ. ``None``: للوكيل قيد
    لا يقرؤه الطالب، فلا يُعرض مجموع ناقص. ولا تُحوَّل إلى درجة أثر: لا معادلة معتمدة لذلك."""
    if not saved:
        return _unlinked("not_linked" if saved is not None else "not_permitted")
    amounts: dict[str, Decimal] = {}
    for s in saved:
        if s.amount is not None and s.currency is not None:
            amounts[s.currency] = amounts.get(s.currency, Decimal(0)) + s.amount
    return {
        "value": str(sum((s.hours for s in saved), Decimal(0))), "reason": None,
        "record_ids": [str(s.entry_id) for s in saved], "unit_ar": "ساعة موفرة",
        "label_ar": "حصة الوكيل من وفر مقيس معتمد، قبل خصم تكلفة تشغيل النماذج",
        "amounts": [{"currency": c, "amount": str(amounts[c])} for c in sorted(amounts)],
    }  # fmt: skip


def _unlinked(reason: str) -> dict[str, Any]:
    return {"value": None, "reason": reason, "record_ids": []}


def _reasons(runs: list[AgentRun]) -> list[dict[str, Any]]:
    codes = sorted({v for r in runs for v in r.violations})
    return [{"code": c, "run_ids": [str(r.id) for r in runs if c in r.violations]} for c in codes]
