"""خدمة محرك الأطر (C3، S3؛ DS-03.R027، DS-06.R002، DS-06.R003، DS-06.R004، DS-06.R005).

كل عملية خلف ``authorize()`` بحالة الرخصة وفي ``tenant_scope`` الفاعل:
- **القراءة** (``framework.read``): الأطر ونسخها وعقدها بصيغة ``framework-criterion``، والفروق.
  قائمة الأطر لمنحة معيار أو إدارة: أسماء المنشور وحده (``framework.published.read``، T-117).
  قراءة بند واحد تحمل رمز معياره فتكفيها منحة نطاق ذلك المعيار.
- **التحرير** (``framework.manage``): إنشاء إطار بمسودته الأولى، ونسخة جديدة من آخر منشورة، وإضافة
  بند وتعديله وحذفه وضبط المسطرة **في المسودة وحدها**، وقبول البند المقترح من نموذج بنداً ببند.
- **الاستيراد** (``framework.manage``): ملف XLSX بالقالب عبر منفذ الموصلات (T-016)، كله أو لا شيء:
  ينشئ الإطار أو يستبدل مسودته أو يفتح نسخة جديدة، ولا ينشر.
- **الاستخراج** (``framework.extract``، Q-263): الطلب يقرأ نص وثيقة DOCX ويحفظها ويُدرج مهمة في
  طابور المهام (C13، ``jobs.py``) ويعيد 202؛ العامل يستدعي ``Extractor`` (بوابة النماذج) ويكتب مسودة
  عقدها ``llm_assisted`` بحالة ``pending`` (``run_extraction``). لا استدعاء نموذج داخل الطلب،
  ولا نشر.
- **الحزم المرجعية** (T-105): ``framework.read`` يسردها، و ``framework.manage`` ينشئ منها مسودة في
  المستأجر بمسار الاستيراد نفسه (``_write`` والتدقيق ``framework.imported``)، كله أو لا شيء، ولا
  ينشر؛ والحزمة مقيدة بـ ``enabled_packs`` في رخصة المستأجر (C15) حين يُوصل مصدرها.
- **النشر** (``framework.publish``): فعل بشري صريح برقم النسخة التي راجعها؛ يفحص البنية والأوزان
  (مجموعها 100 لكل مستوى، أو لا أوزان إن لم ينشرها المصدر) والمسطرة والمراجعة، ثم يختم المحتوى بـ
  SHA-256 ويقفله (محفزات 0032)، ويُدقَّق ``framework.published``، ويُنشر الحدث
  ``framework.published`` في الصندوق الصادر لـ C24 (Q-264).
  فاعل النظام لا يملك الإجراء، فلا نشر آلي.
- **فصل الأيدي** (Q-260، migrations/0036): من أنشأ المسودة أو استوردها أو استخرجها أو حرّرها أو قبل
  بنداً منها (``versions.editors``) لا ينشرها؛ الرفض 409 ``separation_of_duties`` ويُدقَّق
  ``framework.publish_rejected``، وقيد القاعدة يرفضه ولو تجاوز الكود فحصه.

**التدقيق:** ``framework.published`` في العقد فيُكتب مع النشر. البقية (``framework.created`` و
``framework.version_created`` و ``framework.draft_updated`` و ``framework.imported`` و
``framework.import_rejected`` و ``framework.extracted`` و ``framework.node_reviewed``) ليست في العقد
بعد: تُكتب حين يضمها (``audit_wired``)، بلا نص المحتوى. وكذلك مقترحات T-104-cont:
``framework.publish_rejected`` و ``framework.extraction_queued`` و ``framework.extraction_failed``.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from functools import partial
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

import psycopg

from app.audit.api import Actor, append, publish_event
from app.framework import clauses, extraction_record, jobs, record, reviews
from app.framework.events import PUBLISHED_EVENT, FrameworkPublished
from app.framework.extract import Extractor, Heartbeat, parse_proposal
from app.framework.issues import Issue
from app.framework.jobs import ExtractPayload
from app.framework.model import (
    FRAMEWORK_CODE,
    FRAMEWORK_TYPES,
    UNWEIGHTED_TYPE,
    Draft,
    Node,
    check,
    check_structure,
    diff,
    ordered,
    review_pending,
    weight_text,
    without_weights,
)
from app.framework.packs import PACKS_DIR, Pack, contract_rubric, drafts, load_all, validate_all
from app.framework.preparation import CHANGED_AR, CHANNEL_TYPES, LABEL_AR, Preparation
from app.framework.record import FrameworkNotFound, Stored, Version
from app.framework.refs import criterion_code, criterion_key
from app.framework.registry import Registry, applicability, cite, entity_document
from app.framework.registry_rules import weight_issues
from app.framework.rubric import Rubric
from app.framework.xlsx import WEIGHT_SOURCE, node_of, parse, read_row
from app.identity.api import entity_jurisdiction
from app.integration.api import FileImport, FileRejected, read_tables, read_text
from app.policy.api import Awaiting, Deciding, Resource, Subject, authorize, require
from app.shared.config import Setting, load_defaults
from app.shared.contracts import load_schema
from app.shared.tenancy import Connection, tenant_scope

RESOURCE = "framework"
PUBLISHED = "framework.published"
PUBLISH_REJECTED = "framework.publish_rejected"
EXTRACTION_QUEUED = "framework.extraction_queued"
EXTRACTION_FAILED = "framework.extraction_failed"
SEPARATION = "separation_of_duties"
CLASSIFICATIONS = ("public", "internal", "confidential", "secret")
Outcome = Literal["success", "failure"]


def audit_wired(action: str) -> bool:
    """هل يضم عقد ``audit-event`` الإجراء؟ لا كتابة لإجراء خارج العقد."""
    return action in load_schema("audit-event")["properties"]["action"]["enum"]


@dataclass(frozen=True)
class FrameworkSettings:
    max_depth: int
    max_reported_errors: int
    max_document_chars: int
    max_tokens: int
    pending_retry_seconds: int = 300

    def __post_init__(self) -> None:
        if min(self.max_depth, self.max_reported_errors, self.max_document_chars,
               self.max_tokens, self.pending_retry_seconds) < 1:  # fmt: skip
            raise ValueError("إعدادات الأطر framework.* يجب أن تكون موجبة")

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> FrameworkSettings:
        s = load_defaults() if settings is None else settings
        return cls(int(s["framework.structure.max_depth"].value),
                   int(s["framework.import.max_reported_errors"].value),
                   int(s["framework.document.max_chars"].value),
                   int(s["framework.document.max_tokens"].value),
                   int(s["drafting.pending_retry_seconds"].value))  # fmt: skip


class FrameworkInvalid(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    """رُفض الطلب كاملاً: ``errors`` أول ``limit`` خطأ، و ``total`` عددها."""

    def __init__(self, issues: Sequence[Issue], limit: int, message: str | None = None) -> None:
        self.total = len(issues)
        self.errors = [i.as_dict() for i in issues[:limit]]
        self.message = message or f"رُفض الطلب كاملاً ولم يُكتب منه شيء: {self.total} خطأ"
        super().__init__(self.message)


class FrameworkConflict(Exception):  # noqa: N818
    """الحالة لا تسمح: نسخة منشورة مقفلة، أو مسودة قائمة، أو لا مسودة، أو رمز مستعمل."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


class PackNotEntitled(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    """الحزمة خارج ``enabled_packs`` في رخصة المستأجر وباقته."""

    def __init__(self, license_pack: str) -> None:
        super().__init__(license_pack)
        self.license_pack = license_pack


Entitlement = Callable[[Connection, UUID], frozenset[str]]
ExtractionQueue = Callable[[Connection, UUID, ExtractPayload, datetime], UUID]
"""يُدرج مهمة الاستخراج في معاملة المستدعي ويعيد معرّفها (``enqueue_extraction``)."""


def enqueue_extraction(
    conn: Connection, tenant_id: UUID, payload: ExtractPayload, now: datetime
) -> UUID:
    """المنفذ الفعلي: طابور المهام على PostgreSQL (C13)."""
    return jobs.enqueue(conn, tenant_id, payload, now)


"""``enabled_packs`` الفعلية للمستأجر (الرخصة ∩ الباقة، C15) داخل ``tenant_scope``."""


def valid_packs(max_depth: int, root: Path = PACKS_DIR) -> dict[str, Pack]:
    """الحزم التي اجتازت فحص المحرك والعقود والأنطولوجيا وحدها (الحزمة المعيبة لا تُعرض)."""
    packs = load_all(max_depth, root)
    _, issues = validate_all(packs)
    bad = {i.sheet.split("/", 1)[0] for i in issues}
    return {k: v for k, v in packs.items() if k not in bad}


class ExtractionUnavailable(Exception):  # noqa: N818
    """لا مستخرج مهيأ (بوابة النماذج أو نوع المهمة غير موصول)."""


def utcnow() -> datetime:
    return datetime.now(UTC)


_IMMUTABLE = FrameworkConflict("published_immutable", "النسخة المنشورة مقفلة؛ التغيير نسخة جديدة")
_SAME_HANDS = FrameworkConflict(
    SEPARATION, "لا ينشر النسخة من حرّرها أو استوردها؛ يراجعها وينشرها مستخدم آخر له صلاحية النشر"
)


@contextmanager
def _guarded(conn: Connection, tenant_id: UUID) -> Iterator[Connection]:
    """``tenant_scope`` يترجم رفض القاعدة إلى تعارض: محفز النسخة المنشورة، وقيد فصل الأيدي."""
    try:
        with tenant_scope(conn, tenant_id):
            yield conn
    except psycopg.errors.RestrictViolation as exc:
        raise _IMMUTABLE from exc
    except psycopg.errors.CheckViolation as exc:
        if exc.diag.constraint_name != "versions_publisher_not_editor":
            raise
        raise _SAME_HANDS from exc


class FrameworkService:
    def __init__(
        self, files: FileImport, settings: FrameworkSettings, extractor: Extractor | None = None,
        *, clock: Callable[[], datetime] = utcnow, packs: Mapping[str, Pack] | None = None,
        entitlement: Entitlement | None = None, queue: ExtractionQueue | None = None,
    ) -> None:  # fmt: skip
        self.files, self.settings, self.extractor, self._clock = files, settings, extractor, clock
        self._packs, self.entitlement, self.queue = packs, entitlement, queue

    @property
    def reference_packs(self) -> Mapping[str, Pack]:
        if self._packs is None:
            self._packs = valid_packs(self.settings.max_depth)
        return self._packs

    # --- القراءة ---

    def frameworks(self, conn: Connection, subject: Subject) -> list[dict[str, Any]]:
        """كل الأطر بنسخها لمن يملك ``framework.read`` على الجهة. ومن منحته معيار أو إدارة يرى
        (``framework.published.read``) أسماء المنشور وأرقام نسخه وحدها: لا مسودة ولا أثر لوجودها."""
        resource = Resource(RESOURCE, subject.tenant_id)
        whole = authorize(subject, "framework.read", resource).allowed
        if not whole:
            require(subject, "framework.published.read", resource)
        with tenant_scope(conn, subject.tenant_id):
            found = [self._summary(conn, f) for f in record.frameworks(conn)]
        return found if whole else [p for f in found if (p := _published_names(f))["versions"]]

    def get(self, conn: Connection, subject: Subject, framework_id: UUID) -> dict[str, Any]:
        require(subject, "framework.read", self._resource(subject, framework_id))
        with tenant_scope(conn, subject.tenant_id):
            return self._summary(conn, record.framework(conn, framework_id))

    def version(
        self, conn: Connection, subject: Subject, framework_id: UUID, version_no: int
    ) -> dict[str, Any]:
        """النسخة بعقدها (``framework-criterion``) ومسطرتها، وما يمنع نشرها إن كانت مسودة."""
        require(subject, "framework.read", self._resource(subject, framework_id))
        with tenant_scope(conn, subject.tenant_id):
            fw = record.framework(conn, framework_id)
            ver = record.version(conn, framework_id, version_no)
            stored = record.nodes(conn, ver.id)
            registry = self.registry(conn)
            entity = entity_jurisdiction(conn, subject.tenant_id)
        docs = _docs(fw, ver, stored)
        issues = ([] if ver.status == "published"
                  else self._publish_issues(fw, ver, stored, registry))  # fmt: skip
        return {"framework": _fw(fw), "version": ver.summary(), "rubric": _rubric(ver.rubric),
                "nodes": docs, "references": _references(fw, stored, registry, entity),
                "entity_jurisdiction": entity_document(entity),
                "review_pending": sum(n.node.review_status == "pending"
                                                     for n in stored),
                "publish_issues": [i.as_dict() for i in issues],
                "preparation_estimate": self._channels(fw, stored),
                "publishing": self._publishing(subject, fw.id, ver)}  # fmt: skip

    def preparation_estimate(
        self, conn: Connection, subject: Subject, framework_id: UUID, version_no: int,
        channel_type: str,
    ) -> dict[str, Any]:  # fmt: skip
        """حصص نوع قناة في إطار نظام النجوم وأساسها من الدليل، لمن يقرأ النسخة كاملة (Q-311)."""
        require(subject, "framework.read", self._resource(subject, framework_id))
        if channel_type not in CHANNEL_TYPES:
            issue = Issue("القناة", 0, "channel_type", "نوع القناة ليس من أنواع الدليل السبعة")
            raise FrameworkInvalid([issue], self.settings.max_reported_errors)
        with tenant_scope(conn, subject.tenant_id):
            fw = record.framework(conn, framework_id)
            ver = record.version(conn, framework_id, version_no)
            stored = record.nodes(conn, ver.id)
            registry = self.registry(conn)
        found = self._preparation(fw.code, fw.framework_type)
        if found is None:
            raise FrameworkConflict("estimate_not_applicable",
                                    "تقدير الإعداد لإطار نظام النجوم العالمي وحده")  # fmt: skip
        if not found.fits((s.node.code, s.node.parent_code) for s in stored):
            raise FrameworkConflict("estimate_structure_changed", CHANGED_AR)
        return {"framework_id": str(fw.id), "version_no": ver.version_no,
                **found.estimate(channel_type),
                "reference": cite(found.reference_id, edition=found.edition,
                                  registry=registry)}  # fmt: skip

    def _channels(
        self, fw: record.Framework, stored: Sequence[Stored]
    ) -> dict[str, Any] | None:  # fmt: skip
        """أنواع القنوات التي يُطلب لها التقدير، أو سبب غيابه؛ ``None`` لغير نظام النجوم."""
        found = self._preparation(fw.code, fw.framework_type)
        if found is None:
            return None
        fits = found.fits((s.node.code, s.node.parent_code) for s in stored)
        types = [{"id": k, "title_ar": v} for k, v in CHANNEL_TYPES.items()]
        return {"label_ar": LABEL_AR, "channel_types": types if fits else [],
                "unavailable_ar": None if fits else CHANGED_AR}  # fmt: skip

    def _publishing(self, subject: Subject, framework_id: UUID, ver: Version) -> dict[str, Any]:
        """هل للقارئ أن ينشر هذه النسخة، ولماذا لا؟ يصف القاعدة ولا يحل محل ``publish``. ``editor``:
        منعه فصل الأيدي (Q-260)."""
        if ver.status != "draft":
            return {"allowed": False, "reason": "published"}
        resource = self._resource(subject, framework_id)
        if not authorize(subject, "framework.publish", resource).allowed:
            return {"allowed": False, "reason": "no_grant"}
        mine = subject.user_id in ver.editors
        return {"allowed": not mine, "reason": "editor" if mine else None}

    def criterion(
        self, conn: Connection, subject: Subject, framework_id: UUID, version_no: int, code: str
    ) -> dict[str, Any]:
        """بند وفروعه. المورد يحمل مفتاح نطاق المعيار ``<رمز الإطار>:<رمز المعيار>`` (Q-262)، كما في
        سجل الأدلة (``refs.criterion_key``)، فتكفيه منحة معياره في هذا الإطار وحده. ومن نطاقه
        معيار لا يرى نسخة لم تُنشر، ولا يعلم بوجودها."""
        with tenant_scope(conn, subject.tenant_id):
            fw = record.framework(conn, framework_id)
            ver = record.version(conn, framework_id, version_no)
            stored = record.nodes(conn, ver.id)
        by_code = {s.node.code: s for s in stored}
        target = by_code.get(code)
        criterion = None if target is None else criterion_code(by_code, code)
        key = None if criterion is None else criterion_key(fw.code, criterion)
        resource = Resource(RESOURCE, subject.tenant_id, str(framework_id), criterion_id=key)
        require(subject, "framework.read", resource)
        self._published_or_whole(subject, framework_id, ver)
        if target is None:
            raise FrameworkNotFound("لا بند بهذا الرمز في النسخة")
        keep = _subtree(stored, code)
        return {"criterion": criterion, "criterion_key": key,
                "nodes": [d for d in _docs(fw, ver, stored) if d["code"] in keep]}  # fmt: skip

    def diff(
        self, conn: Connection, subject: Subject, framework_id: UUID, old: int, new: int
    ) -> dict[str, Any]:
        require(subject, "framework.read", self._resource(subject, framework_id))
        with tenant_scope(conn, subject.tenant_id):
            a, b = (record.version(conn, framework_id, n) for n in (old, new))
            drafts = [_draft(v, record.nodes(conn, v.id)) for v in (a, b)]
        return {"framework_id": str(framework_id), "from": old, "to": new,
                **diff(drafts[0], drafts[1])}  # fmt: skip

    def node_changes(
        self, conn: Connection, subject: Subject, node_id: UUID, old: int, new: int
    ) -> dict[str, Any]:
        """ما تغيّر في بند واحد بين نسختين، لمن يراجع دليله (T-117، DS-06.R007). القرار على معيار
        البند في **كل** نسخة: بند نُقل من معيار إلى آخر لا يقرأ نصه من يملك أحدهما وحده. ومن نطاقه
        معيار لا يرى نسخة لم تُنشر. ``change`` فارغ حين لم يتغير شيء."""
        with tenant_scope(conn, subject.tenant_id):
            node = record.node(conn, node_id)
            fw = record.framework(conn, record.version_by_id(conn, node.version_id).framework_id)
            versions = [record.version(conn, fw.id, n) for n in (old, new)]
            stored = [record.nodes(conn, v.id) for v in versions]
        code, found = node.node.code, []
        for rows in stored:
            by_code = {s.node.code: s for s in rows}
            if code in by_code:
                found.append((by_code[code], criterion_key(fw.code, criterion_code(by_code, code))))
        for key in dict.fromkeys(k for _, k in found) or (None,):
            require(
                subject,
                "framework.read",
                Resource(RESOURCE, subject.tenant_id, str(fw.id), criterion_id=key),
            )
        for ver in versions:
            self._published_or_whole(subject, fw.id, ver)
        if len(found) != len(versions):
            raise FrameworkNotFound("البند ليس في النسختين معاً")
        a, b = (_draft(v, [s]) for v, (s, _) in zip(versions, found, strict=True))
        changed = diff(a, b)["changed"]
        return {"framework_id": str(fw.id), "from": old, "to": new, "code": code,
                "change": changed[0] if changed else None}  # fmt: skip

    def _published_or_whole(self, subject: Subject, framework_id: UUID, ver: Version) -> None:
        """نسخة غير منشورة لقارئ الإطار كله وحده؛ ولغيره كأنها غير موجودة."""
        if ver.status == "published":
            return
        if not authorize(subject, "framework.read", self._resource(subject, framework_id)).allowed:
            raise FrameworkNotFound("لا نسخة بهذا الرقم")

    # --- التحرير ---

    def create(
        self, conn: Connection, subject: Subject, code: str, framework_type: str, name_ar: str,
        name_en: str | None = None, ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        require(subject, "framework.manage", Resource(RESOURCE, subject.tenant_id))
        issues = _meta_issues(code, framework_type, name_ar, name_en)
        if issues:
            raise FrameworkInvalid(issues, self.settings.max_reported_errors)
        now = self._clock()
        with tenant_scope(conn, subject.tenant_id):
            conn.execute(record.LOCK, (str(subject.tenant_id),))
            if record.framework_by_code(conn, code) is not None:
                raise FrameworkConflict("code_taken", f"الرمز {code} مستعمل لإطار آخر")
            fw = record.insert_framework(conn, subject.tenant_id, code, framework_type,
                                         subject.user_id, now)  # fmt: skip
            ver = record.insert_version(conn, subject.tenant_id, fw.id, Draft(name_ar, (),
                                        name_en), "manual", subject.user_id, now)  # fmt: skip
            self._audit(conn, subject, ip, "framework.created", fw.id,
                        {"code": code, "framework_type": framework_type}, now)  # fmt: skip
        return {"framework": _fw(fw), "version": ver.summary()}

    def new_version(
        self, conn: Connection, subject: Subject, framework_id: UUID, ip: str | None = None
    ) -> dict[str, Any]:
        """مسودة جديدة نسخةً من آخر نسخة منشورة (التغيير بعد النشر نسخة جديدة). معيار أيزو نُشر
        سابقاً بأوزان تُحذف أوزانه من المسودة وحدها، ويذكر التدقيق عدد البنود."""
        require(subject, "framework.manage", self._resource(subject, framework_id))
        now = self._clock()
        with tenant_scope(conn, subject.tenant_id):
            conn.execute(record.LOCK, (str(subject.tenant_id),))
            fw = record.framework(conn, framework_id)
            if record.draft_of(conn, framework_id) is not None:
                raise FrameworkConflict("draft_exists", "للإطار مسودة قائمة؛ حرّرها أو انشرها")
            published = [v for v in record.versions(conn, framework_id) if v.status == "published"]
            base = published[-1]  # لا مسودة ولا منشورة مستحيل: الإنشاء يفتح مسودة
            nodes = [replace(s.node, llm_assisted=False, review_status="not_required")
                     for s in record.nodes(conn, base.id)]  # fmt: skip
            details: dict[str, object] = {"from": base.version_no}
            if fw.framework_type == UNWEIGHTED_TYPE:
                weighted = sum(n.weight is not None for n in nodes)
                nodes = list(without_weights(nodes))
                if weighted:
                    details["weights_removed"] = weighted
            ver = record.insert_version(
                conn, subject.tenant_id, framework_id,
                Draft(base.name_ar, tuple(nodes), base.name_en, base.rubric), "copy",
                subject.user_id, now,
            )  # fmt: skip
            self._audit(conn, subject, ip, "framework.version_created", framework_id,
                        {"version_no": ver.version_no, **details}, now)  # fmt: skip
        return ver.summary()

    def add_node(
        self, conn: Connection, subject: Subject, framework_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        require(subject, "framework.manage", self._resource(subject, framework_id))
        node = self._node(body, None)
        now = self._clock()
        with _guarded(conn, subject.tenant_id):
            fw = record.framework(conn, framework_id)
            ver = self._draft(conn, framework_id)
            stored = record.nodes(conn, ver.id)
            self._structure([s.node for s in stored] + [node])
            self._unmixed(conn, fw, [node])
            record.write_nodes(conn, subject.tenant_id, ver.id, [node], now)
            record.touch(conn, ver.id, subject.user_id, now)
            self._audit(conn, subject, ip, "framework.draft_updated", framework_id,
                        {"version_no": ver.version_no, "op": "add", "code": node.code},
                        now)  # fmt: skip
            stored = record.nodes(conn, ver.id)
        return next(d for d in _docs(fw, ver, stored) if d["code"] == node.code)

    def update_node(
        self, conn: Connection, subject: Subject, node_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        now = self._clock()
        with _guarded(conn, subject.tenant_id):
            current, ver, fw = self._locate(conn, subject, node_id)
            kept = _body(current.node)
            if "weight" in body and str(body["weight"]) != str(kept["weight"]):
                kept |= dict.fromkeys(WEIGHT_SOURCE)  # صفحة الوزن القديم ليست مصدر الجديد
            merged = {**kept, **body, "code": current.node.code}
            node = replace(self._node(merged, current.node), llm_assisted=current.node.llm_assisted,
                           review_status=current.node.review_status)  # fmt: skip
            stored = record.nodes(conn, ver.id)
            self._structure([node if s.id == node_id else s.node for s in stored])
            self._unmixed(conn, fw, [node])
            record.update_node(conn, current, node, now)
            record.touch(conn, ver.id, subject.user_id, now)
            self._audit(conn, subject, ip, "framework.draft_updated", fw.id,
                        {"version_no": ver.version_no, "op": "update", "code": node.code},
                        now)  # fmt: skip
            stored = record.nodes(conn, ver.id)
        return next(d for d in _docs(fw, ver, stored) if d["id"] == str(node_id))

    def delete_node(
        self, conn: Connection, subject: Subject, node_id: UUID, ip: str | None = None
    ) -> None:
        now = self._clock()
        with _guarded(conn, subject.tenant_id):
            current, ver, fw = self._locate(conn, subject, node_id)
            stored = record.nodes(conn, ver.id)
            if any(s.node.parent_code == current.node.code for s in stored):
                raise FrameworkConflict("has_children", "للبند فروع؛ احذفها أو انقلها أولاً")
            record.delete_node(conn, node_id)
            record.touch(conn, ver.id, subject.user_id, now)
            self._audit(conn, subject, ip, "framework.draft_updated", fw.id,
                        {"version_no": ver.version_no, "op": "delete",
                         "code": current.node.code}, now)  # fmt: skip

    def review_node(
        self, conn: Connection, subject: Subject, node_id: UUID, ip: str | None = None
    ) -> dict[str, Any]:
        """قبول إنسان لبند اقترحه نموذج (بعد تعديله إن لزم)؛ لا قبول آلي."""
        now = self._clock()
        with _guarded(conn, subject.tenant_id):
            current, ver, fw = self._locate(conn, subject, node_id)
            if current.node.review_status != "pending":
                raise FrameworkConflict("not_pending", "البند لا ينتظر مراجعة")
            record.accept_node(conn, node_id, subject.user_id, now)
            record.touch(conn, ver.id, subject.user_id, now)
            self._audit(conn, subject, ip, "framework.node_reviewed", fw.id,
                        {"version_no": ver.version_no, "code": current.node.code}, now)  # fmt: skip
            stored = record.nodes(conn, ver.id)
        return next(d for d in _docs(fw, ver, stored) if d["id"] == str(node_id))

    def set_rubric(
        self, conn: Connection, subject: Subject, framework_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any] | None:  # fmt: skip
        require(subject, "framework.manage", self._resource(subject, framework_id))
        try:
            rubric = Rubric.from_dict(body)
        except (KeyError, TypeError, ValueError, ArithmeticError) as exc:
            issue = Issue("المسطرة", 0, "invalid_rubric", "المسطرة لا تطابق الصيغة المتوقعة")
            raise FrameworkInvalid([issue], self.settings.max_reported_errors) from exc
        now = self._clock()
        with _guarded(conn, subject.tenant_id):
            fw = record.framework(conn, framework_id)
            ver = self._draft(conn, framework_id)
            issues = check(fw.framework_type, Draft(ver.name_ar, rubric=rubric), 1, weights=False)
            if issues:
                raise FrameworkInvalid(issues, self.settings.max_reported_errors)
            record.set_rubric(conn, ver.id, rubric, now)
            record.touch(conn, ver.id, subject.user_id, now)
            self._audit(conn, subject, ip, "framework.draft_updated", framework_id,
                        {"version_no": ver.version_no, "op": "rubric"}, now)  # fmt: skip
        return _rubric(None if rubric.empty else rubric)

    # --- حالة تطبيق بنود أيزو (``clauses.py``) ---

    def set_clause_status(
        self, conn: Connection, subject: Subject, framework_id: UUID, code: str,
        body: Mapping[str, Any], ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        with self._clause_errors():
            return clauses.record_status(
                conn, subject, framework_id, code, version_no=body.get("version_no"),
                status=body.get("status"), reason=body.get("reason"), clock=self._clock, ip=ip,
            )  # fmt: skip

    def clause_statuses(
        self, conn: Connection, subject: Subject, framework_id: UUID
    ) -> dict[str, Any]:
        with self._clause_errors():
            return clauses.statuses(conn, subject, framework_id)

    @contextmanager
    def _clause_errors(self) -> Iterator[None]:
        try:
            yield
        except clauses.ClauseConflict as exc:
            raise FrameworkConflict(exc.code, exc.message) from exc
        except clauses.ClauseInvalid as exc:
            raise FrameworkInvalid([exc.issue], self.settings.max_reported_errors) from exc

    # --- سجل المراجع ومراجعته (``reviews.py``، T-119) ---

    def references(self, conn: Connection, subject: Subject) -> dict[str, Any]:
        return reviews.listing(conn, subject, self._clock())

    def reference(self, conn: Connection, subject: Subject, reference_id: str) -> dict[str, Any]:
        return reviews.one(conn, subject, reference_id, self._clock())

    def review_reference(
        self, conn: Connection, subject: Subject, reference_id: str, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        return reviews.review(conn, subject, reference_id, body, self._clock, ip)

    def decide_reference(
        self, conn: Connection, subject: Subject, reference_id: str, review_id: UUID,
        body: Mapping[str, Any], ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        return reviews.decide(conn, subject, reference_id, review_id, body, self._clock, ip)

    # --- النشر ---

    def publish(
        self, conn: Connection, subject: Subject, framework_id: UUID, version_no: int,
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """فعل بشري صريح لنسخة بعينها: لا نشر إلا لمسودة صالحة كلها مراجعة، بيد غير محرريها."""
        require(subject, "framework.publish", self._resource(subject, framework_id))
        now = self._clock()
        try:
            return self._publish(conn, subject, framework_id, version_no, ip, now)
        except FrameworkConflict as exc:
            if exc.code == SEPARATION and audit_wired(PUBLISH_REJECTED):
                with tenant_scope(conn, subject.tenant_id):
                    self._audit(conn, subject, ip, PUBLISH_REJECTED, framework_id,
                                {"version_no": version_no, "code": SEPARATION}, now,
                                "failure")  # fmt: skip
            raise

    def _publish(
        self, conn: Connection, subject: Subject, framework_id: UUID, version_no: int,
        ip: str | None, now: datetime,
    ) -> dict[str, Any]:  # fmt: skip
        with _guarded(conn, subject.tenant_id):
            fw = record.framework(conn, framework_id)
            ver = record.version(conn, framework_id, version_no, lock=True)
            if ver.status != "draft":
                raise _IMMUTABLE
            if subject.user_id in ver.editors:
                raise _SAME_HANDS
            stored = record.nodes(conn, ver.id)
            issues = self._publish_issues(fw, ver, stored, self.registry(conn))
            if issues:
                raise FrameworkInvalid(issues, self.settings.max_reported_errors,
                                       f"النسخة غير قابلة للنشر: {len(issues)} خطأ")  # fmt: skip
            digest = _draft(ver, stored).digest(fw.framework_type)
            record.publish(conn, ver.id, subject.user_id, digest, now)
            self._audit(conn, subject, ip, PUBLISHED, framework_id,
                        {"version_no": version_no, "content_sha256": digest,
                         "nodes": len(stored)}, now)  # fmt: skip
            earlier = [v.version_no for v in record.versions(conn, framework_id)
                       if v.status == "published" and v.version_no < version_no]  # fmt: skip
            event = FrameworkPublished(
                framework_id=str(framework_id), framework_code=fw.code,
                framework_type=fw.framework_type, version_id=str(ver.id), version_no=version_no,
                previous_version_no=max(earlier, default=None), content_sha256=digest,
                nodes=len(stored),
            )  # fmt: skip
            publish_event(conn, subject.tenant_id, PUBLISHED_EVENT, event,
                          aggregate=("framework", str(framework_id)),
                          actor=Actor(type="user", id=str(subject.user_id)), now=now)  # fmt: skip
            published = record.version(conn, framework_id, version_no)
        return published.summary()

    def awaiting(self, conn: Connection, subject: Subject) -> dict[str, Awaiting]:
        """الطبعات التي تنتظر قراراً، والمسودات الجاهزة للنشر (صندوق الاعتماد، T-211-cont). مسودة لم
        تكتمل لا تنتظر الناشر بل محررها، فلا تُعرض."""
        out, deciding = Awaiting(), Deciding(subject, "framework.publish")
        with tenant_scope(conn, subject.tenant_id):
            registry = self.registry(conn)
            for fw in record.frameworks(conn):
                ver = record.draft_of(conn, fw.id, lock=False)
                verdict = deciding.verdict(fw.id, partial(self._resource, subject, fw.id))
                if ver is None or verdict == "no":
                    continue
                if self._publish_issues(fw, ver, record.nodes(conn, ver.id), registry):
                    continue
                item = {"id": str(ver.id), "title_ar": f"{ver.name_ar}، النسخة {ver.version_no}",
                        "since": ver.created_at.isoformat(), "framework_id": str(fw.id),
                        "version_no": ver.version_no}  # fmt: skip
                out.add("own" if subject.user_id in ver.editors else "yes", partial(dict, item))
        return {"reviews": reviews.awaiting(conn, subject), "drafts": out}

    # --- الحزم المرجعية (T-105) ---

    def packs(self, subject: Subject) -> list[dict[str, Any]]:
        require(subject, "framework.read", Resource(RESOURCE, subject.tenant_id))
        return [p.summary() for p in self.reference_packs.values()]

    def instantiate_pack(
        self, conn: Connection, subject: Subject, pack_id: str, ip: str | None = None
    ) -> dict[str, Any]:
        """مسودة من حزمة مرجعية لكل إطار فيها، كاستيراد XLSX: إطار جديد أو استبدال مسودته أو نسخة
        جديدة بعد المنشورة. لا نشر: النشر فعل بشري منفصل (``publish``)."""
        require(subject, "framework.manage", Resource(RESOURCE, subject.tenant_id))
        pack = self.reference_packs.get(pack_id)
        if pack is None:
            raise FrameworkNotFound("لا حزمة مرجعية بهذا المعرّف")
        license_pack = str(pack.manifest["license_pack"])
        if self.entitlement is not None:
            with tenant_scope(conn, subject.tenant_id):
                enabled = self.entitlement(conn, subject.tenant_id)
            if license_pack not in enabled:
                raise PackNotEntitled(license_pack)
        now = self._clock()
        created = []
        with tenant_scope(conn, subject.tenant_id):
            registry = self.registry(conn)
        cited = [cite(r["reference_id"], edition=r["edition"], registry=registry)
                 for r in pack.manifest.get("references", ())]  # fmt: skip
        with _guarded(conn, subject.tenant_id):
            conn.execute(record.LOCK, (str(subject.tenant_id),))
            for code, framework_type, draft in drafts(pack):
                fw = record.framework_by_code(conn, code)
                if fw is not None and fw.framework_type != framework_type:
                    issue = Issue(
                        "الحزمة",
                        0,
                        "type_mismatch",
                        f"الإطار {code} قائم بنوع {fw.framework_type}؛ النوع لا يتغير",
                    )
                    raise FrameworkInvalid([issue], self.settings.max_reported_errors)
                ver = self._write(conn, subject, fw, code, framework_type, draft, "pack", None,
                                  now)  # fmt: skip
                details = {"pack_id": pack.pack_id, "pack_version": pack.manifest["pack_version"],
                           "pack_sha256": pack.sha256, "version_no": ver.version_no,
                           "nodes": len(draft.nodes)}  # fmt: skip
                self._audit(conn, subject, ip, "framework.imported", ver.framework_id, details,
                            now)  # fmt: skip
                created.append({"framework_id": str(ver.framework_id), "code": code,
                                "version": ver.summary()})  # fmt: skip
        return {
            "pack_id": pack.pack_id,
            "pack_version": pack.manifest["pack_version"],
            "frameworks": created,
            "references": cited,
        }

    # --- الاستيراد ---

    def import_xlsx(
        self, conn: Connection, subject: Subject, data: bytes, name: str, ip: str | None = None
    ) -> dict[str, Any]:
        require(subject, "framework.manage", Resource(RESOURCE, subject.tenant_id))
        digest = hashlib.sha256(data).hexdigest()
        try:
            parsed = parse(read_tables(data, name, self.files.limits), self.settings.max_depth)
        except FileRejected as exc:
            self._rejected(conn, subject, ip, exc.code, 0, digest)
            raise
        if parsed.issues:
            self._rejected(conn, subject, ip, "invalid_rows", len(parsed.issues), digest)
            raise FrameworkInvalid(parsed.issues, self.settings.max_reported_errors)
        assert parsed.draft is not None and parsed.code and parsed.framework_type  # noqa: S101
        now = self._clock()
        try:
            with _guarded(conn, subject.tenant_id):
                conn.execute(record.LOCK, (str(subject.tenant_id),))
                fw = record.framework_by_code(conn, parsed.code)
                if fw is not None and fw.framework_type != parsed.framework_type:
                    issue = Issue("الإطار", 2, "type_mismatch",
                                  f"الإطار {fw.code} قائم بنوع {fw.framework_type}؛ "
                                  "النوع لا يتغير بين النسخ")  # fmt: skip
                    raise FrameworkInvalid([issue], self.settings.max_reported_errors)
                system = Subject.for_system(subject.tenant_id, subject.license_state)
                stored = self.files.import_file(conn, system, data, name).file
                ver = self._write(conn, subject, fw, parsed.code, parsed.framework_type,
                                  parsed.draft, "xlsx", stored.id, now)  # fmt: skip
                details = {"file_id": str(stored.id), "sha256": stored.sha256,
                           "version_no": ver.version_no,
                           "nodes": len(parsed.draft.nodes)}  # fmt: skip
                self._audit(conn, subject, ip, "framework.imported", ver.framework_id, details,
                            now)  # fmt: skip
        except FrameworkInvalid as exc:
            self._rejected(conn, subject, ip, "invalid_rows", exc.total, digest)
            raise
        return {"framework_id": str(ver.framework_id), "version": ver.summary(),
                "nodes": len(parsed.draft.nodes),
                "ignored_sheets": list(parsed.ignored_sheets)}  # fmt: skip

    def extract_document(
        self, conn: Connection, subject: Subject, framework_id: UUID, data: bytes, name: str,
        classification: str = "internal", ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """يُدرج استخراج مسودة من وثيقة في طابور المهام (Q-263)؛ لا استدعاء نموذج هنا. النص
        يُقرأ ويُفحص طوله الآن، والوثيقة تُحفظ، والمهمة تُدرج في المعاملة نفسها."""
        require(subject, "framework.extract", self._resource(subject, framework_id))
        if self.queue is None:
            raise ExtractionUnavailable("استخراج الإطار من وثيقة غير مهيأ في هذا النشر")
        limit = self.settings.max_reported_errors
        if classification not in CLASSIFICATIONS:
            issue = Issue("الطلب", 0, "invalid_classification",
                          "التصنيف واحد من public و internal و confidential و secret")  # fmt: skip
            raise FrameworkInvalid([issue], limit)
        text = read_text(data, name, self.files.limits)
        if len(text) > self.settings.max_document_chars:
            issue = Issue("الوثيقة", 0, "document_too_long",
                          f"نص الوثيقة {len(text)} حرفاً، والحد {self.settings.max_document_chars}؛ "
                          "قسّمها أو استورد القالب XLSX")  # fmt: skip
            raise FrameworkInvalid([issue], limit)
        if not text.strip():
            raise FrameworkInvalid([Issue("الوثيقة", 0, "empty_document", "الوثيقة بلا نص")], limit)
        now = self._clock()
        with _guarded(conn, subject.tenant_id):
            conn.execute(record.LOCK, (str(subject.tenant_id),))
            record.framework(conn, framework_id)
            self._replaceable(conn, framework_id)
            system = Subject.for_system(subject.tenant_id, subject.license_state)
            stored = self.files.import_file(conn, system, data, name).file
            payload = ExtractPayload(framework_id=framework_id, file_id=stored.id,
                                     classification=classification, text=text,  # type: ignore[arg-type]
                                     requested_by=subject.user_id, ip=ip)  # fmt: skip
            previous = extraction_record.latest(conn, framework_id)
            if previous is not None and previous.open:
                extraction_record.close(conn, previous.id, now, "superseded")
                self._audit(conn, subject, ip, EXTRACTION_FAILED, framework_id,
                            {"code": "superseded", "errors": 0, "job_id": str(previous.id),
                             "file_id": str(previous.file_id)}, now, "failure")  # fmt: skip
            job_id = self.queue(conn, subject.tenant_id, payload, now)
            extraction_record.insert(conn, subject.tenant_id, job_id, framework_id, stored.id, now)
            self._audit(conn, subject, ip, EXTRACTION_QUEUED, framework_id,
                        {"file_id": str(stored.id), "job_id": str(job_id),
                         "classification": classification}, now)  # fmt: skip
        return {"status": "queued", "job_id": str(job_id), "framework_id": str(framework_id),
                "file_id": str(stored.id), "llm_assisted": True}  # fmt: skip

    def run_extraction(
        self, conn: Connection, tenant_id: UUID, payload: ExtractPayload, *, job_id: UUID,
        heartbeat: Heartbeat | None = None,
    ) -> str:  # fmt: skip
        """تنفيذ المهمة في العامل: مقترح النموذج ← مسودة عقدها ``llm_assisted`` بحالة ``pending``.
        «معلق» يُدرج مهمة لاحقة ويعيد ``waiting`` (A8)؛ وما سواه نتيجة نهائية (``extracted`` أو رمز
        الإخفاق المُدقَّق). ما أُلغي أو سبقه تحرير بشري ينتهي قبل استدعاء النموذج."""
        if self.extractor is None:
            raise ExtractionUnavailable("لا مستخرج مهيأ في العامل")
        subject = Subject(payload.requested_by, tenant_id)
        with tenant_scope(conn, tenant_id):
            fw = record.framework(conn, payload.framework_id)
            first = payload.extraction_id or job_id
            row = extraction_record.get(conn, first)
            if row is not None and not row.open:
                return row.status
            # بلا قفل: المعاملة تبقى مفتوحة والنموذج يعمل، والفحص الملزم بعده تحت القفل
            if any(v.status == "draft" and record.nodes(conn, v.id)
                   for v in record.versions(conn, fw.id)):  # fmt: skip
                return self._extraction_failed(conn, subject, payload, first, "draft_not_empty")
            text = extraction_record.text(conn, tenant_id, first) or payload.text
            if text is None:
                return self._extraction_failed(conn, subject, payload, first, "text_missing")
        proposal = self.extractor.propose(text, fw.framework_type, payload.classification,
                                          tenant_id, heartbeat=heartbeat)  # fmt: skip
        if row is None:  # مهمة أُدرجت قبل جدول الاستخراج
            with tenant_scope(conn, tenant_id):
                if not extraction_record.insert(conn, tenant_id, first, fw.id, payload.file_id,
                                                self._clock()):  # fmt: skip
                    return self._extraction_failed(conn, subject, payload, first, "superseded")
        if proposal.status == "drafting_pending":
            return self._extraction_waits(conn, tenant_id, payload, first, text,
                                          proposal.retry_after)  # fmt: skip
        if proposal.status != "generated" or proposal.text is None:
            return self._extraction_failed(conn, subject, payload, first,
                                           proposal.code or "refused")  # fmt: skip
        nodes, issues = parse_proposal(proposal.text, self.settings.max_depth)
        if issues:
            return self._extraction_failed(conn, subject, payload, first, "invalid_proposal",
                                           len(issues))  # fmt: skip
        now = self._clock()
        try:
            with _guarded(conn, tenant_id):
                conn.execute(record.LOCK, (str(tenant_id),))
                if not extraction_record.close(conn, first, now, "extracted"):
                    return "superseded"  # حل محله طلب أحدث والنموذج يعمل
                current = self._replaceable(conn, payload.framework_id)
                versions = record.versions(conn, payload.framework_id)
                name_ar = current.name_ar if current else versions[-1].name_ar
                draft = Draft(name_ar, tuple(nodes),
                              rubric=None if current is None else current.rubric)  # fmt: skip
                ver = self._write(conn, subject, fw, fw.code, fw.framework_type, draft, "document",
                                  payload.file_id, now, llm=True, current=current)  # fmt: skip
                details = {"file_id": str(payload.file_id), "version_no": ver.version_no,
                           "nodes": len(nodes), "job_id": str(first),
                           "invocation_id": None if proposal.invocation_id is None
                           else str(proposal.invocation_id)}  # fmt: skip
                self._audit(conn, subject, payload.ip, "framework.extracted", fw.id, details, now)
        except FrameworkConflict as exc:
            return self._extraction_failed(conn, subject, payload, first, exc.code)
        return "extracted"

    def _extraction_waits(
        self, conn: Connection, tenant_id: UUID, payload: ExtractPayload, first: UUID, text: str,
        retry_after: datetime | None,
    ) -> str:  # fmt: skip
        """النموذج متوقف: موعد لاحق لا يسبق ``drafting.pending_retry_seconds``، فلا يتكرر الاستدعاء
        أسرع من ذلك ولا يحجز العامل عن غيره."""
        now = self._clock()
        until = max(
            retry_after or now, now + timedelta(seconds=self.settings.pending_retry_seconds)
        )
        with tenant_scope(conn, tenant_id):
            if not extraction_record.wait(conn, tenant_id, first, now, until, text):
                return "superseded"
            later = payload.model_copy(update={"text": None, "extraction_id": first})
            jobs.enqueue(conn, tenant_id, later, now, until)
        return "waiting"

    def _extraction_failed(
        self, conn: Connection, subject: Subject, payload: ExtractPayload, job_id: UUID,
        code: str, errors: int = 0,
    ) -> str:  # fmt: skip
        """نتيجة نهائية بلا كتابة: تُدقَّق برمزها، والمهمة تنتهي بلا إعادة."""
        with tenant_scope(conn, subject.tenant_id):
            if (row := extraction_record.get(conn, job_id)) is not None and not row.open:
                return row.status  # انتهى بطلب أحدث، وحدثه مكتوب
            extraction_record.close(conn, job_id, self._clock(), "failed", code)
            self._audit(conn, subject, payload.ip, EXTRACTION_FAILED, payload.framework_id,
                        {"code": code, "errors": errors, "job_id": str(job_id),
                         "file_id": str(payload.file_id)}, self._clock(), "failure")  # fmt: skip
        return code

    # --- داخلي ---

    def _write(
        self, conn: Connection, subject: Subject, fw: record.Framework | None, code: str,
        framework_type: str, draft: Draft, origin: str, file_id: UUID | None, now: datetime, *,
        llm: bool = False, current: Version | None = None,
    ) -> Version:  # fmt: skip
        tenant = subject.tenant_id
        issues = self._weights(code, framework_type, draft, self.registry(conn))
        if issues and not llm:  # مقترح النموذج يُكتب للمراجعة، ويمنعه فحص النشر
            raise FrameworkInvalid(issues, self.settings.max_reported_errors)
        if fw is None:
            fw = record.insert_framework(conn, tenant, code, framework_type, subject.user_id, now)
            self._audit(conn, subject, None, "framework.created", fw.id,
                        {"code": code, "framework_type": framework_type}, now)  # fmt: skip
        current = current or record.draft_of(conn, fw.id)
        if current is None:
            return record.insert_version(conn, tenant, fw.id, draft, origin, subject.user_id, now,
                                         llm_assisted=llm, source_file_id=file_id)  # fmt: skip
        record.update_version(conn, tenant, current, draft, origin, subject.user_id, now,
                              llm_assisted=llm, source_file_id=file_id)  # fmt: skip
        return record.version(conn, fw.id, current.version_no)

    def _replaceable(self, conn: Connection, framework_id: UUID) -> Version | None:
        """الاستخراج يكتب مسودة جديدة، أو يستبدل مسودة فارغة؛ لا يمحو تحريراً بشرياً."""
        current = record.draft_of(conn, framework_id)
        if current is not None and record.nodes(conn, current.id):
            raise FrameworkConflict("draft_not_empty",
                                    "للإطار مسودة فيها بنود؛ انشرها أو احذف بنودها قبل "
                                    "الاستخراج")  # fmt: skip
        return current

    def _draft(self, conn: Connection, framework_id: UUID) -> Version:
        ver = record.draft_of(conn, framework_id)
        if ver is None:
            raise FrameworkConflict("no_draft", "لا مسودة للإطار؛ افتح نسخة جديدة أولاً")
        return ver

    def _locate(
        self, conn: Connection, subject: Subject, node_id: UUID
    ) -> tuple[Stored, Version, record.Framework]:
        current = record.node(conn, node_id)
        ver = record.version_by_id(conn, current.version_id, lock=True)
        require(subject, "framework.manage", self._resource(subject, ver.framework_id))
        if ver.status != "draft":
            raise _IMMUTABLE
        return current, ver, record.framework(conn, ver.framework_id)

    def _node(self, body: Mapping[str, Any], current: Node | None) -> Node:
        issues: list[Issue] = []
        texts = {k: None if body.get(k) is None else str(body[k])
                 for k in ("code", "title_ar", "title_en", "kind", "parent_code", "weight",
                           "ordinal", "clause_ref", "intent_ar", "obligation",
                           *WEIGHT_SOURCE)}  # fmt: skip
        periods = body.get("results_periods")
        texts["results_periods"] = ",".join(map(str, periods)) if periods else None
        row = read_row("nodes", texts, 0, issues, "الطلب")
        if row is None:
            raise FrameworkInvalid(issues, self.settings.max_reported_errors)
        evidence = current.evidence if current is not None else ()
        return replace(node_of(row, 0), evidence=evidence,
                       rubric=None if current is None else current.rubric)  # fmt: skip

    def _structure(self, nodes: Sequence[Node]) -> None:
        issues = check_structure(nodes, self.settings.max_depth)
        if issues:
            raise FrameworkInvalid(issues, self.settings.max_reported_errors)

    def registry(self, conn: Connection) -> Registry:
        """سجل المراجع الساري للمستأجر، داخل ``tenant_scope``."""
        return reviews.effective(conn)

    def _unmixed(self, conn: Connection, fw: record.Framework, nodes: Sequence[Node]) -> None:
        """وزن من دليل إطار آخر يُرفض عند إدخاله، لا عند النشر وحده (T-119)."""
        issues = self._weights(fw.code, fw.framework_type, Draft("-", tuple(nodes)),
                               self.registry(conn))  # fmt: skip
        if issues:
            raise FrameworkInvalid(issues, self.settings.max_reported_errors)

    def _preparation(self, code: str, framework_type: str) -> Preparation | None:
        found = (p.preparation() for p in self.reference_packs.values())
        return next((p for p in found if p is not None and p.owns(code, framework_type)), None)

    def _weights(
        self, code: str, framework_type: str, draft: Draft, registry: Registry
    ) -> list[Issue]:
        """``weight_issues``، ومعها: إطار له تقدير إعداد لا يقبل وزناً، فلا يُنسخ التقدير وزناً
        بيد أحد (Q-311)."""
        issues = weight_issues(code, framework_type, draft, registry)
        if not issues and self._preparation(code, framework_type) is not None:
            issues = [Issue("البنود", 0, "weight_unpublished",
                            f"وزن البند {n.code}: دليل نظام النجوم لا ينشر أوزاناً، وتقدير الإعداد "
                            "لا يُكتب وزناً")
                      for n in ordered(draft.nodes)
                      if any(w is not None
                             for w in (n.weight, *(e.weight for e in n.evidence)))]  # fmt: skip
        return issues

    def _publish_issues(
        self, fw: record.Framework, ver: Version, stored: Sequence[Stored], registry: Registry
    ) -> list[Issue]:
        draft = _draft(ver, stored)
        issues = [] if draft.nodes else [Issue("البنود", 0, "empty", "النسخة بلا بنود")]
        issues += check(fw.framework_type, draft, self.settings.max_depth, publishing=True)
        issues += self._weights(fw.code, fw.framework_type, draft, registry)
        return issues + review_pending(draft.nodes)

    def _summary(self, conn: Connection, fw: record.Framework) -> dict[str, Any]:
        found = extraction_record.latest(conn, fw.id)
        return {**_fw(fw), "versions": [v.summary() for v in record.versions(conn, fw.id)],
                "extraction": None if found is None else found.document()}  # fmt: skip

    @staticmethod
    def _resource(subject: Subject, framework_id: UUID) -> Resource:
        return Resource(RESOURCE, subject.tenant_id, str(framework_id))

    def _rejected(
        self, conn: Connection, subject: Subject, ip: str | None, code: str, total: int,
        digest: str,
    ) -> None:  # fmt: skip
        if audit_wired("framework.import_rejected"):
            with tenant_scope(conn, subject.tenant_id):
                self._audit(conn, subject, ip, "framework.import_rejected", None,
                            {"code": code, "errors": total, "sha256": digest}, self._clock(),
                            "failure")  # fmt: skip

    def _audit(
        self, conn: Connection, subject: Subject, ip: str | None, action: str,
        resource_id: UUID | None, details: Mapping[str, object], now: datetime,
        outcome: Outcome = "success",
    ) -> None:  # fmt: skip
        if not audit_wired(action):
            return
        actor = Actor(type="user", id=str(subject.user_id), ip=ip)
        append(conn, tenant_id=subject.tenant_id, actor=actor, action=action,
               resource_type=RESOURCE,
               resource_id=None if resource_id is None else str(resource_id),
               details=details, outcome=outcome, now=now)  # fmt: skip


def _meta_issues(code: str, framework_type: str, name_ar: str, name_en: str | None) -> list[Issue]:
    issues = []
    if not FRAMEWORK_CODE.match(code):
        issues.append(Issue("الطلب", 0, "invalid_fcode",
                            "رمز الإطار حروف لاتينية وأرقام و . _ - بطول 1 إلى 40"))  # fmt: skip
    if framework_type not in FRAMEWORK_TYPES:
        issues.append(Issue("الطلب", 0, "invalid_type", "نوع الإطار غير معروف"))
    if not 1 <= len(name_ar.strip()) <= 300 or (name_en is not None and len(name_en) > 300):
        issues.append(Issue("الطلب", 0, "invalid_name", "اسم الإطار من 1 إلى 300 حرف"))
    return issues


def _body(node: Node) -> dict[str, Any]:
    source = node.weight_source
    return {"code": node.code, "title_ar": node.title_ar, "title_en": node.title_en,
            "kind": node.kind, "parent_code": node.parent_code, "weight": weight_text(node.weight),
            "weight_reference": None if source is None else source.reference_id,
            "weight_edition": None if source is None else source.edition,
            "weight_page": None if source is None else source.page,
            "ordinal": node.ordinal, "clause_ref": node.clause_ref,
            "results_periods": list(node.results_periods), "intent_ar": node.intent_ar,
            "obligation": node.obligation}  # fmt: skip


def _draft(ver: Version, stored: Sequence[Stored]) -> Draft:
    return Draft(ver.name_ar, tuple(s.node for s in stored), ver.name_en, ver.rubric)


def _fw(fw: record.Framework) -> dict[str, Any]:
    return {"id": str(fw.id), "code": fw.code, "framework_type": fw.framework_type}


def _published_names(summary: Mapping[str, Any]) -> dict[str, Any]:
    return {**summary, "versions": [{k: v[k] for k in ("id", "version_no", "status", "name_ar",
                                                       "name_en", "published_at")}
                                    for v in summary["versions"]
                                    if v["status"] == "published"]}  # fmt: skip


def _references(
    fw: record.Framework, stored: Sequence[Stored], registry: Registry, entity: str | None
) -> list[dict[str, Any]]:
    """أدلة النسخة بمعرّفها وطبعتها وتحذيرها: مصادر الأوزان، ثم الدليل الرسمي للإطار. ومع كل مرجع هل
    يسري على جهة اختصاصها ``entity`` (``None``: غير محدد)."""
    cited = {(s.node.weight_source.reference_id, s.node.weight_source.edition): None
             for s in stored if s.node.weight_source is not None}  # fmt: skip
    owner = registry.owner(fw.code)
    if owner is not None and owner.reference_id not in {i for i, _ in cited}:
        cited[(owner.reference_id, owner.edition or "")] = None
    out = []
    for reference_id, edition in cited:
        known = registry.rows.get(reference_id)
        if known is None or (edition and not known.knows(edition)):
            note = {"code": "reference_unregistered", "message_ar": "المرجع أو طبعته ليس في السجل"}
            out.append({"reference_id": reference_id, "edition": edition, "warnings": [note]})
            continue
        scope = applicability(known, entity)
        out.append({**cite(reference_id, edition=edition or None, registry=registry),
                    "applicability": scope.status, "applicability_ar": scope.message_ar,
                    })  # fmt: skip
    return out


def _rubric(rubric: Rubric | None) -> dict[str, Any] | None:
    return None if rubric is None else rubric.as_dict()


def _subtree(stored: Sequence[Stored], code: str) -> set[str]:
    children: dict[str | None, list[str]] = {}
    for s in stored:
        children.setdefault(s.node.parent_code, []).append(s.node.code)
    keep, stack = set(), [code]
    while stack:
        current = stack.pop()
        keep.add(current)
        stack.extend(children.get(current, ()))
    return keep


def _docs(fw: record.Framework, ver: Version, stored: Sequence[Stored]) -> list[dict[str, Any]]:
    """عقد النسخة بصيغة ``framework-criterion`` (1.2.1) وحقول مقترحة لـ 1.3.0 (``kind`` الموسع،
    و ``title_en`` و ``ordinal`` و ``parent_code`` و ``llm_assisted`` و ``review_status`` و
    ``rubric``)."""
    ids = {s.node.code: str(s.id) for s in stored}
    scale = None if ver.rubric is None else ver.rubric.star_scale()
    out = []
    for s in sorted(stored, key=lambda s: (s.node.ordinal, s.node.code)):
        n = s.node
        evidence = [{"id": str(i), **e.as_dict()} for i, e in zip(s.evidence_ids, n.evidence,
                                                                 strict=True)]  # fmt: skip
        node_scale = None if n.rubric is None else n.rubric.star_scale()
        out.append({
            "id": str(s.id), "framework_version_id": str(ver.id), "code": n.code,
            "title_ar": n.title_ar, "kind": n.kind,
            "parent_id": None if n.parent_code is None else ids.get(n.parent_code),
            "weight": weight_text(n.weight),
            "weight_source": None if n.weight_source is None else n.weight_source.as_dict(),
            "results_periods_required": list(n.results_periods),
            "evidence_requirements": evidence, "framework_type": fw.framework_type,
            "clause_ref": n.clause_ref,
            "star_scale": node_scale or (scale if fw.framework_type == "star_rating" else None),
            "title_en": n.title_en, "ordinal": n.ordinal, "parent_code": n.parent_code,
            "llm_assisted": n.llm_assisted, "review_status": n.review_status,
            "rubric": contract_rubric(n.rubric),
            "intent_ar": n.intent_ar, "obligation": n.obligation,
        })  # fmt: skip
    return out
