"""الموصل ``file_import``: استيراد ملف غير موثوق إلى سجل الملفات (C19، T-016؛ DS-07.R011،
DS-10.R026، DS-11.R006، DS-11.R007، DS-12.R005).

``import_file`` بالترتيب:
1. **الصلاحية والرخصة:** ``require(subject, "connector.import", ...)`` (فئة ``WRITE``) لفاعل النظام:
   السياق المالك (الأدلة T-106، والهيكل T-101) يصرّح للمستخدم بإجرائه ثم يستورد. ثم القدرة
   ``connector.files`` من الباقة (C15).
2. **الفحص** (``inspect``، صافٍ بلا قاعدة): الحجم، ثم النوع من المحتوى، ثم مطابقة الامتداد، ثم المحلل
   بحدوده. الناتج: البصمة والنوع والحجم وبيانات وصفية حتمية (البايتات نفسها ← البيانات نفسها).
3. **الحفظ** في معاملة المستدعي تحت نطاق مستأجره: البايتات مشفرة في المخزن، وصف السجل.
4. **مرفقات الإيميل** (EML و MSG) تُستورد بالخطوات نفسها ملفاتٍ فرعية (``parent_id``) حتى
   ``max_nesting_depth``؛
   ما بعده يُعد ولا يُستخرج، والمرفق المرفوض يُسجل سببه ولا يُسقط الإيميل الأصل.

**التدقيق (مقترح ``audit-event``):** ``connector.file_imported`` و ``connector.file_rejected``
ليسا في العقد بعد؛ كل منهما يُكتب فقط حين يضمه العقد (``audit_wired``). التفاصيل بصمة ونوع
وحجم ورمز رفض، بلا اسم الملف ولا محتواه.
الرفض يُكتب في معاملة المستدعي: على المستدعي أن يثبّتها قبل إعادة الخطأ.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Collection, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID, uuid4

from app.audit.api import Actor, append
from app.integration import images, mail, outlook, pdf, tables
from app.integration.port import (
    ConnectorError,
    ConnectorRefused,
    ConnectorScope,
    Direction,
    FileRejected,
    ImportLimits,
)
from app.integration.sniff import (
    CSV,
    DOCX,
    EML,
    JPEG,
    PDF,
    PNG,
    WEBP,
    XLSX,
    check_extension,
    detect,
)
from app.integration.store import FileStore, ImportedFile, insert, load
from app.policy.api import CapabilityDecision, Resource, Subject, require
from app.shared.contracts import load_schema
from app.shared.tenancy import Connection, tenant_scope

IMPORTED_ACTION = "connector.file_imported"
REJECTED_ACTION = "connector.file_rejected"
CAPABILITY = "connector.files"
ACTOR = Actor(type="system", id="integration.file_import")


def audit_wired(action: str) -> bool:
    """هل يضم عقد ``audit-event`` الإجراء؟ لا كتابة لإجراء خارج العقد."""
    return action in load_schema("audit-event")["properties"]["action"]["enum"]


class CapabilityGate(Protocol):
    """``CapabilityService.capability_check`` من ``app.policy.api``."""

    def capability_check(self, tenant_id: UUID, name: str) -> CapabilityDecision: ...


@dataclass(frozen=True)
class Inspected:
    media_type: str
    sha256: str
    size_bytes: int
    metadata: dict[str, Any]
    attachments: tuple[mail.Attachment, ...] = ()


@dataclass(frozen=True)
class RejectedAttachment:
    name: str
    code: str


@dataclass(frozen=True)
class ImportResult:
    file: ImportedFile
    attachments: tuple[ImportResult, ...] = ()
    rejected: tuple[RejectedAttachment, ...] = ()
    skipped_beyond_depth: int = 0
    """مرفقات لم تُستخرج لأن عمقها بعد ``max_nesting_depth``."""


def _size(data: bytes, limits: ImportLimits) -> None:
    if not data:
        raise FileRejected("empty")
    if len(data) > limits.max_file_bytes:
        raise FileRejected("too_large")


def inspect(data: bytes, original_name: str, limits: ImportLimits) -> Inspected:
    """الفحص الصافي: لا قاعدة ولا قرص ولا شبكة. يرفع ``FileRejected``."""
    _size(data, limits)
    detected = detect(data, limits)
    media = detected.media_type
    check_extension(media, original_name)
    attachments: list[mail.Attachment] = []
    if detected.archive is not None:
        metadata = tables.ooxml(media, detected.archive, limits)
    elif media == EML:
        metadata, attachments = mail.parse(data, limits)
    elif detected.cfb is not None:
        metadata, attachments = outlook.parse(detected.cfb, limits)
    else:
        metadata = _PARSERS[media](data, limits)
    digest = hashlib.sha256(data).hexdigest()
    return Inspected(media, digest, len(data), metadata, tuple(attachments))


_PARSERS: Mapping[str, Callable[[bytes, ImportLimits], dict[str, Any]]] = {
    PDF: pdf.metadata,
    CSV: tables.csv_metadata,
    PNG: lambda data, _: images.png(data),
    JPEG: lambda data, _: images.jpeg(data),
    WEBP: lambda data, _: images.webp(data),
}


def read_tables(data: bytes, original_name: str, limits: ImportLimits) -> list[tables.Table]:
    """صفوف CSV أو أوراق XLSX بعد الفحص نفسه، لمستورد الهيكل والأطر (T-101، T-104)."""
    _size(data, limits)
    detected = detect(data, limits)
    check_extension(detected.media_type, original_name)
    if detected.media_type == CSV:
        return [tables.csv_table(data, limits)]
    if detected.media_type == XLSX and detected.archive is not None:
        tables.ooxml(XLSX, detected.archive, limits)  # يرفض الماكرو قبل قراءة الصفوف
        return tables.xlsx_tables(detected.archive, limits)
    raise FileRejected("unsupported_type")


def read_book(
    data: bytes, original_name: str, limits: ImportLimits, sheets: Collection[str]
) -> tables.Book:
    """خلايا أوراق ``sheets`` من XLSX بعناوينها بعد الفحص نفسه (T-203). غير XLSX مرفوض."""
    _size(data, limits)
    detected = detect(data, limits)
    check_extension(detected.media_type, original_name)
    if detected.media_type != XLSX or detected.archive is None:
        raise FileRejected("unsupported_type")
    tables.ooxml(XLSX, detected.archive, limits)  # يرفض الماكرو قبل القراءة
    return tables.xlsx_book(detected.archive, limits, sheets)


def read_text(data: bytes, original_name: str, limits: ImportLimits) -> str:
    """نص فقرات وثيقة DOCX بعد الفحص نفسه، لمستورد الأطر من وثيقة (T-104). غير DOCX مرفوض."""
    _size(data, limits)
    detected = detect(data, limits)
    check_extension(detected.media_type, original_name)
    if detected.media_type == DOCX and detected.archive is not None:
        tables.ooxml(DOCX, detected.archive, limits)  # يرفض الماكرو قبل القراءة
        return tables.docx_text(detected.archive, limits)
    raise FileRejected("unsupported_type")


@contextmanager
def scoped(conn: Connection, tenant_id: UUID) -> Iterator[Connection]:
    """``tenant_scope`` يرفض معاملة مستدعٍ في نطاق مستأجر آخر بدل أن يبدّله."""
    if conn.info.transaction_status:
        row = conn.execute("SELECT current_setting('app.tenant_id', true)").fetchone()
        if row is not None and row[0] not in (None, "", str(tenant_id)):
            raise ConnectorError("الاستيراد لمستأجر غير مستأجر المعاملة")
    with tenant_scope(conn, tenant_id):
        yield conn


@dataclass
class FileImport:
    limits: ImportLimits
    store: FileStore
    capabilities: CapabilityGate
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    kind: str = "file_import"
    direction: Direction = "inbound"
    scope: ConnectorScope = "tenant"
    secret_ref: str | None = None

    def import_file(
        self, conn: Connection, subject: Subject, data: bytes, original_name: str
    ) -> ImportResult:
        tenant_id = subject.tenant_id
        require(subject, "connector.import", Resource("imported_file", tenant_id))
        decision = self.capabilities.capability_check(tenant_id, CAPABILITY)
        if not decision.allowed:
            raise ConnectorRefused(decision.reason, decision.upgrade_tier)
        now = self.clock()
        try:
            inspected = inspect(data, original_name, self.limits)
        except FileRejected as exc:
            with scoped(conn, tenant_id):
                self._audit_rejected(conn, tenant_id, exc.code, 0, now)
            raise
        with scoped(conn, tenant_id):
            return self._save(conn, tenant_id, inspected, data, original_name, None, 0, now)

    def get(self, conn: Connection, subject: Subject, file_id: UUID) -> ImportedFile:
        require(subject, "imported_file.read",
                Resource("imported_file", subject.tenant_id, str(file_id)))  # fmt: skip
        with scoped(conn, subject.tenant_id):
            return load(conn, subject.tenant_id, file_id)

    def read(self, conn: Connection, subject: Subject, file_id: UUID) -> bytes:
        """البايتات لمن يعرض الملف أو ينزّله، لا لسياق نموذج (DS-10.R032)."""
        record = self.get(conn, subject, file_id)
        with scoped(conn, subject.tenant_id):
            return self.store.get(conn, subject.tenant_id, record.sha256)

    def _save(
        self,
        conn: Connection,
        tenant_id: UUID,
        inspected: Inspected,
        data: bytes,
        original_name: str,
        parent_id: UUID | None,
        depth: int,
        now: datetime,
    ) -> ImportResult:
        self.store.put(conn, tenant_id, inspected.sha256, data)
        record = ImportedFile(
            id=uuid4(), tenant_id=tenant_id, sha256=inspected.sha256,
            media_type=inspected.media_type, size_bytes=inspected.size_bytes,
            original_name=original_name[:255], metadata=inspected.metadata, parent_id=parent_id,
            depth=depth, imported_at=now,
        )  # fmt: skip
        insert(conn, record)
        self._audit_imported(conn, record)
        children: list[ImportResult] = []
        rejected: list[RejectedAttachment] = []
        skipped = 0
        for attachment in inspected.attachments:
            if depth + 1 > self.limits.max_nesting_depth:
                skipped += 1
                continue
            try:
                child = inspect(attachment.data, attachment.name, self.limits)
            except FileRejected as exc:
                rejected.append(RejectedAttachment(attachment.name, exc.code))
                self._audit_rejected(conn, tenant_id, exc.code, depth + 1, now, record.id)
                continue
            children.append(self._save(conn, tenant_id, child, attachment.data, attachment.name,
                                       record.id, depth + 1, now))  # fmt: skip
        return ImportResult(record, tuple(children), tuple(rejected), skipped)

    @staticmethod
    def _audit_imported(conn: Connection, record: ImportedFile) -> None:
        if not audit_wired(IMPORTED_ACTION):
            return
        details: dict[str, object] = {
            "sha256": record.sha256, "media_type": record.media_type,
            "size_bytes": record.size_bytes, "depth": record.depth,
            "parent_id": None if record.parent_id is None else str(record.parent_id),
        }  # fmt: skip
        append(conn, tenant_id=record.tenant_id, actor=ACTOR, action=IMPORTED_ACTION,
               resource_type="imported_file", resource_id=str(record.id), details=details,
               now=record.imported_at)  # fmt: skip

    @staticmethod
    def _audit_rejected(
        conn: Connection,
        tenant_id: UUID,
        code: str,
        depth: int,
        now: datetime,
        parent_id: UUID | None = None,
    ) -> None:
        if not audit_wired(REJECTED_ACTION):
            return
        details: dict[str, object] = {
            "code": code, "depth": depth,
            "parent_id": None if parent_id is None else str(parent_id),
        }  # fmt: skip
        append(conn, tenant_id=tenant_id, actor=ACTOR, action=REJECTED_ACTION,
               resource_type="imported_file", resource_id=None, outcome="failure",
               details=details, now=now)  # fmt: skip
