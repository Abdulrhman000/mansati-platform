"""بوابة الترقية وقرارات المشرف (C24، ADR-004، A15؛ T-208؛ DS-09.R003، DS-09.R013).

**لا ترقية بشرط واحد.** ``request_promotion`` يلزمه درجة مقيسة تبلغ العتبة وتشغيل جاف ناجح، ولـ L3
و L4 تفويض مكتوب سارٍ. والمستوى يتغير عند ثاني موافقتين: مشرف الوكيل، والإدارة
(``agent.promotion.approve``)، من شخصين غير الطالب. الشروط تُفحص عند الطلب وعند كل
موافقة: هنا، وفي ``promotion.rego``، وفي القاعدة.
``execution_mode`` لا يتغير هنا أبداً (Q-296)، ولا يُكتب Manifest ولا تعليمات ولا قاعدة.

التخفيض والإيقاف اقتراح يقرره مشرف الوكيل (``decide_notice``)، ولا يقع شيء منهما وحده.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta
from decimal import Decimal
from functools import partial
from typing import Any
from uuid import UUID, uuid4

from app.agents.api import (
    AgentDefinition,
    list_agents,
    load_agent,
    suspend_proposed,
    update_level,
)
from app.identity.api import local_day
from app.maturity import record
from app.maturity.base import (
    APPROVE,
    DECIDED,
    LOCK,
    READ,
    REJECTIONS,
    REQUEST,
    REVIEWED,
    SUPERVISE,
    MaturityConflict,
    MaturityNotFound,
    agent_resource,
    choice,
    only,
    permitted,
    require_wired,
    text_field,
    uuid_field,
    wired,
)
from app.maturity.delegation import DelegationService
from app.maturity.policy import current
from app.maturity.record import Delegation, Notice, Request, Review
from app.maturity.schedules import ensure_schedules
from app.maturity.service import DELEGATED_LEVELS, DROP, LAPSED, LEVELS, days_of, delegation_state
from app.maturity.view import REFUSALS, notice_view, request_view
from app.policy.api import (
    Awaiting,
    Deciding,
    Resource,
    Subject,
    authorize,
    promotion_check,
    require,
)
from app.shared.tenancy import Connection, tenant_scope
from app.studio.api import origins, replacement
from app.zero_bureaucracy.api import ZbConflict, handoff

REPLACED = "handoff_ineffective"
SUCCEEDED = "agent_replaced"
_CAUSE_REF = {DROP: "scorecard_id", LAPSED: "delegation_id"}


def _waiting(agent: AgentDefinition, found: dict[str, Any]) -> dict[str, Any]:
    return {**found, "title_ar": f"{agent.code} {agent.name_ar}", "agent_id": str(agent.id)}


class MaturityService(DelegationService):
    # --- الترقية ---

    def request_promotion(
        self, conn: Connection, subject: Subject, agent_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """``scorecard_id`` الدرجة التي قرأها الطالب، و ``delegation_id`` لـ L3 و L4."""
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                agent = permitted(conn, subject, REQUEST, agent_id, lock=True)
                require_wired()
                only(body, "to_level", "scorecard_id", "delegation_id", "reason_ar")
                if agent.supervisor_user_id == subject.user_id:
                    raise MaturityConflict("requester_is_supervisor", "موافقة المشرف من غير الطالب؛"
                                           " يطلب الترقية شخص آخر")  # fmt: skip
                if any(r.status == "pending" for r in record.requests(conn, agent.id)):
                    raise MaturityConflict("already_requested", "للوكيل طلب ترقية معلق")
                origin = origins(conn, agent_id=agent.id)
                given = None if body.get("delegation_id") is None else uuid_field(
                    body, "delegation_id")  # fmt: skip
                made = Request(
                    uuid4(), agent.id, agent.version, agent.maturity_level,
                    choice(body, "to_level", *LEVELS[1:]), uuid_field(body, "scorecard_id"),
                    origin[0].build_id if origin else UUID(int=0), given,
                    text_field(body, "reason_ar"), "pending", subject.user_id, self._clock(),
                )  # fmt: skip
                self._check(conn, subject, agent, made, [], "request")
                record.add_request(conn, subject.tenant_id, made)
                self._audit(conn, subject, ip, "agent.promotion_requested", ("agent", agent.id),
                            _details(made))  # fmt: skip
                return request_view(made, [])
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, "promotion_request", ("agent", agent_id), exc)
            raise

    def decide_promotion(
        self, conn: Connection, subject: Subject, request_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """قرار المشرف أو الإدارة. الموافقة الثانية تطبق المستوى في المعاملة نفسها."""
        target = ("promotion_request", request_id)
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                found = record.request(conn, request_id)
                if found is None:
                    require(subject, APPROVE, Resource("agent", subject.tenant_id))
                    raise MaturityNotFound("لا طلب ترقية بهذا المعرّف")
                agent = load_agent(conn, found.agent_id, for_update=True)
                kind = "management"
                if agent.supervisor_user_id == subject.user_id:
                    kind = "supervisor"
                require(subject, SUPERVISE if kind == "supervisor" else APPROVE,
                        agent_resource(conn, subject, agent),
                        {"submitted_by": found.requested_by})  # fmt: skip
                require_wired()
                only(body, "decision", "reason_ar")
                verdict = choice(body, "decision", "approved", "rejected")
                past = record.reviews(conn, found.id)
                if found.status != "pending" or any(r.kind == kind for r in past):
                    raise MaturityConflict("already_decided", "حُسم هذا الطلب أو سُجل قرارك من قبل")
                if any(r.decided_by == subject.user_id for r in past):
                    raise MaturityConflict("approvers_not_separate",
                                           REFUSALS["approvers_not_separate"])  # fmt: skip
                needed = verdict == "rejected" or body.get("reason_ar") is not None
                review = Review(kind, verdict, text_field(body, "reason_ar") if needed else None,
                                subject.user_id, self._clock())  # fmt: skip
                reviews = [*past, review]
                if verdict == "approved":
                    self._check(conn, subject, agent, found, reviews,
                                "apply" if len(reviews) == 2 else "request")  # fmt: skip
                record.add_review(conn, subject.tenant_id, found.id, review)
                self._audit(conn, subject, ip, REVIEWED, ("agent", agent.id),
                            {**_details(found), "kind": kind, "decision": verdict})  # fmt: skip
                if verdict == "rejected":
                    record.finish_request(conn, found.id, "rejected")
                    self._audit(conn, subject, ip, "agent.promotion_rejected",
                                ("agent", agent.id), {**_details(found), "kind": kind})  # fmt: skip
                elif len(reviews) == 2:
                    self._apply(conn, subject, ip, agent, found, reviews)
                return self._request(conn, record.request(conn, found.id) or found)
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, "promotion_decide", target, exc)
            raise

    def _check(
        self, conn: Connection, subject: Subject, agent: AgentDefinition, r: Request,
        reviews: list[Review], stage: str,
    ) -> None:  # fmt: skip
        """الحقائق من السجلات الآن، والحكم لـ OPA."""
        if agent.status != "deployed":
            raise MaturityConflict("not_deployed", "الترقية لوكيل منشور وحده")
        if (agent.version, agent.maturity_level) != (r.agent_version, r.from_level):
            raise MaturityConflict("agent_changed", "تغيّر الوكيل بعد الطلب؛ ارفضه وقدّم طلباً جديداً")
        policy, card = current(conn), record.latest_card(conn, agent.id)
        today = local_day(conn, subject.tenant_id, self._clock())
        origin = next((o for o in origins(conn, agent_id=agent.id) if o.build_id == r.build_id),
                      None)  # fmt: skip
        notices = record.notices(conn, agent_id=agent.id)
        used = {p.scorecard_id for p in record.requests(conn, agent.id) if p.status == "approved"}
        code = promotion_check(subject, str(agent.id), {
            "stage": stage, "from": r.from_level, "to": r.to_level,
            "score": None if card is None or card.score is None else float(card.score),
            "threshold": float(Decimal(policy.content["promote"][r.to_level]["value"])),
            "latest": card is not None and card.id == r.scorecard_id
            and card.policy_version == policy.version and card.id not in used,
            "fresh": card is not None
            and today - card.window_end <= timedelta(days=days_of(policy, "valid_days")),
            "dry_run": origin is not None and origin.within_targets,
            "open_notice": bool(record.open_notices(notices)),
            "delegation": any(d.id == r.delegation_id and d.level >= r.to_level
                              and delegation_state(conn, d, today) == "in_force"
                              for d in record.delegations(conn, agent.id)),
            "requester": str(r.requested_by),
            "approvals": {v.kind: str(v.decided_by) for v in reviews if v.decision == "approved"},
        })  # fmt: skip
        if code is not None:
            raise MaturityConflict(code, REFUSALS.get(code, "تعذّر قرار السياسة، فلا ترقية"))

    def _apply(
        self, conn: Connection, subject: Subject, ip: str | None, agent: AgentDefinition,
        r: Request, reviews: list[Review],
    ) -> None:  # fmt: skip
        record.finish_request(conn, r.id, "approved")
        ensure_schedules(conn, subject.tenant_id, self._clock())  # سياسة اعتُمدت قبل الجدولين
        card = record.latest_card(conn, agent.id)
        if card is None or card.score is None:  # لا يقع بعد ``_check``
            raise MaturityConflict("score_not_measured", REFUSALS["score_not_measured"])
        update_level(conn, agent.changed(
            self._clock(), maturity_level=r.to_level, autonomy_level=r.to_level,
            maturity_score=float(card.score), version=agent.version + 1,
            autonomy_mandate_ref=None if r.delegation_id is None else str(r.delegation_id),
        ))  # fmt: skip
        self._audit(conn, subject, ip, "agent.promotion_approved", ("agent", agent.id), {
            **_details(r), "decision_record_id": str(card.decision_record_id),
            "approved_by": {v.kind: str(v.decided_by) for v in reviews},
        })  # fmt: skip

    # --- اقتراحات التخفيض والإيقاف ---

    def path_changed(self, conn: Connection, subject: Subject, procedure_id: UUID) -> None:
        """خطاف C25 (Q-335 البند 5): ينبه مشرف كل وكيل منشور بُني على مسار زال، ولا يوقفه."""
        if not wired():
            return
        for origin in origins(conn, procedure_id=procedure_id):
            agent = load_agent(conn, origin.agent_id)
            if agent.status != "deployed" or origin.decision_id is None:
                continue
            try:
                handoff(conn, subject.tenant_id, origin.decision_id)
            except ZbConflict as exc:
                self._raise(conn, subject, None, agent, REPLACED, origin.decision_id, exc.code)

    def agent_replaced(self, conn: Connection, subject: Subject, build_id: UUID) -> None:
        """خطاف C22 (Q-347 البند 2): نُشر بديل لوكيل قائم، فيُقترح على مشرف القائم إيقافه."""
        found = replacement(conn, build_id) if wired() else None
        if found is None:
            return
        agent = load_agent(conn, found.agent_id)
        if agent.status == "deployed":
            self._raise(conn, subject, None, agent, SUCCEEDED, build_id, "replacement_deployed")

    def inbox(self, conn: Connection, subject: Subject) -> dict[str, Any]:
        """المفتوح مما ينتظر المستخدم: وكلاؤه إن كان مشرفاً، والكل لمن يقرأ أداء الوكلاء."""
        with tenant_scope(conn, subject.tenant_id):
            everything = authorize(subject, READ, Resource("agent", subject.tenant_id)).allowed
            agents = {a.id: a for a in list_agents(conn)
                      if everything or a.supervisor_user_id == subject.user_id}  # fmt: skip
            if not everything:
                for a in agents.values():
                    require(subject, SUPERVISE, agent_resource(conn, subject, a))
                if not agents:
                    require(subject, SUPERVISE, Resource("agent", subject.tenant_id))
            require_wired()
            mine = {i for i, a in agents.items() if a.supervisor_user_id == subject.user_id}
            return {
                "notices": [{**notice_view(n), "for_me": n.agent_id in mine}
                            for n in record.notices(conn) if n.agent_id in agents],
                "promotion_requests": [{**self._request(conn, r), "for_me": r.agent_id in mine}
                                       for r in record.requests(conn) if r.agent_id in agents],
            }  # fmt: skip

    def awaiting(self, conn: Connection, subject: Subject) -> dict[str, Awaiting]:
        """ما يقرره الفاعل وحده من ``inbox`` (صندوق الاعتماد، T-211): اقتراحات وكلائه، وطلبات ترقية
        ينقصها قراره هو مشرفاً أو إدارة، ولم يقدّمها ولم يسبق له قرار فيها."""
        notices, promotions = Awaiting(), Awaiting()
        with tenant_scope(conn, subject.tenant_id):
            require_wired()
            agents = {a.id: a for a in list_agents(conn)}
            roles = {k: Deciding(subject, k) for k in (SUPERVISE, APPROVE)}
            for n in record.open_notices(record.notices(conn)):
                a = agents[n.agent_id]
                if a.supervisor_user_id == subject.user_id:
                    place = partial(agent_resource, conn, subject, a)
                    shown = notice_view(n)
                    notices.add(roles[SUPERVISE].verdict(a.id, place), partial(_waiting, a, {
                        "id": shown["id"], "since": shown["raised_at"],
                        "text_ar": shown["text_ar"]}))  # fmt: skip
            for r in record.requests(conn):
                a = agents[r.agent_id]
                mine = a.supervisor_user_id == subject.user_id
                kind, action = ("supervisor", SUPERVISE) if mine else ("management", APPROVE)
                past = record.reviews(conn, r.id)
                if any(kind == d.kind or d.decided_by == subject.user_id for d in past):
                    continue
                place = partial(agent_resource, conn, subject, a)
                promotions.add(
                    roles[action].verdict(a.id, place, [r.requested_by]), partial(_waiting, a, {
                        "id": str(r.id), "since": r.requested_at.isoformat(), "role": kind,
                        "text_ar": f"{r.from_level} إلى {r.to_level}: {r.reason_ar}"}))  # fmt: skip
        return {"notices": notices, "promotions": promotions}

    def decide_notice(
        self, conn: Connection, subject: Subject, notice_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                found = record.notices(conn, notice_id=notice_id)
                agent = load_agent(conn, found[0].agent_id, for_update=True) if found else None
                require(subject, SUPERVISE, agent_resource(conn, subject, agent))
                require_wired()
                if agent is None or agent.supervisor_user_id != subject.user_id:
                    raise MaturityNotFound("لا اقتراح بهذا المعرّف ينتظرك")
                notice = found[0]
                only(body, "decision", "reason_ar")
                status = choice(body, "decision", "accepted", "declined")
                reason = text_field(body, "reason_ar")
                if notice.status != "open":
                    raise MaturityConflict("already_decided", "حُسم هذا الاقتراح من قبل")
                kept = None
                if status == "accepted":
                    self._acceptable(conn, agent, notice)
                elif notice.cause == LAPSED:
                    kept = self._kept(conn, subject, agent)
                record.decide_notice(conn, notice.id, status, agent.version, subject.user_id,
                                     self._clock(), reason)  # fmt: skip
                self._audit(conn, subject, ip, DECIDED, ("agent", agent.id), {
                    "notice_id": str(notice.id), "proposal": notice.proposal, "decision": status,
                    "cause": notice.cause,
                    **({} if kept is None else {"delegation_id": str(kept.id)}),
                })  # fmt: skip
                if status == "accepted" and notice.proposal == "suspend":
                    suspend_proposed(conn, subject, agent, notice.id, ip, self._clock())
                elif status == "accepted":
                    self._demote(conn, subject, ip, agent, notice)
                elif kept is not None and str(kept.id) != agent.autonomy_mandate_ref:
                    update_level(conn, agent.changed(
                        self._clock(), autonomy_mandate_ref=str(kept.id), version=agent.version + 1
                    ))  # fmt: skip
                return notice_view(self._notice(conn, notice.id))
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, "notice_decide", ("agent_notice", notice_id), exc)
            raise

    @staticmethod
    def _acceptable(conn: Connection, agent: AgentDefinition, notice: Notice) -> None:
        if agent.status != "deployed":
            raise MaturityConflict("not_deployed", "الوكيل ليس منشوراً؛ لا حاجة لهذا الاقتراح")
        if notice.cause == SUCCEEDED:
            new = replacement(conn, notice.cause_ref)
            if new is None or not any(load_agent(conn, i).status == "deployed" for i in new.by):
                raise MaturityConflict("replacement_not_deployed", "لم يعد الوكيل البديل منشوراً؛ "
                                       "إيقاف هذا الوكيل الآن يترك عمله بلا منفذ")  # fmt: skip
        same = agent.maturity_level == notice.from_level
        if notice.cause == LAPSED:  # من L4، وقد سبقه تخفيض آخر إلى L3
            same = agent.maturity_level in DELEGATED_LEVELS
        if notice.proposal == "demote" and not same:
            raise MaturityConflict("agent_changed", "تغيّر مستوى الوكيل بعد الاقتراح")

    def _kept(self, conn: Connection, subject: Subject, agent: AgentDefinition
              ) -> Delegation | None:  # fmt: skip
        """التفويض الذي يبقى به الوكيل على مستواه؛ ``None`` إن لم يعد يلزمه تفويض."""
        if agent.status != "deployed" or agent.maturity_level not in DELEGATED_LEVELS:
            return None
        held = self._covered(conn, subject, agent, agent.maturity_level)
        if held is None:
            raise MaturityConflict("delegation_missing", "لا يبقى الوكيل على مستواه بلا تفويض سارٍ:"
                                   " اقبل التخفيض، أو يُسجَّل تفويض جديد أولاً")  # fmt: skip
        return held

    def _demote(
        self, conn: Connection, subject: Subject, ip: str | None, agent: AgentDefinition,
        notice: Notice,
    ) -> None:  # fmt: skip
        level, mandate = LEVELS[LEVELS.index(agent.maturity_level) - 1], agent.autonomy_mandate_ref
        if notice.cause == LAPSED:
            level, held = self._lower(conn, subject, agent)
            mandate = None if held is None else str(held.id)
        card = record.latest_card(conn, agent.id)
        update_level(conn, agent.changed(
            self._clock(), maturity_level=level, autonomy_level=min(agent.autonomy_level, level),
            maturity_score=None if card is None or card.score is None else float(card.score),
            autonomy_mandate_ref=mandate if level in DELEGATED_LEVELS else None,
            version=agent.version + 1,
        ))  # fmt: skip
        self._audit(conn, subject, ip, "agent.demotion_approved", ("agent", agent.id),
                    {"notice_id": str(notice.id), "from_level": agent.maturity_level,
                     "to_level": level,
                     _CAUSE_REF[notice.cause]: str(notice.cause_ref)})  # fmt: skip


def _details(r: Request) -> dict[str, object]:
    return {
        "request_id": str(r.id), "from_level": r.from_level, "to_level": r.to_level,
        "scorecard_id": str(r.scorecard_id),
        "delegation_id": None if r.delegation_id is None else str(r.delegation_id),
    }  # fmt: skip
