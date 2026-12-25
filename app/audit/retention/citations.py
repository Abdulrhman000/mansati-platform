"""هل يذكر سجل آخر هذا العنصر؟ (C12، T-213-cont).

يُقرأ من كتالوج القاعدة لا من قائمة: كل جدول للجهة وكل عمود معرّف أو نص أو JSON، والأعمدة المشفرة
بعد فكها. فجدول جديد يشمله الفحص بلا تعديل هنا، والاستثناء وحده يُكتب بسببه. الذكر يكفي للإبقاء ولو
كان السجل الذاكر غير معتمد: الإبقاء يُصلَح والحذف لا.

حقل مشفر لا يُفتح يوقف الفحص كله: لا نعرف ما فيه.
"""

from __future__ import annotations

import re
from collections.abc import Collection
from uuid import UUID

from psycopg import sql

from app.audit.backup.state import LABELS
from app.shared import keyring
from app.shared.crypto import KeyProvider, key_provider
from app.shared.tenancy import Connection

HISTORY = frozenset({
    "audit.events", "policy.decision_log",
    "audit.jobs", "audit.job_schedules", "audit.domain_events", "audit.event_inbox",
    "audit.retention_policies", "audit.retention_holds", "audit.retention_runs",
    "audit.retention_items", "audit.retention_files",
})  # fmt: skip
"""سجلات ما جرى، لا سجلات تقوم على العنصر: تبقى صحيحة بعد حذفه."""
INPUT_SNAPSHOTS = frozenset({"engines.decision_records.inputs_enc"})
"""مدخلات القرار منسوخة بقيمها، وفيها كل ما كان في السجل يومها. ما استشهد به القرار في مخرجاته."""
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
_COLUMNS = """
SELECT n.nspname || '.' || c.relname, a.attname, format_type(a.atttypid, NULL)
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
 WHERE c.relkind IN ('r', 'p') AND n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'
   AND EXISTS (SELECT 1 FROM pg_attribute t WHERE t.attrelid = c.oid AND t.attname = 'tenant_id'
                  AND NOT t.attisdropped)
   AND a.attname <> 'tenant_id'
 ORDER BY 1, 2
"""
_FOUND = {
    "uuid": "SELECT DISTINCT {c} FROM {t} WHERE {c} = ANY (%s)",
    "uuid[]": "SELECT DISTINCT u FROM {t}, unnest({c}) AS u WHERE u = ANY (%s)",
}
_TEXT = ("SELECT DISTINCT m[1]::uuid FROM {t}, regexp_matches({c}::text, %s, 'g') AS m"
         " WHERE m[1]::uuid = ANY (%s)")  # fmt: skip


def columns(conn: Connection) -> list[tuple[str, str, str]]:
    """الجدول والعمود ونوعه، لكل ما قد يحمل معرّفاً."""
    kinds = {"uuid", "uuid[]", "text", "text[]", "jsonb", "json", "character varying"}
    return [(t, c, k) for t, c, k in conn.execute(_COLUMNS).fetchall()
            if t not in HISTORY and (k in kinds or c.endswith("_enc"))]  # fmt: skip


def mentioned(conn: Connection, tenant_id: UUID, ids: Collection[UUID], own: Collection[str],
              provider: KeyProvider | None = None) -> set[UUID]:  # fmt: skip
    """ما يذكره من ``ids`` جدول ليس في ``own``."""
    if not ids:
        return set()
    wanted, found, key = list(ids), set[UUID](), None
    for table, column, kind in columns(conn):
        if table in own or f"{table}.{column}" in INPUT_SNAPSHOTS:
            continue
        place = {"t": sql.Identifier(*table.split(".")), "c": sql.Identifier(column)}
        if column.endswith("_enc"):
            key = key or keyring.data_key(conn, tenant_id, provider or key_provider())
            found |= _sealed(conn, tenant_id, key, f"{table}.{column}", place)
        elif kind in _FOUND:
            query = sql.SQL(_FOUND[kind]).format(**place)
            found |= {r[0] for r in conn.execute(query, (wanted,)).fetchall()}
        else:
            query = sql.SQL(_TEXT).format(**place)
            pattern = f"({_UUID.pattern})"
            found |= {r[0] for r in conn.execute(query, (pattern, wanted)).fetchall()}
    return found & set(ids)


def _sealed(conn: Connection, tenant_id: UUID, key: bytes, name: str,
            place: dict[str, sql.Identifier]) -> set[UUID]:  # fmt: skip
    label = LABELS.get(name, name.removesuffix("_enc"))
    found: set[UUID] = set()
    query = sql.SQL("SELECT id, {c} FROM {t} WHERE {c} IS NOT NULL").format(**place)
    with conn.cursor(name="retention_citations") as cur:
        cur.execute(query)
        for row_id, blob in cur:
            text = keyring.open_field(key, tenant_id, label, row_id, blob).decode("utf-8")
            found |= {UUID(m) for m in _UUID.findall(text)}
    return found
