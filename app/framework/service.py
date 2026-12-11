"""خدمة محرك الأطر (C3، S3؛ DS-03.R027، DS-06.R002، DS-06.R003، DS-06.R004، DS-06.R005).

كل عملية خلف ``authorize()`` بحالة الرخصة وفي ``tenant_scope`` الفاعل:
- **القراءة** (``framework.read``): الأطر ونسخها وعقدها بصيغة ``framework-criterion``، والفروق.
  قراءة بند واحد تحمل رمز معياره فتكفيها منحة نطاق ذلك المعيار.
- **التحرير** (``framework.manage``): إنشاء إطار بمسودته الأولى، ونسخة جديدة من آخر منشورة، وإضافة
  بند وتعديله وحذفه وضبط المسطرة **في المسودة وحدها**، وقبول البند المقترح من نموذج بنداً ببند.
- **الاستيراد** (``framework.manage``): ملف XLSX بالقالب عبر منفذ الموصلات (T-016)، كله أو لا شيء:
  ينشئ الإطار أو يستبدل مسودته أو يفتح نسخة جديدة، ولا ينشر.
- **الاستخراج** (``framework.extract``): وثيقة DOCX ← نص ← ``Extractor`` (بوابة النماذج) ← مسودة
  عقدها ``llm_assisted`` بحالة ``pending``. لا ينشر، ولا يمسك معاملة أثناء استدعاء النموذج.
- **النشر** (``framework.publish``): فعل بشري صريح برقم النسخة التي راجعها؛ يفحص البنية والأوزان
  (= 100 لكل مستوى) والمسطرة والمراجعة، ثم يختم المحتوى بـ SHA-256 ويقفله (محفزات 0032)، ويُدقَّق
  ``framework.published``. فاعل النظام لا يملك الإجراء، فلا نشر آلي.

**التدقيق:** ``framework.published`` في العقد فيُكتب مع النشر. البقية (``framework.created`` و
``framework.version_created`` و ``framework.draft_updated`` و ``framework.imported`` و
``framework.import_rejected`` و ``framework.extracted`` و ``framework.node_reviewed``) ليست في العقد
بعد: تُكتب حين يضمها (``audit_wired``؛ مقترح ``audit-event`` 1.17.0 في وصف الـ PR)، بلا نص المحتوى.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from typing import Any, Literal
from uuid import UUID

import psycopg

from app.audit.api import Actor, append
from app.framework import record
from app.framework.extract import Extractor
from app.framework.issues import Issue
from app.framework.model import (
    FRAMEWORK_CODE,
    FRAMEWORK_TYPES,
    Draft,
    Node,
    check,
    dec,
    diff,
    review_pending,
)
from app.framework.record import FrameworkNotFound, Stored, Version
from app.framework.rubric import Rubric
from app.integration.api import FileImport
from app.policy.api import Resource, Subject, require
from app.shared.config import Setting, load_defaults
from app.shared.contracts import load_schema
from app.shared.tenancy import Connection, tenant_scope

RESOURCE = "framework"
PUBLISHED = "framework.published"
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

    def __post_init__(self) -> None:
        if min(self.max_depth, self.max_reported_errors, self.max_document_chars,
               self.max_tokens) < 1:  # fmt: skip
            raise ValueError("إعدادات الأطر framework.* يجب أن تكون موجبة")

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> FrameworkSettings:
        s = load_defaults() if settings is None else settings
        return cls(int(s["framework.structure.max_depth"].value),
                   int(s["framework.import.max_reported_errors"].value),
                   int(s["framework.document.max_chars"].value),
                   int(s["framework.document.max_tokens"].value))  # fmt: skip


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


class ExtractionUnavailable(Exception):  # noqa: N818
    """لا مستخرج مهيأ (بوابة النماذج أو نوع المهمة غير موصول)."""


class ExtractionPending(Exception):  # noqa: N818
    """تعذّر كل محول الآن (A8): الرسالة للمستخدم وموعد الإعادة."""

    def __init__(self, message: str, retry_after: datetime | None) -> None:
        super().__init__(message)
        self.message, self.retry_after = message, retry_after


def utcnow() -> datetime:
    return datetime.now(UTC)


_IMMUTABLE = FrameworkConflict("published_immutable", "النسخة المنشورة مقفلة؛ التغيير نسخة جديدة")


@contextmanager
def _guarded(conn: Connection, tenant_id: UUID) -> Iterator[Connection]:
    """``tenant_scope`` يترجم رفض محفز القاعدة لنسخة منشورة إلى تعارض."""
    try:
        with tenant_scope(conn, tenant_id):
            yield conn
    except psycopg.errors.RestrictViolation as exc:
        raise _IMMUTABLE from exc


class FrameworkService:
    def __init__(
        self, files: FileImport, settings: FrameworkSettings, extractor: Extractor | None = None,
        *, clock: Callable[[], datetime] = utcnow,
    ) -> None:  # fmt: skip
        self.files, self.settings, self.extractor, self._clock = files, settings, extractor, clock

    # --- القراءة ---

    def frameworks(self, conn: Connection, subject: Subject) -> list[dict[str, Any]]:
        require(subject, "framework.read", Resource(RESOURCE, subject.tenant_id))
        with tenant_scope(conn, subject.tenant_id):
            return [self._summary(conn, f) for f in record.frameworks(conn)]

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
        docs = _docs(fw, ver, stored)
        issues = [] if ver.status == "published" else self._publish_issues(fw, ver, stored)
        return {"framework": _fw(fw), "version": ver.summary(), "rubric": _rubric(ver.rubric),
                "nodes": docs, "review_pending": sum(n.node.review_status == "pending"
                                                     for n in stored),
                "publish_issues": [i.as_dict() for i in issues]}  # fmt: skip

    def criterion(
        self, conn: Connection, subject: Subject, framework_id: UUID, version_no: int, code: str
    ) -> dict[str, Any]:
        """بند وفروعه. المورد يحمل رمز المعيار (أقرب أصل من نوع ``criterion``)، فتكفيه منحة
        معياره."""
        with tenant_scope(conn, subject.tenant_id):
            fw = record.framework(conn, framework_id)
            ver = record.version(conn, framework_id, version_no)
            stored = record.nodes(conn, ver.id)
        by_code = {s.node.code: s for s in stored}
        target = by_code.get(code)
        criterion = None if target is None else _criterion_of(by_code, code)
        resource = Resource(RESOURCE, subject.tenant_id, str(framework_id), criterion_id=criterion)
        require(subject, "framework.read", resource)
        if target is None:
            raise FrameworkNotFound("لا بند بهذا الرمز في النسخة")
        keep = _subtree(stored, code)
        return {"criterion": criterion,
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
        """مسودة جديدة نسخةً من آخر نسخة منشورة (التغيير بعد النشر نسخة جديدة)."""
        require(subject, "framework.manage", self._resource(subject, framework_id))
        now = self._clock()
        with tenant_scope(conn, subject.tenant_id):
            conn.execute(record.LOCK, (str(subject.tenant_id),))
            record.framework(conn, framework_id)
            if record.draft_of(conn, framework_id) is not None:
                raise FrameworkConflict("draft_exists", "للإطار مسودة قائمة؛ حرّرها أو انشرها")
            published = [v for v in record.versions(conn, framework_id) if v.status == "published"]
            base = published[-1]  # لا مسودة ولا منشورة مستحيل: الإنشاء يفتح مسودة
            nodes = [replace(s.node, llm_assisted=False, review_status="not_required")
                     for s in record.nodes(conn, base.id)]  # fmt: skip
            ver = record.insert_version(
                conn, subject.tenant_id, framework_id,
                Draft(base.name_ar, tuple(nodes), base.name_en, base.rubric), "copy",
                subject.user_id, now,
            )  # fmt: skip
            self._audit(conn, subject, ip, "framework.version_created", framework_id,
                        {"version_no": ver.version_no, "from": base.version_no}, now)  # fmt: skip
        return ver.summary()

    # --- النشر ---

    def publish(
        self, conn: Connection, subject: Subject, framework_id: UUID, version_no: int,
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """فعل بشري صريح لنسخة بعينها: لا نشر إلا لمسودة صالحة كلها مراجعة."""
        require(subject, "framework.publish", self._resource(subject, framework_id))
        now = self._clock()
        with _guarded(conn, subject.tenant_id):
            fw = record.framework(conn, framework_id)
            ver = record.version(conn, framework_id, version_no, lock=True)
            if ver.status != "draft":
                raise _IMMUTABLE
            stored = record.nodes(conn, ver.id)
            issues = self._publish_issues(fw, ver, stored)
            if issues:
                raise FrameworkInvalid(issues, self.settings.max_reported_errors,
                                       f"النسخة غير قابلة للنشر: {len(issues)} خطأ")  # fmt: skip
            digest = _draft(ver, stored).digest(fw.framework_type)
            record.publish(conn, ver.id, subject.user_id, digest, now)
            self._audit(conn, subject, ip, PUBLISHED, framework_id,
                        {"version_no": version_no, "content_sha256": digest,
                         "nodes": len(stored)}, now)  # fmt: skip
            published = record.version(conn, framework_id, version_no)
        return published.summary()

    # --- داخلي ---

    def _draft(self, conn: Connection, framework_id: UUID) -> Version:
        ver = record.draft_of(conn, framework_id)
        if ver is None:
            raise FrameworkConflict("no_draft", "لا مسودة للإطار؛ افتح نسخة جديدة أولاً")
        return ver

    def _publish_issues(
        self, fw: record.Framework, ver: Version, stored: Sequence[Stored]
    ) -> list[Issue]:
        draft = _draft(ver, stored)
        issues = [] if draft.nodes else [Issue("البنود", 0, "empty", "النسخة بلا بنود")]
        issues += check(fw.framework_type, draft, self.settings.max_depth)
        return issues + review_pending(draft.nodes)

    def _summary(self, conn: Connection, fw: record.Framework) -> dict[str, Any]:
        return {**_fw(fw), "versions": [v.summary() for v in record.versions(conn, fw.id)]}

    @staticmethod
    def _resource(subject: Subject, framework_id: UUID) -> Resource:
        return Resource(RESOURCE, subject.tenant_id, str(framework_id))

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
    return {"code": node.code, "title_ar": node.title_ar, "title_en": node.title_en,
            "kind": node.kind, "parent_code": node.parent_code, "weight": str(node.weight),
            "ordinal": node.ordinal, "clause_ref": node.clause_ref,
            "results_periods": list(node.results_periods)}  # fmt: skip


def _draft(ver: Version, stored: Sequence[Stored]) -> Draft:
    return Draft(ver.name_ar, tuple(s.node for s in stored), ver.name_en, ver.rubric)


def _fw(fw: record.Framework) -> dict[str, Any]:
    return {"id": str(fw.id), "code": fw.code, "framework_type": fw.framework_type}


def _rubric(rubric: Rubric | None) -> dict[str, Any] | None:
    return None if rubric is None else rubric.as_dict()


def _criterion_of(by_code: Mapping[str, Stored], code: str) -> str | None:
    current: str | None = code
    for _ in range(len(by_code)):
        if current is None:
            return None
        if by_code[current].node.kind == "criterion":
            return current
        current = by_code[current].node.parent_code
    return None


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
            "weight": dec(n.weight), "results_periods_required": list(n.results_periods),
            "evidence_requirements": evidence, "framework_type": fw.framework_type,
            "clause_ref": n.clause_ref,
            "star_scale": node_scale or (scale if fw.framework_type == "star_rating" else None),
            "title_en": n.title_en, "ordinal": n.ordinal, "parent_code": n.parent_code,
            "llm_assisted": n.llm_assisted, "review_status": n.review_status,
            "rubric": _rubric(n.rubric),
        })  # fmt: skip
    return out
