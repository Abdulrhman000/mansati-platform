"""خدمة محرك الفجوات (C5، T-108؛ DS-03.R026، DS-06.R007، DS-01.R008).

- ``run`` (``gap.run`` بنطاق المستأجر): ``coverage.weighted`` ثم ``gap.detect`` على لقطة الإطار كله،
  بسجلي قرار في معاملة واحدة. السياق يصرّح للمستخدم ثم يشغّل المحركين بفاعل النظام (Q-80). وثائق
  المؤشرات تُقرأ من سجل الأدلة بصلاحية المستخدم نفسه (``evidence.read``). ومعه الإنذار المبكر
  (``kpi.early_warning``) وحدث ``gap.run_completed`` لرادار الفجوات في C23 (T-115).
- ``latest`` (``gap.read``): آخر تشغيل. كل قارئ يرى فجوات معاييره، ومنحة الإدارة فجوات وحدتها
  (``app.gap_engine.scope``)؛ وفجوات الإطار كله (ممارسة غير مربوطة) والتغطية الكلية لمنحة المستأجر.
  ``coverage_summary`` عدد المغطى وغير المغطى. ``stale`` إن نُشرت نسخة أحدث بعد التشغيل، أو تغيّر
  اختصاص الجهة فتغيّر إلزام الإطار (T-119-cont)، أو تغيّر ما يُحتسب من الأدلة في نطاق القارئ
  (T-117)، بأسبابه في ``stale_reasons``. و
  ``suspension`` تفسير الهبوط بسبب دليل ينتظر المراجعة (``app.gap_engine.suspension``، Q-298).
- ``link`` و ``unlink`` (``gap.link`` على معيار البند): ربط إنسان لإجراء أو اختصاص ببند، ومنه تأكيد
  بند مقترح؛ و ``reject`` يرفض الاقتراح فلا يعود (T-108-cont2).
- ``assess`` (``gap.link`` على معيار دليل المؤشر): حكم إنسان على جانب من فاعلية مؤشر لا يُستنتج من
  السجل. يدخل مراجعة المؤشر (``kpi.effectiveness``) في التشغيل التالي، ولا يغيّر فجوة.

كل وثيقة تُخرَج يُتحقق منها بعقدها. قبل ضم العقدين المقترحين: 409 ``contract_pending``.
التدقيق خلف العقد (``audit_wired``): ``gap.detected`` و ``gap.practice_linked`` و
``gap.practice_unlinked`` و ``gap.practice_rejected`` و ``gap.kpi_assessed``.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID, uuid4

from app.audit.api import Actor, append, publish_event
from app.engines.api import DecisionRecord, EngineHub, coverage_inputs, v1_hub
from app.evidence.api import (
    EvidenceIndex,
    EvidenceService,
    agreed_definitions,
    counting,
    holds_frequency,
)
from app.framework.api import (
    FrameworkNotFound,
    NodeRef,
    default_registry,
    enforceable,
    entity_document,
    published,
)
from app.gap_engine import assessments
from app.gap_engine.candidates import suggest
from app.gap_engine.documents import (
    coverage_document,
    coverage_summary,
    gap_documents,
    kpi_documents,
    suggestion_documents,
    wired,
)
from app.gap_engine.effectiveness import ENGINE as REVIEW
from app.gap_engine.effectiveness import NEEDS_EVIDENCE, KpiEffectiveness, review_inputs
from app.gap_engine.engine import GapDetect
from app.gap_engine.events import RUN_COMPLETED_EVENT, GapRunCompleted
from app.gap_engine.review_texts import ORDER, OUTSIDE_UNIT
from app.gap_engine.scope import Reader
from app.gap_engine.sources import gap_inputs, live_kpis, own_evidence
from app.gap_engine.suspension import explain
from app.gap_engine.watch import ENGINE as WATCH
from app.gap_engine.watch import KpiEarlyWarning, watched
from app.identity.api import entity_jurisdiction
from app.organization.api import Graph, current_graph, unit_ids, unit_path
from app.policy.api import Resource, Subject, authorize, require
from app.shared.config import Setting, load_defaults
from app.shared.contracts import load_schema, validate
from app.shared.tenancy import Connection, tenant_scope

RESOURCE = "gap"
STALE_AR = {
    "framework_version": "نُشرت نسخة أحدث من الإطار؛ أعد تشغيل الفجوات",
    "entity_jurisdiction": "تغيّر اختصاص الجهة فتغيّر ما يُعد مخالفة؛ أعد تشغيل الفجوات",
    "evidence_changed": "تغيّر ما يُحتسب من الأدلة بعد هذا التشغيل: اعتُمد دليل أو حل محله بديل، أو"
    " أُوقف احتسابه أو عاد، أو فُتح تعارض أرقام أو حُسم؛ أعد تشغيل الفجوات",
}
_LATEST = (
    "SELECT id, version_id, coverage_record_id, coverage_with_suspended_record_id, gap_record_id,"
    " kpi_review_record_id, entity_jurisdiction, computed_at FROM gap_engine.runs"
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
    max_candidates: int

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> GapSettings:
        s = load_defaults() if settings is None else settings
        return cls(int(s["gap_engine.effectiveness.periods"].value),
                   int(s["gap_engine.candidates.max_nodes"].value))  # fmt: skip


def audit_wired(action: str) -> bool:
    """هل يضم عقد ``audit-event`` الإجراء؟ لا كتابة لإجراء خارج العقد."""
    return action in load_schema("audit-event")["properties"]["action"]["enum"]


def gap_hub(clock: Callable[[], datetime] | None = None) -> EngineHub:
    """محركات V1.0 ومعها ``gap.detect`` و ``kpi.early_warning`` و ``kpi.effectiveness`` (في سياقها،
    فلا يستورد مركز المحركات سياقاً فوقه)."""
    hub = v1_hub(clock=clock)
    hub.register(GapDetect())
    hub.register(KpiEarlyWarning())
    hub.register(KpiEffectiveness())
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
            graph, links = current_graph(conn, subject.tenant_id), self._links(conn, framework_id)
            entity, agreed = entity_jurisdiction(conn, subject.tenant_id), agreed_definitions(conn)
            suggested = suggest(graph, nodes, links, assessments.rejections(conn, framework_id),
                                self.settings.max_candidates)  # fmt: skip
            inputs = gap_inputs(
                nodes, coverage.output, index, kpis=kpis, graph=graph, links=links,
                suggested=suggested, units=unit_ids(conn), claims=claims,
                entity=entity, agreed=agreed, trend_periods=self.settings.trend_periods,
                review=self._review(conn, subject),
                with_suspended=None if counterfactual is None else counterfactual.output,
            )  # fmt: skip
            gaps = self.hub.run(conn, system, "gap.detect", inputs, triggered_by="user")
            reviewed = review_inputs(
                whole, kpis, nodes, assessments.current(conn, framework_id),
                self.settings.trend_periods, agreed, holds_frequency(),
            )  # fmt: skip
            review = None if reviewed is None else self.hub.run(
                conn, system, REVIEW, reviewed, triggered_by="user")  # fmt: skip
            run_id, now, count = uuid4(), self._clock(), len(gaps.output["gaps"])
            conn.execute(
                "INSERT INTO gap_engine.runs (tenant_id, id, framework_id, version_id,"
                " coverage_record_id, coverage_with_suspended_record_id, gap_record_id, gaps,"
                " kpi_review_record_id, entity_jurisdiction, computed_by, computed_at)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (subject.tenant_id, run_id, framework_id, nodes[0].version_id, coverage.id,
                 None if counterfactual is None else counterfactual.id, gaps.id, count,
                 None if review is None else review.id, entity, subject.user_id, now),
            )  # fmt: skip
            details = {"framework_id": str(framework_id), "gaps": count,
                       "by_type": gaps.output["by_type"], "coverage_record_id": str(coverage.id),
                       "gap_record_id": str(gaps.id), "suspended": len(suspended),
                       "suggested": len(suggested), "entity_jurisdiction": entity,
                       "kpi_review_record_id":
                       None if review is None else str(review.id)}  # fmt: skip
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
            self._known(current_graph(conn, subject.tenant_id), practice)
            now = self._clock()
            assessments.withdraw(conn, framework_id, practice, node_code)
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

    def reject(
        self, conn: Connection, subject: Subject, framework_id: UUID, practice: str,
        node_code: str, ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """يرفض إنسان بنداً مقترحاً لممارسة، فلا يُقترح ثانية. المربوط يُفك ربطه أولاً."""
        with tenant_scope(conn, subject.tenant_id):
            self._linkable(conn, subject, framework_id, node_code)
            self._auditable("gap.practice_rejected")
            self._known(current_graph(conn, subject.tenant_id), practice)
            if (practice, node_code) in self._links(conn, framework_id):
                raise GapConflict("practice_linked", "الممارسة مربوطة بهذا البند؛ فك الربط أولاً")
            now = self._clock()
            added = assessments.reject(conn, subject.tenant_id, framework_id, practice, node_code,
                                       subject.user_id, now)  # fmt: skip
            if added:
                self._audit(conn, subject, ip, "gap.practice_rejected", practice,
                            {"framework_id": str(framework_id), "node_code": node_code},
                            now)  # fmt: skip
        return {"practice": practice, "node_code": node_code, "created": added}

    def assess(
        self, conn: Connection, subject: Subject, framework_id: UUID, evidence_id: UUID, *,
        aspect: str, outcome: str, note_ar: str | None = None,
        evidence_item_ids: Collection[UUID] = (), ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """حكم إنسان على مؤشر محتسب في بنده. ``benchmark`` مؤكد: المقارنة لصالح المؤشر. الدليل
        المرفق ملف محتسب يقرؤه الفاعل."""
        note = (note_ar or "").strip() or None
        support = sorted(set(evidence_item_ids), key=str)
        self.evidence.ensure_conflicts(conn, subject.tenant_id)
        with tenant_scope(conn, subject.tenant_id):
            nodes = {str(n.id): n for n in self._nodes(conn, framework_id)}
            rows = {
                r["id"]: r
                for r in EvidenceIndex.load(conn, self.evidence.settings.index).frame.to_dicts()
            }
            row = rows.get(str(evidence_id))
            node = None if row is None else nodes.get(row["subcriterion_id"])
            if row is None or node is None or row["kind"] != "kpi_series":
                require(subject, "gap.link", self._resource(subject))
                raise GapNotFound("لا مؤشر بهذا الدليل على بنود النسخة المنشورة")
            require(subject, "gap.link", self._resource(subject, node.criterion_key))
            self._auditable("gap.kpi_assessed")
            if not row["counted"]:
                raise GapConflict("kpi_not_counted", "المؤشر غير محتسب الآن، فلا يُحكم على فاعليته")
            if note is None and (outcome == "rejected" or aspect == "target_justification"):
                raise GapConflict("note_required", "اكتب المبرر أو سبب عدم التأكيد")
            needs = aspect == "benchmark" or (outcome == "confirmed" and aspect in NEEDS_EVIDENCE)
            if needs and not support:
                raise GapConflict("support_required", "أرفق الدليل الذي يثبت هذا الحكم")
            if not all(self._usable(conn, subject, rows.get(str(i))) for i in support):
                raise GapConflict("support_not_usable",
                                  "الدليل المرفق ملف معتمد محتسب في نطاق قراءتك")  # fmt: skip
            now = self._clock()
            seq = assessments.assess(conn, subject.tenant_id, framework_id, evidence_id, node.code,
                                     aspect, outcome, note, support, subject.user_id,
                                     now)  # fmt: skip
            details = {"framework_id": str(framework_id), "node_code": node.code, "aspect": aspect,
                       "outcome": outcome, "support": [str(i) for i in support]}  # fmt: skip
            self._audit(conn, subject, ip, "gap.kpi_assessed", str(evidence_id), details, now)
        return {"evidence_item_id": str(evidence_id), "node_code": node.code, "aspect": aspect,
                "outcome": outcome, "assessment": seq}  # fmt: skip

    # --- داخلي ---

    @staticmethod
    def _auditable(action: str) -> None:
        """قرار الإنسان هنا لا يُحفظ قبل أن يقبله عقد التدقيق (``audit-event`` 1.31.0)."""
        if not audit_wired(action):
            raise GapConflict("contract_pending", "هذا القرار بانتظار اعتماد عقد التدقيق")

    @staticmethod
    def _known(graph: Graph, practice: str) -> None:
        if practice not in {f"sop:{c}" for c in graph.sops} | {
            f"mandate:{c}" for c in graph.mandates
        }:
            raise GapNotFound("لا إجراء ولا اختصاص بهذا الرمز في الهيكل")

    @staticmethod
    def _usable(conn: Connection, subject: Subject, row: Mapping[str, Any] | None) -> bool:
        if row is None or not row["counted"] or row["kind"] == "kpi_series":
            return False
        path = None if row["unit_id"] is None else unit_path(conn, UUID(row["unit_id"]))
        resource = Resource("evidence", subject.tenant_id, criterion_id=row["criterion_key"],
                            unit_path=path)  # fmt: skip
        return authorize(subject, "evidence.read", resource).allowed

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
        reader = Reader(conn, subject, sorted({n.criterion_key for n in nodes}))
        mine = reader.keys
        self._contracts()
        row = conn.execute(_LATEST, {"framework": framework_id, "run": run_id}).fetchone()
        if row is None:
            raise GapNotFound("لم يُشغَّل محرك الفجوات على هذا الإطار بعد")
        (run_id, version_id, coverage_id, counterfactual_id, gap_id, review_id, entity,
         computed_at) = row  # fmt: skip
        system = Subject.for_system(subject.tenant_id, subject.license_state)
        coverage = self.hub.get(conn, system, coverage_id)
        record = self.hub.get(conn, system, gap_id)
        stale = self._stale(conn, subject, nodes[0], version_id, entity)
        if self._evidence_changed(conn, reader, nodes[0].framework_code, record):
            stale.append({"code": "evidence_changed", "message_ar": STALE_AR["evidence_changed"]})
        counterfactual = None if counterfactual_id is None else self.hub.get(
            conn, system, counterfactual_id)  # fmt: skip
        result = coverage_document(run_id, coverage, record, mine)
        shown = reader.gaps(record)
        gaps = gap_documents(record, shown)
        validate("coverage-result", result)
        for gap in gaps:
            validate("gap", gap)
        seen = {n.code for n in nodes if mine is None or n.criterion_key in mine}
        practices, linked = reader.practices(record), self._links(conn, framework_id)
        links = [{"practice": p, "node_code": c} for p, c in linked
                 if mine is None or c in seen or p in practices]  # fmt: skip
        decided = {*linked, *assessments.rejections(conn, framework_id)}
        suggestions = [s for s in suggestion_documents(shown)
                       if (s["practice"], s["node_code"]) not in decided]  # fmt: skip
        reviews = [] if review_id is None else reader.reviews(
            record, self.hub.get(conn, system, review_id).output["reviews"],
            assessments.current(conn, framework_id))  # fmt: skip
        summary = coverage_summary(record, mine)
        if mine is not None and not mine:
            summary["message_ar"] = OUTSIDE_UNIT
        basis = record.output.get("order_basis", "code")  # سجل قبل gap.detect 1.4.0
        suspension = explain(
            coverage, counterfactual, record, *self.evidence.suspended(conn, subject, framework_id),
            mine,
        )  # fmt: skip
        return {"run_id": str(run_id), "framework_id": str(framework_id),
                "computed_at": computed_at.isoformat(),
                "stale": bool(stale), "stale_reasons": stale,
                "entity_jurisdiction": entity_document(entity), "partial": mine is not None,
                "coverage": result, "coverage_summary": summary,
                "gaps": gaps, "gap_order": {"basis": basis, "message_ar": ORDER[basis]},
                "practice_links": links, "practice_suggestions": suggestions,
                "kpi_reviews": kpi_documents(reviews),
                "suspension": suspension}  # fmt: skip

    @staticmethod
    def _stale(
        conn: Connection, subject: Subject, node: NodeRef, version_id: UUID, entity: str | None
    ) -> list[dict[str, str]]:
        """لماذا لا يصف التشغيل الحال الآن؟ ``entity``: اختصاص الجهة الذي حُسب به. تغيّر لا يمس إلزام
        هذا الإطار لا يجعله قديماً: إعادة التشغيل تعطي النتيجة نفسها."""
        code, registry = node.framework_code, default_registry()
        now = entity_jurisdiction(conn, subject.tenant_id)
        found = []
        if version_id != node.version_id:
            found.append("framework_version")
        if enforceable(code, entity, registry) != enforceable(code, now, registry):
            found.append("entity_jurisdiction")
        return [{"code": c, "message_ar": STALE_AR[c]} for c in found]

    @staticmethod
    def _evidence_changed(
        conn: Connection, reader: Reader, framework_code: str, record: DecisionRecord
    ) -> bool:
        """هل اختلف المحتسب والموقوف الآن عما في لقطة التشغيل؟ مقارنة حال بحال لا بالأوقات، فمسودة
        جديدة أو تغيّر عاد كما كان لا يجعله قديماً. والمقارنة على ما في نطاق القارئ وحده: تغيّر دليل
        خارجه لا يُقال له، ولا أن شيئاً تغيّر."""
        then = {e["evidence_item_id"]: e["status"] for e in record.inputs["evidence"]
                if e["status"] in ("approved", "suspended")}  # fmt: skip
        now = counting(conn, framework_code, [UUID(i) for i in then])
        return any(state != then.get(i) for i, key, unit, state in now if reader.sees(key, unit))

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
