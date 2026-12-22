"""ربط دليل قائم بمعيار آخر، وتأكيد المراجعة بعد تغيّر الإطار (C4، T-106-cont؛ DS-06.R007).

- **الربط** (``link``، ``evidence.link`` على معيار البند الهدف و ``evidence.read`` على الأصل؛
  Q-276): دليل جديد ``draft`` بالملف نفسه (معرّفه وبصمته) بلا رفع، يمر بدورة الاعتماد نفسها، فاعتماد
  الأصل لمعياره لا ينسحب على غيره. الأصل المعتمد الحالي من نوع ملف وحده، والربط بدليل مربوط يعود إلى
  أصله الأول. المرفقات أدلة مستقلة: تُربط كل منها بنفسها. قفل المعيار الهدف يمنعه كأي دليل جديد.
- **التأكيد** (``confirm_review``): مراجع غير الرافع (``evidence.approve``) يؤكد أن الدليل ما زال
  صالحاً بعد تغيّر بنده أو حذفه، فيُغلق العلم بحدث ``evidence.review_confirmed`` ويعود
  احتسابه إن كان موقوفاً (Q-298). ومن لا يراه صالحاً
  يطلب بديلاً. لا يغير حالة الدليل ولا ربطه.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any
from uuid import UUID, uuid4

from app.evidence import record
from app.evidence.base import CREATED, REVIEWED, audit_wired, guarded
from app.evidence.decisions import Decisions
from app.evidence.model import LOCKED, EvidenceConflict, uuid_of
from app.evidence.record import NewItem
from app.evidence.service import _current_node
from app.policy.api import Subject, require
from app.shared.tenancy import Connection

FLAGS = ("changed", "removed", "moved")


class Links(Decisions):
    def link(
        self,
        conn: Connection,
        subject: Subject,
        item_id: UUID,
        body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:
        node_id = uuid_of(body.get("subcriterion_id"), "subcriterion_id", required=True)
        assert node_id is not None  # noqa: S101 - required
        requirement = uuid_of(body.get("requirement_id"), "requirement_id")
        wanted_unit = uuid_of(body.get("unit_id"), "unit_id")
        now, tenant = self._clock(), subject.tenant_id
        with guarded(conn, tenant):
            it = record.item(conn, item_id)
            require(subject, "evidence.read", self._item_resource(conn, subject, it))
            unit = wanted_unit or it.unit_id
            node = _current_node(conn, node_id)
            self._check_link(conn, node, requirement, unit)
            require(
                subject, "evidence.link", self._resource(conn, subject, node.criterion_key, unit)
            )
            # قفل صف الأصل يسلسل الروابط المتزامنة منه، فلا يتكرر ربط
            root = record.item(conn, it.linked_from_id or it.id, lock=True)
            if it.kind != "file" or not it.current or not root.current:
                raise EvidenceConflict("not_linkable", "يُربط دليل الملف المعتمد الحالي وحده")
            same = record.items(
                conn,
                "(id = %s OR linked_from_id = %s) AND subcriterion_id = %s"
                " AND requirement_id IS NOT DISTINCT FROM %s AND status <> 'rejected'"
                " AND superseded_by IS NULL",
                (root.id, root.id, node.id, requirement),
            )
            if same:
                raise EvidenceConflict("already_linked", "الدليل مربوط بهذا البند ومتطلبه")
            day = record.lock_day(conn, tenant, root)
            if record.locked(conn, tenant, node.criterion_key, day):
                raise LOCKED
            title, description = record.title(conn, tenant, root)
            new = NewItem(
                uuid4(),
                "file",
                node.framework_id,
                node.id,
                node.criterion_key,
                requirement,
                unit,
                title,
                description,
                root.evidence_date,
                subject.user_id,
                now,
                file_id=root.file_id,
                sha256=root.sha256,
                media_type=root.media_type,
                size_bytes=root.size_bytes,
                linked_from_id=root.id,
            )
            record.insert_item(conn, tenant, new)
            details = {"criterion_key": node.criterion_key, "linked_from": str(root.id)}
            self._audit(conn, subject, ip, CREATED, new.id, details, now)
        return {
            "id": str(new.id),
            "status": "draft",
            "criterion_key": node.criterion_key,
            "sha256": root.sha256,
            "linked_from_id": str(root.id),
        }

    def confirm_review(
        self, conn: Connection, subject: Subject, item_id: UUID, ip: str | None = None
    ) -> dict[str, Any]:
        if not audit_wired(REVIEWED):
            raise EvidenceConflict(
                "review_unaudited",
                "تأكيد المراجعة يتطلب حدث تدقيق evidence.review_confirmed في العقد",
            )
        now = self._clock()
        with guarded(conn, subject.tenant_id):
            it = record.item(conn, item_id, lock=True)
            source = None if it.linked_from_id is None else record.item(conn, it.linked_from_id)
            self._require_other_hands(conn, subject, "evidence.approve", it, source)
            if not it.current:
                raise EvidenceConflict("not_approved", "تُؤكد مراجعة الدليل المعتمد الحالي وحده")
            closed = record.resolve_reviews(conn, it.id, subject.user_id, now, FLAGS)
            if not closed:
                raise EvidenceConflict("nothing_to_review", "لا علم مراجعة مفتوح على هذا الدليل")
            self._audit(
                conn,
                subject,
                ip,
                REVIEWED,
                it.id,
                {"criterion_key": it.criterion_key, "reasons": closed},
                now,
            )
            remaining = record.reviews(conn, it)
        return {"id": str(it.id), "confirmed": closed, "review": remaining}
