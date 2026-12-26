"""مهمة الجرد والاستيراد ``integration.source_scan`` (C19، T-410).

**الدفعة** مهمة ومعاملة واحدة: تقرأ ملفاتها أولاً، ثم تكتب صفوفها ومؤشرها وتدرج التالية معاً. فقتل
العامل في وسطها يعيدها وحدها، وقتله بين دفعتين يكمل من المؤشر، وفي الحالين لا يتكرر صف.

**لكل ملف حالة واحدة وسبب:** حُفظ (``imported``)، أو رُفض بقاعدة استيراد (``rejected``)، أو تعذر فتحه
(``unreadable``)، أو ليس ملفاً عادياً (``refused``). العدّاد يزيد مع سرد المجلد، ويُقابَل عند الإتمام
بعدد الصفوف. وحالة التغطية تكتبها القاعدة مع كل صف (``coverage``، T-411).

**التغيّر** ببصمة المحتوى: البصمة نفسها لا تكتب صفاً جديداً، وبصمة أخرى نسخة جديدة وملف جديد. وما لم
يُر يُعلَّم مفقوداً ولا يُحذف. ومجلد لا يُفتح يوقف الجرد قبل أن يُعلَّم شيء.

**العزل:** النوع في طابور ``sources`` وحده، فلا يحجزه العامل القائم الذي يستدعي النموذج. وما يحتاجه
المعالج (المخزن والجذور والرخصة) يحقنه ``configure`` في عملية الاستخراج وحدها، ولا بوابة نماذج فيه.
"""

from __future__ import annotations

import hashlib
import logging
from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.audit.api import Actor, DeadJob, append, enqueue_job, register_job
from app.commercial.api import LicenseState
from app.integration.file_import import CapabilityGate, FileImport, inspect
from app.integration.port import ConnectorRefused, FileRejected
from app.integration.sources import coverage, record
from app.integration.sources.folder import (
    FOLDER_UNREADABLE,
    Content,
    Entry,
    Folder,
    FolderUnavailable,
    Gone,
    RelPath,
    Unread,
    shown,
)
from app.integration.sources.roots import Roots, folder_parts
from app.policy.api import CapabilityDecision, Subject
from app.shared.config import load_defaults
from app.shared.tenancy import Connection

JOB_TYPE, QUEUE = "integration.source_scan", "sources"
CREATED, STARTED = "source.created", "source.scan_started"
COMPLETED, FAILED = "source.scan_completed", "source.scan_failed"
ACTIONS = (CREATED, STARTED, COMPLETED, FAILED)
ACTOR = Actor(type="system", id="integration.sources")
STORED, ARCHIVE, PARSER_FAILED = "stored", "archive_not_opened", "parser_failed"
_ARCHIVES = (b"PK\x03\x04", b"PK\x05\x06", b"Rar!\x1a\x07", b"7z\xbc\xaf\x27\x1c", b"\x1f\x8b",
             b"BZh", b"\xfd7zXZ\x00", b"\x28\xb5\x2f\xfd")  # fmt: skip
_ARCHIVE_NAMES = (".zip", ".rar", ".7z", ".tar", ".gz", ".tgz", ".bz2", ".xz", ".zst")
_OFFICE_NAMES = tuple(f".{stem}{end}" for stem in ("doc", "dot", "xls", "xlt", "ppt", "pot", "pps")
                      for end in "xm")  # fmt: skip
_KNOWN_NAMES = (".pdf", ".csv", ".eml", ".msg", ".png", ".jpg", ".jpeg", ".webp")
log = logging.getLogger(__name__)


class ScanPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: UUID
    scan_no: int = Field(ge=1)


class SourceScanNotConfigured(RuntimeError):  # noqa: N818 - اسم الحالة
    """عملية بلا مجلد ملفات ولا مجلد مصدر: لا تنفذ الجرد، والمهمة تُعاد لاحقاً."""


@dataclass(frozen=True)
class ScanLimits:
    batch_files: int
    batch_bytes: int

    @classmethod
    def from_defaults(cls) -> ScanLimits:
        found = load_defaults()
        return cls(*(int(found[f"connectors.local_folder.{name}"].value)
                     for name in ("batch_files", "batch_bytes")))  # fmt: skip


@dataclass(frozen=True)
class Runner:
    """ما تحتاجه عملية الاستخراج (الشريحة 3): مخزن الملفات، وجذور المشغّل، وحالة الرخصة."""

    files: FileImport
    roots: Roots
    license_state: Callable[[UUID], LicenseState]
    limits: ScanLimits


_provider: Callable[[], Runner] | None = None


def configure(provider: Callable[[], Runner] | None) -> None:
    global _provider
    _provider = provider


# --- قراءة الدفعة، قبل أي كتابة ---


@dataclass(frozen=True)
class Found:
    path: RelPath
    state: str = ""
    """فارغة: ملف قُرئ ولم يُحكم عليه بعد."""
    reason: str = ""
    size: int | None = None
    modified: datetime | None = None
    sha256: str | None = None
    data: bytes | None = None


def archive_code(data: bytes, name: str) -> str | None:
    """الأرشيف يُعرف من أول بايتاته واسمه ولا يُفتح (T-413). ملفات Office وحدها ZIP يُفحص هنا."""
    name = name.lower()
    if name.endswith(_ARCHIVE_NAMES) or data[257:262] == b"ustar":
        return ARCHIVE
    if not data.startswith(_ARCHIVES) or name.endswith(_OFFICE_NAMES):
        return None
    return "extension_mismatch" if name.endswith(_KNOWN_NAMES) else ARCHIVE


def _judge(entry: Entry, folder: Folder, max_bytes: int) -> Found | None:
    """``None``: زال قبل فتحه، فليس مما وُجد."""
    path = entry.path
    if entry.problem is not None:
        state = "unreadable" if entry.problem == FOLDER_UNREADABLE else "refused"
        return Found(path, state, entry.problem)
    try:
        content: Content = folder.read(path, max_bytes)
    except Gone:
        return None
    except Unread as exc:
        refused = exc.code in ("link", "special_file")
        return Found(path, "refused" if refused else "unreadable", exc.code)
    size, modified, data = content.size, content.modified, content.data
    if data is None:
        return Found(path, "rejected", "too_large", size, modified)
    digest = hashlib.sha256(data).hexdigest()
    code = "empty" if not data else archive_code(data, path[-1])
    if code is not None:
        return Found(path, "rejected", code, size, modified, digest)
    return Found(path, "", "", size, modified, digest, data)


def _gather(folder: Folder, after: RelPath | None, runner: Runner,
            beat: Callable[[], object]) -> tuple[list[Found], RelPath | None]:  # fmt: skip
    """ملفات الدفعة وموضع آخرها، أو ``None`` إن انتهى المجلد."""
    batch: list[Found] = []
    held = 0
    for entry in folder.walk(after):
        found = _judge(entry, folder, runner.files.limits.max_file_bytes)
        beat()
        if found is None:
            continue
        batch.append(found)
        held += len(found.data or b"")
        if len(batch) >= runner.limits.batch_files or held >= runner.limits.batch_bytes:
            return batch, found.path
    return batch, None


# --- كتابتها ---


class _Once:
    """قرار القدرة مرة لكل دفعة لا لكل ملف: كل قرار اتصال جديد بالقاعدة."""

    def __init__(self, gate: CapabilityGate) -> None:
        self._gate, self._known = gate, dict[str, CapabilityDecision]()

    def capability_check(self, tenant_id: UUID, name: str) -> CapabilityDecision:
        if name not in self._known:
            self._known[name] = self._gate.capability_check(tenant_id, name)
        return self._known[name]


@dataclass(frozen=True)
class _Batch:
    conn: Connection
    system: Subject
    files: FileImport
    paths: record.Paths
    scan_no: int
    now: datetime

    def write(self, found: Found, known: record.Item | None) -> None:
        state, reason, sha256, file_id = found.state, found.reason, found.sha256, None
        if known is not None and known.file_id is not None:
            if state == "unreadable" or (sha256 is not None and sha256 == known.sha256):
                # المحتوى نفسه، أو لا نعرف أنه تغيّر: يبقى مربوطاً بما حُفظ منه.
                sha256, file_id = known.sha256, known.file_id
                if state != "unreadable":
                    state, reason = "imported", STORED
        if not state:
            state, reason, file_id = self._import(found, known)
        self._save(found, known, state, reason, sha256, file_id)

    def _import(self, found: Found, known: record.Item | None) -> tuple[str, str, UUID | None]:
        assert found.data is not None  # noqa: S101 - ``_judge``: بلا حالة ← قُرئ
        name = shown(found.path[-1:])
        if known is not None and (known.state, known.sha256) == ("rejected", found.sha256):
            # مرفوض لم يتغير: يُعاد فحصه لأن الحدود قد تتغير، ولا يُكتب رفضه في التدقيق كل جرد.
            code = self._refusal(found.data, name)
            if code is not None:
                return "rejected", code, None
        try:
            stored = self.files.import_file(self.conn, self.system, found.data, name)
        except FileRejected as exc:
            return "rejected", exc.code, None
        except Exception:
            # ملف يُسقط محلله لا يوقف جرد غيره. وخطأ من القاعدة أو المخزن أو الصلاحية يُرفع كما هو.
            if self._refusal(found.data, name) != PARSER_FAILED:
                raise
            return "rejected", PARSER_FAILED, None
        return "imported", STORED, stored.file.id

    def _refusal(self, data: bytes, name: str) -> str | None:
        try:
            inspect(data, name, self.files.limits)
        except FileRejected as exc:
            return exc.code
        except Exception as exc:
            log.warning("محلل أسقطه ملف في جرد: %s", type(exc).__name__)
            return PARSER_FAILED
        return None

    def _save(self, found: Found, known: record.Item | None, state: str, reason: str,
              sha256: str | None, file_id: UUID | None) -> None:  # fmt: skip
        size, modified = found.size, found.modified
        if known is None or (known.file_id is not None and file_id != known.file_id):
            version = 1
            if known is not None:
                record.supersede(self.conn, known.id, self.now)
                version = known.version + 1
            added = self.paths.add(found.path, version, state, reason, size, modified, sha256,
                                   file_id, self.scan_no, self.now)  # fmt: skip
            if known is not None:
                coverage.carry(self.conn, self.system.tenant_id, known.id, added)
            return
        record.update(self.conn, known.id, state, reason, size, modified, sha256, file_id,
                      self.scan_no, self.now)  # fmt: skip


def _finish(conn: Connection, source: record.Source, paths: record.Paths, now: datetime) -> int:
    """يعلّم ما لم يُر. وما كان تحت مجلد لا يُفتح الآن «متعذر» لا مفقود، ويعيد عدده."""
    closed = [f"{p}/" for p in record.seen_with(conn, paths, source.id, source.scan_no,
                                                FOLDER_UNREADABLE)]  # fmt: skip
    hidden: list[UUID] = []
    lost: list[UUID] = []
    for item_id, path in record.unseen(conn, paths, source.id, source.scan_no):
        (hidden if path.startswith(tuple(closed)) else lost).append(item_id)
    record.unreachable(conn, hidden, FOLDER_UNREADABLE, source.scan_no, now)
    record.missing(conn, lost, now)
    return len(hidden)


def _fail(conn: Connection, tenant_id: UUID, source_id: UUID, scan_no: int, code: str,
          now: datetime) -> None:  # fmt: skip
    found = record.close(conn, source_id, scan_no, code, now)
    if found is not None:
        append(conn, tenant_id=tenant_id, actor=ACTOR, action=FAILED, resource_type="file_source",
               resource_id=str(source_id), outcome="failure",
               details={"scan_no": scan_no, "code": code, "found": found}, now=now)  # fmt: skip


def handle(ctx: Any, payload: ScanPayload) -> None:
    if _provider is None:
        raise SourceScanNotConfigured("هذه العملية لا تجرد المصادر")
    runner, conn, tenant = _provider(), ctx.conn, ctx.tenant_id
    try:
        source = record.load(conn, tenant, payload.source_id, "FOR UPDATE")
    except record.SourceNotFound:
        return
    if source.scan_no != payload.scan_no or source.scan_status not in record.BUSY:
        return  # جرد أحدث، أو أُغلق هذا

    def fail(code: str) -> None:
        _fail(conn, tenant, source.id, source.scan_no, code, ctx.now)

    root = runner.roots.get(source.root)
    if root is None:
        return fail("root_not_allowed")
    try:
        with Folder(root, folder_parts(source.folder)) as folder:
            batch, last = _gather(folder, source.cursor, runner, ctx.extend_lease)
            if last is None:
                folder.check()
    except FolderUnavailable:
        return fail("folder_unavailable")
    system = Subject.for_system(tenant, runner.license_state(tenant))
    files = replace(runner.files, capabilities=_Once(runner.files.capabilities))
    paths = record.Paths(conn, tenant, source.id)
    writer = _Batch(conn, system, files, paths, source.scan_no, ctx.now)
    macs = [paths.mac(found.path) for found in batch]
    known = paths.current(macs)
    try:
        with conn.transaction():
            for found, digest in zip(batch, macs, strict=True):
                writer.write(found, known.get(digest))
                ctx.extend_lease()
    except ConnectorRefused:
        return fail("connector_refused")
    hidden = _finish(conn, source, paths, ctx.now) if last is None else 0
    record.advance(conn, tenant, source, len(batch) + hidden, last)
    if last is not None:
        enqueue_job(conn, tenant, JOB_TYPE, payload, now=ctx.now)
        return
    total, states = record.counts(conn, source.id)
    if total != sum(sum(reasons.values()) for reasons in states.values()):
        return fail("count_mismatch")
    record.close(conn, source.id, source.scan_no, None, ctx.now)
    append(conn, tenant_id=tenant, actor=ACTOR, action=COMPLETED, resource_type="file_source",
           resource_id=str(source.id), now=ctx.now,
           details={"scan_no": source.scan_no, "found": total, "counts": states,
                    "missing": record.absent(conn, source.id)})  # fmt: skip


def dead(job: DeadJob) -> None:
    """مهمة ماتت: يُغلق الجرد فلا يبقى «جارياً». الجرد التالي يعيد من الأول بلا تكرار صف."""
    source_id, scan_no = job.payload.get("source_id"), job.payload.get("scan_no")
    if source_id is not None and isinstance(scan_no, int):
        _fail(job.conn, job.tenant_id, UUID(str(source_id)), scan_no, "job_failed", job.now)


register_job(JOB_TYPE, ScanPayload, handle, max_attempts=5, on_dead=dead, queue=QUEUE)
