"""خدمة محرك الفجوات (C5، T-108؛ DS-03.R026، DS-06.R007، DS-01.R008).

- ``run`` (``gap.run`` بنطاق المستأجر): ``coverage.weighted`` ثم ``gap.detect`` على لقطة الإطار كله،
  بسجلي قرار في معاملة واحدة. السياق يصرّح للمستخدم ثم يشغّل المحركين بفاعل النظام (Q-80). وثائق
  المؤشرات تُقرأ من سجل الأدلة بصلاحية المستخدم نفسه (``evidence.read``). ومعه الإنذار المبكر
  (``kpi.early_warning``) وحدث ``gap.run_completed`` لرادار الفجوات في C23 (T-115).
- ``latest`` (``gap.read``): آخر تشغيل. كل قارئ يرى فجوات معاييره؛ وفجوات الإطار كله (ممارسة غير
  مربوطة) والتغطية الكلية لمنحة المستأجر وحدها.
  ``coverage_summary`` عدد المغطى وغير المغطى. ``stale`` إن نُشرت نسخة أحدث بعد التشغيل، و
  ``suspension`` تفسير الهبوط بسبب دليل ينتظر المراجعة (``app.gap_engine.suspension``، Q-298).
- ``link`` و ``unlink`` (``gap.link`` على معيار البند): ربط إنسان لإجراء أو اختصاص ببند.

كل وثيقة تُخرَج يُتحقق منها بعقدها. قبل ضم العقدين المقترحين: 409 ``contract_pending``.
التدقيق خلف العقد (``audit_wired``): ``gap.detected`` و ``gap.practice_linked`` و
``gap.practice_unlinked``.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID, uuid4

from app.audit.api import Actor, append, publish_event
from app.engines.api import DecisionRecord, EngineHub, coverage_inputs, v1_hub
from app.evidence.api import EvidenceIndex, EvidenceService
from app.framework.api import FrameworkNotFound, NodeRef, published
from app.gap_engine.documents import coverage_document, coverage_summary, gap_documents, wired
from app.gap_engine.engine import GapDetect
from app.gap_engine.events import RUN_COMPLETED_EVENT, GapRunCompleted
from app.gap_engine.sources import gap_inputs, live_kpis, own_evidence
from app.gap_engine.suspension import explain
from app.gap_engine.watch import ENGINE as WATCH
from app.gap_engine.watch import KpiEarlyWarning, watched
from app.organization.api import current_graph
from app.policy.api import PermissionDenied, Resource, Subject, authorize, require
from app.shared.config import Setting, load_defaults
from app.shared.contracts import load_schema, validate
from app.shared.tenancy import Connection, tenant_scope

RESOURCE = "gap"
_LATEST = (
    "SELECT id, version_id, coverage_record_id, coverage_with_suspended_record_id, gap_record_id,"
    " computed_at FROM gap_engine.runs"
    " WHERE framework_id = %(framework)s"
    " AND (%(run)s::uuid IS NULL OR id = %(run)s) ORDER BY computed_at DESC, id DESC LIMIT 1"
)


class GapNotFound(LookupError):  # noqa: N818 - اسم الحالة
    """لا إطار منشوراً أو لا تشغيل أو لا بند أو ممارسة بهذا المعرّف للمستأجر."""


class GapConflict(Exception):  # noqa: N818 - اسم الحالة
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


class ClaimSource(Protocol):
    """ادعاءات بنود الإطار من سجل الادعاء (T-111، Q-291 البند 4)؛ ``conn`` داخل ``tenant_scope``."""

    def claims(
        self, conn: Connection, framework_id: UUID, codes: Collection[str]
    ) -> Sequence[Mapping[str, Any]]:
        """``claim_key`` و ``node_code`` و ``evidence_item_ids`` و ``scope_unit_ids``."""
        ...


@dataclass(frozen=True)
class GapSettings:
    trend_periods: int

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> GapSettings:
        s = load_defaults() if settings is None else settings
        return cls(int(s["gap_engine.effectiveness.periods"].value))


def audit_wired(action: str) -> bool:
    """هل يضم عقد ``audit-event`` الإجراء؟ لا كتابة لإجراء خارج العقد."""
    return action in load_schema("audit-event")["properties"]["action"]["enum"]


def gap_hub(clock: Callable[[], datetime] | None = None) -> EngineHub:
    """محركات V1.0 ومعها ``gap.detect`` و ``kpi.early_warning`` (في سياقهما، فلا يستورد
    مركز المحركات سياقاً فوقه)."""
    hub = v1_hub(clock=clock)
    hub.register(GapDetect())
    hub.register(KpiEarlyWarning())
    return hub


def _utcnow() -> datetime:
    return datetime.now(UTC)


class GapService:
    def __init__(
        self, evidence: EvidenceService, settings: GapSettings, hub: EngineHub | None = None,
        clock: Callable[[], datetime] = _utcnow, claims: ClaimSource | None = None,
    ) -> None:  # fmt: skip
        """``claims``: سجل الادعاء؛ بلا مصدر لا فجوات ادعاء (لا مسار API يقبلها من المستدعي)."""
        self.evidence, self.settings, self._clock = evidence, settings, clock
        self.hub = hub or gap_hub(clock)
        self._claims = claims

    def run(
        self, conn: Connection, subject: Subject, framework_id: UUID, *,
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        require(subject, "gap.run", self._resource(subject))
        self._contracts()
        self.evidence.ensure_conflicts(conn, subject.tenant_id)
        system = Subject.for_system(subject.tenant_id, subject.license_state)
        with tenant_scope(conn, subject.tenant_id):
            nodes = self._nodes(conn, framework_id)
            whole = EvidenceIndex.load(conn, self.evidence.settings.index)
            index = own_evidence(whole, nodes[0].framework_code)
            coverage = self.hub.run(conn, system, "coverage.weighted",
                                    coverage_inputs(index, nodes), triggered_by="user")  # fmt: skip
            suspended = index.suspended()
            counterfactual = self.hub.run(
                conn, system, "coverage.weighted", coverage_inputs(index.with_suspended(), nodes),
                triggered_by="user",
            ) if suspended else None  # fmt: skip
            live = live_kpis(index)
            series = self.evidence.series_batch(conn, subject, [UUID(s) for s in live.values()])
            kpis = {i: series[s]["series"] for i, s in live.items()}
            claims = () if self._claims is None else self._claims.claims(
                conn, framework_id, [n.code for n in nodes])  # fmt: skip
            inputs = gap_inputs(
                nodes, coverage.output, index, kpis=kpis,
                graph=current_graph(conn, subject.tenant_id),
                links=self._links(conn, framework_id), claims=claims,
                trend_periods=self.settings.trend_periods, review=self._review(conn, subject),
                with_suspended=None if counterfactual is None else counterfactual.output,
            )  # fmt: skip
            gaps = self.hub.run(conn, system, "gap.detect", inputs, triggered_by="user")
            run_id, now, count = uuid4(), self._clock(), len(gaps.output["gaps"])
            conn.execute(
                "INSERT INTO gap_engine.runs (tenant_id, id, framework_id, version_id,"
                " coverage_record_id, coverage_with_suspended_record_id, gap_record_id, gaps,"
                " computed_by, computed_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (subject.tenant_id, run_id, framework_id, nodes[0].version_id, coverage.id,
                 None if counterfactual is None else counterfactual.id, gaps.id, count,
                 subject.user_id, now),
            )  # fmt: skip
            details = {"framework_id": str(framework_id), "gaps": count,
                       "by_type": gaps.output["by_type"], "coverage_record_id": str(coverage.id),
                       "gap_record_id": str(gaps.id), "suspended": len(suspended)}  # fmt: skip
            self._audit(conn, subject, ip, "gap.detected", str(run_id), details, now)
            self._announce(conn, subject, framework_id, nodes, run_id, gaps,
                           self._watch(conn, system, index, kpis, nodes), now)  # fmt: skip
            return self._view(conn, subject, framework_id, nodes, run_id)

    def latest(self, conn: Connection, subject: Subject, framework_id: UUID) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            return self._view(conn, subject, framework_id, self._nodes(conn, framework_id))

    def link(
        self, conn: Connection, subject: Subject, framework_id: UUID, practice: str,
        node_code: str, ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        with tenant_scope(conn, subject.tenant_id):
            self._linkable(conn, subject, framework_id, node_code)
            graph = current_graph(conn, subject.tenant_id)
            known = {f"sop:{c}" for c in graph.sops} | {f"mandate:{c}" for c in graph.mandates}
            if practice not in known:
                raise GapNotFound("لا إجراء ولا اختصاص بهذا الرمز في الهيكل")
            now = self._clock()
            added = conn.execute(
                "INSERT INTO gap_engine.practice_links (tenant_id, framework_id, practice,"
                " node_code, linked_by, linked_at) VALUES (%s, %s, %s, %s, %s, %s)"
                " ON CONFLICT DO NOTHING",
                (subject.tenant_id, framework_id, practice, node_code, subject.user_id, now),
            ).rowcount
            if added:
                self._audit(conn, subject, ip, "gap.practice_linked", practice,
                            {"framework_id": str(framework_id), "node_code": node_code},
                            now)  # fmt: skip
        return {"practice": practice, "node_code": node_code, "created": bool(added)}

    def unlink(
        self, conn: Connection, subject: Subject, framework_id: UUID, practice: str,
        node_code: str, ip: str | None = None,
    ) -> None:  # fmt: skip
        with tenant_scope(conn, subject.tenant_id):
            self._linkable(conn, subject, framework_id, node_code)
            gone = conn.execute(
                "DELETE FROM gap_engine.practice_links WHERE framework_id = %s AND practice = %s"
                " AND node_code = %s", (framework_id, practice, node_code),
            ).rowcount  # fmt: skip
            if not gone:
                raise GapNotFound("لا ربط بهذه الممارسة على هذا البند")
            self._audit(conn, subject, ip, "gap.practice_unlinked", practice,
                        {"framework_id": str(framework_id), "node_code": node_code},
                        self._clock())  # fmt: skip

    # --- داخلي ---

    def _watch(
        self, conn: Connection, system: Subject, index: EvidenceIndex,
        kpis: Mapping[str, Mapping[str, Any]], nodes: Sequence[NodeRef],
    ) -> DecisionRecord | None:  # fmt: skip
        """الإنذار المبكر على وثائق المؤشرات نفسها التي قرأها الطالب (Q-297، T-115)."""
        rows = watched(index, kpis, nodes)
        if not any(r["target"] is not None for r in rows):
            return None
        inputs = {"kpis": rows, "trend_periods": self.settings.trend_periods}
        return self.hub.run(conn, system, WATCH, inputs, triggered_by="user")

    @staticmethod
    def _announce(
        conn: Connection, subject: Subject, framework_id: UUID, nodes: Sequence[NodeRef],
        run_id: UUID, gaps: DecisionRecord, watch: DecisionRecord | None, now: datetime,
    ) -> None:  # fmt: skip
        event = GapRunCompleted(
            framework_id=str(framework_id), version_id=str(nodes[0].version_id),
            run_id=str(run_id), gap_record_id=str(gaps.id),
            watch_record_id=None if watch is None else str(watch.id),
            gaps=len(gaps.output["gaps"]),
            warnings=0 if watch is None else len(watch.output["warnings"]),
        )  # fmt: skip
        publish_event(conn, subject.tenant_id, RUN_COMPLETED_EVENT, event,
                      aggregate=("gap_run", str(framework_id)),
                      actor=Actor(type="user", id=str(subject.user_id)), now=now)  # fmt: skip

    def _view(
        self, conn: Connection, subject: Subject, framework_id: UUID, nodes: Sequence[NodeRef],
        run_id: UUID | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """``run_id`` أو آخر تشغيل، كما يراه الفاعل: الصلاحية قبل أي وجود أو عقد."""
        tenant = authorize(subject, "gap.read", self._resource(subject))
        keys = sorted({n.criterion_key for n in nodes})
        mine = None if tenant.allowed else {
            k for k in keys if authorize(subject, "gap.read", self._resource(subject, k)).allowed
        }  # fmt: skip
        if mine is not None and not mine:
            raise PermissionDenied(tenant)
        self._contracts()
        row = conn.execute(_LATEST, {"framework": framework_id, "run": run_id}).fetchone()
        if row is None:
            raise GapNotFound("لم يُشغَّل محرك الفجوات على هذا الإطار بعد")
        run_id, version_id, coverage_id, counterfactual_id, gap_id, computed_at = row
        system = Subject.for_system(subject.tenant_id, subject.license_state)
        coverage = self.hub.get(conn, system, coverage_id)
        record = self.hub.get(conn, system, gap_id)
        counterfactual = None if counterfactual_id is None else self.hub.get(
            conn, system, counterfactual_id)  # fmt: skip
        result = coverage_document(run_id, coverage, record, mine)
        gaps = gap_documents(record, mine)
        validate("coverage-result", result)
        for gap in gaps:
            validate("gap", gap)
        seen = {n.code for n in nodes if mine is None or n.criterion_key in mine}
        links = [{"practice": p, "node_code": c}
                 for p, c in self._links(conn, framework_id)
                 if mine is None or c in seen]  # fmt: skip
        suspension = explain(
            coverage, counterfactual, record, *self.evidence.suspended(conn, subject, framework_id),
            mine,
        )  # fmt: skip
        return {"run_id": str(run_id), "framework_id": str(framework_id),
                "computed_at": computed_at.isoformat(),
                "stale": version_id != nodes[0].version_id, "partial": mine is not None,
                "coverage": result, "coverage_summary": coverage_summary(record, mine),
                "gaps": gaps, "practice_links": links,
                "suspension": suspension}  # fmt: skip

    def _linkable(
        self, conn: Connection, subject: Subject, framework_id: UUID, node_code: str
    ) -> None:
        node = next((n for n in self._nodes(conn, framework_id) if n.code == node_code), None)
        if node is None:
            require(subject, "gap.link", self._resource(subject))
            raise GapNotFound("لا بند بهذا الرمز في النسخة المنشورة")
        require(subject, "gap.link", self._resource(subject, node.criterion_key))

    @staticmethod
    def _nodes(conn: Connection, framework_id: UUID) -> list[NodeRef]:
        try:
            nodes = published(conn, framework_id)
        except FrameworkNotFound as exc:
            raise GapNotFound(str(exc)) from exc
        if not nodes:  # pragma: no cover - النشر يرفض نسخة بلا بنود
            raise GapNotFound("النسخة المنشورة بلا بنود")
        return nodes

    def _review(self, conn: Connection, subject: Subject) -> dict[str, list[str]]:
        """أعلام المراجعة المفتوحة من سجل الأدلة بصلاحية الفاعل، بلا فك ولا قراءة شخصية."""
        return self.evidence.review_flags(conn, subject)

    @staticmethod
    def _links(conn: Connection, framework_id: UUID) -> list[tuple[str, str]]:
        rows = conn.execute(
            "SELECT practice, node_code FROM gap_engine.practice_links WHERE framework_id = %s"
            " ORDER BY practice, node_code", (framework_id,),
        )  # fmt: skip
        return [(r[0], r[1]) for r in rows.fetchall()]

    @staticmethod
    def _contracts() -> None:
        if not wired():
            raise GapConflict("contract_pending",
                              "عقدا الفجوة ونتيجة التغطية بانتظار الاعتماد")  # fmt: skip

    @staticmethod
    def _resource(subject: Subject, key: str | None = None) -> Resource:
        return Resource(RESOURCE, subject.tenant_id, criterion_id=key)

    @staticmethod
    def _audit(
        conn: Connection, subject: Subject, ip: str | None, action: str, resource_id: str,
        details: Mapping[str, object], now: datetime,
    ) -> None:  # fmt: skip
        if audit_wired(action):
            append(conn, tenant_id=subject.tenant_id,
                   actor=Actor(type="user", id=str(subject.user_id), ip=ip), action=action,
                   resource_type=RESOURCE, resource_id=resource_id, details=details,
                   now=now)  # fmt: skip
