"""تنفيذ مهمة الصياغة (C6 في C13، T-111؛ CLAUDE.md §3.7، A3، A8).

``requested → generating → gate_failed | provenance_failed | awaiting_review``. لا حالة بعدها من
هنا: الفاعل نظام، والاعتماد قرار إنسان في ``service.py`` ويفرضه trigger الهجرة 0041.

- ``generating`` تُثبَّت باتصال مستقل قبل استدعاء النموذج، فيراها القارئ أثناء المهمة.
- «معلق» (A8): تعود المسودة ``requested`` ومعها وقت المحاولة، وتُدرج مهمة جديدة له. لا يُستهلك بها
  عدد محاولات الطابور.
- رفض السياسة (التصنيف، أو السقف، أو الرخصة) ومخرج لا يُقرأ: ``gate_failed`` بملاحظة، لا إعادة
  آلية ولا تخفيف لبوابة [افتراض]؛ الطلب الجديد قرار إنسان.
- الدرجة من ``claim.proof`` بسجل قرار لكل ادعاء، على أدلة اللقطة التي ما زالت معتمدة.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

from app.audit.api import Actor, enqueue_job
from app.commercial.api import LicenseDenied
from app.drafting import record
from app.drafting.api import NOT_USABLE, MarketNotSet
from app.drafting.assess import TG_REFUSED, TG_UNREADABLE, Content, assess, finding
from app.drafting.base import CLASSIFICATION, TASK_TYPE, DraftingUnavailable
from app.drafting.context import approved_items, for_model
from app.drafting.critic import Critic
from app.drafting.ledger import analysis, covers, proof_inputs, requirement_text
from app.drafting.output import OutputInvalid, Proposed, messages, parse
from app.drafting.record import ClaimRow, DraftRow
from app.policy.api import Subject
from app.shared.tenancy import Connection, tenant_scope

SYSTEM = Actor(type="system", id="drafting")
DONE_ACTION = {"awaiting_review": "draft.generated", "gate_failed": "draft.gate_failed",
               "provenance_failed": "draft.provenance_failed"}  # fmt: skip


class _Refused(Exception):  # noqa: N818 - نتيجة نهائية بملاحظة
    def __init__(self, rule: str, code: str, message: str) -> None:
        super().__init__(message)
        self.rule, self.code, self.message = rule, code, message


class Generation(Critic):
    def generate(
        self, conn: Connection, tenant_id: UUID, draft_id: UUID, *,
        heartbeat: Callable[[], object] | None = None,
    ) -> str:  # fmt: skip
        """يعيد حالة المسودة بعد المهمة (``requested`` إن بقيت معلقة)."""
        if self.ports.gateway is None or self.ports.connect is None or self.ports.licences is None:
            raise DraftingUnavailable("بوابة النماذج غير مهيأة في العامل")
        self.ports.evidence.ensure_conflicts(conn, tenant_id)
        with tenant_scope(conn, tenant_id):
            draft = record.get(conn, draft_id)
        if draft.status not in ("requested", "generating"):
            return draft.status  # مهمة مكررة بعد نتيجة نهائية
        with self.ports.connect() as own, tenant_scope(own, tenant_id):
            record.update(own, tenant_id, draft_id, self._clock(),
                          {"status": "generating", "pending_until": None})  # fmt: skip
        try:
            with tenant_scope(conn, tenant_id):  # الرفض يلغي ما كُتب قبله من ادعاءات
                return self._run(conn, tenant_id, draft, heartbeat)
        except _Refused as exc:
            with tenant_scope(conn, tenant_id):
                return self._fail(conn, tenant_id, draft_id, exc)

    def abandon(self, tenant_id: UUID, draft_id: UUID) -> None:
        """آخر محاولة انتهت بخطأ غير متوقع: لا تبقى المسودة ``generating`` بلا مهمة. باتصال مستقل،
        لأن معاملة المهمة تُلغى مع الخطأ."""
        if self.ports.connect is None:  # pragma: no cover - ``generate`` يرفض قبله
            return
        with self.ports.connect() as own, tenant_scope(own, tenant_id):
            if record.get(own, draft_id, lock=True).status in ("requested", "generating"):
                self._fail(own, tenant_id, draft_id, _Refused(
                    TG_REFUSED, "job_failed", "تعذرت الصياغة بعد محاولات متكررة؛ اطلب مسودة جديدة"
                ))  # fmt: skip

    def _run(
        self, conn: Connection, tenant_id: UUID, draft: DraftRow,
        heartbeat: Callable[[], object] | None,
    ) -> str:  # fmt: skip
        context = record.context(conn, tenant_id, draft.id)
        facts = self.ports.lookup.facts(tenant_id, draft.evidence_item_ids)
        evidence = approved_items(context, {i for i, f in facts.items() if f.status == "approved"})
        if not evidence:
            if any(f.status == "disputed" for f in facts.values()):
                raise _Refused(TG_REFUSED, "evidence_disputed", NOT_USABLE["disputed"])
            raise _Refused(TG_REFUSED, "no_approved_evidence", "لم يبق للبند دليل معتمد في السياق")
        result = self._ask(tenant_id, draft, context, evidence, heartbeat)
        if result.status == "drafting_pending":
            return self._pending(conn, tenant_id, draft.id, result)
        try:
            proposed = parse(result.text or "", uuid4)
            if any(set(c.evidence) - set(evidence) for c in proposed.claims):
                raise OutputInvalid("ادعاء يستند إلى دليل ليس في السياق المعتمد")
        except OutputInvalid as exc:
            raise _Refused(TG_UNREADABLE, "unreadable_output",
                           f"مخرج النموذج لا يطابق البنية المطلوبة: {exc}") from exc  # fmt: skip
        assert self.ports.licences is not None  # noqa: S101 - فُحص في generate
        system = Subject.for_system(tenant_id, self.ports.licences.state_for(tenant_id))
        claims = self._claims(conn, system, draft, context, evidence, proposed)
        content = Content(proposed.text_ar, proposed.summary_ar, proposed.steps)
        records = {UUID(g["decision_record_id"]) for g in context["gaps"]}
        try:
            done = assess(tenant_id, content, claims, records, self.ports.lookup,
                          self.ports.markets,
                          improved=self._improved(conn, system, claims))  # fmt: skip
        except MarketNotSet as exc:
            raise _Refused(TG_REFUSED, "market_not_set", str(exc)) from exc
        record.update(
            conn, tenant_id, draft.id, self._clock(),
            {"status": done.status, "market": done.market, "invalidated_at": None,
             "ruleset_version": done.ruleset_version, "evidence_digest": done.evidence_digest,
             "model_invocation_id": result.invocation_id}, done.document,
        )  # fmt: skip
        self._audit(conn, tenant_id, SYSTEM, DONE_ACTION[done.status], draft.id,
                    {"claims": len(claims), "invocation_id": str(result.invocation_id)},
                    "success" if done.status == "awaiting_review" else "failure")  # fmt: skip
        if done.status == "awaiting_review":
            self._request_critique(conn, tenant_id, draft.id, draft.revision)
        return done.status

    def _ask(
        self, tenant_id: UUID, draft: DraftRow, context: Mapping[str, Any],
        evidence: Mapping[UUID, Mapping[str, Any]], heartbeat: Callable[[], object] | None,
    ) -> Any:  # fmt: skip
        from app.model_gateway.api import CallContext, GatewayError, TokenCapReached

        assert self.ports.gateway is not None  # noqa: S101 - فُحص في generate
        prompt = messages(context["register"], for_model(context, evidence,
                                                         self.settings.trend_periods))  # fmt: skip
        try:
            return self.ports.gateway.generate(
                TASK_TYPE,
                prompt,
                self.settings.max_tokens,
                CLASSIFICATION,
                draft.register,
                ctx=CallContext(tenant_id, heartbeat=heartbeat),
            )
        except GatewayError as exc:
            code = exc.code
        except TokenCapReached:
            code = "token_cap_reached"
        except LicenseDenied:
            code = "license_denied"
        raise _Refused(TG_REFUSED, code, f"رفضت بوابة النماذج الصياغة بالسياسة (الرمز {code})")

    def _pending(self, conn: Connection, tenant_id: UUID, draft_id: UUID, result: Any) -> str:
        from app.drafting.jobs import JOB_TYPE, DraftPayload

        now = self._clock()
        wait = now + timedelta(seconds=self.settings.pending_retry_seconds)
        until = max(result.retry_after or wait, now)
        record.update(conn, tenant_id, draft_id, now,
                      {"status": "requested", "pending_until": until})  # fmt: skip
        enqueue_job(conn, tenant_id, JOB_TYPE, DraftPayload(draft_id=draft_id), now=now,
                    run_at=until)  # fmt: skip
        return "requested"

    def _claims(
        self, conn: Connection, system: Subject, draft: DraftRow, context: Mapping[str, Any],
        evidence: Mapping[UUID, Mapping[str, Any]], proposed: Proposed,
    ) -> list[ClaimRow]:  # fmt: skip
        rows = []
        for n, claim in enumerate(proposed.claims, start=1):
            inputs = proof_inputs(claim, evidence, self.settings.trend_periods)
            proof = self.hub.run(conn, system, "claim.proof", inputs, triggered_by="pipeline")
            covered = covers(evidence, claim.evidence, context["departments"])
            sufficiency, limits = analysis(proof.output["steps"], covered, claim.entity_wide)
            row = ClaimRow(
                claim.id, n, proof.output["degree"], proof.id, list(claim.evidence),
                claim.entity_wide, covered,
                [UUID(d) for d in context["departments"]] if claim.entity_wide else [],
                self._clock(),
                {"requirement_ar": requirement_text(context["node"]),
                 "statement_ar": claim.statement_ar, "sufficiency_ar": sufficiency,
                 "limits_ar": limits, "assessment_ar": claim.assessment_ar,
                 "recommendation_ar": claim.recommendation_ar},
            )  # fmt: skip
            record.insert_claim(conn, system.tenant_id, draft.id, row)
            rows.append(row)
        return rows

    def _fail(self, conn: Connection, tenant_id: UUID, draft_id: UUID, exc: _Refused) -> str:
        record.update(conn, tenant_id, draft_id, self._clock(), {"status": "gate_failed"},
                      {"gate_findings": [finding(exc.rule, exc.message)]})  # fmt: skip
        self._audit(conn, tenant_id, SYSTEM, "draft.gate_failed", draft_id, {"code": exc.code},
                    "failure")  # fmt: skip
        return "gate_failed"
