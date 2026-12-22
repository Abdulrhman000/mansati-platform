"""دورة اعتماد الأدلة والقفل (C4، T-106؛ DS-07.R011، DS-06.R007، X-11).

- **الدورة:** ``submit`` ← ``approve`` أو ``reject`` (سبب إلزامي). البت قرار بشري (``decided_by``)
  بفصل المهام: من رفع الدليل لا يبت فيه (C21)، وفاعل النظام لا يملك الإجراء، والقاعدة ترفض
  ``decided_by`` الرافع أو الصفري. لا مسار آخر يكتب ``approved``.
- **القفل (X-11):** ``lock`` يقفل أدلة معيار لفترة (أو كله) بحدث مُدقَّق. في الفترة المقفلة لا دليل
  جديد ولا اعتماد، إلا **بديل** لدليل معتمد: يمر بالدورة نفسها، واعتماده يُحل محل الأصل ومرفقاته
  في المعاملة نفسها مع ``evidence.replaced``. القاعدة تفرض ذلك كله أيضاً (0034).
- **فك القفل (Q-277):** ``unlock`` لمالك المعيار بسبب إلزامي وحدث ``evidence.unlocked``. القفل
  المفكوك يبقى صفاً بفاعله وسببه، والقفل من جديد صف جديد.
- **الربط بدليل قائم (Q-276):** يرسله من يملك ``evidence.link``، ولا يعتمده رافع الأصل ولا من ربطه،
  ولا يُعتمد بعد أن حل بديل محل الأصل.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import date
from typing import Any
from uuid import UUID, uuid4

from app.evidence import conflict_record, record
from app.evidence.base import (
    APPROVED,
    LOCKED_ACTION,
    REJECTED,
    REPLACED,
    SUBMITTED,
    UNLOCKED,
    audit_wired,
    guarded,
)
from app.evidence.model import (
    LOCKED,
    MAX_REASON,
    EvidenceConflict,
    EvidenceNotFound,
    period_bounds,
    text,
    uuid_of,
)
from app.evidence.record import Item
from app.evidence.service import Lifecycle
from app.framework.api import FrameworkNotFound, criterion_key, published
from app.policy.api import Subject, require
from app.shared.tenancy import Connection


class Decisions(Lifecycle):
    # --- الدورة ---

    def submit(
        self, conn: Connection, subject: Subject, item_id: UUID, ip: str | None = None
    ) -> dict[str, Any]:
        now = self._clock()
        with guarded(conn, subject.tenant_id):
            it = record.item(conn, item_id, lock=True)
            # البديل والربط يرسلهما من فتحهما (``evidence.replace`` و ``evidence.link``)
            if it.linked_from_id is not None:
                action = "evidence.link"
            else:
                action = "evidence.replace" if self._replacement(conn, it) else "evidence.submit"
            require(subject, action, self._item_resource(conn, subject, it))
            if it.status != "draft":
                raise EvidenceConflict("not_draft", "يُرسل الدليل وهو مسودة فقط")
            if it.kpi_series_id is not None and not record.values(conn, [it.kpi_series_id]):
                # الإرسال يقفل القيم، فسلسلة فارغة تبقى فارغة بعده.
                raise EvidenceConflict("empty_series", "أضف قيمة واحدة على الأقل قبل إرسال المؤشر")
            record.set_submitted(conn, it.id, now)
            self._audit(
                conn, subject, ip, SUBMITTED, it.id, {"criterion_key": it.criterion_key}, now
            )
        return {"id": str(it.id), "status": "submitted"}

    def approve(
        self, conn: Connection, subject: Subject, item_id: UUID, ip: str | None = None
    ) -> dict[str, Any]:
        return self._decide(conn, subject, item_id, "approved", None, ip)

    def reject(
        self,
        conn: Connection,
        subject: Subject,
        item_id: UUID,
        reason: object,
        ip: str | None = None,
    ) -> dict[str, Any]:
        clean = text(reason, "reason_ar", MAX_REASON)
        return self._decide(conn, subject, item_id, "rejected", clean, ip)

    def _decide(
        self,
        conn: Connection,
        subject: Subject,
        item_id: UUID,
        status: str,
        reason: str | None,
        ip: str | None,
    ) -> dict[str, Any]:
        now, tenant = self._clock(), subject.tenant_id
        superseded: list[UUID] = []
        with guarded(conn, tenant):
            # الأصل يُقفل قبل الدليل: ترتيب الإنشاء نفسه في نقل النسخ (``carry``)، فلا قفل متبادل
            peek = record.item(conn, item_id)
            numbers = status == "approved" and peek.kpi_series_id is not None
            if numbers:  # قبل أي كتابة تدقيق: ترتيب القفلين واحد في كل مسار
                conflict_record.hold(conn, tenant)
            origin = peek.linked_from_id or peek.replaces_id
            before = None if origin is None else record.item(conn, origin, lock=True)
            it = record.item(conn, item_id, lock=True)
            source = None if it.linked_from_id is None else before
            action = "evidence.approve" if status == "approved" else "evidence.reject"
            self._require_other_hands(conn, subject, action, it, source)
            if it.status != "submitted":
                raise EvidenceConflict("not_submitted", "يُبت في الدليل المرسل فقط")
            replaces = it.replaces_id
            if status == "approved":
                if replaces is not None and not audit_wired(REPLACED):
                    raise EvidenceConflict(
                        "replacement_unaudited",
                        "الاستبدال يتطلب حدث تدقيق evidence.replaced في العقد",
                    )
                if source is not None and not source.current:
                    raise EvidenceConflict(
                        "source_replaced", "حل بديل محل الدليل الأصل؛ اربط البديل بدلاً منه"
                    )
                if not self._replacement(conn, it) and record.item_locked(conn, tenant, it):
                    raise LOCKED
            record.set_decided(conn, it.id, status, subject.user_id, now, reason)
            # البت قرار على البند الحالي، فيغلق علم تغيّره (لا علم حذفه)
            record.resolve_reviews(conn, it.id, subject.user_id, now, ("changed",))
            self._audit(
                conn,
                subject,
                ip,
                APPROVED if status == "approved" else REJECTED,
                it.id,
                {"criterion_key": it.criterion_key},
                now,
            )
            if status == "approved" and replaces is not None:
                old = record.item(conn, replaces, lock=True)
                superseded = record.supersede(conn, old, it.id)
                self._audit(
                    conn,
                    subject,
                    ip,
                    REPLACED,
                    it.id,
                    {
                        "replaces": str(old.id),
                        "superseded": len(superseded),
                        "criterion_key": it.criterion_key,
                    },
                    now,
                )
            if numbers:  # رقم معتمد جديد: ما خالفه يُجمَّد في المعاملة نفسها (T-116-cont)
                conflict_record.refresh(conn, tenant, now)
        return {
            "id": str(it.id),
            "status": status,
            "decided_at": now.isoformat(),
            "superseded": [str(i) for i in superseded],
        }

    def _require_other_hands(
        self, conn: Connection, subject: Subject, action: str, it: Item, source: Item | None
    ) -> None:
        """الإذن بفصل المهام عن الرافع، وعن رافع الأصل إن كان الدليل ربطاً بدليل قائم."""
        resource = self._item_resource(conn, subject, it)
        for one in (it, source):
            if one is not None:
                require(subject, action, resource, {"submitted_by": one.submitted_by})

    @staticmethod
    def _replacement(conn: Connection, it: Item) -> bool:
        if it.replaces_id is not None:
            return True
        if it.parent_evidence_id is None:
            return False
        return record.item(conn, it.parent_evidence_id).replaces_id is not None

    # --- القفل (X-11) ---

    def lock(
        self, conn: Connection, subject: Subject, body: Mapping[str, Any], ip: str | None = None
    ) -> dict[str, Any]:
        """يقفل أدلة معيار ``criterion`` في إطار ``framework_id`` لفترة ``period`` (أو كله)."""
        if not audit_wired(LOCKED_ACTION):
            raise EvidenceConflict(
                "lock_unaudited", "القفل يتطلب حدث تدقيق evidence.locked في العقد"
            )
        framework_id, code = self._lock_target(body)
        period = text(body.get("period"), "period", 7, required=False)
        bounds: tuple[date, date] | None = None if period is None else period_bounds(period)
        now = self._clock()
        with guarded(conn, subject.tenant_id):
            try:
                nodes = published(conn, framework_id)
            except FrameworkNotFound as exc:
                raise EvidenceNotFound(str(exc)) from exc
            key = criterion_key(nodes[0].framework_code, code)
            if not any(n.criterion_key == key for n in nodes):
                raise EvidenceNotFound("لا معيار بهذا الرمز في آخر نسخة منشورة")
            require(subject, "evidence.lock", self._resource(conn, subject, key, None))
            created = record.insert_lock(
                conn,
                subject.tenant_id,
                uuid4(),
                nodes[0].framework_id,
                key,
                period,
                bounds,
                subject.user_id,
                now,
            )
            if created:
                self._audit(
                    conn,
                    subject,
                    ip,
                    LOCKED_ACTION,
                    None,
                    {"criterion_key": key, "period": period},
                    now,
                )
        return {
            "criterion_key": key,
            "period": period,
            "created": created,
            "locked_at": now.isoformat(),
        }

    def unlock(
        self, conn: Connection, subject: Subject, body: Mapping[str, Any], ip: str | None = None
    ) -> dict[str, Any]:
        """يفك قفل معيار لفترة بعينها (أو القفل الكامل حين لا ``period``) بسبب إلزامي.

        لا يُشترط أن يبقى المعيار في آخر نسخة: قفل معيار حُذف يُفك أيضاً."""
        if not audit_wired(UNLOCKED):
            raise EvidenceConflict(
                "unlock_unaudited", "فك القفل يتطلب حدث تدقيق evidence.unlocked في العقد"
            )
        framework_id, code = self._lock_target(body)
        period = text(body.get("period"), "period", 7, required=False)
        if period is not None:
            period_bounds(period)
        reason = text(body.get("reason_ar"), "reason_ar", MAX_REASON) or ""
        now = self._clock()
        with guarded(conn, subject.tenant_id):
            try:
                nodes = published(conn, framework_id)
            except FrameworkNotFound as exc:
                raise EvidenceNotFound(str(exc)) from exc
            key = criterion_key(nodes[0].framework_code, code)
            require(subject, "evidence.unlock", self._resource(conn, subject, key, None))
            lock_id = record.release_lock(conn, key, period, subject.user_id, now, reason)
            if lock_id is None:
                raise EvidenceConflict("not_locked", "لا قفل قائم لهذا المعيار في هذه الفترة")
            self._audit(
                conn,
                subject,
                ip,
                UNLOCKED,
                lock_id,
                {"criterion_key": key, "period": period},
                now,
            )
            remaining = [p for _, p in record.locks(conn, [key])]
        return {
            "criterion_key": key,
            "period": period,
            "unlocked_at": now.isoformat(),
            "remaining_locks": remaining,
        }

    @staticmethod
    def _lock_target(body: Mapping[str, Any]) -> tuple[UUID, str]:
        framework_id = uuid_of(body.get("framework_id"), "framework_id", required=True)
        code = text(body.get("criterion"), "criterion", 20)
        assert framework_id is not None and code is not None  # noqa: S101 - required
        return framework_id, code
