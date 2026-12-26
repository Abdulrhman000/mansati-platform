"""قراءة سجل التغطية وقرار الاستبعاد فيه (migrations/0082، T-411).

الحالة تحسبها القاعدة في معاملة الجرد نفسها. هنا تُعد وتُعرض، ويُكتب قرار الإنسان وحده.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime
from typing import Any
from uuid import UUID

from app.integration.sources.reasons import LABELS, STATES, explain
from app.integration.sources.record import Paths, SourceNotFound, archives
from app.shared.keyring import decrypt_field, encrypt_field
from app.shared.tenancy import Connection

DECISION = "integration.file_processing.decision_reason"
EXCLUDE, INCLUDE = "excluded", "included"
# العددان من جدولين في استعلام واحد: لقطة واحدة، فلا تقع كتابة بينهما.
_COUNTS = """
WITH inventory AS (
    SELECT count(*) AS total FROM integration.source_items
     WHERE source_id = %(source)s AND superseded_at IS NULL AND state <> 'opened'
), groups AS (
    SELECT state, reason, count(*) AS total FROM integration.file_processing
     WHERE source_id = %(source)s AND is_current GROUP BY 1, 2
)
SELECT i.total, g.state, g.reason, g.total FROM inventory i LEFT JOIN groups g ON true
 ORDER BY g.state, g.total DESC, g.reason
"""
_PAGE = """
SELECT i.seq, i.id, i.path_enc, i.version, i.file_id, p.reason, p.extractor, p.extractor_version,
       p.pages_read, p.pages_total, p.duplicate_of, d.path_enc, p.decision, p.decided_by,
       p.decided_at, p.decision_reason_enc, (p.state, p.reason) = (p.outcome, p.outcome_reason),
       i.parent_id, i.name_guessed
  FROM integration.file_processing p
  JOIN integration.source_items i ON i.id = p.id
  LEFT JOIN integration.source_items d ON d.id = p.duplicate_of
 WHERE p.source_id = %s AND p.is_current AND p.state = %s AND (%s::text IS NULL OR p.reason = %s)
   AND i.seq > %s ORDER BY i.seq LIMIT %s
"""


class ItemNotFound(SourceNotFound):
    """لا ملف حالي بهذا المعرّف في هذا المصدر."""


def counts(conn: Connection, source_id: UUID) -> dict[str, Any]:
    """عدد كل حالة وسبب، ومجموعها، وعدد الجرد. و ``archives`` ما فُتح: ملفاته معدودة لا هو."""
    rows = conn.execute(_COUNTS, {"source": source_id}).fetchall()
    states: dict[str, list[dict[str, Any]]] = {state: [] for state in STATES}
    for _, state, reason, total in rows:
        if state is not None:
            states[state].append({"reason": reason, "count": total, **explain(reason)})
    totals = {state: sum(r["count"] for r in found) for state, found in states.items()}
    inventory, total = int(rows[0][0]), sum(totals.values())
    return {
        "inventory": inventory, "total": total, "matches": inventory == total,
        "archives": archives(conn, source_id),
        "states": [{"state": s, "state_ar": LABELS[s], "count": totals[s], "reasons": states[s]}
                   for s in STATES],
    }  # fmt: skip


def page(conn: Connection, tenant_id: UUID, source_id: UUID, state: str, reason: str | None,
         after: int, limit: int) -> list[dict[str, Any]]:  # fmt: skip
    rows = conn.execute(_PAGE, (source_id, state, reason, reason, after, limit)).fetchall()
    paths = Paths(conn, tenant_id, source_id)
    return [_item(conn, tenant_id, paths, row) for row in rows]


def _item(conn: Connection, tenant_id: UUID, paths: Paths, r: Sequence[Any]) -> dict[str, Any]:
    duplicate = None if r[10] is None else {"id": str(r[10]), "path": paths.open(r[10], r[11])}
    decision = None
    if r[12] is not None:
        decision = {"decision": r[12], "by": str(r[13]), "at": r[14].isoformat(),
                    "reason": decrypt_field(conn, tenant_id, DECISION, r[1], r[15])}  # fmt: skip
    # الصفحات تُعرض حين تصف الحالة المعروضة، فلا يبدو المستبعد مقروءاً.
    shown = r[6:10] if r[16] else (None,) * 4
    return {
        "seq": r[0], "id": str(r[1]), "path": paths.open(r[1], r[2]), "version": r[3],
        "file_id": None if r[4] is None else str(r[4]), "reason": r[5], **explain(r[5]),
        "extractor": shown[0], "extractor_version": shown[1], "pages_read": shown[2],
        "pages_total": shown[3], "duplicate_of": duplicate, "decision": decision,
        "parent_id": None if r[17] is None else str(r[17]), "name_guessed": r[18],
    }  # fmt: skip


def is_open_archive(conn: Connection, source_id: UUID, item_id: UUID) -> bool:
    row = conn.execute("SELECT 1 FROM integration.source_items WHERE source_id = %s AND id = %s"
                       " AND state = 'opened' AND superseded_at IS NULL",
                       (source_id, item_id)).fetchone()  # fmt: skip
    return row is not None


def current(conn: Connection, source_id: UUID, item_id: UUID) -> tuple[str, str, str | None]:
    """حالة ملف وسببها وآخر قرار فيه."""
    row = conn.execute(
        "SELECT state, reason, decision FROM integration.file_processing"
        " WHERE source_id = %s AND id = %s AND is_current",
        (source_id, item_id)).fetchone()  # fmt: skip
    if row is None:
        raise ItemNotFound("لا ملف حالي بهذا المعرّف في هذا المصدر")
    return row[0], row[1], row[2]


def decide(conn: Connection, tenant_id: UUID, item_id: UUID, decision: str, reason: str,
           user_id: UUID, now: datetime) -> None:  # fmt: skip
    """بعد ``record.lock``. ويلغي محاولة قراءة جارية: نتيجة ملف استُبعد لا تُقبل."""
    conn.execute(
        "UPDATE integration.file_processing SET decision = %s, decided_by = %s, decided_at = %s,"
        " decision_reason_enc = %s, attempt_id = NULL, attempt_until = NULL, updated_at = %s"
        " WHERE id = %s",
        (decision, user_id, now, encrypt_field(conn, tenant_id, DECISION, item_id, reason), now,
         item_id),
    )  # fmt: skip


def carry(conn: Connection, tenant_id: UUID, old_id: UUID, new_id: UUID) -> None:
    """استبعاد الملف يبقى على نسخته الجديدة، بصاحبه ووقته وسببه: تغيّر محتواه لا يعيده."""
    row = conn.execute(
        "SELECT decided_by, decided_at, decision_reason_enc FROM integration.file_processing"
        " WHERE id = %s AND decision = 'excluded'", (old_id,)).fetchone()  # fmt: skip
    if row is not None:
        reason = decrypt_field(conn, tenant_id, DECISION, old_id, row[2])
        decide(conn, tenant_id, new_id, EXCLUDE, reason, row[0], row[1])
