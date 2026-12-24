"""ما تحمله القاعدة وما يثبت أنه عاد كما كان (C12، T-213).

**الجداول** تُنسخ بـ ``COPY`` نصاً من لقطة واحدة. وبصمة الجدول مجموع تجزئات أسطره، فلا تتأثر بترتيبها.

**الفحص** (``inspect``) يُجرى مرتين بالكود نفسه: عند النسخ ويُحفظ في البيان، وبعد الاستعادة ويُقارن به.
فيُكشف ما كسرته الاستعادة، ولا يمنع خلل كان في الأصل استعادة ما بقي سليماً: يُذكر ولا يُخفى.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

import psycopg
from psycopg import sql

from app.audit.log import check_chain
from app.shared import keyring
from app.shared.crypto import CryptoError, KeyProvider
from app.shared.migrate import APP_GROUP_ROLE
from app.shared.tenancy import Connection, tenant_scope

_SYSTEM = "n.nspname !~ '^pg_' AND n.nspname <> 'information_schema'"
_TABLES = f"""
SELECT n.nspname, c.relname, c.relrowsecurity AND c.relforcerowsecurity,
       array_agg(a.attname ORDER BY a.attnum) FILTER (WHERE a.attgenerated = ''),
       array_agg(a.attname || ' ' || format_type(a.atttypid, a.atttypmod)
                 || CASE WHEN a.attnotnull THEN ' not null' ELSE '' END ORDER BY a.attnum)
  FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
  JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
 WHERE c.relkind IN ('r', 'p') AND {_SYSTEM}
 GROUP BY 1, 2, 3 ORDER BY 1, 2
"""  # noqa: S608 - نص ثابت
_SEQUENCES = f"""
SELECT n.nspname, c.relname FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
 WHERE c.relkind = 'S' AND {_SYSTEM} ORDER BY 1, 2
"""  # noqa: S608 - نص ثابت
_OBJECTS = f"""
SELECT (SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
         WHERE {_SYSTEM})
     + (SELECT count(*) FROM pg_proc c JOIN pg_namespace n ON n.oid = c.pronamespace
         WHERE {_SYSTEM})
"""  # noqa: S608 - نص ثابت
_FORMATS = ("row_security = off", "datestyle = 'ISO, YMD'", "intervalstyle = 'postgres'",
            "timezone = 'UTC'", "extra_float_digits = 1", "statement_timeout = 0")  # fmt: skip
_LABELS = {
    "identity.sso_login_states.verifier_enc": "identity.sso_login_states.code_verifier",
    "drafting.drafts.context_enc": "drafting.drafts.context_enc",
    "drafting.drafts.content_enc": "drafting.drafts.content_enc",
    "drafting.claims.content_enc": "drafting.claims.content_enc",
    "drafting.critiques.content_enc": "drafting.critiques.content_enc",
}
"""أعمدة لا يطابق اسمها في البيانات المرتبطة اسمها في الجدول بلا ``_enc``."""


@dataclass(frozen=True)
class Table:
    schema: str
    name: str
    isolated: bool
    """RLS مفعّل ومفروض على المالك أيضاً."""
    columns: tuple[str, ...]
    definition: tuple[str, ...]

    @property
    def full(self) -> str:
        return f"{self.schema}.{self.name}"

    @property
    def identifier(self) -> sql.Identifier:
        return sql.Identifier(self.schema, self.name)

    def copy(self, direction: str) -> sql.Composed:
        names = sql.SQL(", ").join(map(sql.Identifier, self.columns))
        statement = {"out": "COPY {} ({}) TO STDOUT", "in": "COPY {} ({}) FROM STDIN"}[direction]
        return sql.SQL(statement).format(self.identifier, names)


class RowDigest:
    """عدد أسطر ``COPY`` ومجموع تجزئاتها. السطر الجديد داخل القيمة مهرَّب، فالفاصل لا يلتبس."""

    def __init__(self) -> None:
        self.rows, self._sum, self._rest = 0, 0, b""

    def feed(self, data: bytes) -> None:
        *lines, self._rest = (self._rest + data).split(b"\n")
        for line in lines:
            self._sum += int.from_bytes(hashlib.sha256(line).digest(), "big")
        self.rows += len(lines)

    @property
    def result(self) -> list[Any]:
        return [self.rows, f"{self._sum % (1 << 256):064x}"]


def fixed_formats(conn: Connection) -> None:
    """صيغ نص ثابتة لـ ``COPY``. و ``row_security = off`` يحوّل الحجب الصامت إلى خطأ."""
    for setting in _FORMATS:
        conn.execute(f"SET LOCAL {setting}")


def object_count(conn: Connection) -> int:
    row = conn.execute(_OBJECTS).fetchone()
    return int(row[0]) if row else 0


def tables(conn: Connection) -> list[Table]:
    return [Table(r[0], r[1], r[2], tuple(r[3]), tuple(r[4]))
            for r in conn.execute(_TABLES).fetchall()]  # fmt: skip


def copy_out(conn: Connection, table: Table) -> Iterator[bytes]:
    with conn.cursor() as cur, cur.copy(table.copy("out")) as copy:
        for data in copy:
            yield bytes(data)


def digest(conn: Connection, table: Table) -> list[Any]:
    found = RowDigest()
    for data in copy_out(conn, table):
        found.feed(data)
    return found.result


def sequences(conn: Connection) -> dict[str, list[Any]]:
    """قيمة المتسلسلة خارج اللقطة، فهي أكبر مما في الجداول أو تساويه: لا رقم يتكرر بعد الاستعادة."""
    found = {}
    for schema, name in conn.execute(_SEQUENCES).fetchall():
        query = sql.SQL("SELECT last_value, is_called FROM {}").format(sql.Identifier(schema, name))
        found[f"{schema}.{name}"] = list(conn.execute(query).fetchone() or ())
    return found


def set_sequences(conn: Connection, values: Mapping[str, list[Any]]) -> None:
    for name, (value, called) in values.items():
        conn.execute("SELECT setval(%s::regclass, %s, %s)", (name, value, called))


def tenants(conn: Connection) -> list[UUID]:
    return [r[0] for r in conn.execute("SELECT id FROM identity.tenants ORDER BY id").fetchall()]


def _chains(conn: Connection) -> dict[str, list[int | None]]:
    rows = conn.execute("SELECT DISTINCT tenant_id FROM audit.events ORDER BY 1").fetchall()
    results = [check_chain(conn, row[0]) for row in rows]
    return {str(r.tenant_id): [r.checked, r.first_broken_seq] for r in results}


def _readable(key: bytes | None, tenant_id: UUID, label: str, row_id: UUID, blob: bytes) -> bool:
    if key is None:
        return False
    try:
        keyring.open_field(key, tenant_id, label, row_id, blob)
    except CryptoError:
        return False
    return True


def _fields(conn: Connection, found: list[Table], keys: Mapping[UUID, bytes | None]) -> Any:
    """كل قيمة مشفرة تُفك بمفتاح مستأجرها، ويُعد ما لم يُفك. النص الصريح لا يُحفظ ولا يُعرض."""
    counts: dict[str, list[int]] = {}
    for table in found:
        for column in (c for c in table.columns if c.endswith("_enc")):
            name = f"{table.full}.{column}"
            label = _LABELS.get(name, name.removesuffix("_enc"))
            total = failed = 0
            query = sql.SQL("SELECT tenant_id, id, {0} FROM {1} WHERE {0} IS NOT NULL")
            with conn.cursor(name="backup_fields") as cur:
                cur.execute(query.format(sql.Identifier(column), table.identifier))
                for tenant_id, row_id, blob in cur:
                    total += 1
                    failed += not _readable(keys.get(tenant_id), tenant_id, label, row_id, blob)
            counts[name] = [total, failed]
    return counts


def inspect(conn: Connection, found: list[Table], provider: KeyProvider) -> dict[str, Any]:
    keys = keyring.stored_keys(conn, provider)
    return {
        "chains": _chains(conn),
        "keys": [len(keys), sum(k is None for k in keys.values())],
        "fields": _fields(conn, found, keys),
    }


def warnings(facts: Mapping[str, Any]) -> list[str]:
    """خلل كان في القاعدة الأصلية نفسها، بأعداد لا بأسماء."""
    broken = sum(b is not None for _, b in facts["chains"].values())
    unread = sum(f for _, f in facts["fields"].values())
    return [text for text, count in (
        (f"سلاسل تدقيق مكسورة: {broken}", broken),
        (f"مفاتيح مستأجرين لا تُفتح: {facts['keys'][1]}", facts["keys"][1]),
        (f"حقول مشفرة لا تُفتح: {unread}", unread),
    ) if count]  # fmt: skip


def leaks(conn: Connection, found: list[Table]) -> list[str]:
    """جداول يرى فيها دور التطبيق ما ليس لمستأجره، أو لا يرى فيها كل ما له."""
    isolated = [t for t in found if t.isolated and "tenant_id" in t.columns]
    known = tenants(conn)
    bad: list[str] = []
    for table in isolated:
        query = sql.SQL("SELECT tenant_id, count(*) FROM {} GROUP BY 1").format(table.identifier)
        owned: dict[Any, int] = {r[0]: r[1] for r in conn.execute(query).fetchall()}
        for tenant_id in (None, *known):
            seen = _seen(conn, table, tenant_id)
            if seen is not None and seen != (owned.get(tenant_id, 0), 0):
                bad.append(table.full)
                break
    return bad


def _seen(conn: Connection, table: Table, tenant_id: UUID | None) -> tuple[int, int] | None:
    """ما يراه ``mansati_app`` بلا مستأجر أو لمستأجر، وما ليس له منه. ``None``: لا صلاحية قراءة."""
    query = sql.SQL(
        "SELECT count(*), count(*) FILTER (WHERE tenant_id IS DISTINCT FROM %s) FROM {}"
    )
    try:
        with conn.transaction():
            conn.execute("SET LOCAL row_security = on")
            conn.execute(sql.SQL("SET LOCAL ROLE {}").format(sql.Identifier(APP_GROUP_ROLE)))
            if tenant_id is None:  # tenant_scope داخل معاملة أوسع يبقى بعد خروجه
                conn.execute("SELECT set_config('app.tenant_id', '', true)")
                row = conn.execute(query.format(table.identifier), (None,)).fetchone()
            else:
                with tenant_scope(conn, tenant_id):
                    row = conn.execute(query.format(table.identifier), (tenant_id,)).fetchone()
    except psycopg.errors.InsufficientPrivilege:
        return None
    finally:
        conn.execute("RESET ROLE")
        conn.execute("SET LOCAL row_security = off")
    return (int(row[0]), int(row[1])) if row else None
