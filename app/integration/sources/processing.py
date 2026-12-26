"""ما يبلّغه مستخرج المتن عن ملف (T-411). لا مستخرج هنا: يكتبه T-412 على هذه الواجهة.

المستخرج لا يعلن حالة. يعطي حروف كل صفحة، والحالة تُستنتج: كل الصفحات ← «قُرئ»، وبعضها ← «جزئي»،
ولا حرف في الملف كله ← «تعذر». فملف PDF ممسوح لا يصير «قُرئ»، والقاعدة ترفضه أيضاً (0082).

الاستعمال: ``claim`` في معاملة تُثبَّت قبل القراءة، ثم القراءة، ثم ``report`` في معاملة واحدة مع
حفظ ما استُخرج. إن أعاد ``report`` ``None`` فالملف لم يعد ينتظر (استُبعد أو استُبدل أو زال): تراجع
عما حفظته. كل دالة تقفل صف المصدر، وتعمل داخل نطاق الجهة.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from app.integration.sources.reasons import (
    DIED,
    EXHAUSTED,
    FAILED,
    FAILURES,
    NEWER,
    NO_TEXT,
    PARTIAL,
    READ,
    SOME_PAGES,
    WAITING,
    WHOLE,
)
from app.shared.config import load_defaults
from app.shared.tenancy import Connection

_LAPSE = """
UPDATE integration.file_processing
   SET outcome = CASE WHEN attempts >= %(most)s THEN 'failed' ELSE 'waiting' END,
       outcome_reason = CASE WHEN attempts >= %(most)s THEN %(exhausted)s ELSE %(died)s END,
       attempt_id = NULL, attempt_until = NULL, updated_at = %(now)s
 WHERE source_id = %(source)s AND state = 'waiting' AND
"""
_CLAIM = """
UPDATE integration.file_processing p
   SET attempts = CASE WHEN (p.extractor, p.extractor_version)
                            IS NOT DISTINCT FROM (%(name)s, %(version)s)
                       THEN p.attempts ELSE 0 END + 1,
       extractor = %(name)s, extractor_version = %(version)s, attempt_id = %(attempt)s,
       attempt_until = %(until)s, updated_at = %(now)s
  FROM (SELECT i.id, i.file_id FROM integration.file_processing q
          JOIN integration.source_items i ON i.id = q.id
          JOIN integration.imported_files f ON f.id = i.file_id
         WHERE q.source_id = %(source)s AND q.is_current AND q.state = 'waiting'
           AND q.attempt_id IS NULL AND f.media_type = ANY (%(media)s)
           AND (q.extractor IS DISTINCT FROM %(name)s OR q.extractor_version <= %(version)s)
         ORDER BY i.seq LIMIT 1) n
 WHERE p.id = n.id RETURNING p.id, n.file_id
"""
_FINISH = """
UPDATE integration.file_processing
   SET outcome = %s, outcome_reason = %s, pages_read = %s, pages_total = %s, characters = %s,
       attempt_id = NULL, attempt_until = NULL, updated_at = %s
 WHERE id = %s AND attempt_id = %s AND state = 'waiting' RETURNING state
"""


@dataclass(frozen=True)
class Extractor:
    name: str
    version: int
    """رقم يزيد كلما تغيّر ناتج المستخرج، ومنه تغيّر مكتبته."""
    media_types: frozenset[str]


@dataclass(frozen=True)
class Page:
    """صفحة أو ورقة أو شريحة، أو الملف كله إن لم تكن له صفحات."""

    characters: int
    """حروف نصها بلا فراغات. صفر لصفحة هي صورة."""
    blank: bool = False
    """ثبت أنها فارغة: لا نص ولا صورة ولا رسم. الشك ليس ``blank``."""


@dataclass(frozen=True)
class Attempt:
    id: UUID
    source_id: UUID
    item_id: UUID
    file_id: UUID


@dataclass(frozen=True)
class AttemptLimits:
    max_attempts: int
    attempt_seconds: int

    @classmethod
    def from_defaults(cls) -> AttemptLimits:
        found = load_defaults()
        return cls(*(int(found[f"connectors.extraction.{name}"].value)
                     for name in ("max_attempts", "attempt_seconds")))  # fmt: skip


def _lock(conn: Connection, source_id: UUID) -> None:
    conn.execute("SELECT 1 FROM integration.sources WHERE id = %s FOR UPDATE", (source_id,))


def _lapse(conn: Connection, source_id: UUID, limits: AttemptLimits, now: datetime,
           attempt_id: UUID | None = None) -> None:  # fmt: skip
    """محاولة ماتت: يعود الملف إلى الانتظار، وبعد الحد يتعذر."""
    which = "attempt_until <= %(now)s" if attempt_id is None else "attempt_id = %(attempt)s"
    conn.execute(_LAPSE + which, {
        "most": limits.max_attempts, "exhausted": EXHAUSTED, "died": DIED, "now": now,
        "source": source_id, "attempt": attempt_id})  # fmt: skip


def claim(conn: Connection, source_id: UUID, extractor: Extractor, now: datetime,
          limits: AttemptLimits) -> Attempt | None:  # fmt: skip
    """أول ملف ينتظر من أنواع المستخرج، بعد إنهاء ما ماتت محاولته. ``None``: لا شيء الآن."""
    _lock(conn, source_id)
    _lapse(conn, source_id, limits, now)
    attempt = uuid4()
    row = conn.execute(_CLAIM, {
        "name": extractor.name, "version": extractor.version, "attempt": attempt, "now": now,
        "until": now + timedelta(seconds=limits.attempt_seconds), "source": source_id,
        "media": sorted(extractor.media_types)}).fetchone()  # fmt: skip
    return None if row is None else Attempt(attempt, source_id, row[0], row[1])


def _finish(conn: Connection, attempt: Attempt, outcome: str, reason: str,
            pages: tuple[int, int, int] | tuple[None, None, None],
            now: datetime) -> str | None:  # fmt: skip
    _lock(conn, attempt.source_id)
    row = conn.execute(_FINISH, (outcome, reason, *pages, now, attempt.item_id,
                                 attempt.id)).fetchone()  # fmt: skip
    return None if row is None else str(row[0])


def report(conn: Connection, attempt: Attempt, pages: Sequence[Page],
           now: datetime) -> str | None:  # fmt: skip
    """الحالة التي استُنتجت من الصفحات، و ``None`` إن لم تعد المحاولة سارية."""
    if not pages or any(p.characters < 0 or (p.blank and p.characters) for p in pages):
        raise ValueError("النتيجة تحتاج صفحة على الأقل، وعدد حروف كل صفحة")
    characters = sum(p.characters for p in pages)
    done = sum(p.characters > 0 or p.blank for p in pages) if characters else 0
    if not characters:
        outcome, reason = FAILED, NO_TEXT
    elif done == len(pages):
        outcome, reason = READ, WHOLE
    else:
        outcome, reason = PARTIAL, SOME_PAGES
    return _finish(conn, attempt, outcome, reason, (done, len(pages), characters), now)


def fail(conn: Connection, attempt: Attempt, reason: str, now: datetime) -> str | None:
    """تعذر نهائي مع هذه النسخة من المستخرج. الانقطاع ليس تعذراً: له ``abandon``."""
    if reason not in FAILURES:
        raise ValueError(f"سبب تعذر غير معرّف: {reason}")
    return _finish(conn, attempt, FAILED, reason, (None, None, None), now)


def abandon(conn: Connection, attempt: Attempt, now: datetime, limits: AttemptLimits) -> None:
    """المحاولة ماتت ومن شغّلها يعرف. ومن قُتل تُنهى محاولته في ``claim`` بعد مهلتها."""
    _lock(conn, attempt.source_id)
    _lapse(conn, attempt.source_id, limits, now, attempt.id)


def reopen(conn: Connection, source_id: UUID, extractor: Extractor, now: datetime) -> int:
    """نسخة أحدث تعيد إلى الانتظار ما تعذر على نسخة أقدم من المستخرج نفسه، ولا غيره.

    الجزئي لا يُعاد: له متن محفوظ يُستعمل، وإعادته تخفيه حتى تنتهي قراءة قد تأتي بأقل منه.
    """
    _lock(conn, source_id)
    return conn.execute(
        "UPDATE integration.file_processing SET outcome = %s, outcome_reason = %s,"
        " extractor_version = %s, pages_read = NULL, pages_total = NULL, characters = NULL,"
        " attempts = 0, updated_at = %s WHERE source_id = %s AND is_current AND state = 'failed'"
        " AND outcome = 'failed' AND extractor = %s AND extractor_version < %s",
        (WAITING, NEWER, extractor.version, now, source_id, extractor.name, extractor.version),
    ).rowcount  # fmt: skip
