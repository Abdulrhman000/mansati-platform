"""قراءات سجل الأدلة (C4، T-106؛ DS-06.R007، DS-10.R032، A6).

- ``list_items``: الأدلة مصفاة ومقصورة على نطاق الفاعل، الأحدث أولاً: قرار ``evidence.read`` لكل
  معيار ولكل إدارة ممنوحة (``_allowed``)، وما لا تغطيه منحه لا يُعد ولا يُعاد (صفر تسرب).
  الصفحة وحدها يُفك عنوانها وبياناتها الوصفية.
- ``get``: دليل بأدلته الفرعية، وقيم سلسلته إن كان مؤشراً.
- ``series`` و ``series_batch``: السلسلة بصيغة ``kpi-series`` 1.1.0 (بمنهجيتها)، واحدة أو دفعة.
- ``review_flags``: أعلام المراجعة وحدها للمستهلكين (محرك الفجوات)، بلا فك ولا تدقيق قراءة شخصية.
- ``summary`` و ``context``: مجاميع معيار من الفهرس (Code-to-Data) بلا ملف خام.
- ``readiness``: قائمة جاهزية اليوم الأول (X-11) لآخر نسخة منشورة من إطار: لكل بند متطلباته بعدد
  المعتمد والمعلّق والمرفوض، وتغطية فترات النتائج المطلوبة، وأقفاله، وعدد أدلته الموسومة للمراجعة؛ و
  ``detached_evidence`` الموسوم على بند ليس في آخر نسخة. المعيار خارج النطاق لا يظهر.
  ومن منحته إدارة يرى بنود الإطار كلها ليختار ما يرفع إليه، والأعداد من أدلة وحداته وحدها، وعلى
  البند ``scope = "units"`` (T-117، Q-318)، فـ ``ready`` عنده جاهزية ما قدمته وحداته لا البند كله.

كل وثيقة بصيغة ``evidence-item``، وحقولها الشخصية ``***`` ما لم يملك الفاعل
``evidence.personal.read`` في نطاقها؛ الكشف الفعلي يُدقَّق (``evidence.personal_read`` خلف العقد).
الوحدة والبديل وما حل محله داخل الوثيقة (``evidence-item`` 1.4.0). وما ليس في العقد حولها لا فيها:
مفتاح المعيار، و«يُعد»، و«موقوف» (``suspended``، Q-298)، و«محل تعارض» (``disputed``) و«حُسم
لغيره» (``not_adopted``، T-116-cont)، والقفل، وأصل الربط
(``linked_from_id``)، وأسباب المراجعة المفتوحة (``review``؛ ``needs_review=1``
يصفي بها، و ``suspended=1`` بالموقوف، و ``disputed=1`` بالمجمّد، و ``counted=1`` بالمحتسب).
- ``suspended``: أدلة إطار الموقوف أو المجمّد احتسابها وسببها ومن يراجعها، في نطاق القارئ.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Set
from functools import partial
from typing import Any
from uuid import UUID

from app.evidence import conflict_record as store
from app.evidence import record
from app.evidence.base import PERSONAL_READ, PERSONAL_READ_ACTION, RESOURCE, audit_wired
from app.evidence.conflicts import RESOLVE, Conflicts
from app.evidence.index import EvidenceIndex, context_messages
from app.evidence.model import EvidenceInvalid, EvidenceNotFound, mask_personal, uuid_of
from app.evidence.record import Item
from app.framework.api import FrameworkNotFound, published
from app.organization.api import reach
from app.policy.api import (
    Awaiting,
    Deciding,
    PermissionDenied,
    Subject,
    authorize,
    require,
    roles_with,
)
from app.shared.tenancy import Connection, tenant_scope

FILTERS = {
    "framework_id": "framework_id",
    "subcriterion_id": "subcriterion_id",
    "parent_evidence_id": "parent_evidence_id",
}
Group = tuple[str, UUID | None]
"""مفتاح المعيار ووحدة الدليل."""
STATUSES = ("draft", "submitted", "approved", "rejected")


def _s(value: object) -> str | None:
    return None if value is None else str(value)


class Reads(Conflicts):
    def list_items(
        self,
        conn: Connection,
        subject: Subject,
        query: Mapping[str, str | None],
        limit: int | None = None,
        offset: int = 0,
        ip: str | None = None,
    ) -> dict[str, Any]:
        where, params = self._where(query)
        size = self.settings.default_limit if limit is None else limit
        if not 1 <= size <= self.settings.max_limit or offset < 0:
            raise EvidenceInvalid("invalid_page", f"حد الصفحة من 1 إلى {self.settings.max_limit}")
        with tenant_scope(conn, subject.tenant_id):
            rows = record.items(conn, where, params, newest=True)
            groups = {(it.criterion_key, it.unit_id) for it in rows}
            read = self._allowed(conn, subject, "evidence.read", groups)
            unmask = read & self._allowed(conn, subject, PERSONAL_READ, read)
            visible = [it for it in rows if (it.criterion_key, it.unit_id) in read]
            page = visible[offset : offset + size]
            entries = [
                self._entry(conn, subject, it, (it.criterion_key, it.unit_id) in unmask)
                for it in page
            ]
            self._personal_audit(conn, subject, ip, entries)
        return {"total": len(visible), "limit": size, "offset": offset, "items": entries}

    def awaiting(self, conn: Connection, subject: Subject) -> Awaiting:
        """الأدلة المرسلة التي يبت فيها الفاعل ويقرؤها (صندوق الاعتماد، T-211)."""
        out, deciding = Awaiting(), Deciding(subject, "evidence.approve")
        with tenant_scope(conn, subject.tenant_id):
            rows = record.items(conn, "status = 'submitted'")
            groups = {(it.criterion_key, it.unit_id) for it in rows}
            read = self._allowed(conn, subject, "evidence.read", groups)
            for it in rows:
                group = (it.criterion_key, it.unit_id)
                if group not in read:
                    continue
                origin = None if it.linked_from_id is None else record.item(conn, it.linked_from_id)
                out.add(
                    deciding.verdict(
                        group,
                        partial(self._resource, conn, subject, *group),
                        {it.submitted_by, None if origin is None else origin.submitted_by},
                    ),
                    partial(self._waiting_item, conn, subject, it),
                )
        return out

    @staticmethod
    def _waiting_item(conn: Connection, subject: Subject, it: Item) -> dict[str, Any]:
        return {
            "id": str(it.id),
            "title_ar": record.title(conn, subject.tenant_id, it)[0],
            "since": it.created_at.isoformat(),
            "criterion_key": it.criterion_key,
        }

    def get(
        self, conn: Connection, subject: Subject, item_id: UUID, ip: str | None = None
    ) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            it = record.item(conn, item_id)
            resource = self._item_resource(conn, subject, it)
            require(subject, "evidence.read", resource)
            unmask = authorize(subject, PERSONAL_READ, resource).allowed
            entry = self._entry(conn, subject, it, unmask)
            children = [
                self._entry(conn, subject, c, unmask)
                for c in record.items(conn, "parent_evidence_id = %s", (it.id,))
            ]
            self._personal_audit(conn, subject, ip, [entry, *children])
            series = self._series_doc(conn, subject, it) if it.kpi_series_id else None
        return {**entry, "sub_evidence": children, "kpi_series": series}

    def series(self, conn: Connection, subject: Subject, series_id: UUID) -> dict[str, Any]:
        """السلسلة بصيغة ``kpi-series`` ودليلها وحالته (قيمها لا تُعد قبل اعتماده)."""
        with tenant_scope(conn, subject.tenant_id):
            it = record.series_item(conn, series_id)
            require(subject, "evidence.read", self._item_resource(conn, subject, it))
            doc = self._series_doc(conn, subject, it)
        return {
            "series": doc,
            "evidence_id": str(it.id),
            "status": it.status,
            "counted": it.counted,
        }

    def series_batch(
        self, conn: Connection, subject: Subject, series_ids: Collection[UUID]
    ) -> dict[str, dict[str, Any]]:
        """قراءة دفعة (Q-292 البند 4): ``series`` لكل معرّف باستعلامات ثابتة العدد. معرّف السلسلة ←
        النتيجة نفسها؛ سلسلة غير موجودة أو خارج النطاق ترفض الدفعة كلها كما ترفض ``series``."""
        wanted = list(dict.fromkeys(series_ids))
        with tenant_scope(conn, subject.tenant_id):
            found = {it.kpi_series_id: it for it in record.series_items(conn, wanted)}
            missing = [s for s in wanted if s not in found]
            if missing:
                raise EvidenceNotFound("لا سلسلة مؤشر بهذا المعرّف")
            for sid in wanted:
                it = found[sid]
                require(subject, "evidence.read", self._item_resource(conn, subject, it))
            docs = self._series_docs(conn, subject, wanted)
        return {
            str(sid): {
                "series": docs[sid],
                "evidence_id": str(found[sid].id),
                "status": found[sid].status,
                "counted": found[sid].counted,
            }
            for sid in wanted
        }

    def review_flags(self, conn: Connection, subject: Subject) -> dict[str, list[str]]:
        """أعلام المراجعة المفتوحة وحدها (Q-291 البند 13): معرّف الدليل ← أسبابه (``changed``
        و ``removed`` و ``moved`` و ``source_replaced``) كما في ``review`` لـ ``needs_review=1``،
        لما في نطاق ``evidence.read`` للفاعل. بلا فك عنوان ولا بيانات شخصية، فلا تدقيق قراءة
        شخصية."""
        with tenant_scope(conn, subject.tenant_id):
            rows = record.review_flags(conn)
            read = self._allowed(conn, subject, "evidence.read", {(r[1], r[2]) for r in rows})
        return {str(item): reasons for item, key, unit, reasons in rows if (key, unit) in read}

    def suspended(
        self, conn: Connection, subject: Subject, framework_id: UUID
    ) -> tuple[list[dict[str, Any]], dict[str, str]]:
        """الأدلة المعتمدة الموقوف احتسابها حتى يبت إنسان: تغيّر نص بنودها (``changed``، Q-298)، أو
        أرقامها محل تعارض (``disputed``، T-116-cont؛ ``conflict_ids`` تعارضاتها)، مما يقرؤه الفاعل
        (``evidence.read``)، بلا عنوان ولا اسم؛ ثم ما خرج عن قراءته: معرّفه ← مفتاح معياره، ليعدّه
        المستدعي ولا يعرض معرّفه. ``reviewers``: الإجراء وأدواره ونطاقه، لا أشخاص؛ و
        ``can_review`` للفاعل نفسه بفصل المهام."""
        with tenant_scope(conn, subject.tenant_id):
            out: list[dict[str, Any]] = []
            hidden: dict[str, str] = {}
            disputes = {d.evidence_id: d for d in record.disputes(conn, framework_id)}
            open_ids = {c for d in disputes.values() for c in d.conflict_ids}
            found = {c.id: c for c in store.conflicts(conn, open_ids)} if open_ids else {}
            for s in record.suspensions(conn, framework_id):
                resource = self._resource(conn, subject, s.criterion_key, s.unit_id, s.evidence_id)
                if not authorize(subject, "evidence.read", resource).allowed:
                    hidden[str(s.evidence_id)] = s.criterion_key
                    continue
                dispute = disputes.pop(s.evidence_id, None)
                uploaders = [u for u in (s.submitted_by, s.source_submitted_by) if u is not None]
                out.append(
                    {
                        "evidence_id": str(s.evidence_id),
                        "kind": s.kind,
                        "node_id": str(s.node_id),
                        "node_code": s.node_code,
                        "criterion_key": s.criterion_key,
                        "unit_id": _s(s.unit_id),
                        "reason": "changed",
                        "conflict_ids": [str(c) for c in dispute.conflict_ids] if dispute else [],
                        "changed_fields": s.changed_fields,
                        "from_version_no": s.from_version_no,
                        "to_version_no": s.to_version_no,
                        "requirement_lost": s.requirement_lost,
                        "reviewers": {
                            "action": "evidence.approve",
                            "roles": roles_with("evidence.approve"),
                            "not_uploader": True,
                        },
                        "can_review": all(
                            authorize(
                                subject, "evidence.approve", resource, {"submitted_by": u}
                            ).allowed
                            for u in uploaders
                        ),
                    }
                )
            for d in disputes.values():
                resource = self._resource(conn, subject, d.criterion_key, d.unit_id, d.evidence_id)
                if not authorize(subject, "evidence.read", resource).allowed:
                    hidden[str(d.evidence_id)] = d.criterion_key
                    continue
                out.append(
                    {
                        "evidence_id": str(d.evidence_id),
                        "kind": d.kind,
                        "node_id": str(d.node_id),
                        "node_code": d.node_code,
                        "criterion_key": d.criterion_key,
                        "unit_id": _s(d.unit_id),
                        "reason": "disputed",
                        "conflict_ids": [str(c) for c in d.conflict_ids],
                        "changed_fields": [],
                        "from_version_no": None,
                        "to_version_no": None,
                        "requirement_lost": False,
                        "reviewers": {
                            "action": RESOLVE,
                            "roles": roles_with(RESOLVE),
                            "not_uploader": True,
                        },
                        "can_review": all(
                            self.may_decide(conn, subject, found[c]) for c in d.conflict_ids
                        ),
                    }
                )
        return out, hidden

    def _series_doc(self, conn: Connection, subject: Subject, it: Item) -> dict[str, Any]:
        assert it.kpi_series_id is not None  # noqa: S101
        return self._series_docs(conn, subject, [it.kpi_series_id])[it.kpi_series_id]

    def _series_docs(
        self, conn: Connection, subject: Subject, series_ids: Collection[UUID]
    ) -> dict[UUID, dict[str, Any]]:
        values: dict[UUID, list[dict[str, str]]] = {}
        for sid, p, v, src in record.values(conn, series_ids):
            values.setdefault(sid, []).append(
                {"period": p, "value": v, "source_evidence_item_id": str(src)}
            )
        out: dict[UUID, dict[str, Any]] = {}
        for s in record.series_many(conn, series_ids):
            baseline = (
                None
                if s.baseline_value is None
                else {
                    "period": s.baseline_period,
                    "value": s.baseline_value,
                    "source_evidence_item_id": str(s.baseline_evidence_id),
                }
            )
            out[s.id] = {
                "id": str(s.id),
                "tenant_id": str(subject.tenant_id),
                "name_ar": s.name_ar,
                "unit": s.unit,
                "direction": s.direction,
                "baseline": baseline,
                "target": s.target,
                "methodology": None if s.methodology is None else s.methodology.document(),
                "values": values.get(s.id, []),
            }
        return out

    # --- الفهرس (Code-to-Data) ---

    def _index(self, conn: Connection, subject: Subject, key: str) -> EvidenceIndex:
        require(subject, "evidence.read", self._resource(conn, subject, key, None))
        return EvidenceIndex.load(conn, self.settings.index).restrict([key])

    def summary(self, conn: Connection, subject: Subject, key: str) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            return self._index(conn, subject, key).summary(key)

    def context(self, conn: Connection, subject: Subject, key: str) -> list[dict[str, str]]:
        """رسائل السياق لبوابة النماذج: مجاميع ومراجع معتمدة محدودة، بلا ملف خام (DS-10.R032)."""
        with tenant_scope(conn, subject.tenant_id):
            index = self._index(conn, subject, key)
        return context_messages(
            index.summary(key), index.approved_refs(key, self.settings.index.context_items)
        )

    def readiness(self, conn: Connection, subject: Subject, framework_id: UUID) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            try:
                nodes = published(conn, framework_id)
            except FrameworkNotFound as exc:
                raise EvidenceNotFound(str(exc)) from exc
            keys = sorted({n.criterion_key for n in nodes})
            decisions = {
                k: authorize(subject, "evidence.read", self._resource(conn, subject, k, None))
                for k in keys
            }
            allowed = [k for k in keys if decisions[k].allowed]
            units = (
                reach(conn, subject, "evidence.read", RESOURCE)
                if len(allowed) < len(keys)
                else set()
            )
            if not allowed and not units:
                raise PermissionDenied(decisions[keys[0]]) if keys else EvidenceNotFound("لا بنود")
            shown = keys if units else allowed
            mine = [
                n
                for n in nodes
                if n.criterion_key in shown and (n.requirements or n.results_periods)
            ]
            index = EvidenceIndex.load(conn, self.settings.index).restrict(allowed, units)
            locks = record.locks(conn, shown)
            flagged = record.flagged(conn, framework_id, allowed, units)
        found = index.readiness(mine)
        latest = {n.id for n in nodes}
        out = []
        for n in mine:
            got = found.get(str(n.id), {"requirements": {}, "periods": {}})
            reqs = []
            for r in n.requirements:
                approved, pending, rejected, baseline, suspended = got["requirements"].get(
                    str(r.id), (0, 0, 0, 0, 0)
                )
                ready = approved > 0 and (not r.requires_baseline or baseline > 0)
                reqs.append(
                    {
                        "requirement_id": str(r.id),
                        "description_ar": r.description_ar,
                        "type": r.type,
                        "weight": None if r.weight is None else format(r.weight, "f"),
                        "requires_baseline": r.requires_baseline,
                        "approved": approved,
                        "pending": pending,
                        "rejected": rejected,
                        "suspended": suspended,
                        "ready": ready,
                    }
                )
            periods = [
                {"period": p, "covered": got["periods"].get(p, False)} for p in n.results_periods
            ]
            out.append(
                {
                    "node_id": str(n.id),
                    "code": n.code,
                    "kind": n.kind,
                    "title_ar": n.title_ar,
                    "criterion_key": n.criterion_key,
                    "scope": "criterion" if n.criterion_key in allowed else "units",
                    "requirements": reqs,
                    "results_periods": periods,
                    "locked_periods": [p for k, p in locks if k == n.criterion_key],
                    "needs_review": sum(c for node, c in flagged if node == n.id),
                    "ready": all(r["ready"] for r in reqs) and all(p["covered"] for p in periods),
                }
            )
        version = nodes[0].version_no if nodes else None
        return {
            "framework_id": str(framework_id),
            "version_no": version,
            "nodes": out,
            "ready": sum(n["ready"] for n in out),
            "total": len(out),
            "detached_evidence": sum(c for node, c in flagged if node not in latest),
        }

    # --- مساعدات ---

    def _allowed(
        self, conn: Connection, subject: Subject, action: str, groups: Set[Group]
    ) -> set[Group]:
        """ما تغطيه المنح من أزواج (معيار، وحدة). منحة تقبل المعيار بلا وحدة تقبله بأي وحدة، ومنحة
        تقبل الوحدة بلا معيار تقبلها لأي معيار؛ فالقرارات بعدد المعايير والمنح لا بعدد الوحدات."""
        keys = {
            k
            for k in sorted({k for k, _ in groups})
            if authorize(subject, action, self._resource(conn, subject, k, None)).allowed
        }
        rest = any(k not in keys for k, _ in groups)
        units = reach(conn, subject, action, RESOURCE) if rest else set()
        return {(k, u) for k, u in groups if k in keys or str(u) in units}

    @staticmethod
    def _where(query: Mapping[str, str | None]) -> tuple[str, list[Any]]:
        parts: list[str] = ["TRUE"]
        params: list[Any] = []
        for name, column in FILTERS.items():
            value = uuid_of(query.get(name), name)
            if value is not None:
                parts.append(f"{column} = %s")
                params.append(value)
        if query.get("criterion"):
            parts.append("criterion_key = %s")
            params.append(query["criterion"])
        status = query.get("status")
        if status:
            if status not in STATUSES:
                raise EvidenceInvalid("invalid_status", "الحالة غير معروفة")
            parts.append("status = %s")
            params.append(status)
        if query.get("root") in ("1", "true"):
            parts.append("parent_evidence_id IS NULL")
        if query.get("counted") in ("1", "true"):
            parts.append(record.counted_sql("items"))
        if query.get("suspended") in ("1", "true"):
            parts.append(record.suspended_sql("items"))
        if query.get("disputed") in ("1", "true"):
            parts.append(record.disputed_sql("items"))
        if query.get("needs_review") in ("1", "true"):
            parts.append("status <> 'rejected' AND superseded_by IS NULL")
            parts.append(record.NEEDS_REVIEW)
        return " AND ".join(parts), params

    def _entry(self, conn: Connection, subject: Subject, it: Item, unmask: bool) -> dict[str, Any]:
        title, description = record.title(conn, subject.tenant_id, it)
        file = meta = None
        if it.file_id is not None:
            system = Subject.for_system(subject.tenant_id, subject.license_state)
            f = self.files.get(conn, system, it.file_id)
            file = {
                "sha256": f.sha256,
                "media_type": f.media_type,
                "size_bytes": f.size_bytes,
                "original_name": f.original_name,
            }
            meta = dict(f.metadata)
        doc = {
            "id": str(it.id),
            "tenant_id": str(subject.tenant_id),
            "subcriterion_id": str(it.subcriterion_id),
            "requirement_id": _s(it.requirement_id),
            "kind": it.kind,
            "title_ar": title,
            "description_ar": description,
            "file": file,
            "parent_evidence_id": _s(it.parent_evidence_id),
            "extracted_metadata": meta,
            "kpi_series_id": _s(it.kpi_series_id),
            "evidence_date": None if it.evidence_date is None else it.evidence_date.isoformat(),
            "status": it.status,
            "submitted_by": str(it.submitted_by),
            "decided_by": _s(it.decided_by),
            "decided_at": None if it.decided_at is None else it.decided_at.isoformat(),
            "rejection_reason_ar": it.rejection_reason_ar,
            "created_at": it.created_at.isoformat(),
            "unit_id": _s(it.unit_id),
            "replaces_id": _s(it.replaces_id),
            "superseded_by": _s(it.superseded_by),
        }
        return {
            "evidence": doc if unmask else mask_personal(doc),
            "masked": not unmask,
            "criterion_key": it.criterion_key,
            "counted": it.counted,
            "suspended": it.suspended,
            "disputed": it.disputed,
            "not_adopted": it.not_adopted,
            "locked": record.item_locked(conn, subject.tenant_id, it),
            "linked_from_id": _s(it.linked_from_id),
            "review": record.reviews(conn, it),
        }

    def _personal_audit(
        self, conn: Connection, subject: Subject, ip: str | None, entries: list[dict[str, Any]]
    ) -> None:
        shown = sum(not e["masked"] for e in entries)
        if shown and audit_wired(PERSONAL_READ_ACTION):
            self._audit(
                conn, subject, ip, PERSONAL_READ_ACTION, None, {"count": shown}, self._clock()
            )
