"""ما للجهة في القاعدة، وما يُصدَّر منه وما يُترك وسببه، وما يبقى بعد حذفها (C12، T-213-cont).

القائمة من القاعدة نفسها لا من الكود: كل جدول فيه ``tenant_id`` للجهة، ويُصدَّر ما لم يُستثن هنا
بسبب. جدول جديد يدخل التصدير والحذف بلا تعديل، وعمود جديد يشبه سراً يوقف التصدير حتى يُصنَّف.
"""

from __future__ import annotations

import json
import re
from collections import Counter
from collections.abc import Iterator
from uuid import UUID

from psycopg import sql

from app.audit.backup import state
from app.audit.backup.state import Table
from app.shared import keyring
from app.shared.crypto import CryptoError
from app.shared.tenancy import Connection

TENANTS, EVENTS, EXITS = "identity.tenants", "audit.events", "audit.tenant_exits"
DECISIONS, LICENCES, KEYS = ("policy.decision_log", "commercial.licenses",
                             "identity.tenant_data_keys")  # fmt: skip
FILES = "integration.imported_files"
_LOGIN = "سر دخول أو بصمته: تصديره يضعف حساب صاحبه"
_WORK = "حال داخلي لتشغيل المنصة، لا محتوى للجهة فيه"
LEFT_OUT = {
    KEYS: "مفتاح تشفير الجهة: المصدَّر مفكوك فلا حاجة إليه",
    "identity.sessions": _LOGIN, "identity.invitations": _LOGIN,
    "identity.mfa_recovery_codes": _LOGIN, "identity.sso_login_states": _LOGIN,
    "audit.jobs": _WORK, "audit.job_schedules": _WORK, "audit.event_cursors": _WORK,
    "audit.event_inbox": _WORK, "audit.siem_state": _WORK, "audit.retention_files": _WORK,
    LICENCES: "رخصة التثبيت: وثيقة المورد لا بيانات الجهة",
    EXITS: "طلبات التصدير والحذف نفسها: تتغير أثناء التصدير، وأحداثها في سجل التدقيق",
}  # fmt: skip
WITHHELD = {
    "identity.users.password_hash": _LOGIN, "identity.users.mfa_secret_enc": _LOGIN,
    "identity.users.mfa_last_step": _LOGIN, "identity.users.failed_attempts": _WORK,
    "identity.users.locked_until": _WORK,
    "identity.sso_providers.client_secret_enc": _LOGIN,
    "audit.siem_destinations.client_key_enc": "مفتاح خاص لاتصال الجهة بخادمها",
    "integration.sources.folder_mac": _WORK, "integration.sources.scan_cursor_enc": _WORK,
    "integration.source_items.path_mac": _WORK,
    "integration.file_processing.attempt_id": _WORK,
    "integration.file_processing.attempt_until": _WORK,
}  # fmt: skip
OUTSIDE = {
    "نصوص مكتبة الأدلة المرجعية": "مرخصة للمنصة ولا يحق للجهة توزيعها، وأسماؤها في سجلاتها",
    "بيانات جهات أخرى": "ليست لهذه الجهة",
    "النسخ الاحتياطية": "للخادم كله ومشفرة بمفتاحه",
}
KEPT = {
    EVENTS: "سجل التدقيق: مدة بقائه قرار مفتوح للمالك، ولا يُحذف منه شيء قبله",
    DECISIONS: "سجل قرارات الصلاحيات: يتبع قرار مدة سجل التدقيق نفسه",
    EXITS: "طلب الحذف ومن وافق عليه وشهادته",
    TENANTS: "اسم الجهة ورقمها: تشير إليهما السجلات الباقية",
    LICENCES: "رخصة التثبيت: وثيقة المورد",
}
MOVING = frozenset({EVENTS, DECISIONS})
"""يكتب فيها التصدير نفسه أو قراءة الصلاحية، فلا تُقارن بين التصدير والحذف. وهي لا تُحذف."""
_SECRET_NAMES = re.compile(r"token$|token_hash|secret|password|csrf|nonce|verifier|private"
                           r"|code_hash|client_key|wrapped")  # fmt: skip
_FORMATS = ("datestyle = 'ISO, YMD'", "intervalstyle = 'postgres'", "timezone = 'UTC'",
            "extra_float_digits = 1", "statement_timeout = 0")  # fmt: skip
_KEY_COLUMNS = """
SELECT a.attname FROM pg_index i, unnest(i.indkey) WITH ORDINALITY k(attnum, place)
  JOIN pg_attribute a ON a.attnum = k.attnum
 WHERE i.indisprimary AND i.indrelid = %s::regclass AND a.attrelid = i.indrelid ORDER BY k.place
"""


class Unclassified(Exception):  # noqa: N818 - حالة تحتاج قراراً في الكود
    """عمود يشبه سراً، أو ثنائي بلا تشفير معروف، ولم يُصنَّف."""


def fixed_formats(conn: Connection) -> None:
    for setting in _FORMATS:
        conn.execute(f"SET LOCAL {setting}")


def owned(conn: Connection) -> list[Table]:
    """كل جدول للجهة فيه صفوف أو قد تكون."""
    return [t for t in state.tables(conn) if "tenant_id" in t.columns or t.full == TENANTS]


def exported(tables: list[Table]) -> list[Table]:
    """ما يُصدَّر صفوفاً. سجل التدقيق يُصدَّر بصيغته الموقعة لا هنا."""
    return [t for t in tables if t.full not in LEFT_OUT and t.full != EVENTS]


def erased(tables: list[Table]) -> list[Table]:
    return [t for t in tables if t.full not in KEPT]


def owner_column(table: Table) -> sql.Identifier:
    return sql.Identifier("id" if table.full == TENANTS else "tenant_id")


def shown(table: Table) -> list[str]:
    """أعمدة الجدول المصدَّرة، بعد أن يثبت أن كل ما يشبه سراً مصنَّف."""
    columns = [c for c in table.columns if f"{table.full}.{c}" not in WITHHELD]
    types = dict(d.split(" ", 1) for d in table.definition)
    for column in columns:
        binary = types[column].startswith("bytea") and not column.endswith("_enc")
        if binary or _SECRET_NAMES.search(column):
            raise Unclassified(f"عمود غير مصنَّف في التصدير: {table.full}.{column}")
    return columns


def rows(conn: Connection, table: Table, tenant_id: UUID, key: bytes | None,
         unreadable: Counter[str]) -> Iterator[bytes]:  # fmt: skip
    """صفوف الجهة، كل صف كائن JSON في سطر، مرتبة بمفتاحها الأساسي فالنص واحد للبيانات نفسها.

    القيم بنص PostgreSQL نفسه، فلا يفقد رقم خانة. والحقل المشفر يُكتب نصاً باسمه بلا ``_enc``."""
    columns = shown(table)
    order = [r[0] for r in conn.execute(_KEY_COLUMNS, (table.full,)).fetchall()]
    parts: list[sql.Composable] = [
        sql.Identifier(c)
        if c.endswith("_enc")
        else sql.SQL("to_json({})::text").format(sql.Identifier(c))
        for c in columns
    ]
    place = columns.index("id") if any(c.endswith("_enc") for c in columns) else 0
    query = sql.SQL("SELECT {} FROM {} WHERE {} = %s ORDER BY {}").format(
        sql.SQL(", ").join(parts), table.identifier, owner_column(table),
        sql.SQL(", ").join(sql.SQL("{}::text COLLATE \"C\"").format(sql.Identifier(c))
                           for c in order))  # fmt: skip
    names = [json.dumps(c.removesuffix("_enc")) for c in columns]
    with conn.cursor(name="tenant_rows") as cur:
        cur.execute(query, (tenant_id,))
        for found in cur:
            values = list(found)
            for n, column in enumerate(columns):
                if values[n] is None:
                    values[n] = "null"
                elif column.endswith("_enc"):
                    name = f"{table.full}.{column}"
                    text = opened(key, tenant_id, name, UUID(json.loads(found[place])), values[n])
                    unreadable[name] += text is None
                    values[n] = json.dumps(text, ensure_ascii=False)
            line = ",".join(f"{n}:{v}" for n, v in zip(names, values, strict=True))
            yield b"{" + line.encode() + b"}\n"


def opened(key: bytes | None, tenant_id: UUID, name: str, row_id: UUID, blob: bytes) -> str | None:
    """نص حقل مشفر، و ``None`` إن لم يُفتح."""
    label = state.LABELS.get(name, name.removesuffix("_enc"))
    if key is None:
        return None
    try:
        return keyring.open_field(key, tenant_id, label, row_id, blob).decode("utf-8")
    except CryptoError:
        return None
