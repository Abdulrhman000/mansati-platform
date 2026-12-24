"""البحث والتطوير الحتمي: الرصد، والدراسة، والأثر الصافي (C24، T-209؛ DS-09.R007، DS-09.R009،
DS-09.R010).

- ``scan`` (``rnd.scan.run``) و ``scan_scheduled`` (الجدول) و ``framework_published`` (الحدث):
  الإشارات الأربع بعتبات الجهة المعتمدة. لا سجل قرار ولا دراسة إلا لما تجاوز عتبته.
- ``assess`` (``rnd.study.assess``): أرقام المعادلة بأدلتها، ثم الحكم. ما اجتاز ينتظر المصنع،
  وما سقط لا يصل إلى القيادة، وسببه محفوظ بسجله وفي التدقيق.

**لا تكرار:** دراسة قائمة واحدة لكل موضوع. وما سقط أو أُغلق بسبب لا يُفتح من جديد ما دامت
الإشارة قائمة بالقيمة نفسها: يُفتح إن زادت، أو إن زالت الإشارة ثم عادت.
**ولا نموذج هنا:** لا بوابة نماذج تُستدعى ولا نص يُولَّد.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID, uuid4

from app.agents.api import load_agent
from app.engines.api import (
    IMPACT_COMPONENTS,
    DecisionRecord,
    EngineBudgetExceeded,
    InvalidEngineInput,
    org_graph,
)
from app.evidence.api import counted_items, require_readable
from app.framework.api import version_change
from app.identity.api import local_day
from app.maturity import rnd_record, rnd_signals
from app.maturity.base import (
    LOCK,
    REJECTIONS,
    RND_ACTOR,
    RND_ASSESS,
    RND_ASSESSED,
    RND_EVENTS,
    RND_OPENED,
    RND_READ,
    RND_SCAN,
    RND_SCANNED,
    Audited,
    MaturityConflict,
    MaturityInvalid,
    MaturityNotFound,
    agent_resource,
    choice,
    only,
    require_wired,
    text_field,
    wired,
)
from app.maturity.policy import approved_policy
from app.maturity.record import RND_POLICIES, StoredPolicy
from app.maturity.rnd_record import Assessment, Study
from app.maturity.rnd_signals import ENGINES, Candidate, limit
from app.maturity.rnd_view import peers, study_view
from app.measurement.api import hour_cost
from app.organization.api import current_graph, unit_path, unit_place
from app.policy.api import Resource, Subject, authorize, require
from app.shared.tenancy import Connection, tenant_scope

NET, REACH = "roi.net_institutional", "graph.dependency"
Trigger = Literal["user", "schedule", "event"]
STATUSES = ("open", "passed", "dropped", "closed")


def _policy(conn: Connection) -> StoredPolicy:
    found = approved_policy(conn, RND_POLICIES)
    if found is None:
        raise MaturityConflict("no_policy", "لا نسخة معتمدة من عتبات البحث والتطوير؛ احفظها "
                               "واعتمدها أولاً")  # fmt: skip
    return found


class RndService(Audited):
    system_actor = RND_ACTOR

    # --- الرصد ---

    def scan(self, conn: Connection, subject: Subject, ip: str | None = None) -> dict[str, Any]:
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                require(subject, RND_SCAN, Resource("rnd_study", subject.tenant_id))
                require_wired(*RND_EVENTS)
                return self._scan(conn, subject, ip, _policy(conn), "user")
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, "rnd_scan", ("rnd_study", None), exc)
            raise

    def scan_scheduled(
        self, conn: Connection, system: Subject, beat: Callable[[], object] = lambda: None
    ) -> None:
        if not wired(*RND_EVENTS):
            return
        with tenant_scope(conn, system.tenant_id):
            conn.execute(LOCK, (str(system.tenant_id),))
            self._scan(conn, system, None, _policy(conn), "schedule", beat)

    def framework_published(
        self, conn: Connection, system: Subject, framework_id: UUID, version_no: int
    ) -> None:
        """بلا عتبات معتمدة لا دراسة الآن، والرصد التالي بعد اعتمادها يقرأ آخر نسخة منشورة."""
        with tenant_scope(conn, system.tenant_id):
            conn.execute(LOCK, (str(system.tenant_id),))
            policy = approved_policy(conn, RND_POLICIES)
            if policy is None:
                return
            change = version_change(conn, framework_id, version_no)
            found = rnd_signals.framework_changes(conn, policy.content, change)
            self._observe(conn, system, None, policy, found, "event", lambda: None)

    def _scan(
        self, conn: Connection, subject: Subject, ip: str | None, policy: StoredPolicy,
        trigger: Trigger, beat: Callable[[], object] = lambda: None,
    ) -> dict[str, Any]:  # fmt: skip
        tenant, content = subject.tenant_id, policy.content
        today = local_day(conn, tenant, self._clock())
        short = list(rnd_signals.bottlenecks(conn, tenant, content))
        gone = rnd_record.present_keys(conn, "bottleneck") - {c.key for c in short}
        rnd_record.mark(conn, "bottleneck", gone, present=False)  # اكتمل البيان
        seen: set[UUID] = set()
        counts = self._observe(conn, subject, ip, policy, [
            *rnd_signals.performance(conn, tenant, content, today), *short,
            *rnd_signals.latest_changes(conn, content),
        ], trigger, beat, seen)  # fmt: skip
        details = {"policy_version": policy.version, "triggered_by": trigger, "signals": counts}
        rnd_record.add_scan(conn, tenant, policy.version, trigger, counts, seen, self._clock())
        self._audit(conn, subject, ip, RND_SCANNED, ("rnd_study", None), details)
        return details

    def _observe(
        self, conn: Connection, subject: Subject, ip: str | None, policy: StoredPolicy,
        found: Iterable[Candidate], trigger: Trigger, beat: Callable[[], object],
        seen: set[UUID] | None = None,
    ) -> dict[str, dict[str, int]]:  # fmt: skip
        """يحسب كل مرشح بمحركه، ويفتح دراسة لما تجاوز. العدد لكل إشارة: ما قيس، وما لم تكف سجلاته،
        وما تجاوز، وما فُتح."""
        names = ("measured", "not_measured", "exceeded", "opened", "failed")
        counts = {s: dict.fromkeys(names, 0) for s in ENGINES}
        for c in found:
            beat()
            engine, count = self.hub.engine(ENGINES[c.signal]), counts[c.signal]
            try:
                out = engine.compute(engine.inputs_model.model_validate(c.inputs), None).output
            except ValueError as exc:  # رمز في بيانات الجهة لا يقبله المحرك: لا يوقف غيره
                count["failed"] += 1
                self._failed(conn, subject, ip, c, InvalidEngineInput(str(exc)))
                continue
            if out.value is None:
                count["not_measured"] += 1
                continue
            count["measured"] += 1
            if seen is not None and c.agent_id is not None:
                seen.add(c.agent_id)
            if not out.exceeded:
                rnd_record.mark(conn, c.signal, [c.key], present=False)
                continue
            count["exceeded"] += 1
            last = rnd_record.latest(conn, c.signal, c.key)
            if last is not None and (last.status not in ("dropped", "closed") or (
                last.present and Decimal(out.value) <= last.value
            )):  # fmt: skip
                rnd_record.mark(conn, c.signal, [c.key], present=True)
                continue
            try:
                with conn.transaction():
                    self._open(conn, subject, ip, policy, c, trigger)
                count["opened"] += 1
            except EngineBudgetExceeded as exc:
                count["failed"] += 1
                self._failed(conn, subject, ip, c, exc)
        return counts

    def _failed(
        self, conn: Connection, subject: Subject, ip: str | None, c: Candidate, exc: Exception
    ) -> None:
        code = "too_large" if isinstance(exc, EngineBudgetExceeded) else "invalid_input"
        self._refused(conn, subject, ip, f"rnd_signal_{c.signal}", ("rnd_study", None),
                      MaturityConflict(code, str(exc)))  # fmt: skip

    def _open(
        self, conn: Connection, subject: Subject, ip: str | None, policy: StoredPolicy,
        c: Candidate, trigger: Trigger,
    ) -> None:  # fmt: skip
        made = self.hub.run(conn, _system(subject), ENGINES[c.signal], c.inputs,
                            triggered_by=trigger)  # fmt: skip
        s = Study(uuid4(), c.signal, c.key, c.agent_id, c.unit_id, policy.version, made.id,
                  Decimal(made.output["value"]), "open", True, self._clock())  # fmt: skip
        rnd_record.add_study(conn, subject.tenant_id, s)
        self._audit(conn, subject, ip, RND_OPENED, ("rnd_study", s.id), {
            "signal": s.signal, "agent_id": None if s.agent_id is None else str(s.agent_id),
            "unit_id": None if s.unit_id is None else str(s.unit_id),
            "value": made.output["value"], "threshold": made.output["threshold"],
            "policy_version": policy.version, "decision_record_id": str(made.id),
        })  # fmt: skip

    # --- القراءة ---

    def studies(
        self, conn: Connection, subject: Subject, status: str | None = None,
        agent_id: UUID | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """ما في نطاق القارئ. الساقط والمغلق لا يظهران إلا بـ ``status``، بسببهما."""
        if status is not None:
            choice({"status": status}, "status", *STATUSES)
        with tenant_scope(conn, subject.tenant_id):
            found = [
                s
                for s in rnd_record.studies(conn, status, agent_id)
                if authorize(subject, RND_READ, _resource(conn, subject, s)).allowed
            ]
            if not found:
                require(subject, RND_READ, _whole(subject))
            require_wired(*RND_EVENTS)
            return {"items": [self._view(conn, subject, s) for s in found]}

    def study(self, conn: Connection, subject: Subject, study_id: UUID) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            s = self._permitted(conn, subject, RND_READ, study_id)
            require_wired(*RND_EVENTS)
            return self._view(conn, subject, s)

    # --- الأثر الصافي ---

    def assess(
        self, conn: Connection, subject: Subject, study_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """``months`` و ``currency`` و ``figures`` الستة، و ``mandate_conflicts``: رموز
        اختصاصات يتعارض معها المقترح، و ``[]`` لا تعارض بعد المراجعة، وغيابه لم تُراجع."""
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                s = self._permitted(conn, subject, RND_ASSESS, study_id, lock=True)
                require_wired(*RND_EVENTS)
                if s.status != "open":
                    raise MaturityConflict("study_closed", "صدر حكم هذه الدراسة")
                only(body, "months", "currency", "figures", "mandate_conflicts", "note_ar")
                policy = _policy(conn)
                note = None if body.get("note_ar") is None else text_field(body, "note_ar")
                reach = self._reach(conn, subject, s)
                made = self._net(conn, subject, s, body, policy)
                number = len(rnd_record.assessments(conn, s.id)) + 1
                verdict, reason = made.output["verdict"], made.output["reason"]
                a = Assessment(number, verdict, reason if verdict == "dropped" else None,
                               policy.version, made.id, None if reach is None else reach.id, note,
                               subject.user_id, self._clock())  # fmt: skip
                rnd_record.add_assessment(conn, subject.tenant_id, s.id, a)
                self._audit(conn, subject, ip, RND_ASSESSED, ("rnd_study", s.id), {
                    "number": number, "verdict": verdict, "reason": reason,
                    "missing": made.output["missing"], "policy_version": policy.version,
                    "decision_record_id": str(made.id),
                })  # fmt: skip
                return self._view(conn, subject, self._found(conn, s.id))
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, "rnd_assess", ("rnd_study", study_id), exc)
            raise

    def _net(
        self, conn: Connection, subject: Subject, s: Study, body: Mapping[str, Any],
        policy: StoredPolicy,
    ) -> DecisionRecord:  # fmt: skip
        figures = body.get("figures")
        if not isinstance(figures, dict) or set(figures) != set(IMPACT_COMPONENTS):
            raise MaturityInvalid("figures", "مدخلات المعادلة الستة كلها، والناقص بسببه")
        self._cited(conn, subject, figures)
        conflicts = body.get("mandate_conflicts")
        if conflicts is not None:
            known = current_graph(conn, subject.tenant_id).mandates
            if not isinstance(conflicts, list) or any(
                not isinstance(c, str) or c not in known for c in conflicts
            ):
                raise MaturityInvalid("mandate_conflicts", "رموز اختصاصات من هيكل الجهة")
        cost = hour_cost(conn, local_day(conn, subject.tenant_id, self._clock()))
        if cost is not None and cost.currency != body.get("currency"):
            raise MaturityInvalid("currency", "العملة هي عملة تكلفة الساعة المعتمدة: "
                                  f"{cost.currency}")  # fmt: skip
        inputs = {
            "study_id": str(s.id), "months": body.get("months"), "currency": body.get("currency"),
            "figures": figures, "mandates_reviewed": conflicts is not None,
            "conflicts": conflicts or [],
            "hour_rate": None if cost is None else {
                "reference_id": str(cost.id), "value": cost.value,
                "evidence_item_ids": [str(cost.evidence_item_id)]},
            "min_hours": limit(policy.content, "net_hours"),
            "min_amount": limit(policy.content, "net_amount"),
        }  # fmt: skip
        try:
            return self.hub.run(conn, _system(subject), NET, inputs, triggered_by="user")
        except InvalidEngineInput:
            raise MaturityInvalid("figures", "لكل قيمة وحدة وأساس ودليل، ولما لم يُقس سببه؛ والوقت "
                                  "الموفر بالساعات والتكلفة الموفرة بالمبلغ، و months من 1 إلى 60"
                                  ) from None  # fmt: skip

    @staticmethod
    def _cited(conn: Connection, subject: Subject, figures: Mapping[str, Any]) -> None:
        """كل دليل معتمد محتسب الآن ويقرؤه من يستشهد به."""
        try:
            ids = {UUID(str(i)) for f in figures.values() for i in f.get("evidence_item_ids") or ()}
        except (AttributeError, TypeError, ValueError):
            raise MaturityInvalid("figures", "معرّفات الأدلة بصيغة UUID") from None
        counted = counted_items(conn, ids)
        require_readable(conn, subject, counted.values())
        if ids - set(counted):
            raise MaturityConflict("evidence_not_counted", "دليل غير معتمد أو موقوف احتسابه")

    def _reach(self, conn: Connection, subject: Subject, s: Study) -> DecisionRecord | None:
        """كل من يتأثر صعوداً وهبوطاً من وحدة الدراسة (DS-09.R007 البند 2).
        ``None``: بلا وحدة نشطة."""
        place = None if s.unit_id is None else unit_place(conn, s.unit_id)
        graph = org_graph(current_graph(conn, subject.tenant_id))
        focus = None if place is None else f"unit:{place.code}"
        if focus not in {n["id"] for n in graph["nodes"]}:
            return None
        try:
            return self.hub.run(conn, _system(subject), REACH, {"graph": graph, "focus": focus},
                                triggered_by="user")  # fmt: skip
        except EngineBudgetExceeded as exc:
            raise MaturityConflict("too_large", "هيكل الجهة أكبر من حد المحرك") from exc

    # --- الداخل ---

    def _permitted(
        self, conn: Connection, subject: Subject, action: str, study_id: UUID, *,
        lock: bool = False,
    ) -> Study:  # fmt: skip
        """من لا يملك الإجراء يلقى 403 ولو لم تكن الدراسة موجودة."""
        s = rnd_record.study(conn, study_id, lock=lock)
        require(subject, action, _whole(subject) if s is None else _resource(conn, subject, s))
        return self._found(conn, study_id)

    @staticmethod
    def _found(conn: Connection, study_id: UUID) -> Study:
        s = rnd_record.study(conn, study_id)
        if s is None:
            raise MaturityNotFound("لا دراسة بهذا المعرّف")
        return s

    def _record(self, conn: Connection, subject: Subject, record_id: UUID) -> DecisionRecord:
        return self.hub.get(conn, _system(subject), record_id)

    def _view(self, conn: Connection, subject: Subject, s: Study) -> dict[str, Any]:
        system = _system(subject)
        made = [(a, self.hub.get(conn, system, a.decision_record_id),
                 None if a.reach_record_id is None else self.hub.get(conn, system,
                                                                     a.reach_record_id))
                for a in rnd_record.assessments(conn, s.id)]  # fmt: skip
        signal = self.hub.get(conn, system, s.decision_record_id)
        hidden = {
            a
            for a in peers(signal)
            if not authorize(
                subject, RND_READ, agent_resource(conn, subject, load_agent(conn, UUID(a)))
            ).allowed
        }
        return study_view(s, signal, made, subject.user_id, hidden)


def _system(subject: Subject) -> Subject:
    return Subject.for_system(subject.tenant_id, subject.license_state)


def _whole(subject: Subject) -> Resource:
    return Resource("rnd_study", subject.tenant_id)


def _resource(conn: Connection, subject: Subject, s: Study) -> Resource:
    """مورد الدراسة بوحدة وكيلها الآن، أو بوحدتها."""
    if s.agent_id is not None:
        return agent_resource(conn, subject, load_agent(conn, s.agent_id))
    path = None if s.unit_id is None else unit_path(conn, s.unit_id)
    return Resource("rnd_study", subject.tenant_id, str(s.id), unit_path=path)
