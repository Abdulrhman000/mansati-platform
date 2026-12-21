"""رفع الأدلة في سجل الأدلة (C4، T-106؛ DS-07.R011، DS-06.R007، DS-10.R032).

- **الرفع** (``evidence.submit`` على معيار البند): الملف يمر عبر منفذ الموصلات (T-016: الحجم، والنوع
  من المحتوى، ومطابقة الامتداد، والمحلل بحدوده، والبصمة) بفاعل النظام بعد تصريح المستخدم، ثم يُنشأ
  دليل ``draft`` مربوط ببند من نسخة منشورة وبمتطلبه. مرفقات الإيميل (EML و MSG) أدلة فرعية بالأصل
  (``parent_evidence_id``) ولكل منها بصمته ودورته. لا OCR: النص المرافق يُدخله الرافع (العنوان
  والوصف). الحد الفعلي للحجم ``evidence.file.max_bytes`` (لا يتجاوز سقف العقد).
- **الرفض قبل الحفظ (Q-155):** حدث ``connector.file_rejected`` يُكتب في معاملتنا، فيُثبَّت قبل
  إعادة الخطأ.
- **البديل** (``replace``، ``evidence.replace``) لدليل معتمد حالي: يُرفع مسودة بالحقول نفسها ويمر
  بالدورة (``app.evidence.decisions``).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from datetime import date, datetime
from typing import Any
from uuid import UUID, uuid4

from app.evidence import record
from app.evidence.base import (
    CREATED,
    METADATA,
    REPLACED,
    Base,
    audit_wired,
    guarded,
)
from app.evidence.model import (
    LOCKED,
    MAX_DESCRIPTION,
    MAX_TITLE,
    EvidenceConflict,
    EvidenceInvalid,
    EvidenceNotFound,
    day,
    text,
    uuid_of,
)
from app.evidence.record import Item, NewItem
from app.framework.api import FrameworkNotFound, NodeRef, locate, published
from app.integration.api import FileRejected, ImportResult
from app.organization.api import unit_path
from app.policy.api import Subject, require
from app.shared.tenancy import Connection, tenant_scope


def _node(conn: Connection, node_id: UUID) -> NodeRef:
    try:
        return locate(conn, node_id)
    except FrameworkNotFound as exc:
        raise EvidenceNotFound(str(exc)) from exc


def _current_node(conn: Connection, node_id: UUID) -> NodeRef:
    """البند لربط جديد: من آخر نسخة منشورة، وإلا بقي الدليل على نسخة تجاوزها الإطار (Q-275).

    الفحص تحت قفل الإطار المشترك حتى نهاية معاملة الحفظ (Q-289 البند 10): نسخة نُشرت بعده لا ينقل
    مشتركُها (``app.evidence.carry``، قفل حصري) شيئاً قبل أن يُحفظ هذا الدليل فيراه وينقله؛ ونسخة
    نُشرت قبله يراها الفحص فيرفض بند السابقة."""
    node = _node(conn, node_id)
    record.hold_framework(conn, node.framework_id)
    if published(conn, node.framework_id)[0].version_id != node.version_id:
        raise EvidenceConflict(
            "outdated_node", "البند من نسخة سابقة للإطار؛ اربط الدليل ببند النسخة المنشورة الأخيرة"
        )
    return node


def upload_day(conn: Connection, tenant_id: UUID, when: date | None, now: datetime) -> date | None:
    """يوم الدليل للقفل: تاريخه، وإلا يوم رفعه بمنطقة المستأجر الزمنية (Q-277، Q-289 البند 8)."""
    return when or record.day_of(conn, tenant_id, None, now)


class Lifecycle(Base):
    # --- الرفع ---

    def create(
        self,
        conn: Connection,
        subject: Subject,
        data: bytes,
        name: str,
        fields: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:
        node_id = uuid_of(fields.get("subcriterion_id"), "subcriterion_id", required=True)
        assert node_id is not None  # noqa: S101 - required
        return self._upload(conn, subject, data, name, node_id, fields, None, ip)

    def replace(
        self,
        conn: Connection,
        subject: Subject,
        item_id: UUID,
        data: bytes,
        name: str,
        fields: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:
        """بديل لدليل معتمد (والسبيل الوحيد في فترة مقفلة)؛ لا بديل بلا حدث مُدقَّق."""
        if not audit_wired(REPLACED):
            raise EvidenceConflict(
                "replacement_unaudited", "الاستبدال يتطلب حدث تدقيق evidence.replaced في العقد"
            )
        with tenant_scope(conn, subject.tenant_id):
            old = record.item(conn, item_id)
            require(subject, "evidence.replace", self._item_resource(conn, subject, old))
        if not old.current or old.parent_evidence_id is not None:
            raise EvidenceConflict("not_replaceable", "يُستبدل الدليل الأصل المعتمد الحالي وحده")
        merged = {
            "requirement_id": old.requirement_id,
            "unit_id": old.unit_id,
            "evidence_date": old.evidence_date,
            **fields,
        }
        return self._upload(conn, subject, data, name, old.subcriterion_id, merged, old, ip)

    def _upload(
        self,
        conn: Connection,
        subject: Subject,
        data: bytes,
        name: str,
        node_id: UUID,
        fields: Mapping[str, Any],
        old: Item | None,
        ip: str | None,
    ) -> dict[str, Any]:
        title = text(fields.get("title_ar"), "title_ar", MAX_TITLE)
        description = text(fields.get("description_ar"), "description_ar", MAX_DESCRIPTION, False)
        requirement = uuid_of(fields.get("requirement_id"), "requirement_id")
        unit = uuid_of(fields.get("unit_id"), "unit_id")
        when = day(fields.get("evidence_date"))
        if len(data) > self.settings.max_bytes:
            raise FileRejected("too_large")
        now, tenant = self._clock(), subject.tenant_id
        rejected: FileRejected | None = None
        result: ImportResult | None = None
        created: list[tuple[UUID, ImportResult]] = []
        with guarded(conn, tenant):
            if old is None:
                node = _current_node(conn, node_id)
            else:  # ربط الأصل الآن تحت القفل: ربما نقله نشر بعد قراءته
                record.hold_framework(conn, old.framework_id)
                now_at = record.item(conn, old.id)
                node = _node(conn, now_at.subcriterion_id)
                if requirement == old.requirement_id:
                    requirement = now_at.requirement_id
            self._check_link(conn, node, requirement, unit)
            action = "evidence.submit" if old is None else "evidence.replace"
            require(subject, action, self._resource(conn, subject, node.criterion_key, unit))
            if old is None and record.locked(
                conn, tenant, node.criterion_key, upload_day(conn, tenant, when, now)
            ):
                raise LOCKED
            system = Subject.for_system(tenant, subject.license_state)
            try:
                result = self.files.import_file(conn, system, data, name)
            except FileRejected as exc:
                rejected = exc  # يُثبَّت حدث الرفض بخروج المعاملة سليمة (Q-155)
            else:
                base = NewItem(
                    uuid4(),
                    "file",
                    node.framework_id,
                    node.id,
                    node.criterion_key,
                    requirement,
                    unit,
                    title or "",
                    description,
                    when,
                    subject.user_id,
                    now,
                    replaces_id=None if old is None else old.id,
                )
                created = self._insert_tree(conn, tenant, base, result, None)
                details = {
                    "criterion_key": node.criterion_key,
                    "sub_evidence": len(created) - 1,
                    "replaces": None if old is None else str(old.id),
                }
                self._audit(conn, subject, ip, CREATED, base.id, details, now)
                for item_id, imported in created:
                    self._audit(
                        conn,
                        subject,
                        ip,
                        METADATA,
                        item_id,
                        {"sha256": imported.file.sha256, "media_type": imported.file.media_type},
                        now,
                    )
        if rejected is not None:
            raise rejected
        assert result is not None  # noqa: S101 - لا رفض فثمة نتيجة
        root = result
        return {
            "id": str(base.id),
            "status": "draft",
            "criterion_key": node.criterion_key,
            "sha256": root.file.sha256,
            "media_type": root.file.media_type,
            "replaces_id": None if old is None else str(old.id),
            "sub_evidence": [
                {"id": str(i), "sha256": r.file.sha256, "media_type": r.file.media_type}
                for i, r in created[1:]
            ],
            "rejected_attachments": _rejected(root),
            "attachments_not_extracted": _skipped(root),
        }

    @staticmethod
    def _check_link(
        conn: Connection, node: NodeRef, requirement: UUID | None, unit: UUID | None
    ) -> None:
        if requirement is not None and requirement not in {r.id for r in node.requirements}:
            raise EvidenceInvalid("invalid_requirement", "المتطلب ليس من متطلبات أدلة هذا البند")
        if unit is not None and unit_path(conn, unit) is None:
            raise EvidenceInvalid("invalid_unit_id", "الوحدة غير موجودة في الهيكل")

    def _insert_tree(
        self,
        conn: Connection,
        tenant: UUID,
        base: NewItem,
        result: ImportResult,
        parent: UUID | None,
    ) -> list[tuple[UUID, ImportResult]]:
        f = result.file
        if parent is None:
            this = base
        else:
            this = NewItem(
                uuid4(),
                "file",
                base.framework_id,
                base.subcriterion_id,
                base.criterion_key,
                base.requirement_id,
                base.unit_id,
                f.original_name or "مرفق",
                None,
                base.evidence_date,
                base.submitted_by,
                base.created_at,
                parent_evidence_id=parent,
            )
        this = replace(
            this, file_id=f.id, sha256=f.sha256, media_type=f.media_type, size_bytes=f.size_bytes
        )
        record.insert_item(conn, tenant, this)
        out = [(this.id, result)]
        for child in result.attachments:
            out += self._insert_tree(conn, tenant, base, child, this.id)
        return out


def _rejected(result: ImportResult) -> list[dict[str, str]]:
    out = [{"name": r.name, "code": r.code} for r in result.rejected]
    for child in result.attachments:
        out += _rejected(child)
    return out


def _skipped(result: ImportResult) -> int:
    return result.skipped_beyond_depth + sum(_skipped(c) for c in result.attachments)
