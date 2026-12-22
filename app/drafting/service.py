"""خدمة الصياغة (C6، T-111؛ ADR-003، CLAUDE.md §3.1 و §3.4؛ CR-004 البندان 3 و 4؛ DS-05.R008).

- ``request`` (``draft.request`` على معيار البند): يختار السجل، ويأخذ لقطة الأدلة المعتمدة بصلاحية
  الطالب، ويُدرج المهمة. لا استدعاء نموذج هنا.
- ``edit`` (``draft.request``): تحرير بشري يعيد البوابات كلها ويضيف المحرر إلى كُتّاب المسودة.
- ``review``: ``approve`` أو ``request_changes`` من مالك المعيار (``draft.approve``) أو المراجع
  (``draft.review``)، لا من طلبها ولا ممن حررها. الاعتماد يعيد البوابات على حالة الأدلة الآن،
  ويُرفض لمسودة مبطلة أو معلّمة.
- ``export_sections`` (``draft.read``): نصوص التصدير وما يمنع كلاً منها، بإعادة البوابات (T-113).
- ``get`` المستويان الأول والثاني من الشرح مع إسناد كل جملة، و ``trace`` المسار الكامل.

الأعلام تُحسب عند القراءة: ``evidence_changed`` من بصمة الأدلة، و ``framework_changed`` من آخر نسخة
منشورة، و ``flag_reasons`` سبب كل دليل تغيّر (رقمه محل تعارض، أو حُسم لغيره…). الإبطال عند تغيير
السوق يُكتب في معاملته (``invalidate``)، والقراءة تقارن السوق أيضاً، فلا تفلت مسودة كُتبت أثناء
التغيير."""

from __future__ import annotations

from collections.abc import Collection, Mapping
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from app.audit.api import Actor, append, enqueue_job
from app.drafting import record
from app.drafting.api import MarketNotSet, tenant_market
from app.drafting.assess import (
    CHANGED,
    Assessment,
    Content,
    assess,
    changes,
    cited_evidence,
    digest,
    numbers_in,
)
from app.drafting.base import DraftConflict, DraftInvalid, audit_wired, user
from app.drafting.context import snapshot
from app.drafting.generate import DONE_ACTION, Generation
from app.drafting.jobs import JOB_TYPE, DraftPayload
from app.drafting.ledger import claim_document
from app.drafting.output import MAX_SUMMARY, MAX_TEXT
from app.drafting.record import ClaimRow, DraftRow
from app.framework.api import FrameworkNotFound, NodeRef, locate, published
from app.model_gateway.api import PENDING_MESSAGE
from app.organization.api import current_graph
from app.policy.api import PermissionDenied, Subject, authorize, require
from app.register.api import RegisterChoice, RegisterUnresolved, audience_of, choose
from app.shared.contracts import validate
from app.shared.tenancy import Connection, tenant_scope

INVALIDATED = "draft.invalidated"
EDITABLE = ("gate_failed", "provenance_failed", "awaiting_review", "changes_requested")
MAX_NOTES = 2_000
_DECIDERS = ("draft.approve", "draft.review")
_STALE = "تغير دليل مُسنَد إليه أو نُشرت نسخة إطار أحدث بعد كتابة المسودة؛ اطلب مسودة جديدة"


def _iso(value: Any) -> str | None:
    return None if value is None else value.isoformat()


class DraftingService(Generation):
    def request(
        self, conn: Connection, subject: Subject, body: Mapping[str, Any], ip: str | None = None
    ) -> dict[str, Any]:
        tenant, now = subject.tenant_id, self._clock()
        self.ports.evidence.ensure_conflicts(conn, tenant)
        with tenant_scope(conn, tenant):
            node = self._node(conn, subject, body["subcriterion_id"])
            require(subject, "draft.request", self._resource(subject, node.criterion_key))
            self._contracts()
            choice = self._register(conn, tenant, body)
            try:
                market = tenant_market(self.ports.markets, tenant)
            except MarketNotSet as exc:
                raise DraftConflict("market_not_set", str(exc)) from exc
            context = snapshot(conn, subject, self.ports, node, self.settings.max_evidence, ip)
            frozen = self.ports.evidence.held_numbers(conn, subject, node.id)
            if not context["evidence"]:
                if "disputed" in frozen:
                    raise DraftConflict("evidence_disputed", frozen["disputed"])
                held, _ = self.ports.evidence.suspended(conn, subject, node.framework_id)
                if any(i["node_id"] == str(node.id) and i["reason"] == "changed" for i in held):
                    raise DraftConflict(
                        "evidence_suspended", "تغيّر نص البند في نسخة الإطار الجديدة، وأدلته"
                        " المعتمدة تنتظر المراجعة؛ يؤكدها المراجع ثم تُطلب المسودة"
                    )  # fmt: skip
                if "not_adopted" in frozen:
                    raise DraftConflict("evidence_not_adopted", frozen["not_adopted"])
                raise DraftConflict(
                    "no_approved_evidence", "لا دليل معتمداً لهذا البند في نطاقك، فلا نص يستند إليه"
                )
            draft_id = uuid4()
            record.insert(conn, tenant, {
                "id": draft_id, "framework_id": node.framework_id,
                "framework_version_id": node.version_id, "node_id": node.id,
                "node_code": node.code, "criterion_key": node.criterion_key,
                "status": "requested", "document_type": choice.document_type,
                "register": choice.register, "situation": choice.situation,
                "register_matrix_version": choice.matrix_version, "market": market,
                "evidence_item_ids": [UUID(e["id"]) for e in context["evidence"]],
                "requested_by": subject.user_id, "created_at": now, "updated_at": now,
            }, {**context, "register": vars(choice)})  # fmt: skip
            self._audit(conn, tenant, user(subject, ip), "draft.requested", draft_id,
                        {"node_code": node.code, "register": choice.register,
                         "situation": choice.situation,
                         "register_matrix_version": choice.matrix_version})  # fmt: skip
            enqueue_job(conn, tenant, JOB_TYPE, DraftPayload(draft_id=draft_id), now=now)
            view = self._view(conn, subject, record.get(conn, draft_id))
        excluded = [{"reason": k, "message_ar": v} for k, v in sorted(frozen.items())]
        return {**view, "excluded_evidence": excluded}

    def get(self, conn: Connection, subject: Subject, draft_id: UUID) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            return self._view(conn, subject, self._readable(conn, subject, draft_id))

    def trace(self, conn: Connection, subject: Subject, draft_id: UUID) -> dict[str, Any]:
        """المستوى الثالث: المسار الكامل من النص إلى الأدلة وسجلات القرار واستدعاء النموذج."""
        with tenant_scope(conn, subject.tenant_id):
            row = self._readable(conn, subject, draft_id)
            view = self._view(conn, subject, row)
            context = record.context(conn, subject.tenant_id, draft_id)
            wanted = [c["decision_record_id"] for c in view["claims"]]
            wanted += [g["decision_record_id"] for g in context["gaps"]]
            system = Subject.for_system(subject.tenant_id, subject.license_state)
            decisions = [self.hub.get(conn, system, UUID(i)).to_contract()
                         for i in dict.fromkeys(wanted) if i]  # fmt: skip
        return {
            **view, "decision_records": decisions, "gaps": context["gaps"],
            "evidence": [{k: e[k] for k in ("id", "title_ar", "evidence_date")}
                         for e in context["evidence"]],
            "evidence_total": context["evidence_total"],
            "register": {k: v for k, v in context["register"].items() if v is not None},
        }  # fmt: skip

    def export_sections(
        self, conn: Connection, subject: Subject, framework_id: UUID,
        draft_ids: Collection[UUID] | None = None,
    ) -> list[dict[str, Any]]:  # fmt: skip
        """مسودات التصدير (T-113): المذكورة، وإلا أحدث مسودة لكل بند في آخر نسخة منشورة ضمن نطاق
        القارئ. ``evidence_item_ids`` أدلة ادعاءاتها، و ``problems`` كل ما يمنع تصدير المسودة بفحص
        البوابات على حالة الأدلة الآن؛ والنص ``None`` حين يوجد مانع. لا كتابة ولا تغيير حالة."""
        with tenant_scope(conn, subject.tenant_id):
            nodes = {n.id: n for n in published(conn, framework_id)}
            version = next(iter(nodes.values())).version_id
            chosen = record.latest_ids(conn, version) if draft_ids is None else draft_ids
            out = []
            for row in (record.get(conn, i) for i in dict.fromkeys(chosen)):
                resource = self._resource(subject, row.criterion_key, row.id)
                if draft_ids is None and not authorize(subject, "draft.read", resource).allowed:
                    continue
                require(subject, "draft.read", resource)
                problems = self._export_problems(conn, subject, framework_id, row)
                text, evidence = None, []
                if not problems:
                    content, claims = self._written(conn, subject.tenant_id, row)
                    text = content.text_ar
                    evidence = [str(i) for c in claims for i in c.evidence_item_ids]
                out.append({
                    "draft_id": str(row.id), "node_id": str(row.node_id),
                    "node_code": row.node_code, "criterion_key": row.criterion_key,
                    "text_ar": text, "evidence_item_ids": list(dict.fromkeys(evidence)),
                    "reviewed_at": row.reviewed_at, "problems": problems,
                })  # fmt: skip
        return out

    def _export_problems(
        self, conn: Connection, subject: Subject, framework_id: UUID, row: DraftRow
    ) -> list[tuple[str, str]]:
        """(الرمز، الرسالة) لكل مانع؛ غير المعتمدة لا تُفحص بعد ذلك."""
        tenant = subject.tenant_id
        if row.framework_id != framework_id:
            return [("other_framework", "المسودة على إطار آخر")]
        if row.status != "approved":
            return [("not_approved", "المسودة لم يعتمدها إنسان")]
        found = []
        if self._invalidated(tenant, row):
            found.append(("invalidated", "أبطل تغيير سوق المستأجر هذه المسودة"))
        flags = self._flags(conn, tenant, row)
        if "framework_changed" in flags:
            found.append(("framework_changed", "نُشرت نسخة أحدث من الإطار بعد كتابة المسودة"))
        if "evidence_changed" in flags:
            reasons = self._reasons(conn, tenant, row, flags) or [
                {"reason": "changed", "message_ar": CHANGED["changed"]}]  # fmt: skip
            found += [("unresolved_conflict" if r["reason"] == "disputed" else "evidence_changed",
                       r["message_ar"]) for r in reasons]  # fmt: skip
        if not found:
            content, _ = self._written(conn, tenant, row)
            try:
                status = self._assess(conn, subject, row, content).status
            except DraftConflict as exc:
                return [(exc.code, exc.message)]
            if status == "provenance_failed":
                found.append(("number_without_evidence", "في النص رقم بلا دليل معتمد يسنده"))
            elif status != "awaiting_review":
                found.append(("gates_failed", "النص لا يجتاز البوابات بقواعدها الحالية"))
        return list(dict.fromkeys(found))

    def edit(
        self, conn: Connection, subject: Subject, draft_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        tenant = subject.tenant_id
        self.ports.evidence.ensure_conflicts(conn, tenant)
        with tenant_scope(conn, tenant):
            row = record.get(conn, draft_id, lock=True)
            require(subject, "draft.request", self._resource(subject, row.criterion_key, draft_id))
            self._contracts()
            self._current(row, body["revision"])
            old = record.content(conn, tenant, draft_id)
            if row.status not in EDITABLE or not old.get("text_ar"):
                raise DraftConflict("not_editable", "لا نص يُحرر في حالة المسودة الحالية")
            if self._flags(conn, tenant, row):
                raise self._stale(conn, tenant, row)
            text = str(body["text_ar"]).strip()
            summary = str(body.get("summary_ar") or old["summary_ar"]).strip()
            if not text or len(text) > MAX_TEXT:
                raise DraftInvalid("invalid_text", f"النص من 1 إلى {MAX_TEXT} محرف")
            if len(summary) > MAX_SUMMARY or "\n" in summary:
                raise DraftInvalid("invalid_summary", f"الملخص سطر واحد حتى {MAX_SUMMARY} محرف")
            content = Content(text, summary, tuple(old["reasoning_steps"]))
            done = self._assess(conn, subject, row, content)
            editors = row.editors if subject.user_id in row.editors else [
                *row.editors, subject.user_id]  # fmt: skip
            record.update(
                conn, tenant, draft_id, self._clock(),
                {"status": done.status, "revision": row.revision + 1, "editors": editors,
                 "market": done.market, "ruleset_version": done.ruleset_version,
                 "evidence_digest": done.evidence_digest, "invalidated_at": None,
                 "reviewed_by": None, "reviewed_at": None, "review_decision": None},
                done.document,
            )  # fmt: skip
            self._audit(conn, tenant, user(subject, ip), "draft.text_edited", draft_id,
                        {"revision": row.revision + 1, "status": done.status})  # fmt: skip
            if done.status != "awaiting_review":
                self._audit(conn, tenant, user(subject, ip), DONE_ACTION[done.status], draft_id,
                            {"revision": row.revision + 1}, "failure")  # fmt: skip
            return self._view(conn, subject, record.get(conn, draft_id))

    def review(
        self, conn: Connection, subject: Subject, draft_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        tenant, decision = subject.tenant_id, body["decision"]
        self.ports.evidence.ensure_conflicts(conn, tenant)
        with tenant_scope(conn, tenant):
            row = record.get(conn, draft_id, lock=True)
            self._decider(subject, row)
            self._contracts()
            notes = str(body.get("notes_ar") or "").strip() or None
            if decision not in ("approve", "request_changes") or len(notes or "") > MAX_NOTES:
                raise DraftInvalid("invalid_decision", "القرار approve أو request_changes")
            if decision == "request_changes" and notes is None:
                raise DraftInvalid("notes_required", "اذكر ما يلزم تغييره")
            self._current(row, body["revision"])
            if row.status != "awaiting_review":
                raise DraftConflict("not_awaiting_review", "المسودة ليست بانتظار المراجعة")
            content = record.content(conn, tenant, draft_id)
            if decision == "approve":
                self._approvable(conn, subject, row, content)
            now = self._clock()
            record.update(
                conn, tenant, draft_id, now,
                {"status": "approved" if decision == "approve" else "changes_requested",
                 "reviewed_by": subject.user_id, "reviewed_at": now, "review_decision": decision},
                {**content, "notes_ar": notes},
            )  # fmt: skip
            self._audit(conn, tenant, user(subject, ip), "draft.review_decided", draft_id,
                        {"decision": decision, "revision": row.revision})  # fmt: skip
            return self._view(conn, subject, record.get(conn, draft_id))

    # --- داخلي ---

    def _node(self, conn: Connection, subject: Subject, node_id: UUID) -> NodeRef:
        try:
            node = locate(conn, node_id)
            latest = published(conn, node.framework_id)
        except FrameworkNotFound as exc:
            require(subject, "draft.request", self._resource(subject, None))
            raise record.DraftNotFound("لا بند بهذا المعرّف في نسخة منشورة") from exc
        if latest[0].version_id != node.version_id:
            require(subject, "draft.request", self._resource(subject, node.criterion_key))
            raise DraftConflict("node_superseded", "نُشرت نسخة أحدث من الإطار؛ اختر البند منها")
        return node

    @staticmethod
    def _register(conn: Connection, tenant: UUID, body: Mapping[str, Any]) -> RegisterChoice:
        try:
            level = body.get("audience_level")
            if body.get("reader_code"):
                level = audience_of(current_graph(conn, tenant), body["reader_code"])
            return choose(body["document_type"], audience_level=level,
                          situation=body.get("situation"))  # fmt: skip
        except RegisterUnresolved as exc:
            raise DraftInvalid(exc.reason, str(exc)) from exc

    def _readable(self, conn: Connection, subject: Subject, draft_id: UUID) -> DraftRow:
        row = record.get(conn, draft_id)
        require(subject, "draft.read", self._resource(subject, row.criterion_key, draft_id))
        self._contracts()
        return row

    def _decider(self, subject: Subject, row: DraftRow) -> None:
        """منحة القرار في النطاق، ثم فصل المهام عن كل من كتب المسودة."""
        resource = self._resource(subject, row.criterion_key, row.id)
        granted = [a for a in _DECIDERS if authorize(subject, a, resource).allowed]
        if not granted:
            raise PermissionDenied(authorize(subject, _DECIDERS[0], resource))
        for author in row.authors:
            require(subject, granted[0], resource, {"submitted_by": author})

    @staticmethod
    def _current(row: DraftRow, revision: int) -> None:
        if row.revision != revision:
            raise DraftConflict("revision_changed", "تغيرت المسودة بعد أن قرأتها؛ أعد قراءتها")

    def _assess(
        self, conn: Connection, subject: Subject, row: DraftRow, content: Content
    ) -> Assessment:
        tenant = subject.tenant_id
        system = Subject.for_system(tenant, subject.license_state)
        claims = record.claims(conn, tenant, row.id)
        records = {UUID(g["decision_record_id"])
                   for g in record.context(conn, tenant, row.id)["gaps"]}  # fmt: skip
        try:
            return assess(tenant, content, claims, records, self.ports.lookup, self.ports.markets,
                          improved=self._improved(conn, system, claims))  # fmt: skip
        except MarketNotSet as exc:
            raise DraftConflict("market_not_set", str(exc)) from exc

    def _approvable(
        self, conn: Connection, subject: Subject, row: DraftRow, content: Mapping[str, Any]
    ) -> None:
        tenant = subject.tenant_id
        if self._invalidated(tenant, row):
            raise DraftConflict(
                "invalidated", "أبطل تغيير سوق المستأجر هذه المسودة؛ أعد فحصها بتحريرها"
            )
        if self._flags(conn, tenant, row):
            raise self._stale(conn, tenant, row)
        again = Content(content["text_ar"], content["summary_ar"],
                        tuple(content["reasoning_steps"]))  # fmt: skip
        if self._assess(conn, subject, row, again).status != "awaiting_review":
            raise DraftConflict("gates_failed", "النص لا يجتاز البوابات بقواعدها الحالية")

    def _invalidated(self, tenant: UUID, row: DraftRow) -> bool:
        return row.invalidated_at is not None or self.ports.markets.market(tenant) != row.market

    @staticmethod
    def _written(conn: Connection, tenant: UUID, row: DraftRow) -> tuple[Content, list[ClaimRow]]:
        stored = record.content(conn, tenant, row.id)
        steps = tuple(stored["reasoning_steps"])
        content = Content(stored["text_ar"], stored["summary_ar"], steps)
        return content, record.claims(conn, tenant, row.id)

    def _reasons(
        self, conn: Connection, tenant: UUID, row: DraftRow, flags: list[str]
    ) -> list[dict[str, str]]:
        if "evidence_changed" not in flags:
            return []
        return changes(self.ports.lookup, tenant, *self._written(conn, tenant, row))

    def _stale(self, conn: Connection, tenant: UUID, row: DraftRow) -> DraftConflict:
        """رفض المسودة المعلّمة، ومعه سبب كل دليل تغيّر."""
        found = self._reasons(conn, tenant, row, self._flags(conn, tenant, row))
        why = "؛ ".join(dict.fromkeys(r["message_ar"] for r in found))
        return DraftConflict("stale", f"{_STALE}. السبب: {why}" if why else _STALE)

    def _flags(self, conn: Connection, tenant: UUID, row: DraftRow) -> list[str]:
        flags = []
        if row.evidence_digest is not None:
            content, claims = self._written(conn, tenant, row)
            cited, numbers = cited_evidence(content, claims), numbers_in(content, claims)
            if digest(self.ports.lookup, tenant, cited, numbers) != row.evidence_digest:
                flags.append("evidence_changed")
        if published(conn, row.framework_id)[0].version_id != row.framework_version_id:
            flags.append("framework_changed")
        return flags

    def _view(self, conn: Connection, subject: Subject, row: DraftRow) -> dict[str, Any]:
        tenant = subject.tenant_id
        content = record.content(conn, tenant, row.id)
        notes = content.pop("notes_ar", None)
        claims = [claim_document(tenant, row, c) for c in record.claims(conn, tenant, row.id)]
        flags = self._flags(conn, tenant, row)
        doc = {
            "id": str(row.id), "tenant_id": str(tenant), "subcriterion_id": str(row.node_id),
            "status": row.status, "kind": "llm_assisted", "market": row.market,
            "document_type": row.document_type, "register": row.register,
            "situation": row.situation, "register_matrix_version": row.register_matrix_version,
            "framework_version_id": str(row.framework_version_id), "revision": row.revision,
            "evidence_item_ids": [str(i) for i in row.evidence_item_ids],
            "claim_ids": [c["id"] for c in claims],
            "model_invocation_id": None if row.model_invocation_id is None
            else str(row.model_invocation_id),
            "requested_by": str(row.requested_by), "created_at": _iso(row.created_at),
            "flags": flags,
            "invalidated": {"reason": "market_changed",
                            "at": _iso(row.invalidated_at) or _iso(self._clock())}
            if self._invalidated(tenant, row) else None,
            "review": None if row.reviewed_by is None else
            {"decision": row.review_decision, "reviewer_id": str(row.reviewed_by),
             "notes_ar": notes, "decided_at": _iso(row.reviewed_at)},
            **content,
        }  # fmt: skip
        if row.ruleset_version is not None:
            doc["ruleset_version"] = row.ruleset_version
        validate("draft-section", doc)
        for claim in claims:
            validate("claim", claim)
        pending = None if row.pending_until is None else {
            "message": PENDING_MESSAGE, "retry_at": _iso(row.pending_until)}  # fmt: skip
        return {"draft": doc, "claims": claims, "pending": pending,
                "flag_reasons": self._reasons(conn, tenant, row, flags)}  # fmt: skip


def invalidate(
    conn: Connection, tenant_id: UUID, actor: Actor, old: str | None, new: str | None
) -> None:
    """يبطل مسودات السوق السابق في معاملة تغييره نفسها (Q-285)؛ يسجله الإقلاع خطافاً لإعدادات
    المستأجر. حدث واحد بعددها."""
    count = record.invalidate_all(conn, new, datetime.now(UTC))
    if count and audit_wired(INVALIDATED):
        append(conn, tenant_id=tenant_id, actor=actor, action=INVALIDATED, resource_type="draft",
               details={"reason": "market_changed", "drafts": count, "from": old,
                        "to": new})  # fmt: skip
