"""تمريرة الناقد التحريري العربي في الطابور (C7 في C13، T-112؛ DS-05.R003، DS-05.R007، DS-10.R018).

كل نسخة من المسودة تصل إلى ``awaiting_review`` (بعد الصياغة أو بعد تحرير بشري) تُطلب لها تمريرة نقد
واحدة، والبوابات الحتمية سبقتها وتبقى الحكم. الناقد:

- لا يكتب في ``drafting.drafts``: لا نص ولا حالة، ولا يمنع اعتماداً ولا يمنحه. ملاحظاته تظهر للمراجع
  موسومة ``llm_assisted``، ومن شاء عدّل النص بيده (``PATCH``) فتُعاد البوابات.
- يستدعي النموذج من ``ModelGateway.generate`` وحده، بسجل المسودة، فلا يصل إلا إلى نموذج
  ``g2_certified``؛ والنص ``confidential`` فلا يصل إلى محول مستضاف. وموجّهه غير موجّه الصياغة.
- لا يعمل على نسخة استُبدلت أو اعتُمدت أو تغيرت أدلتها: ``failed`` برمز، بلا استدعاء.

«معلق» (A8) كالصياغة: تبقى ``requested`` ومعها وقت المحاولة. رفض السياسة ومخرج لا يُقرأ نتيجة نهائية.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping
from datetime import timedelta
from typing import Any
from uuid import UUID, uuid4

from app.audit.api import Actor, enqueue_job
from app.commercial.api import LicenseDenied
from app.drafting import critique, critique_record, record
from app.drafting.api import check_text
from app.drafting.assess import passes
from app.drafting.base import CLASSIFICATION, DraftingUnavailable, audit_wired
from app.drafting.critique_record import CritiqueRow
from app.drafting.output import OutputInvalid
from app.drafting.record import DraftRow
from app.drafting.state import DraftState
from app.drafting.text_gate.gate import default_gate
from app.drafting.text_gate.ruleset import Market
from app.policy.api import Subject
from app.shared.contracts import UnknownContractError, load_schema, validate
from app.shared.tenancy import Connection, tenant_scope

CONTRACT, ACTION = "editorial-critique", "draft.critiqued"
TASK_TYPE = "editorial_critique"
CRITIC = Actor(type="system", id="arabic_critic")
MESSAGES = {
    "requested": "الناقد التحريري لم ينته من هذه النسخة بعد",
    "completed": "ملاحظات بمساعدة نموذج، يقرر فيها المراجع؛ لا يتغير النص إلا بتحريره",
    "empty": "لم يسجل الناقد التحريري ملاحظة؛ هذا لا يغني عن قراءة المراجع",
    "all_dropped": "لم تجتز أي ملاحظة من الناقد الفحص الحتمي، فلم تُعرض؛ يراجع المراجع النص بنفسه",
    "superseded": "حُررت المسودة قبل أن يقرأها الناقد",
    "decided": "اعتُمدت المسودة قبل أن يقرأها الناقد",
    "stale": "تغيرت أدلة المسودة أو إطارها أو سوق المستأجر قبل أن يقرأها الناقد",
    "unreadable_output": "مخرج الناقد لا يطابق البنية المطلوبة، فلم يُؤخذ منه شيء",
    "job_failed": "تعذرت تمريرة الناقد بعد محاولات متكررة",
}
_REFUSED = "رفضت بوابة النماذج تمريرة الناقد بالسياسة (الرمز {code})"


class _Failed(Exception):  # noqa: N818 - نتيجة نهائية برمز
    def __init__(self, code: str, invocation: UUID | None = None) -> None:
        super().__init__(code)
        self.code, self.invocation = code, invocation


def critic_wired() -> bool:
    """هل ضُم عقد ``editorial-critique`` ونوع المهمة وحدث التدقيق؟ قبلها لا تُطلب تمريرة."""
    try:
        load_schema(CONTRACT)
    except UnknownContractError:
        return False
    tasks = load_schema("model-invocation")["properties"]["task_type"]["enum"]
    return TASK_TYPE in tasks and audit_wired(ACTION)


class Critic(DraftState):
    def _request_critique(
        self, conn: Connection, tenant_id: UUID, draft_id: UUID, revision: int
    ) -> None:
        """في معاملة وصول النسخة إلى ``awaiting_review`` نفسها."""
        if not critic_wired():
            return
        critique_id, now = uuid4(), self._clock()
        critique_record.insert(conn, tenant_id, critique_id, draft_id, revision,
                               critique.VERSION, now)  # fmt: skip
        self._enqueue_critique(conn, tenant_id, critique_id)

    def _enqueue_critique(
        self, conn: Connection, tenant_id: UUID, critique_id: UUID, run_at: Any = None
    ) -> None:
        from app.drafting.jobs import CRITIQUE_JOB, CritiquePayload

        enqueue_job(conn, tenant_id, CRITIQUE_JOB, CritiquePayload(critique_id=critique_id),
                    now=self._clock(), run_at=run_at)  # fmt: skip

    def critique(
        self, conn: Connection, tenant_id: UUID, critique_id: UUID, *,
        heartbeat: Callable[[], object] | None = None,
    ) -> str | None:  # fmt: skip
        """يعيد حالة النقد بعد المهمة، و ``None`` إن لم يوجد."""
        if self.ports.gateway is None or self.ports.connect is None or self.ports.licences is None:
            raise DraftingUnavailable("بوابة النماذج غير مهيأة في العامل")
        self.ports.evidence.ensure_conflicts(conn, tenant_id)
        with tenant_scope(conn, tenant_id):
            row = critique_record.get(conn, critique_id, lock=True)
            if row is None or row.status != "requested":
                return None if row is None else row.status  # مهمة مكررة بعد نتيجة نهائية
            try:
                return self._critique(conn, tenant_id, row, heartbeat)
            except _Failed as exc:
                return self._critique_failed(conn, tenant_id, row, exc)

    def abandon_critique(self, tenant_id: UUID, critique_id: UUID) -> None:
        """آخر محاولة انتهت بخطأ غير متوقع؛ باتصال مستقل لأن معاملة المهمة تُلغى."""
        if self.ports.connect is None:  # pragma: no cover - ``critique`` يرفض قبله
            return
        with self.ports.connect() as own, tenant_scope(own, tenant_id):
            row = critique_record.get(own, critique_id)
            if row is not None and row.status == "requested":
                self._critique_failed(own, tenant_id, row, _Failed("job_failed"))

    def _critique(
        self, conn: Connection, tenant_id: UUID, row: CritiqueRow,
        heartbeat: Callable[[], object] | None,
    ) -> str:  # fmt: skip
        draft = record.get(conn, row.draft_id)
        self._still_wanted(conn, tenant_id, draft, row.revision)
        content, claims = self._written(conn, tenant_id, draft)
        fields = {"text_ar": content.text_ar, "summary_ar": content.summary_ar}
        sentences = critique.lines(fields)
        market: Market = "ae" if draft.market == "ae" else "sa"
        rules, limit = critique.style_rules(default_gate(market)), self.settings.critic_max_notes
        register = record.context(conn, tenant_id, draft.id)["register"]
        result = self._ask_critic(
            tenant_id, draft, critique.messages(register, sentences, rules, limit), heartbeat
        )
        if result.status == "drafting_pending":
            return self._critique_pending(conn, tenant_id, row, result)
        assert self.ports.licences is not None  # noqa: S101 - فُحص في critique
        system = Subject.for_system(tenant_id, self.ports.licences.state_for(tenant_id))
        records, improved = (self._gap_records(conn, tenant_id, draft),
                             self._improved(conn, system, claims))  # fmt: skip
        checks = critique.Checks(
            lambda text: not check_text(tenant_id, text, self.ports.markets).blocked,
            lambda text: passes(tenant_id, text, claims, records, self.ports.lookup,
                                self.ports.markets, improved=improved),
        )  # fmt: skip
        try:
            found = critique.read(result.text or "", fields, sentences, rules, checks, limit)
        except OutputInvalid as exc:
            raise _Failed("unreadable_output", result.invocation_id) from exc
        critique_record.update(
            conn, tenant_id, row.id,
            {"status": "completed", "dropped_notes": sum(found.dropped.values()),
             "model_invocation_id": result.invocation_id, "pending_until": None,
             "finished_at": self._clock()}, found.notes,
        )  # fmt: skip
        self._critiqued(conn, tenant_id, row, "success", {
            "status": "completed", "notes": len(found.notes), "dropped": dict(found.dropped),
            "refused_suggestions": Counter(
                n["suggestion_refused_ar"] is not None for n in found.notes)[True],
            "invocation_id": str(result.invocation_id)})  # fmt: skip
        return "completed"

    def _still_wanted(
        self, conn: Connection, tenant_id: UUID, draft: DraftRow, revision: int
    ) -> None:
        if draft.revision != revision:
            raise _Failed("superseded")
        if draft.status == "approved":
            raise _Failed("decided")
        if self._invalidated(tenant_id, draft) or self._flags(conn, tenant_id, draft):
            raise _Failed("stale")

    def _ask_critic(
        self, tenant_id: UUID, draft: DraftRow, prompt: list[dict[str, str]],
        heartbeat: Callable[[], object] | None,
    ) -> Any:  # fmt: skip
        from app.model_gateway.api import CallContext, GatewayError, TokenCapReached

        assert self.ports.gateway is not None  # noqa: S101 - فُحص في critique
        try:
            return self.ports.gateway.generate(
                TASK_TYPE, prompt, self.settings.critic_max_tokens, CLASSIFICATION, draft.register,
                ctx=CallContext(tenant_id, actor=CRITIC, heartbeat=heartbeat),
            )  # fmt: skip
        except GatewayError as exc:
            code = exc.code
        except TokenCapReached:
            code = "token_cap_reached"
        except LicenseDenied:
            code = "license_denied"
        raise _Failed(code)

    def _critique_pending(
        self, conn: Connection, tenant_id: UUID, row: CritiqueRow, result: Any
    ) -> str:
        now = self._clock()
        wait = now + timedelta(seconds=self.settings.pending_retry_seconds)
        until = max(result.retry_after or wait, now)
        critique_record.update(conn, tenant_id, row.id, {"pending_until": until})
        self._enqueue_critique(conn, tenant_id, row.id, until)
        return "requested"

    def _critique_failed(
        self, conn: Connection, tenant_id: UUID, row: CritiqueRow, exc: _Failed
    ) -> str:
        critique_record.update(
            conn, tenant_id, row.id,
            {"status": "failed", "code": exc.code, "model_invocation_id": exc.invocation,
             "pending_until": None, "finished_at": self._clock()},
        )  # fmt: skip
        self._critiqued(conn, tenant_id, row, "failure", {"status": "failed", "code": exc.code})
        return "failed"

    def _critiqued(
        self, conn: Connection, tenant_id: UUID, row: CritiqueRow, outcome: str,
        details: Mapping[str, object],
    ) -> None:  # fmt: skip
        self._audit(conn, tenant_id, CRITIC, ACTION, row.draft_id,
                    {"critique_id": str(row.id), "revision": row.revision, **details},
                    outcome)  # fmt: skip

    def _critique_view(
        self, conn: Connection, tenant_id: UUID, draft: DraftRow
    ) -> dict[str, Any] | None:
        """نقد النسخة الحالية وحدها؛ ``None`` لنسخة لم تُطلب لها تمريرة."""
        if not critic_wired():
            return None
        row = critique_record.of_revision(conn, draft.id, draft.revision)
        if row is None:
            return None
        notes = critique_record.notes(conn, tenant_id, row.id)
        key = row.code or row.status
        if row.status == "completed" and not notes:
            key = "all_dropped" if row.dropped_notes else "empty"
        doc = {
            "id": str(row.id), "tenant_id": str(tenant_id), "draft_id": str(row.draft_id),
            "revision": row.revision, "kind": "llm_assisted", "status": row.status,
            "code": row.code, "message_ar": MESSAGES.get(key, _REFUSED.format(code=key)),
            "critic_version": row.critic_version, "notes": notes,
            "dropped_notes": row.dropped_notes,
            "model_invocation_id": None if row.model_invocation_id is None
            else str(row.model_invocation_id),
            "retry_at": None if row.pending_until is None else row.pending_until.isoformat(),
            "created_at": row.created_at.isoformat(),
            "finished_at": None if row.finished_at is None else row.finished_at.isoformat(),
        }  # fmt: skip
        validate(CONTRACT, doc)
        return doc
