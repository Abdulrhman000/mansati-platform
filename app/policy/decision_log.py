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
from collections import deque
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

from app.shared.config import load_defaults
from app.shared.contracts import list_contracts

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
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _bounded(value: str | None) -> str | None:
    if value is None or len(value) <= MAX_ID:
        return value
    return "sha256:" + hashlib.sha256(value.encode("utf-8")).hexdigest()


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
