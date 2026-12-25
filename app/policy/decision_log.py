"""سجل قرارات السياسة ``policy_decision_log`` (C21، Q-179؛ DS-11.R010، DS-09.R011؛ T-018f، T-018h).

**ما يُسجَّل:** لكل قرار من ``authorize()`` و ``capability_check`` و ``quota_check`` صف واحد: المستأجر،
والفاعل (النوع والمعرّف)، والإجراء، ونوع المورد ومعرّفه، والقبول، ورمز السبب، وإصدار الحزمة،
وبصمة المدخل (SHA-256 على JSON قانوني)، والوقت. **لا محتوى:** لا منح ولا حالة رخصة ولا سياق ولا نص؛
البصمة وحدها تربط الصف بمدخله. معرّف أطول من 100 حرف يُحفظ ببصمته، وإجراء خارج صيغة الرموز
يُحفظ ``invalid``، فلا يدخل السجلَّ نصٌّ حر من مستدعٍ.

**العينة (C21):** كل رفض يُسجَّل، والقبول بعينة حتمية من بصمة المدخل بنسبة
``policy.decision_log.allow_sample_rate`` (الافتراضي 1: كل قرار، "لا قرار بلا سجل" في 05).

**الكتابة بلا اتصال في ``authorize()``:** القرار يُلحق بمخزن مؤقت محدود في الذاكرة
(``policy.decision_log.buffer_capacity``)، ويفرّغه كاتب: خطوة في العامل (``flush_step``)، وخيط في
``api`` (``Writer``). **الامتلاء فشل مغلق:** قرار لا يتسع له المخزن يصير رفضاً بالرمز
``policy_log_full`` (لا قرار بلا سجل)، ويُعدّ في ``dropped`` مع سجل خطأ. وفشل الكتابة في القاعدة يعيد
الصفوف إلى رأس المخزن (وما لا يتسع يُعدّ في ``dropped``).

**التخزين:** ``policy.decision_log`` (الهجرة 0026) تحت RLS، إلحاقي (لا تعديل ولا حذف ولا تفريغ)،
والاحتفاظ ``policy.decision_log.retention_days`` تنفذه ``policy.decision_log_purge`` من العامل.

**خلف العقد:** لا عقد ``policy-decision`` بعد (المقترح في وصف PR T-018-cont)، فالسجل لا يعمل
(``NullLog``) حتى يُدمج العقد (``wired``)، كنمط ``audit_wired``. الاختبارات تحقن السجل دائماً.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

from app.shared.config import load_defaults
from app.shared.contracts import list_contracts
from app.shared.tenancy import Connection, tenant_scope

CONTRACT = "policy-decision"
MAX_ID = 100
_CODE = re.compile(r"^[a-z][a-z0-9_.]{0,99}$")
_INSERT = (
    "INSERT INTO policy.decision_log (tenant_id, decided_at, subject_type, subject_id, action,"
    " resource_type, resource_id, allowed, reason_code, bundle_revision, input_hash)"
    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
)
_log = logging.getLogger("mansati.policy.decision_log")


def wired() -> bool:
    """هل دُمج عقد ``policy-decision``؟ لا كتابة لكيان بلا عقد."""
    return CONTRACT in list_contracts()


def input_hash(document: Mapping[str, Any]) -> str:
    """SHA-256 على JSON قانوني للمدخل (مفاتيح مرتبة، بلا مسافات): المدخل نفسه ← البصمة نفسها."""
    canonical = json.dumps(document, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8", "surrogatepass")).hexdigest()


def _bounded(value: str | None) -> str | None:
    """المعرّف، أو بصمته إن طال أو حمل محرفاً لا يُطبع. NUL من مسار الطلب ترفضه القاعدة، فيعود الصف
    إلى رأس المخزن في كل دورة ويحبس ما بعده حتى يمتلئ ويُرفض كل طلب (T-214)."""
    if value is None or (len(value) <= MAX_ID and value.isprintable()):
        return value
    return "sha256:" + hashlib.sha256(value.encode("utf-8", "surrogatepass")).hexdigest()


@dataclass(frozen=True)
class Entry:
    tenant_id: UUID
    subject_type: str
    subject_id: str
    action: str
    resource_type: str
    resource_id: str | None
    allowed: bool
    reason_code: str
    bundle_revision: str | None
    input_hash: str
    decided_at: datetime

    @classmethod
    def build(
        cls,
        *,
        tenant_id: UUID,
        subject: tuple[str, str],
        action: str,
        resource: tuple[str, str | None],
        allowed: bool,
        reason_code: str,
        revision: object,
        document: Mapping[str, Any],
        now: datetime,
    ) -> Entry:
        """يبني الصف ويقيّد حقوله بصيغ العقد (لا نص حر)."""
        return cls(
            tenant_id, subject[0], _bounded(subject[1]) or "",
            action if _CODE.match(action) else "invalid",
            resource[0] if _CODE.match(resource[0]) else "invalid", _bounded(resource[1]),
            allowed, reason_code, revision if isinstance(revision, str) else None,
            input_hash(document), now,
        )  # fmt: skip

    def document(self) -> dict[str, Any]:
        """الصف بشكل عقد ``policy-decision`` المقترح."""
        return {
            "tenant_id": str(self.tenant_id),
            "decided_at": self.decided_at.astimezone(UTC).isoformat().replace("+00:00", "Z"),
            "subject": {"type": self.subject_type, "id": self.subject_id},
            "action": self.action,
            "resource": {"type": self.resource_type, "id": self.resource_id},
            "allowed": self.allowed,
            "reason_code": self.reason_code,
            "bundle_revision": self.bundle_revision,
            "input_hash": self.input_hash,
        }

    def row(self) -> tuple[object, ...]:
        return (self.tenant_id, self.decided_at, self.subject_type, self.subject_id, self.action,
                self.resource_type, self.resource_id, self.allowed, self.reason_code,
                self.bundle_revision, self.input_hash)  # fmt: skip


class Sink(Protocol):
    def record(self, entry: Entry) -> bool:
        """``False`` = لم يُسجَّل لامتلاء المخزن، والمستدعي يرفض (فشل مغلق)."""
        ...


class NullLog:
    """قبل دمج العقد: لا شيء يُسجَّل ولا شيء يُرفض بسبب السجل."""

    def record(self, entry: Entry) -> bool:
        return True


class DecisionLog:
    """المخزن المؤقت المحدود. آمن بين الخيوط."""

    def __init__(self, capacity: int, allow_sample_rate: float = 1.0) -> None:
        if capacity < 1 or not 0.0 <= allow_sample_rate <= 1.0:
            raise ValueError("سعة موجبة ونسبة عينة بين 0 و 1")
        self.capacity, self.allow_sample_rate = capacity, allow_sample_rate
        self._buffer: deque[Entry] = deque()
        self._lock = threading.Lock()
        self.dropped = 0

    @classmethod
    def from_defaults(cls) -> DecisionLog:
        s = load_defaults()
        return cls(int(s["policy.decision_log.buffer_capacity"].value),
                   float(s["policy.decision_log.allow_sample_rate"].value))  # fmt: skip

    def sampled(self, entry: Entry) -> bool:
        """كل رفض، والقبول بعينة حتمية من البصمة (المدخل نفسه ← القرار نفسه دائماً)."""
        if not entry.allowed or self.allow_sample_rate >= 1.0:
            return True
        return int(entry.input_hash[:8], 16) < self.allow_sample_rate * 0x1_0000_0000

    def record(self, entry: Entry) -> bool:
        if not self.sampled(entry):
            return True
        with self._lock:
            if len(self._buffer) >= self.capacity:
                self.dropped += 1
                return False
            self._buffer.append(entry)
            return True

    def drain(self, limit: int) -> list[Entry]:
        with self._lock:
            return [self._buffer.popleft() for _ in range(min(limit, len(self._buffer)))]

    def requeue(self, entries: Iterable[Entry]) -> None:
        """يعيد صفوفاً لم تُكتب إلى رأس المخزن بترتيبها؛ ما لا يتسع يُعدّ في ``dropped``."""
        with self._lock:
            for entry in reversed(list(entries)):
                if len(self._buffer) >= self.capacity:
                    self.dropped += 1
                else:
                    self._buffer.appendleft(entry)

    def __len__(self) -> int:
        return len(self._buffer)


_sink: Sink | None = None


def configure(sink: Sink | None) -> None:
    """يضبط السجل (الاختبارات تحقنه)؛ ``None`` يعيد الافتراضي عند أول قرار."""
    global _sink
    _sink = sink


def current() -> Sink:
    global _sink
    if _sink is None:
        _sink = DecisionLog.from_defaults() if wired() else NullLog()
    return _sink


def flush(log: DecisionLog, conn: Connection, limit: int) -> int:
    """يكتب حتى ``limit`` صفاً، معاملة لكل مستأجر تحت RLS. فشل الكتابة يعيد ما لم يُكتب ثم يرفع."""
    entries = log.drain(limit)
    by_tenant: dict[UUID, list[Entry]] = {}
    for entry in entries:
        by_tenant.setdefault(entry.tenant_id, []).append(entry)
    written = 0
    try:
        for tenant_id, rows in by_tenant.items():
            with tenant_scope(conn, tenant_id), conn.cursor() as cur:
                cur.executemany(_INSERT, [r.row() for r in rows])
            written += len(rows)
    except Exception:
        log.requeue([e for rows in by_tenant.values() for e in rows][written:])
        raise
    return written


def purge(conn: Connection, retention_days: int) -> int:
    """يحذف ما تجاوز مدة الاحتفاظ (عبر دالة المالك؛ دور التطبيق لا يحذف)."""
    row = conn.execute("SELECT policy.decision_log_purge(%s)", (retention_days,)).fetchone()
    return int(row[0]) if row else 0


@dataclass(frozen=True)
class WriterSettings:
    flush_interval_seconds: float
    batch_size: int
    retention_days: int
    purge_interval_seconds: float

    @classmethod
    def from_defaults(cls) -> WriterSettings:
        s = load_defaults()
        return cls(float(s["policy.decision_log.flush_interval_ms"].value) / 1000,
                   int(s["policy.decision_log.batch_size"].value),
                   int(s["policy.decision_log.retention_days"].value),
                   float(s["policy.decision_log.purge_interval_seconds"].value))  # fmt: skip


def purge_step(
    settings: WriterSettings,
    enabled: Callable[[], bool] = wired,
    monotonic: Callable[[], float] = time.monotonic,
) -> Callable[[Connection, datetime], int]:
    """خطوة العامل: الاحتفاظ مرة كل ``purge_interval_seconds`` على الأكثر، بعد دمج العقد."""
    due: list[float] = []

    def step(conn: Connection, now: datetime) -> int:
        tick = monotonic()
        if (due and tick < due[0]) or not enabled():
            return 0
        due[:] = [tick + settings.purge_interval_seconds]
        removed = purge(conn, settings.retention_days)
        if removed:
            _log.info("الاحتفاظ: حُذف %d صفاً من سجل قرارات السياسة", removed)
        return removed

    return step


def flush_step(
    settings: WriterSettings, sink: Callable[[], Sink] = current
) -> Callable[[Connection, datetime], int]:
    """خطوة العامل (``JobWorker.pre_steps``): تفرّغ مخزن العامل نفسه."""

    def step(conn: Connection, now: datetime) -> int:
        log = sink()
        if not isinstance(log, DecisionLog):
            return 0
        try:
            return flush(log, conn, settings.batch_size)
        except Exception:
            _log.exception("تعذّرت كتابة سجل قرارات السياسة؛ أُعيدت الصفوف إلى المخزن")
            return 0

    return step


class Writer(threading.Thread):
    """كاتب ``api``: خيط يفرّغ المخزن كل فاصل باتصاله الخاص (``authorize()`` بلا اتصال)."""

    def __init__(
        self,
        log: DecisionLog,
        connect: Callable[[], Any],
        settings: WriterSettings,
    ) -> None:
        super().__init__(name="policy-decision-log", daemon=True)
        self.log, self._connect, self.settings = log, connect, settings
        self.stop_event = threading.Event()

    def flush_all(self) -> int:
        written = 0
        with self._connect() as conn:
            while len(self.log):
                written += flush(self.log, conn, self.settings.batch_size)
        return written

    def run(self) -> None:
        while not self.stop_event.wait(self.settings.flush_interval_seconds):
            self._safe_flush()
        self._safe_flush()

    def _safe_flush(self) -> None:
        try:
            self.flush_all()
        except Exception:
            _log.exception("تعذّرت كتابة سجل قرارات السياسة؛ أُعيدت الصفوف إلى المخزن")

    def stop(self) -> None:
        self.stop_event.set()
        self.join()
