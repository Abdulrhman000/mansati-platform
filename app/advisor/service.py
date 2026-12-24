"""خدمة الاستشاري (C23، T-115؛ DS-03.R011، DS-03.R014، DS-03.R017، DS-03.R018).

- ``proposals`` و ``proposal`` (``advisor.proposal.read``): الصندوق مقصوراً على نطاق القارئ.
- ``decide`` (``advisor.proposal.decide``): قبول أو رفض أو تأجيل بسبب، بيد إنسان. **القبول قرار مسجَّل
  لا ينفّذ شيئاً**، ولا مسار هنا إلى تشغيل وكيل أو ترقيته (Q-296 البند 1).
- ``lens`` و ``skills`` و ``run`` (``advisor.run``): جداول العدسة، وكتالوج المهارات الخمس، وتشغيل
  واحدة منها. ``micro`` على مورد الوحدة فتكفيه منحة إدارتها، و ``macro`` بنطاق المستأجر.

**الوكيل** اختياري في التشغيل: إن ذُكر فهو منشور، والمهارة في فريقه، والعدسة والوحدة عدسته ووحدته.
الصلاحية صلاحية الإنسان الطالب في الحالين، والوكيل يقصرها ولا يزيدها.

**المراجع** (T-119): للمهارة قائمتها (``config/references/skills.json``)، ومع وكيل ما تشترك فيه مع
قائمته المختومة وحدها. الاستشهاد خارجها يُرفض بسببه ويظهر في ``citations``، والحساب لا يتغير.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from functools import partial
from typing import Any
from uuid import UUID, uuid5

import psycopg

from app.advisor import record
from app.advisor.base import AdvisorRejected, AdvisorSettings, Ports
from app.advisor.documents import register_for, view, wired
from app.advisor.lens import Lens, LensView, metric_key
from app.advisor.record import ACTIVE, Decision, Draft, Proposal, ProposalNotFound
from app.advisor.skills import NAMES_AR, SKILLS, activate
from app.advisor.steps import Finding, Reference, SkillRun
from app.advisor.texts import title
from app.agents.api import AgentNotFound, LoadRejected, SkillManifest
from app.audit.api import Actor, append
from app.engines.api import EngineHub, canonical_json
from app.evidence.api import EvidenceNotFound
from app.framework.api import (
    FrameworkNotFound,
    NodeRef,
    common,
    effective_registry,
    published,
    resolve,
    skill_grants,
)
from app.gap_engine.api import gap_hub
from app.organization.api import unit_path
from app.policy.api import (
    Awaiting,
    Deciding,
    PermissionDenied,
    Resource,
    Subject,
    authorize,
    require,
)
from app.shared.tenancy import Connection, tenant_scope
from app.studio.api import grants_of

NAMESPACE = UUID("5b7a2c1e-0f64-5c3b-9a4d-7e1f2d3c4b55")
DECISIONS = ("accepted", "rejected", "deferred")
PERSONAL_READ = "org.personal.read"
AGENT_VIOLATIONS = ("skill_not_in_team", "outside_agent_lens")
"""خروج عن فريق الوكيل أو عدسته: يُرفض، ويُحسب في التزامه (C24، T-208)."""


def _utcnow() -> datetime:
    return datetime.now(UTC)


class AdvisorService:
    def __init__(
        self, ports: Ports, settings: AdvisorSettings, hub: EngineHub | None = None,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:  # fmt: skip
        self.ports, self.settings, self._clock = ports, settings, clock
        self.hub = hub or gap_hub(clock)

    # --- الصندوق ---

    def proposals(
        self, conn: Connection, subject: Subject, where: Mapping[str, str | UUID | None],
        limit: int = 50, offset: int = 0,
    ) -> dict[str, Any]:  # fmt: skip
        self._human(subject)
        self._reads_anything(subject)
        self._contracts()
        with tenant_scope(conn, subject.tenant_id):
            rights: dict[tuple[str | None, UUID | None], bool] = {}
            visible = []
            for p in record.search(conn, where):
                group = (p.criterion_key, p.unit_id)
                if group not in rights:
                    resource = self._resource(conn, subject, p)
                    rights[group] = authorize(subject, "advisor.proposal.read", resource).allowed
                if rights[group]:
                    visible.append(p)
            items = self._views(conn, subject, visible[offset : offset + limit])
        return {"total": len(visible), "limit": limit, "offset": offset, "items": items}

    def awaiting(self, conn: Connection, subject: Subject) -> Awaiting:
        """المقترحات المفتوحة والمؤجلة التي يبت فيها الفاعل (صندوق الاعتماد، T-211)."""
        self._human(subject)
        self._contracts()
        out, deciding = Awaiting(), Deciding(subject, "advisor.proposal.decide")
        with tenant_scope(conn, subject.tenant_id):
            for status in ACTIVE:
                for p in record.search(conn, {"status": status}):
                    verdict = deciding.verdict(
                        (p.criterion_key, p.unit_id), partial(self._resource, conn, subject, p)
                    )
                    out.add(verdict, partial(self._waiting_item, p))  # fmt: skip
        return out

    @staticmethod
    def _waiting_item(p: Proposal) -> dict[str, Any]:
        return {"id": str(p.id), "title_ar": title(p.kind, p.code), "severity": p.severity,
                "status": p.status, "since": p.created_at.isoformat(),
                "criterion_key": p.criterion_key}  # fmt: skip

    def proposal(self, conn: Connection, subject: Subject, proposal_id: UUID) -> dict[str, Any]:
        self._human(subject)
        self._reads_anything(subject)
        self._contracts()
        with tenant_scope(conn, subject.tenant_id):
            p = record.load(conn, proposal_id)
            require(subject, "advisor.proposal.read", self._resource(conn, subject, p))
            return self._views(conn, subject, [p])[0]

    def decide(
        self, conn: Connection, subject: Subject, proposal_id: UUID, decision: str, reason: str,
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        self._human(subject)
        self._contracts()
        reason = reason.strip()
        if decision not in DECISIONS or not 3 <= len(reason) <= 500:
            raise AdvisorRejected("invalid_decision", "القرار قبول أو رفض أو تأجيل، وبسبب مكتوب",
                                  "invalid")  # fmt: skip
        with tenant_scope(conn, subject.tenant_id):
            p = record.load(conn, proposal_id, lock=True)
            require(subject, "advisor.proposal.decide", self._resource(conn, subject, p))
            if p.status not in ACTIVE:
                raise AdvisorRejected("already_decided", "المقترح ليس بانتظار قرار",
                                      status=p.status)  # fmt: skip
            now = self._clock()
            d = Decision(p.id, decision, reason, subject.user_id, now)
            record.decide(conn, subject.tenant_id, d)
            self._audit(conn, subject, ip, "advisor.proposal_decided", "proposal", str(p.id),
                        {"decision": decision, "from": p.status, "kind": p.kind, "code": p.code,
                         "decision_record_id": str(p.decision_record_id)}, now)  # fmt: skip
            return self._views(conn, subject, [record.load(conn, p.id)])[0]

    # --- العدستان والمهارات ---

    def lens(
        self, conn: Connection, subject: Subject, lens: Lens, framework_id: UUID,
        unit_id: UUID | None = None, ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        self._human(subject)
        with tenant_scope(conn, subject.tenant_id):
            return self._view(conn, subject, lens, framework_id, unit_id, ip).document()

    def skills(
        self, conn: Connection, subject: Subject, unit_id: UUID | None = None
    ) -> list[dict[str, Any]]:
        """ملفات Manifest الخمسة وحدها: لا خطوات تُحمَّل ولا بيانات تُقرأ (DS-03.R017)."""
        self._human(subject)
        with tenant_scope(conn, subject.tenant_id):
            self._authorize_run(conn, subject, unit_id)
        out = []
        for skill_id in SKILLS:
            m = self._manifest(skill_id)
            out.append({"id": m.id, "version": m.version, "name_ar": NAMES_AR[m.id],
                        "kind": m.kind, "stage": m.stage, "engine_ref": m.engine_ref,
                        "activation": m.activation,
                        "references": [{"reference_id": g.reference_id,
                                        "purposes": sorted(g.purposes)}
                                       for g in skill_grants(m.id)]})  # fmt: skip
        return out

    def run(
        self, conn: Connection, subject: Subject, skill_id: str, lens: Lens, framework_id: UUID,
        *, unit_id: UUID | None = None, agent_id: UUID | None = None,
        references: Sequence[Mapping[str, str]] = (), ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        self._human(subject)
        try:
            with tenant_scope(conn, subject.tenant_id):
                return self._run(conn, subject, skill_id, lens, framework_id, unit_id, agent_id,
                                 references, ip)  # fmt: skip
        except AdvisorRejected as exc:
            if agent_id is not None and exc.code in AGENT_VIOLATIONS:  # يبقى أثره بعد التراجع
                with tenant_scope(conn, subject.tenant_id):
                    record.add_run(conn, subject.tenant_id, agent_id, skill_id, [exc.code], [],
                                   subject.user_id, self._clock(), refused=True)  # fmt: skip
            raise
        except psycopg.errors.UniqueViolation as exc:
            raise AdvisorRejected("concurrent_run", "تشغيل آخر للمهارة نفسها جارٍ؛ أعد المحاولة"
                                  ) from exc  # fmt: skip

    def _run(
        self, conn: Connection, subject: Subject, skill_id: str, lens: Lens, framework_id: UUID,
        unit_id: UUID | None, agent_id: UUID | None, references: Sequence[Mapping[str, str]],
        ip: str | None,
    ) -> dict[str, Any]:  # fmt: skip
        view = self._view(conn, subject, lens, framework_id, unit_id, ip)
        self._contracts()
        if skill_id not in SKILLS:
            raise AdvisorRejected("unknown_skill", "ليست من مهارات الاستشاري الخمس", "invalid")
        manifest = self._manifest(skill_id)
        self._entitled(subject, manifest)
        if agent_id is not None:
            self._agent(conn, subject, agent_id, manifest, view)
        cited = self._references(conn, subject, skill_id, references, view)
        allowed = skill_grants(skill_id)
        if agent_id is not None:
            allowed = common(allowed, grants_of(conn, agent_id))
        registry = effective_registry(conn)
        system = Subject.for_system(subject.tenant_id, subject.license_state)
        run = SkillRun(
            view, self.settings,
            compute=lambda e, i: self.hub.run(conn, system, e, i, triggered_by="user"),
            load=lambda i: self.hub.get(conn, system, i), references=cited,
            guide=lambda r, p, page: resolve(allowed, r, p, page=page, registry=registry),
        )  # fmt: skip
        activate(skill_id)(run)
        now = self._clock()
        shown = run.findings[: self.settings.max_findings]
        raised = [self._raise(conn, subject, skill_id, view, f, now) for f in shown]
        refused = [c for c in run.citations if c["status"] == "refused"]
        if agent_id is not None:
            record.add_run(conn, subject.tenant_id, agent_id, skill_id,
                           ["reference_refused"] if refused else [],
                           [i for i, new in raised if new], subject.user_id, now)  # fmt: skip
        details = {"skill_id": skill_id, "lens": lens, "framework_id": str(framework_id),
                   "unit_id": _str(unit_id), "agent_id": _str(agent_id),
                   "steps": {s.id: s.status for s in run.steps},
                   "references_refused": sorted(c["reference_id"] for c in refused),
                   "raised": sum(new for _, new in raised)}  # fmt: skip
        self._audit(conn, subject, ip, "advisor.skill_run", "skill", skill_id, details, now)
        return {
            "skill_id": skill_id, "version": manifest.version, "kind": manifest.kind,
            "lens": lens, "framework_id": str(framework_id), "unit_id": _str(unit_id),
            "agent_id": _str(agent_id), "computed_at": now.isoformat(),
            "steps": [s.document() for s in run.steps], "citations": run.citations,
            "proposals": [{"id": str(i), "new": new} for i, new in raised],
            "findings_not_raised": len(run.findings) - len(shown),
        }  # fmt: skip

    # --- داخلي ---

    def _raise(
        self, conn: Connection, subject: Subject, skill_id: str, view: LensView, f: Finding,
        now: datetime,
    ) -> tuple[UUID, bool]:  # fmt: skip
        """مقترح للنتيجة، أو المقترح السابق نفسه إن لم يتغير ما قامت عليه (ولو بُتّ فيه)."""
        place = (skill_id, view.lens, view.unit_id, view.framework_id, f.code, f.key)
        subject_id = uuid5(NAMESPACE, "|".join("-" if p is None else str(p) for p in place))
        basis = {"sources": [dict(s) for s in f.sources], "facts": [dict(x) for x in f.facts]}
        print_ = hashlib.sha256(
            canonical_json({**basis, "evidence": sorted(f.evidence_item_ids)})
        ).hexdigest()
        old = record.latest(conn, subject_id)
        if old is not None and old.detail.get("fingerprint") == print_:
            return old.id, False
        unit = view.unit_id if f.unit_id is None else UUID(f.unit_id)
        draft = Draft(
            subject_id=subject_id, kind="skill", code=f.code, lens=view.lens,
            decision_record_id=f.record.id, engine_id=f.record.engine_id,
            engine_version=f.record.engine_version, detail={**basis, "fingerprint": print_},
            evidence_item_ids=[UUID(i) for i in f.evidence_item_ids],
            framework_id=view.framework_id, criterion_key=f.criterion_key,
            node_code=f.node_code, unit_id=unit, skill_id=skill_id,
            requested_by=subject.user_id,
        )  # fmt: skip
        new = record.insert(conn, subject.tenant_id, draft, *register_for(view.lens), now,
                            replaces=record.active(conn, subject_id),
                            supersedes=None if old is None else old.id)  # fmt: skip
        return new, True

    def _view(
        self, conn: Connection, subject: Subject, lens: Lens, framework_id: UUID,
        unit_id: UUID | None, ip: str | None,
    ) -> LensView:  # fmt: skip
        if (lens == "micro") != (unit_id is not None):
            raise AdvisorRejected("lens_unit", "عدسة الوحدة تلزمها وحدة، والعابرة للوحدات بلا وحدة",
                                  "invalid")  # fmt: skip
        self._authorize_run(conn, subject, unit_id)
        nodes = self._nodes(conn, framework_id)
        return LensView(conn, subject, self.ports, lens, framework_id, nodes, unit_id, ip)

    @staticmethod
    def _authorize_run(conn: Connection, subject: Subject, unit_id: UUID | None) -> None:
        path = None if unit_id is None else unit_path(conn, unit_id)
        require(subject, "advisor.run",
                Resource("advisor", subject.tenant_id, _str(unit_id), unit_path=path))  # fmt: skip
        if unit_id is not None and path is None:
            raise ProposalNotFound("لا وحدة بهذا المعرّف")

    @staticmethod
    def _nodes(conn: Connection, framework_id: UUID) -> list[NodeRef]:
        try:
            return published(conn, framework_id)
        except FrameworkNotFound as exc:
            raise ProposalNotFound(str(exc)) from exc

    def _manifest(self, skill_id: str) -> SkillManifest:
        return self.ports.agents.catalog[skill_id]

    def _entitled(self, subject: Subject, manifest: SkillManifest) -> None:
        name = manifest.requires_capability
        decision = self.ports.capabilities.capability_check(subject.tenant_id, name)
        if not decision.allowed:
            raise AdvisorRejected(decision.reason, "القدرة اللازمة للمهارة غير مستحقة في الرخصة",
                                  "forbidden", upgrade_tier=decision.upgrade_tier)  # fmt: skip

    def _agent(
        self, conn: Connection, subject: Subject, agent_id: UUID, manifest: SkillManifest,
        view: LensView,
    ) -> None:  # fmt: skip
        try:
            agent, team = self.ports.agents.deployed(conn, subject.tenant_id, agent_id)
            team.activate(manifest.id, manifest.stage)
        except AgentNotFound as exc:
            raise ProposalNotFound("لا وكيل منشوراً بهذا المعرّف") from exc
        except LoadRejected as exc:
            raise AdvisorRejected("skill_not_in_team", "المهارة ليست من فريق الوكيل") from exc
        placed = (agent.placement or {}).get("organization_unit_id")
        if agent.lens != view.lens or (view.lens == "micro" and placed != str(view.unit_id)):
            raise AdvisorRejected("outside_agent_lens", "العدسة أو الوحدة خارج عدسة الوكيل ووحدته")

    def _references(
        self, conn: Connection, subject: Subject, skill_id: str,
        references: Sequence[Mapping[str, str]], view: LensView,
    ) -> dict[str, list[Reference]]:  # fmt: skip
        """كل مرجع سلسلة **معتمدة حالية** يقرؤها الطالب، بوحدة قياس المؤشر واتجاهه."""
        if not references:
            return {}
        if skill_id != "excellence.benchmarking":
            raise AdvisorRejected("references_not_used",
                                  "المرجع الخارجي لمهارة المقارنات وحدها", "invalid")  # fmt: skip
        wanted = [UUID(r["reference_series_id"]) for r in references]
        try:
            found = self.ports.evidence.series_batch(conn, subject, wanted)
        except EvidenceNotFound as exc:
            raise AdvisorRejected("reference_unknown", "سلسلة المقارنة غير موجودة في سجل الأدلة",
                                  "invalid") from exc  # fmt: skip
        kpis = {k["series_id"]: k for k in view.table("kpis").rows}
        out: dict[str, list[Reference]] = {}
        for r in references:
            entry, kpi = found[r["reference_series_id"]], kpis.get(r["series_id"])
            if not entry["counted"]:
                raise AdvisorRejected("reference_not_approved", "سلسلة المقارنة بلا دليل معتمد",
                                      "invalid")  # fmt: skip
            doc = entry["series"]
            if kpi is None or r["series_id"] == r["reference_series_id"] or (
                    metric_key("", doc["unit"], doc["direction"])
                    != metric_key("", kpi["measure"], kpi["direction"])):  # fmt: skip
                raise AdvisorRejected(
                    "reference_mismatch", "المؤشر خارج العدسة، أو وحدة قياسه أو اتجاهه مختلف",
                    "invalid")  # fmt: skip
            ref = Reference(r["reference_series_id"], "leading" if r["kind"] == "leading"
                            else "competitive", doc, entry["evidence_id"])  # fmt: skip
            out.setdefault(r["series_id"], []).append(ref)
        return out

    def _views(
        self, conn: Connection, subject: Subject, proposals: Sequence[Proposal]
    ) -> list[dict[str, Any]]:
        history = record.decisions(conn, [p.id for p in proposals])
        present = record.presence(conn, [p.subject_id for p in proposals])
        personal = Resource("person", subject.tenant_id)
        unmask = authorize(subject, PERSONAL_READ, personal).allowed
        out = []
        for p in proposals:
            shown, current, changed = present.get(p.subject_id, (None, None, None))
            out.append(view(subject.tenant_id, p, history[p.id], present=shown,
                            reader=subject.user_id, unmask=unmask,
                            changed_in=changed if current == p.id else None))  # fmt: skip
        return out

    @staticmethod
    def _resource(conn: Connection, subject: Subject, p: Proposal) -> Resource:
        path = None if p.unit_id is None else unit_path(conn, p.unit_id)
        return Resource("proposal", subject.tenant_id, str(p.id), criterion_id=p.criterion_key,
                        unit_path=path)  # fmt: skip

    @staticmethod
    def _reads_anything(subject: Subject) -> None:
        """بلا أي منحة تقرأ المقترحات ← 403 قبل أي وجود أو عقد، لا قائمة فارغة."""
        tenant = Resource("proposal", subject.tenant_id)
        decision = authorize(subject, "advisor.proposal.read", tenant)
        scopes = [Resource("proposal", subject.tenant_id, criterion_id=g.scope.id,
                           unit_path=(g.scope.id,)) for g in subject.grants]  # fmt: skip
        if not decision.allowed and not any(
            authorize(subject, "advisor.proposal.read", s).allowed for s in scopes
        ):
            raise PermissionDenied(decision)

    @staticmethod
    def _human(subject: Subject) -> None:
        if subject.system:
            raise AdvisorRejected("human_only", "المقترح يقرره إنسان؛ فاعل النظام يرفع ولا يبت",
                                  "forbidden")  # fmt: skip

    @staticmethod
    def _contracts() -> None:
        if not wired():
            raise AdvisorRejected("contract_pending", "عقد المقترح لم يُضم بعد")

    @staticmethod
    def _audit(
        conn: Connection, subject: Subject, ip: str | None, action: str, resource: str,
        resource_id: str, details: Mapping[str, object], now: datetime,
    ) -> None:  # fmt: skip
        append(conn, tenant_id=subject.tenant_id, action=action, resource_type=resource,
               actor=Actor(type="user", id=str(subject.user_id), ip=ip),
               resource_id=resource_id, details=details, now=now)  # fmt: skip


def _str(value: UUID | None) -> str | None:
    return None if value is None else str(value)
