"""خدمة المصنع (C22، T-114؛ DS-03.R001، DS-03.R008، DS-03.R009، DS-03.R028، DS-09.R001، DS-09.R003).

المسار: هدف أو إطار ← أسئلة السياسة ← ميثاق وخطة ← فحوص المحمّل ← تشغيل جاف وتقرير 80/15/5 ← ختم
وتقديم ← موافقة كل مشرف ← اعتماد الإدارة ← نشر.

- **لا مسار حول السجل:** ``AgentRegistry.check_template`` عند الاختبار، ثم ``register`` و
  ``transition("deploy")`` عند النشر بصلاحيتيهما، فتبقى R1 إلى R3 والحصة والمشرف النشط و L0 كما هي.
  النشر كله أو لا شيء. المصنع يُنشئ وكلاء جدداً ولا يعدّل قائماً.
- **القرار بشري:** ``_human`` يرفض فاعل النظام قبل أي خطوة تغيّر، والقاعدة تلزم مستخدماً حقيقياً.
  معتمد الإدارة ليس محرراً للمسودة ولا مشرفاً على عضو فيها (409 ``separation_of_duties``).
- **أي تعديل** يعيد المسودة إلى ``draft`` ويمحو تقريرها، والمختوم لا يُعدَّل إلا بعد رفضه.
- **النموذج** (``propose``) نص مقترح في مهمة طابور، يقبله إنسان أو يرفضه.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import replace
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID, uuid4

from app.agents.api import AgentNotFound, AgentRegistry, AgentRejected, Team, autonomy_names
from app.audit.api import Actor, append
from app.engines.api import EngineHub, v1_hub
from app.framework.api import (
    FrameworkNotFound,
    Grant,
    ReferenceRefused,
    effective_registry,
    governing,
    published,
    resolve,
)
from app.gap_engine.api import GapConflict, GapNotFound, GapService, confirmed_places
from app.organization.api import OrgService, current_graph
from app.policy.api import PermissionDenied, Resource, Subject, authorize, require
from app.shared.tenancy import Connection, tenant_scope
from app.studio import documents, dryrun, plan, record
from app.studio.approval import ApprovalSteps
from app.studio.base import StudioRejected, StudioSettings, utcnow, with_editor
from app.studio.blueprints import Blueprint, classify, load
from app.studio.jobs import ProposePayload, enqueue
from app.studio.people import PeopleSteps
from app.studio.proposal import (
    REFUSED_TEXT,
    Gate,
    Heartbeat,
    Proposer,
    adapted,
    gateway_ready,
    overlay,
    parse,
)
from app.studio.record import Build
from app.studio.spec import SOURCE as SPEC_SOURCE
from app.studio.spec import missing as unfilled
from app.studio.spec_steps import SpecSteps
from app.studio.study_steps import SOURCE as STUDY_SOURCE
from app.studio.study_steps import StudySteps, past_cases

ADVISOR_DOMAIN = "excellence"
EDITABLE = ("draft", "tested", "rejected")
Enqueue = Callable[[Connection, UUID, ProposePayload, datetime], UUID]


WAITING_AR = (
    "المقترح ينتظر النموذج اللغوي لأنه متوقف الآن، ويُستأنف وحده حين يعود."
    " يمكنك إكمال الميثاق يدوياً."
)


class StudioService(ApprovalSteps, SpecSteps, StudySteps, PeopleSteps):
    def __init__(
        self, registry: AgentRegistry, settings: StudioSettings, *,
        gaps: GapService | None = None, org: OrgService | None = None,
        blueprints: Mapping[str, Blueprint] | None = None, queue: Enqueue | None = None,
        proposer: Proposer | None = None, gate: Gate | None = None,
        clock: Callable[[], datetime] = utcnow, hub: EngineHub | None = None,
    ) -> None:  # fmt: skip
        self.registry, self.settings = registry, settings
        self.gaps, self.org, self.queue = gaps, org, queue
        self.proposer, self.gate, self._clock = proposer, gate, clock
        self.hub = hub or v1_hub(clock=clock)
        self.blueprints = dict(blueprints if blueprints is not None else load())

    # --- القراءة ---

    def reference(self, subject: Subject) -> dict[str, Any]:
        require(subject, "studio.read", self._resource(subject))
        return {
            "stages": [{"id": k, "name_ar": v} for k, v in documents.STAGES.items()],
            "autonomy": autonomy_names(),
            "domains": [{"id": b.id, "name_ar": b.domain.name_ar,
                         "has_team": b.domain.team is not None,
                         "subtasks": [t.model_dump() for t in b.domain.subtasks],
                         "references": plan.reference_docs([r.grant() for r in
                                                            b.domain.references]),
                         "skills": [] if b.domain.team is None else list(b.domain.team.micro),
                         "specialists": _specialists(b)}
                        for b in self.blueprints.values()],
            "case_decisions": documents.decision_options(),
        }  # fmt: skip

    def list_builds(
        self, conn: Connection, subject: Subject, limit: int = 50
    ) -> list[dict[str, Any]]:
        require(subject, "studio.read", self._resource(subject))
        self._contracts()
        with tenant_scope(conn, subject.tenant_id):
            return [self._view(conn, subject, b) for b in record.recent(conn, limit)]

    def get(self, conn: Connection, subject: Subject, build_id: UUID) -> dict[str, Any]:
        """``studio.read``، أو مشرف على عضو فيها بصلاحية ``studio.supervise`` على وحدته."""
        with tenant_scope(conn, subject.tenant_id):
            decision = authorize(subject, "studio.read", self._resource(subject, build_id))
            if not decision.allowed:
                try:
                    self._supervises(conn, subject, record.load(conn, build_id))
                except record.BuildNotFound as exc:
                    raise PermissionDenied(decision) from exc
            self._contracts()
            return self._view(conn, subject, record.load(conn, build_id))

    # --- مراجع الوكيل (T-119؛ Q-302) ---

    def agent_references(
        self, conn: Connection, subject: Subject, agent_id: UUID
    ) -> dict[str, Any]:
        """مراجع الوكيل المنشور كما خُتمت خطته، بطبعاتها السارية. وكيل بلا قائمة لا مرجع له."""
        require(subject, "studio.read", Resource("agent", subject.tenant_id, str(agent_id)))
        with tenant_scope(conn, subject.tenant_id):
            grants, registry = self._grants(conn, subject, agent_id), effective_registry(conn)
        rows = []
        for reference_id, purpose in ((g.reference_id, p) for g in grants
                                      for p in sorted(g.purposes)):  # fmt: skip
            try:
                rows.append(resolve(grants, reference_id, purpose, registry=registry))
            except ReferenceRefused as exc:  # سجل أحدث ضيّق المرجع بعد ختم الخطة
                rows.append({"reference_id": reference_id, "purpose": purpose, "code": exc.code,
                             "reason_ar": exc.message})  # fmt: skip
        return {"agent_id": str(agent_id), "references": rows}

    def agent_reference(
        self, conn: Connection, subject: Subject, agent_id: UUID, reference_id: str, purpose: str,
        page: int | None = None, edition: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """مرجع واحد لغرض واحد: معرّفه وطبعته وصفحته ورابط ناشره، أو رفض بسببه."""
        require(subject, "studio.read", Resource("agent", subject.tenant_id, str(agent_id)))
        with tenant_scope(conn, subject.tenant_id):
            grants, registry = self._grants(conn, subject, agent_id), effective_registry(conn)
        try:
            return resolve(grants, reference_id, purpose, page=page, edition=edition,
                           registry=registry)  # fmt: skip
        except ReferenceRefused as exc:
            raise StudioRejected(exc.code, exc.message, "forbidden") from exc

    def _grants(self, conn: Connection, subject: Subject, agent_id: UUID) -> list[Grant]:
        try:
            self.registry.deployed(conn, subject.tenant_id, agent_id)
        except AgentNotFound as exc:
            raise record.BuildNotFound("لا وكيل منشوراً بهذا المعرّف") from exc
        return grants_of(conn, agent_id)

    # --- البناء ---

    def create_from_goal(
        self, conn: Connection, subject: Subject, goal: str, supervisor_id: UUID, *,
        domain: str | None = None, subtasks: Sequence[str] | None = None, ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """جملة هدف ← مسودة. المجال من كلمات الهدف حتمياً، أو يختاره الإنسان إن التبس."""
        self._design(subject)
        goal = goal.strip()
        if domain is None:
            found = classify(goal, self.blueprints)
            if len(found) != 1:
                raise StudioRejected(
                    "domain_unclear",
                    "المجال غير واضح من الهدف؛ اختره من القائمة",
                    "invalid",
                    candidates=found or list(self.blueprints),
                )
            [domain] = found
        blueprint = self._blueprint(domain)
        body = {"goal_ar": goal, "framework": None, "facts": [], "deferred": [],
                "members": plan.goal_team(blueprint, goal)}  # fmt: skip
        return self._create(conn, subject, "goal", blueprint, body, subtasks, supervisor_id, ip)

    def create_advisor(
        self, conn: Connection, subject: Subject, framework_id: UUID, supervisor_id: UUID,
        ip: str | None = None, *, specialists: Sequence[str] = (),
    ) -> dict[str, Any]:  # fmt: skip
        """قالب الاستشاري المؤسسي من آخر تشغيل فجوات والهيكل، بصلاحيات المصمم نفسه.

        ``specialists``: متخصصون بالمهارات الاستشارية يطلبهم المصمم، ضمن سقف أعضاء الفرقة."""
        self._design(subject)
        blueprint = self._blueprint(ADVISOR_DOMAIN)
        extra = self._requested(blueprint, specialists)
        view, framework = self._gap_view(conn, subject, framework_id)
        with tenant_scope(conn, subject.tenant_id):
            nodes, guides = self._nodes(conn, framework_id), governing(conn, framework_id)
        snapshot = plan.GapSnapshot(confirmed_places(view), {
            n.code: n.criterion_key.rsplit(":", 1)[-1] for n in nodes}, view["practice_links"],
            self._practice_units(conn, subject))  # fmt: skip
        room = self.settings.max_members - len(extra)
        members, deferred = plan.advisor_team(blueprint, snapshot, room, guides)
        members += extra
        body = {
            "goal_ar": f"استشاري مؤسسي لإطار {framework['code']}", "framework": framework,
            "facts": self._facts(view, members), "members": members, "deferred": deferred,
        }  # fmt: skip
        return self._create(conn, subject, "institutional_advisor", blueprint, body, None,
                            supervisor_id, ip)  # fmt: skip

    def _gap_view(
        self, conn: Connection, subject: Subject, framework_id: UUID
    ) -> tuple[dict[str, Any], dict[str, Any]]:
        """آخر تشغيل فجوات كامل وحديث بصلاحية المصمم، والنسخة المنشورة التي قيس عليها."""
        if self.gaps is None or self.org is None:
            raise StudioRejected("unavailable", "الفجوات أو الهيكل غير مهيأ", "unavailable")
        try:
            view = self.gaps.latest(conn, subject, framework_id)
        except GapNotFound as exc:
            raise StudioRejected("no_gap_run", str(exc)) from exc
        except GapConflict as exc:
            raise StudioRejected(exc.code, exc.message) from exc
        if view["partial"]:
            require(subject, "gap.run", Resource("gap", subject.tenant_id))
            raise StudioRejected("partial_view", "يلزم نطاق المؤسسة كلها لقراءة الفجوات")
        if view["stale"]:
            raise StudioRejected(
                "gaps_stale", "؛ ".join(r["message_ar"] for r in view["stale_reasons"])
            )
        with tenant_scope(conn, subject.tenant_id):
            node = self._nodes(conn, framework_id)[0]
        return view, {"framework_id": str(framework_id), "version_id": str(node.version_id),
                      "code": node.framework_code, "gap_run_id": view["run_id"],
                      "gaps_computed_at": view["computed_at"]}  # fmt: skip

    def update(
        self, conn: Connection, subject: Subject, build_id: UUID, *,
        answers: Mapping[str, str] | None = None, decisions: Mapping[str, str] | None = None,
        subtasks: Sequence[str] | None = None, members: Sequence[Mapping[str, Any]] = (),
        adopt_recommended: bool = False, ip: str | None = None,
        spec: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """تعديل بشري: إجابات (أو اعتماد الموصى به لما لم يُجب عنه بضغطة)، وقرارات
        حالات كشفها التشغيل الجاف، ومهام، وحقول أعضاء (``skills`` و ``supervisor_user_id``
        و ``name_ar`` و ``goal_ar``، و ``references`` تضييقاً داخل قائمة القالب)."""
        self._design(subject)
        with tenant_scope(conn, subject.tenant_id):
            b = self._editable(conn, build_id)
            blueprint, body = self._respec(conn, subject, b, spec, members)
            b = replace(b, domain=blueprint.id)
            for key, value in (answers or {}).items():
                question = blueprint.question(key)
                if question is None or question.option(value) is None:
                    raise StudioRejected("unknown_answer", "سؤال أو خيار خارج القائمة", "invalid")
            for key, value in (decisions or {}).items():
                if key not in body["open_cases"] or value not in dryrun.DECISIONS:
                    raise StudioRejected("unknown_case", "القرار لحالة كشفها التشغيل الجاف وحدها",
                                         "invalid")  # fmt: skip
            adopted = {q.id: q.recommended for q in blueprint.domain.questions
                       if adopt_recommended and q.id not in body["answers"]}  # fmt: skip
            answers = {**adopted, **(answers or {})}
            body["answers"] = {**body["answers"], **answers}
            body["decisions"] = {**body["decisions"], **(decisions or {})}
            body["members"] = _merge(body["members"], members, body.get("reference_offers", {}))
            if subtasks is not None:
                body["subtasks"] = list(subtasks)
            changed = self._draft(b, body, blueprint, subject)
            details: dict[str, object] = {"answers": sorted(answers),
                                          "decisions": sorted(decisions or {}),
                                          "members": [m["key"] for m in members]}  # fmt: skip
            if b.source == SPEC_SOURCE:
                details |= {"spec_fields": sorted(spec or {}), **_spec_trace(changed)}
            return self._save(conn, subject, changed, "studio.build_updated", details, ip)

    # --- الفحوص والتشغيل الجاف ---

    def test(
        self, conn: Connection, subject: Subject, build_id: UUID, ip: str | None = None
    ) -> dict[str, Any]:
        """فحوص المحمّل لكل عضو ثم المحاكاة. رفض عضو يُدقَّق في السجل ويوقف كل شيء."""
        self._design(subject)
        with tenant_scope(conn, subject.tenant_id):
            b = self._editable(conn, build_id)
            self._spec_ready(conn, subject.tenant_id, b)
        blueprint = self._blueprint(b.domain)
        missing = [q.id for q in blueprint.domain.questions
                   if q.option(b.body["answers"].get(q.id, "")) is None]  # fmt: skip
        if missing:
            raise StudioRejected("questions_open", "أجب عن أسئلة السياسة قبل التشغيل الجاف",
                                 "invalid", questions=missing)  # fmt: skip
        if not b.body["members"]:
            raise StudioRejected(
                "no_approved_skills", "لا مهارات معتمدة لهذا المجال في الكتالوج بعد", "invalid"
            )
        teams = {m["key"]: self._check(conn, subject, b, m, ip) for m in b.body["members"]}
        facts = [dryrun.CriterionFact(**f) for f in b.body["facts"]]
        with tenant_scope(conn, subject.tenant_id):
            current = self._editable(conn, build_id)
            if (current.body, current.status) != (b.body, b.status):
                raise StudioRejected("changed", "تغيرت المسودة أثناء الفحص؛ أعد المحاولة")
            draft = self._draft(current, current.body, blueprint, subject)
            if b.status == "rejected":  # المرفوض يعود مسودة قبل أن يُختبر
                record.save(conn, draft)
            body = draft.body
            report = dryrun.simulate(blueprint, body["answers"], body["decisions"], teams,
                                     self.settings.targets, facts, past_cases(b))  # fmt: skip
            opened = sorted({*body["decisions"], *report["unresolved"]})
            tested = replace(draft, status="tested",
                             body={**body, "dry_run": report, "open_cases": opened})  # fmt: skip
            details = {"counts": report["counts"], "within_targets": report["within_targets"],
                       "unresolved": len(report["unresolved"])}  # fmt: skip
            return self._save(conn, subject, tested, "studio.dry_run_completed", details, ip)

    # --- مقترح النموذج ---

    def request_proposal(
        self, conn: Connection, subject: Subject, build_id: UUID, ip: str | None = None
    ) -> dict[str, Any]:
        """طلب جديد يحل محل سابقه: المهمة السابقة تُهمل قبل أن تستدعي نموذجاً."""
        self._design(subject)
        if not gateway_ready():
            raise StudioRejected("contract_pending", "نوع مهمة النموذج غير مضموم إلى العقد بعد")
        if self.queue is None:
            raise StudioRejected("unavailable", "طابور المقترحات غير مهيأ", "unavailable")
        with tenant_scope(conn, subject.tenant_id):
            b, now = self._editable(conn, build_id), self._clock()
            if b.source == SPEC_SOURCE:
                raise StudioRejected("spec_recorded_only", "مواصفة من مسار معتمد لا يكتبها نموذج")
            payload = ProposePayload(build_id=b.id, proposal_id=uuid4(),
                                     requested_by=subject.user_id, ip=ip)  # fmt: skip
            self.queue(conn, subject.tenant_id, payload, now)
            changed = replace(b, proposal=_proposal(payload.proposal_id, "queued"), updated_at=now)
            return self._save(conn, subject, changed, "studio.proposal_queued",
                              {"proposal_id": str(payload.proposal_id)}, ip)  # fmt: skip

    def run_proposal(
        self, conn: Connection, tenant_id: UUID, payload: ProposePayload, *,
        heartbeat: Heartbeat | None = None,
    ) -> str:  # fmt: skip
        """في العامل: نص النموذج ← مقترح ``pending_review`` أو فشل برمزه. لا يمس الميثاق."""
        if self.proposer is None or self.gate is None:
            raise StudioRejected("unavailable", "لا مقترح مهيأ في العامل", "unavailable")
        with tenant_scope(conn, tenant_id):
            b = record.load(conn, payload.build_id)
        if not _awaits(b, payload.proposal_id):
            return "discarded"
        blueprint = self._blueprint(b.domain)
        reply = self.proposer.propose(tenant_id, blueprint, b.body["charter"]["goal_ar"],
                                      heartbeat=heartbeat)  # fmt: skip
        if reply.status == "drafting_pending":
            return self._proposal_waits(conn, tenant_id, payload, reply.retry_after)
        value: dict[str, Any] | None = None
        code: str | None = reply.code or "refused"
        if reply.status == "generated" and reply.text is not None:
            value, code = parse(reply.text, blueprint)
            if value is not None:
                code = self.gate(tenant_id, _joined(value))
        ready = value is not None and code is None
        with tenant_scope(conn, tenant_id):
            if not close_proposal(conn, tenant_id, payload.build_id, payload.proposal_id,
                                  str(payload.requested_by), self._clock(),
                                  value if ready else None, code, reply.invocation_id):  # fmt: skip
                return "discarded"
        return "pending_review" if ready else str(code)

    def _proposal_waits(
        self, conn: Connection, tenant_id: UUID, payload: ProposePayload,
        retry_after: datetime | None,
    ) -> str:  # fmt: skip
        """النموذج متوقف: المقترح يبقى ``queued`` برسالته وموعده، ومهمة لاحقة تكمله (A8)."""
        now = self._clock()
        until = max(
            retry_after or now, now + timedelta(seconds=self.settings.pending_retry_seconds)
        )
        with tenant_scope(conn, tenant_id):
            b = record.load(conn, payload.build_id, for_update=True)
            if b.proposal is None or not _awaits(b, payload.proposal_id):
                return "discarded"
            proposal = {**b.proposal, "code": "drafting_pending", "message_ar": WAITING_AR,
                        "retry_at": documents.stamp(until)}  # fmt: skip
            record.save(conn, replace(b, proposal=proposal, updated_at=now))
            enqueue(conn, tenant_id, payload, now, until)
        return "waiting"

    def decide_proposal(
        self, conn: Connection, subject: Subject, build_id: UUID, accept: bool,
        ip: str | None = None, *, text: Mapping[str, Any] | None = None,
        proposal_id: UUID | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """``text``: نص المقترح بعد تعديل القارئ، بشروط نص النموذج نفسها. و ``proposal_id``: ما
        قرأه، فمقترح أحدث منه لا يُقبل به."""
        self._design(subject)
        with tenant_scope(conn, subject.tenant_id):
            b = self._editable(conn, build_id)
            if b.proposal is None or b.proposal["status"] != "pending_review":
                raise StudioRejected("no_proposal", "لا مقترح بانتظار قرارك")
            if proposal_id is not None and b.proposal["id"] != str(proposal_id):
                raise StudioRejected("proposal_changed", "وصل مقترح أحدث مما قرأته؛ اقرأه أولاً")
            status = "accepted" if accept else "rejected"
            taken = b.proposal["text"]
            if accept and text is not None:
                taken = self._adapted(subject, b, text)
            changed = replace(b, proposal={**b.proposal, "status": status},
                              updated_at=self._clock())  # fmt: skip
            if accept:
                body = {**b.body, "overlay": overlay(b.body["overlay"] or {}, taken),
                        "subtasks": taken["subtasks"]}  # fmt: skip
                changed = self._draft(changed, body, self._blueprint(b.domain), subject)
            return self._save(
                conn,
                subject,
                changed,
                "studio.proposal_decided",
                {"proposal_id": b.proposal["id"], "decision": status,
                 "edited": accept and taken != b.proposal["text"]},
                ip,
            )  # fmt: skip

    def _adapted(self, subject: Subject, b: Build, text: Mapping[str, Any]) -> dict[str, Any]:
        value, code = adapted(text, self._blueprint(b.domain))
        if value is not None and code is None:
            if self.gate is None:
                raise StudioRejected("unavailable", "بوابة النص غير مهيأة", "unavailable")
            code = self.gate(subject.tenant_id, _joined(value))
        if value is None or code is not None:
            code = code or "invalid_proposal"
            raise StudioRejected(code, REFUSED_TEXT[code], "invalid")
        return value

    # --- الداخل ---

    def _check(
        self, conn: Connection, subject: Subject, b: Build, member: Mapping[str, Any],
        ip: str | None,
    ) -> Team:  # fmt: skip
        try:
            return self.registry.check_template(
                conn, subject, self._template(b, member, "TMP-000"), ip
            )
        except AgentRejected as exc:
            raise StudioRejected(exc.code, f"{member['name_ar']}: {exc.message}", "invalid",
                                 member=member["key"], rule=exc.rule, skill=exc.skill,
                                 upgrade_tier=exc.upgrade_tier) from exc  # fmt: skip

    def _requested(self, blueprint: Blueprint, keys: Sequence[str]) -> list[dict[str, Any]]:
        team = blueprint.domain.team
        known = {} if team is None else {s.key: s for s in team.specialists}
        if team is None or not keys:
            return []
        if not documents.specialists_wired():
            raise StudioRejected("contract_pending", "متخصصو الاستشاري بانتظار ضم عقد الخطة")
        if set(keys) - set(known) or len(set(keys)) != len(keys):
            raise StudioRejected("unknown_specialist", "متخصص خارج قائمة المجال أو مكرر", "invalid",
                                 candidates=list(known))  # fmt: skip
        if len(keys) >= self.settings.max_members:
            raise StudioRejected("too_many_members", "المتخصصون المطلوبون فوق سقف أعضاء الفرقة",
                                 "invalid", limit=self.settings.max_members)  # fmt: skip
        return [plan.specialist_member(team, known[k]) for k in keys]

    def _create(
        self, conn: Connection, subject: Subject, source: str, blueprint: Blueprint,
        body: Mapping[str, Any], subtasks: Sequence[str] | None, supervisor_id: UUID | None,
        ip: str | None,
    ) -> dict[str, Any]:  # fmt: skip
        now = self._clock()
        offers = {m["key"]: m["references"] for m in body["members"]}
        full = {"answers": {}, "overlay": None, **body, "reference_offers": offers,
                "decisions": {}, "dry_run": None, "open_cases": [],
                "subtasks": None if subtasks is None else list(subtasks),
                "members": [m if supervisor_id is None
                            else {**m, "supervisor_user_id": str(supervisor_id)}
                            for m in body["members"]]}  # fmt: skip
        b = Build(uuid4(), source, blueprint.id, "draft", full, None, (subject.user_id,), 0, None,
                  subject.user_id, now, now)  # fmt: skip
        b = self._draft(b, full, blueprint, subject)
        with tenant_scope(conn, subject.tenant_id):
            record.insert(conn, subject.tenant_id, b)
            details: dict[str, object] = {
                "source": source, "domain": blueprint.id, "members": len(b.body["members"]),
                "deferred": len(b.body["deferred"])}  # fmt: skip
            if source == SPEC_SOURCE:
                record.link_spec(conn, subject.tenant_id, b.id, UUID(b.body["spec"]["decision_id"]))
                details |= _spec_trace(b)
            if source == STUDY_SOURCE:
                record.link_study(conn, subject.tenant_id, b.id, UUID(b.body["study"]["study_id"]))
                details |= {"study_id": b.body["study"]["study_id"]}
            self._audit(conn, subject, ip, "studio.build_created", b.id, details)
            return self._view(conn, subject, b)

    def _draft(
        self, b: Build, body: Mapping[str, Any], blueprint: Blueprint, subject: Subject
    ) -> Build:
        """مسودة بميثاقها المعاد بناؤه وبلا تقرير، والمحرر في قائمة المحررين."""
        titles = {c.id: c.title_ar for c in blueprint.cases}
        titles |= {f"criterion_{f['code']}": f"المعيار {f['code']}" for f in body["facts"]}
        titles |= {k: title for k, (title, _) in past_cases(replace(b, body=dict(body))).items()}
        decisions = {k: v for k, v in body["decisions"].items() if k in titles}
        body = {**body, "decisions": decisions}  # حالة حذفها إصدار أحدث من القالب تسقط معه
        try:
            charter = documents.charter(blueprint, body["goal_ar"], body["subtasks"],
                                        body["overlay"], body["answers"], body["decisions"],
                                        titles)  # fmt: skip
        except KeyError as exc:
            raise StudioRejected("unknown_subtask", "مهمة فرعية خارج قائمة المجال",
                                 "invalid") from exc  # fmt: skip
        return replace(b, status="draft", body={**body, "charter": charter, "dry_run": None},
                       seal=None, updated_at=self._clock(), submitted_by=None, submitted_at=None,
                       editors=with_editor(b.editors, subject.user_id))  # fmt: skip

    def _editable(self, conn: Connection, build_id: UUID) -> Build:
        b = record.load(conn, build_id, for_update=True)
        if b.status not in EDITABLE:
            raise StudioRejected("sealed", "الفرقة مختومة أو منشورة؛ لا تُعدَّل")
        return b

    @staticmethod
    def _nodes(conn: Connection, framework_id: UUID) -> list[Any]:
        try:
            return list(published(conn, framework_id))
        except FrameworkNotFound as exc:  # pragma: no cover - آخر تشغيل فجوات يثبت النشر
            raise StudioRejected("no_gap_run", str(exc)) from exc

    def _practice_units(self, conn: Connection, subject: Subject) -> dict[str, plan.UnitRef]:
        """الممارسة ← وحدتها النشطة (``org.read`` للمصمم؛ الوحدات غير النشطة خارج الرسم)."""
        if self.org is None:  # pragma: no cover - المستدعي فحصه
            return {}
        docs = self.org.graph(conn, subject)["units"]
        units = {u["code"]: plan.UnitRef(u["id"], u["code"], u["name_ar"]) for u in docs}
        with tenant_scope(conn, subject.tenant_id):
            graph = current_graph(conn, subject.tenant_id)
        owned = [(f"sop:{s.code}", s.unit_code) for s in graph.sops.values()]
        owned += [(f"mandate:{m.code}", m.unit_code) for m in graph.mandates.values()]
        return {p: units[c] for p, c in owned if c in units}

    @staticmethod
    def _facts(
        view: Mapping[str, Any], members: Sequence[Mapping[str, Any]]
    ) -> list[dict[str, Any]]:
        by_code = {c: m["key"] for m in members for c in m["criterion_codes"]}
        counts: dict[str, int] = {}
        for gap in confirmed_places(view):
            if gap["criterion_key"] is not None:
                code = gap["criterion_key"].rsplit(":", 1)[-1]
                counts[code] = counts.get(code, 0) + 1
        measured = set(view["coverage_summary"]["measured_codes"])  # بلا وزن ≠ غير مقاس
        return [{"code": c["code"], "measured": c["code"] in measured,
                 "gaps": counts.get(c["code"], 0),
                 "member": by_code.get(c["code"], members[0]["key"])}
                for c in view["coverage"]["criteria"]]  # fmt: skip


MEMBER_FIELDS = frozenset({"key", "skills", "supervisor_user_id", "name_ar", "goal_ar",
                           "references"})  # fmt: skip
"""ما يغيّره الإنسان في العضو؛ التسكين والمعايير وسبب الاستدعاء من البيانات، والنضج من السجل."""


def _merge(
    members: Sequence[Mapping[str, Any]], edits: Sequence[Mapping[str, Any]],
    offers: Mapping[str, Sequence[Mapping[str, Any]]],
) -> list[dict[str, Any]]:  # fmt: skip
    by_key = {e["key"]: e for e in edits}
    if set(by_key) - {m["key"] for m in members} or any(set(e) - MEMBER_FIELDS for e in edits):
        raise StudioRejected("unknown_member", "عضو أو حقل خارج الخطة", "invalid")
    out = []
    for m in members:
        edit: dict[str, Any] = {k: v if k in ("skills", "references") else str(v)
                for k, v in by_key.get(m["key"], {}).items()}  # fmt: skip
        if "references" in edit:
            edit["references"] = _narrowed(edit["references"], offers.get(m["key"], ()))
        out.append({**m, **edit})
    return out


def _narrowed(
    wanted: Sequence[Mapping[str, Any]], offer: Sequence[Mapping[str, Any]]
) -> list[dict[str, Any]]:
    """قائمة مراجع العضو تضيق ولا تتسع: ما ليس في قالبه لا يضيفه أحد هنا (Q-302)."""
    allowed = {o["reference_id"]: set(o["purposes"]) for o in offer}
    ids = [w["reference_id"] for w in wanted]
    outside = {w["reference_id"] for w in wanted
               if not w["purposes"]
               or set(w["purposes"]) - allowed.get(w["reference_id"], set())}  # fmt: skip
    if outside or len(set(ids)) != len(ids):
        raise StudioRejected(
            "reference_not_offered",
            "مرجع أو غرض خارج قائمة قالب العضو، أو مكرر؛ القائمة تضيق ولا تتسع",
            "invalid",
            references=sorted(outside),
        )
    return plan.reference_docs([Grant(w["reference_id"], frozenset(w["purposes"]))
                                for w in wanted])  # fmt: skip


def grants_of(conn: Connection, agent_id: UUID) -> list[Grant]:
    """مراجع الوكيل من خطته المختومة، داخل ``tenant_scope``. بلا خطة أو بلا قائمة ← لا مرجع."""
    member = record.member_of(conn, agent_id)
    return [Grant(r["reference_id"], frozenset(r["purposes"]))
            for r in (member or {}).get("references", ())]  # fmt: skip


def _specialists(blueprint: Blueprint) -> list[dict[str, Any]]:
    team = blueprint.domain.team
    if team is None:
        return []
    fields = ("key", "name_ar", "goal_ar", "skills", "references")
    return [{k: m[k] for k in fields}
            for m in (plan.specialist_member(team, s) for s in team.specialists)]  # fmt: skip


def _spec_trace(b: Build) -> dict[str, object]:
    """ما يربط حدث التدقيق بمصدر المسودة: معرّفات وأسماء حقول، بلا محتوى ولا اسم."""
    held = b.body["spec"]
    keys = ("decision_id", "decision_record_id", "procedure_id", "baseline_version", "step_no")
    return {**{k: held[k] for k in keys}, "missing": unfilled(held["fields"])}


def _awaits(b: Build, proposal_id: UUID) -> bool:
    return (b.status in EDITABLE and b.proposal is not None and b.proposal["status"] == "queued"
            and b.proposal["id"] == str(proposal_id))  # fmt: skip


def close_proposal(
    conn: Connection, tenant_id: UUID, build_id: UUID, proposal_id: UUID, requested_by: str,
    now: datetime, text: Mapping[str, Any] | None = None, code: str | None = None,
    invocation_id: UUID | None = None,
) -> bool:  # fmt: skip
    """نتيجة المقترح المنتظَر: ``pending_review`` بنصه أو ``failed`` برمزه، مُدققة. ``False`` إن حل
    محله طلب أحدث أو لم يعد منتظَراً. داخل معاملة المستأجر، ولا تحتاج خدمة المصنع."""
    b = record.load(conn, build_id, for_update=True)
    if not _awaits(b, proposal_id):
        return False
    ready = text is not None
    result = _proposal(proposal_id, "pending_review" if ready else "failed", text, code,
                       invocation_id)  # fmt: skip
    record.save(conn, replace(b, proposal=result, updated_at=now))
    append(conn, tenant_id=tenant_id, actor=Actor("system", "studio.proposer"),
           action="studio.proposal_ready" if ready else "studio.proposal_failed",
           resource_type="agent_build", resource_id=str(b.id),
           outcome="success" if ready else "failure", now=now,
           details={"proposal_id": str(proposal_id), "code": code, "requested_by": requested_by,
                    "invocation_id": result["invocation_id"]})  # fmt: skip
    return True


def _proposal(
    proposal_id: UUID, status: str, text: Mapping[str, Any] | None = None,
    code: str | None = None, invocation_id: UUID | None = None,
) -> dict[str, Any]:  # fmt: skip
    return {"id": str(proposal_id), "status": status, "text": None if text is None else dict(text),
            "code": code, "llm_assisted": True,
            "invocation_id": None if invocation_id is None else str(invocation_id)}  # fmt: skip


def _joined(value: Mapping[str, Any]) -> str:
    parts = [value["persona_ar"], *value["steps_ar"], *value["constraints_ar"],
             *value["failure_criteria_ar"]]  # fmt: skip
    return "\n".join(parts)
