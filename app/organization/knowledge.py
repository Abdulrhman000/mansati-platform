"""خدمة المعرفة المؤسسية (C2، T-103): القاموس المؤسسي، والدروس المستفادة، والملف القيادي
(DS-02.R007، DS-05.R005، G-12، X-19).

**دورة واحدة للثلاثة:** ``save`` تكتب نسخة ``pending`` بإنسان، و ``decide`` يعتمدها أو يرفضها أو
يسحب المعتمدة إنسان آخر (409 ``separation_of_duties`` لمحررها، والقاعدة تمنعه أيضاً). المعتمد يبقى
سارياً حتى تُعتمد نسخة أحدث. لا مسار لفاعل النظام ولا لنموذج.

- **القاموس:** الاسم (مصطلحاً أو مرادفاً) لمدخل معتمد واحد؛ يُفحص عند الاعتماد (409 ``term_taken``).
- **الدرس:** مصدره إلزامي نصاً، ومعرّف دليله اختياري: يقرؤه الفاعل عند الحفظ، ويُشترط أن يكون معتمداً
  عند الاعتماد. وحدته تعطيه نطاق الإدارة. والمعتمد وحده يُقارن به (``similar``).
- **الملف القيادي:** لشخص في الرسم، وتفضيلاته صريحة يقر المعتمِد أن صاحبها أو مكتبه وافق عليها
  (``approval_source``). بيانات شخصية: ``***`` لمن لا يملك ``org.personal.read``، وكشفها يُدقَّق.

**الحجب حتى ضم العقود المقترحة:** 409 ``contract_pending`` لكل عملية ما لم يكن عقد النوع وإجراءاه في
``audit-event`` موجودين؛ لا اعتماد بلا تدقيق. التدقيق بلا نص: المعرّفات والنسخة والقرار.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from fractions import Fraction
from functools import partial
from typing import Any
from uuid import UUID, uuid4

from app.audit.api import Actor, append
from app.evidence.api import EvidenceNotFound, EvidenceService
from app.organization import knowledge_record as store
from app.organization.knowledge_content import (
    LONG,
    PARSERS,
    KnowledgeInvalid,
    Reader,
    names_of,
)
from app.organization.knowledge_record import Version
from app.organization.record import OrgNotFound, unit_path
from app.organization.service import (
    PERSONAL_READ,
    PERSONAL_READ_ACTION,
    WRITE_REJECTED,
    Outcome,
    audit_wired,
    mask_personal,
)
from app.organization.similarity import Match, SimilaritySettings, Text, comparable, compare
from app.policy.api import (
    Awaiting,
    Deciding,
    PermissionDenied,
    Resource,
    Subject,
    authorize,
    require,
)
from app.shared.config import Setting, load_defaults
from app.shared.contracts import list_contracts, validate
from app.shared.tenancy import Connection, tenant_scope

STATUSES = ("pending", "approved", "rejected", "superseded", "retired")
DECISIONS = ("approve", "reject", "retire")
SOURCES = ("owner", "office")


@dataclass(frozen=True)
class Kind:
    contract: str
    edit: str
    approve: str
    saved: str
    decided: str


KINDS: Mapping[str, Kind] = {
    "lexicon": Kind("lexicon-entry", "org.lexicon.manage", "org.lexicon.approve",
                    "org.lexicon_saved", "org.lexicon_decided"),
    "lesson": Kind("lesson", "org.lesson.record", "org.lesson.approve",
                   "org.lesson_saved", "org.lesson_decided"),
    "persona": Kind("executive-persona", "org.persona.manage", "org.persona.approve",
                    "org.persona_saved", "org.persona_decided"),
}  # fmt: skip


class KnowledgeConflict(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


@dataclass(frozen=True)
class KnowledgeSettings:
    max_limit: int
    similarity: SimilaritySettings

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> KnowledgeSettings:
        s = load_defaults() if settings is None else settings
        return cls(
            int(s["organization.knowledge.max_limit"].value), SimilaritySettings.from_defaults(s)
        )


def _utcnow() -> datetime:
    return datetime.now(UTC)


class KnowledgeService:
    def __init__(
        self,
        ledger: EvidenceService | None,
        settings: KnowledgeSettings,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        self.ledger, self.settings, self._clock = ledger, settings, clock

    # --- القراءة ---

    def entries(
        self, conn: Connection, subject: Subject, kind: str, status: str = "approved",
        limit: int | None = None, offset: int = 0, ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """صفحة من النسخ بحالة واحدة (المعتمد افتراضياً)."""
        require(subject, "org.read", _resource(subject, kind))
        _wired(kind)
        size = self.settings.max_limit if limit is None else limit
        if status not in STATUSES or not 1 <= size <= self.settings.max_limit or offset < 0:
            raise KnowledgeInvalid(
                "invalid_page",
                f"الحالة من: {'، '.join(STATUSES)}؛ وحد الصفحة من 1 إلى {self.settings.max_limit}",
            )
        with tenant_scope(conn, subject.tenant_id):
            total, rows = store.page(conn, subject.tenant_id, kind, status, size, offset)
            items = self._present(conn, subject, kind, rows, ip)
        return {"total": total, "limit": size, "offset": offset, "items": items}

    def _present(
        self, conn: Connection, subject: Subject, kind: str, rows: list[Version], ip: str | None
    ) -> list[dict[str, Any]]:
        """الوثائق بعقدها، وحقولها الشخصية محجوبة عمن لا يملك كشفها؛ والكشف يُدقَّق."""
        docs = [_document(subject.tenant_id, v) for v in rows]
        for doc in docs:
            validate(KINDS[kind].contract, doc)
        if kind != "persona" or not docs:
            return docs
        if not authorize(subject, PERSONAL_READ, _resource(subject, kind)).allowed:
            return [mask_personal(d, KINDS[kind].contract) for d in docs]
        self._audit(conn, subject, ip, kind, PERSONAL_READ_ACTION, None, {"count": len(docs)})
        return docs

    # --- التشابه (DS-02.R007) ---

    def similar(
        self, conn: Connection, subject: Subject, body: Mapping[str, Any]
    ) -> dict[str, Any]:
        """تنبيهات بند جديد (عنوان ووصف اختياري) لم يُحفظ. قراءة فقط."""
        require(subject, "org.read", _resource(subject, "lesson"))
        _wired("lesson")
        r = Reader(body)
        r.only(("title_ar", "description_ar"))
        title, description = r.text("title_ar", LONG), r.text("description_ar", LONG, False)
        r.done({})
        return self._alerts(conn, subject, Text(title or "", description or ""), None)

    def similar_to(self, conn: Connection, subject: Subject, version_id: UUID) -> dict[str, Any]:
        """تنبيهات درس محفوظ (أي حالة) مقابل المعتمد من غيره."""
        require(subject, "org.read", _resource(subject, "lesson"))
        _wired("lesson")
        with tenant_scope(conn, subject.tenant_id):
            v = _found(store.one(conn, subject.tenant_id, "lesson", version_id))
        return self._alerts(conn, subject, _text(v), v.entry_id)

    def _alerts(
        self, conn: Connection, subject: Subject, new: Text, own: UUID | None
    ) -> dict[str, Any]:
        rules = self.settings.similarity
        with tenant_scope(conn, subject.tenant_id):
            known = [
                v for v in store.approved(conn, subject.tenant_id, "lesson") if v.entry_id != own
            ]
        found = [(m, v) for v in known if (m := compare(new, _text(v), rules)) is not None]
        found.sort(key=lambda pair: (-pair[0].score, str(pair[1].id)))
        status = "alert" if found else "none_found"
        if not known:
            status = "nothing_to_compare"
        elif not comparable(new, rules):
            status = "text_too_short"
        return {
            "status": status,
            "compared": len(known),
            "threshold": _decimal(rules.threshold),
            "alerts": [_alert(m, v) for m, v in found],
        }

    # --- الكتابة ---

    def save(
        self, conn: Connection, subject: Subject, kind: str, body: Mapping[str, Any],
        entry_id: UUID | None = None, ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """نسخة معلقة لمدخل جديد، أو لمدخل قائم (``entry_id``) فتُستبدل المعلقة السابقة."""
        try:
            return self._save(conn, subject, kind, body, entry_id, ip)
        except _REJECTIONS as exc:
            self._rejected(conn, subject, ip, kind, None, exc)
            raise

    def _save(
        self, conn: Connection, subject: Subject, kind: str, body: Mapping[str, Any],
        entry_id: UUID | None, ip: str | None,
    ) -> dict[str, Any]:  # fmt: skip
        tenant_id, rules = subject.tenant_id, KINDS[kind]
        with tenant_scope(conn, tenant_id):
            conn.execute(store.LOCK, (str(tenant_id),))
            unit = _unit_of(kind, body)
            path = None if unit is None else unit_path(conn, unit)
            require(subject, rules.edit, _resource(subject, kind, path))
            _wired(kind)
            content = PARSERS[kind](body)
            if unit is not None and path is None:
                raise OrgNotFound("لا وحدة بهذا المعرّف")
            last = self._previous(conn, subject, kind, entry_id)
            self._cited(conn, subject, content, ip, approved=False)
            now = self._clock()
            v = Version(
                id=uuid4(), kind=kind, entry_id=entry_id or uuid4(),
                version=1 if last is None else last.version + 1, status="pending", unit_id=unit,
                created_by=subject.user_id, created_at=now, decided_at=None, approval_source=None,
                closed_at=None, content=content, reason_ar=None,
            )  # fmt: skip
            pending = store.live(conn, tenant_id, kind, v.entry_id, "pending")
            if pending is not None:
                store.close(conn, tenant_id, pending, "superseded", subject.user_id, now)
            store.insert(conn, tenant_id, v)
            self._audit(conn, subject, ip, kind, rules.saved, v.id, _ids(v))
            (doc,) = self._present(conn, subject, kind, [v], ip)
        out: dict[str, Any] = {"entry": doc}
        if kind == "lesson":  # التنبيه يحمل دروس المستأجر كله، فلمن يقرؤها وحده
            reads = authorize(subject, "org.read", _resource(subject, kind)).allowed
            out["similar"] = self._alerts(conn, subject, _text(v), v.entry_id) if reads else None
        return out

    def _previous(
        self, conn: Connection, subject: Subject, kind: str, entry_id: UUID | None
    ) -> Version | None:
        """آخر نسخة للمدخل، بعد التصريح على وحدتها أيضاً (نقل الدرس بين وحدتين)."""
        if kind == "persona":
            if entry_id is None or not store.person_exists(conn, entry_id):
                raise OrgNotFound("لا شخص بهذا المعرّف في الرسم المؤسسي")
            return store.newest(conn, subject.tenant_id, kind, entry_id)
        if entry_id is None:
            return None
        last = _found(store.newest(conn, subject.tenant_id, kind, entry_id))
        self._require_on(conn, subject, KINDS[kind].edit, last)
        return last

    def _cited(
        self, conn: Connection, subject: Subject, content: Mapping[str, Any], ip: str | None,
        *, approved: bool,
    ) -> None:  # fmt: skip
        """دليل الدرس إن ذُكر: يقرؤه الفاعل بصلاحيته، وليس مرفوضاً ولا مستبدلاً؛ ومعتمد عند
        الاعتماد."""
        cited = content.get("source_evidence_item_id")
        if cited is None:
            return
        if self.ledger is None:
            raise KnowledgeConflict("evidence_unavailable", "خدمة الأدلة غير مهيأة")
        try:
            entry = self.ledger.get(conn, subject, UUID(cited), ip)
        except EvidenceNotFound as exc:
            raise OrgNotFound("لا دليل بهذا المعرّف") from exc
        doc = entry["evidence"]
        if doc["status"] == "rejected" or doc["superseded_by"] is not None:
            raise KnowledgeConflict("source_retired", "دليل الدرس مرفوض أو حل محله بديل")
        if approved and entry["suspended"]:
            raise KnowledgeConflict(
                "source_suspended", "تغيّر نص بند دليل الدرس في الإطار، ولا يُحتسب حتى يُراجع"
            )
        if approved and entry["disputed"]:
            raise KnowledgeConflict(
                "source_disputed", "رقم دليل الدرس محل تعارض بين مصدرين، ولا يُستخدم حتى يحسمه مراجع"
            )
        if approved and entry["not_adopted"]:
            raise KnowledgeConflict(
                "source_not_adopted", "حُسم التعارض في رقم دليل الدرس لصالح مصدر آخر"
            )
        if approved and not entry["counted"]:
            raise KnowledgeConflict("source_not_approved", "دليل الدرس لم يُعتمد بعد")

    def decide(
        self, conn: Connection, subject: Subject, kind: str, version_id: UUID,
        body: Mapping[str, Any], ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """``approve`` أو ``reject`` لنسخة معلقة، أو ``retire`` لمعتمدة. السبب إلزامي للأخيرين."""
        try:
            return self._decide(conn, subject, kind, version_id, body, ip)
        except _REJECTIONS as exc:
            self._rejected(conn, subject, ip, kind, version_id, exc)
            raise

    def _decide(
        self, conn: Connection, subject: Subject, kind: str, version_id: UUID,
        body: Mapping[str, Any], ip: str | None,
    ) -> dict[str, Any]:  # fmt: skip
        tenant_id, rules = subject.tenant_id, KINDS[kind]
        with tenant_scope(conn, tenant_id):
            conn.execute(store.LOCK, (str(tenant_id),))
            v = store.one(conn, tenant_id, kind, version_id)
            if v is None:  # لا يُكشف غياب المعرّف لمن لا يملك القرار
                require(subject, rules.approve, _resource(subject, kind))
            v = _found(v)
            self._require_on(conn, subject, rules.approve, v)
            _wired(kind)
            decision, reason, source = _decision(kind, body)
            expected = "approved" if decision == "retire" else "pending"
            if v.status != expected:
                raise KnowledgeConflict(
                    "wrong_status", "الاعتماد والرفض لنسخة معلقة، والسحب لنسخة معتمدة"
                )
            now, by = self._clock(), subject.user_id
            if decision == "retire":
                store.close(conn, tenant_id, v.id, "retired", by, now, reason)
            else:
                if v.created_by == by:
                    raise KnowledgeConflict(
                        "separation_of_duties", "فصل المهام: من حرّر النسخة لا يبتّ فيها"
                    )
                if decision == "approve":
                    self._approvable(conn, subject, v, ip)
                    current = store.live(conn, tenant_id, kind, v.entry_id, "approved")
                    if current is not None:
                        store.close(conn, tenant_id, current, "superseded", by, now)
                status = "approved" if decision == "approve" else "rejected"
                store.decide(conn, tenant_id, v.id, status, by, now, reason, source)
            if kind == "lexicon" and decision == "approve" and self.ledger is not None:
                self.ledger.refresh_conflicts(
                    conn, tenant_id
                )  # مرادف جديد قد يجمع اسمين (T-116-cont)
            details = {**_ids(v), "decision": decision}
            if source is not None:
                details["approval_source"] = source
            self._audit(conn, subject, ip, kind, rules.decided, v.id, details)
            after = _found(store.one(conn, tenant_id, kind, v.id))
            (doc,) = self._present(conn, subject, kind, [after], ip)
        return {"entry": doc}

    def _approvable(self, conn: Connection, subject: Subject, v: Version, ip: str | None) -> None:
        if v.kind == "lesson":
            self._cited(conn, subject, v.content, ip, approved=True)
        if v.kind == "lexicon":
            names = names_of(v.content)
            for other in store.approved(conn, subject.tenant_id, "lexicon"):
                taken = sorted(names[k] for k in names.keys() & names_of(other.content).keys())
                if other.entry_id != v.entry_id and taken:
                    raise KnowledgeConflict(
                        "term_taken",
                        f"«{taken[0]}» في المدخل المعتمد «{other.content['term_ar']}»؛ الاسم "
                        "لمصطلح واحد",
                    )

    def _require_on(self, conn: Connection, subject: Subject, action: str, v: Version) -> None:
        path = None if v.unit_id is None else unit_path(conn, v.unit_id)
        require(subject, action, _resource(subject, v.kind, path, v.id))

    # --- صندوق الاعتماد (T-211-cont) ---

    def awaiting(self, conn: Connection, subject: Subject) -> dict[str, Awaiting]:
        """النسخ المعلقة التي يبت فيها الفاعل، لكل نوع. الملف القيادي بلا محتواه ولا صاحبه: بيانات
        شخصية تُقرأ من مسارها فيُدقَّق كشفها."""
        out = {kind: Awaiting() for kind in KINDS}
        deciding = {kind: Deciding(subject, rules.approve) for kind, rules in KINDS.items()}
        with tenant_scope(conn, subject.tenant_id):
            for v in store.pending(conn, subject.tenant_id):
                path = None if v.unit_id is None else unit_path(conn, v.unit_id)
                verdict = deciding[v.kind].verdict(
                    v.unit_id, partial(_resource, subject, v.kind, path)
                )
                if verdict == "yes" and v.created_by == subject.user_id:  # كما في ``_decide``
                    verdict = "own"
                out[v.kind].add(verdict, partial(_waiting, v))
        return out

    # --- التدقيق ---

    def _rejected(
        self, conn: Connection, subject: Subject, ip: str | None, kind: str,
        version_id: UUID | None, exc: Exception,
    ) -> None:  # fmt: skip
        """رفض الكتابة بعد التراجع (نمط Q-256): النوع والرمز وعدد الأخطاء، بلا شيء من الطلب."""
        code, errors = "not_found", 0
        if isinstance(exc, PermissionDenied):
            state = exc.decision.license_state
            code = "forbidden" if state is None else f"license_{state}"
        elif isinstance(exc, KnowledgeInvalid):
            code, errors = exc.code, len(exc.errors)
        elif isinstance(exc, KnowledgeConflict):
            code = exc.code
        details = {"operation": kind, "code": code, "errors": errors}
        with tenant_scope(conn, subject.tenant_id):
            self._audit(conn, subject, ip, kind, WRITE_REJECTED, version_id, details, "failure")

    def _audit(
        self, conn: Connection, subject: Subject, ip: str | None, kind: str, action: str,
        version_id: UUID | None, details: Mapping[str, object], outcome: Outcome = "success",
    ) -> None:  # fmt: skip
        if not audit_wired(action):
            return
        actor = Actor(type="user", id=str(subject.user_id), ip=ip)
        append(
            conn, tenant_id=subject.tenant_id, actor=actor, action=action,
            resource_type=f"org_{kind}",
            resource_id=None if version_id is None else str(version_id),
            details=details, outcome=outcome, now=self._clock(),
        )  # fmt: skip


_REJECTIONS = (PermissionDenied, KnowledgeInvalid, KnowledgeConflict, OrgNotFound)


def _wired(kind: str) -> None:
    rules = KINDS[kind]
    if rules.contract not in list_contracts() or not (
        audit_wired(rules.saved) and audit_wired(rules.decided)
    ):
        raise KnowledgeConflict(
            "contract_pending", f"عقد {rules.contract} وإجراءا تدقيقه لم يُضما بعد"
        )


def _resource(
    subject: Subject, kind: str, path: tuple[str, ...] | None = None, row: UUID | None = None
) -> Resource:
    row_id = None if row is None else str(row)
    return Resource(f"org_{kind}", subject.tenant_id, row_id, unit_path=path)


def _waiting(v: Version) -> dict[str, Any]:
    c, item = v.content, {"id": str(v.id), "since": v.created_at.isoformat()}
    if v.kind == "persona":
        return {**item, "title_ar": f"تفضيلات ملف قيادي، النسخة {v.version}"}
    if v.kind == "lexicon":
        names = "، ".join(c["synonyms_ar"]) or "لا مرادفات"
        return {**item, "title_ar": c["term_ar"],
                "text_ar": f"{c['definition_ar']}؛ المرادفات: {names}"}  # fmt: skip
    cited = c["source_evidence_item_id"]
    advice = f"؛ المقترح: {c['recommendation_ar']}" if c["recommendation_ar"] else ""
    return {**item, "title_ar": c["title_ar"],
            "evidence_item_ids": [] if cited is None else [cited],
            "text_ar": f"{c['description_ar']}؛ الأسباب: {c['reasons_ar']}{advice}"
            f"؛ المصدر: {c['source_ar']}"}  # fmt: skip


def _found(v: Version | None) -> Version:
    if v is None:
        raise OrgNotFound("لا مدخل بهذا المعرّف")
    return v


def _unit_of(kind: str, body: Mapping[str, Any]) -> UUID | None:
    """وحدة الدرس قبل قراءة بقية الطلب، فالتصريح يسبق رسائل الفحص؛ غير الصالح يرفضه الفحص."""
    try:
        return UUID(body["unit_id"]) if kind == "lesson" else None
    except (KeyError, ValueError, TypeError, AttributeError):
        return None


def _decision(kind: str, body: Mapping[str, Any]) -> tuple[str, str | None, str | None]:
    r = Reader(body)
    r.only(("decision", "reason_ar", "approval_source"))
    decision = r.choice("decision", DECISIONS)
    reason = None
    if decision in ("reject", "retire"):
        reason = r.text("reason_ar", LONG)
    elif "reason_ar" in body:
        r.fail("reason_ar", "للرفض والسحب وحدهما")
    source = None
    if kind == "persona" and decision == "approve":
        source = r.choice("approval_source", SOURCES)
    elif "approval_source" in body:
        r.fail("approval_source", "لاعتماد الملف القيادي وحده")
    r.done({})
    return str(decision), reason, source


def _ids(v: Version) -> dict[str, object]:
    return {"entry_id": str(v.entry_id), "version": v.version}


def _iso(moment: datetime | None) -> str | None:
    return None if moment is None else moment.isoformat()


def _document(tenant_id: UUID, v: Version) -> dict[str, Any]:
    doc = {
        "id": str(v.id),
        "tenant_id": str(tenant_id),
        "entry_id": str(v.entry_id),
        "version": v.version,
        "status": v.status,
        "created_at": _iso(v.created_at),
        "decided_at": _iso(v.decided_at),
        "closed_at": _iso(v.closed_at),
        "reason_ar": v.reason_ar,
        **v.content,
    }
    return {**doc, "approval_source": v.approval_source} if v.kind == "persona" else doc


def _text(v: Version) -> Text:
    return Text(v.content["title_ar"], v.content["description_ar"])


def _decimal(value: Fraction) -> str:
    """خانتان **نحو الأسفل**: لا تُعرض درجة أعلى من المحسوبة."""
    hundredths = value.numerator * 100 // value.denominator
    return f"{hundredths // 100}.{hundredths % 100:02d}"


_TOLD = {
    "succeeded": "ونجح لأسباب",
    "stalled": "وتعثر بسبب",
}


def _alert(match: Match, v: Version) -> dict[str, Any]:
    c = v.content
    when = f" ({c['period']})" if c["period"] else ""
    told = _TOLD.get(c["outcome"], "وسُجل فيه")
    advice = f"؛ والمقترح: {c['recommendation_ar']}" if c["recommendation_ar"] else ""
    return {
        "lesson_id": str(v.id),
        "level": "information" if c["outcome"] == "succeeded" else "caution",
        "score": _decimal(match.score),
        "compared": match.compared,
        "shared_words": list(match.shared_words),
        "message_ar": f"يشبه درساً مسجلاً: «{c['title_ar']}»{when}، {told}: {c['reasons_ar']}"
        f"{advice}. المصدر: {c['source_ar']}",
        **{
            k: c[k]
            for k in ("lesson_kind", "outcome", "title_ar", "period", "reasons_ar",
                      "recommendation_ar", "source_ar", "source_evidence_item_id")
        },
    }  # fmt: skip
