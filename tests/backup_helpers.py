"""قواعد مؤقتة وبيانات مصطنعة لاختبار النسخ والاستعادة (T-213). لا تمس إلا ما تنشئه هنا."""

from __future__ import annotations

import hashlib
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4

from psycopg import sql

from app.audit.api import Actor, append
from app.integration.api import FileStore, ImportedFile
from app.integration.sources import record as sources
from app.integration.store import insert
from app.shared import keyring, migrate
from app.shared.db import DbSettings
from app.shared.tenancy import Connection, tenant_scope
from tests.work_helpers import add_project, add_task, link

T0 = datetime(2027, 1, 5, 9, tzinfo=UTC)


@contextmanager
def empty_database(admin: DbSettings) -> Iterator[DbSettings]:
    name = f"mansati_b_{secrets.token_hex(6)}"
    with admin.connect() as conn:
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        yield replace(admin, dbname=name)
    finally:
        with admin.connect() as conn:
            conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name))
            )


@dataclass(frozen=True)
class Source:
    db: DbSettings
    files: Path
    tenants: tuple[UUID, ...]


def fill(db: DbSettings, files: Path, *, tenants: int = 2, events: int = 5, documents: int = 2,
         document_bytes: int = 2000) -> Source:  # fmt: skip
    """جهات بمستخدم وجلسة وسلسلة تدقيق ومهام وملفات. كل القيم مصطنعة."""
    store, ids = FileStore(files), tuple(uuid4() for _ in range(tenants))
    with db.connect() as conn:
        migrate.apply(conn, migrate.discover())
        for number, tenant_id in enumerate(ids):
            user_id = uuid4()
            name = f"جهة تجريبية {number}\n\\."
            conn.execute(
                "INSERT INTO identity.tenants (id, slug, name) VALUES (%s, %s, %s)",
                (tenant_id, f"backup-{tenant_id.hex[:12]}", name),
            )
            with tenant_scope(conn, tenant_id):
                conn.execute(
                    "INSERT INTO identity.users (tenant_id, id, email, display_name,"
                    " password_hash) VALUES (%s, %s, %s, 'مستخدم تجريبي', '$argon2id$x')",
                    (tenant_id, user_id, f"user{number}@example.test"),
                )
                secret = keyring.encrypt_field(
                    conn, tenant_id, keyring.TOTP_COLUMN, user_id, "SAMPLE")  # fmt: skip
                conn.execute("UPDATE identity.users SET mfa_secret_enc = %s WHERE id = %s",
                             (secret, user_id))  # fmt: skip
                conn.execute(
                    "INSERT INTO identity.sessions (tenant_id, id, user_id, token_hash, csrf_hash,"
                    " state, expires_at) VALUES (%s, %s, %s, %s, %s, 'active', %s)",
                    (tenant_id, uuid4(), user_id, secrets.token_hex(32), secrets.token_hex(32),
                     T0 + timedelta(days=1)),
                )  # fmt: skip
                project = add_project(conn, tenant_id, user_id, T0)
                first, second = (add_task(conn, tenant_id, project, user_id, T0) for _ in "ab")
                link(conn, tenant_id, project, second, first, user_id, T0)
                for n in range(documents):
                    data = f"ملف {number} {n} ".encode() + secrets.token_bytes(document_bytes)
                    sha = hashlib.sha256(data).hexdigest()
                    store.put(conn, tenant_id, sha, data)
                    name = f"ملف-{n}.txt"
                    insert(conn, ImportedFile(uuid4(), tenant_id, sha, "text/plain", len(data),
                                              name, {"rows": n}, None, 0, T0))  # fmt: skip
                _source(conn, tenant_id, user_id)
            for start in range(0, events, 500):
                with tenant_scope(conn, tenant_id):
                    for n in range(start, min(start + 500, events)):
                        append(conn, tenant_id=tenant_id, actor=Actor("user", str(user_id)),
                               action="user.updated", resource_type="user", resource_id=str(n),
                               details={"n": n, "note": "سطر\nوعلامة \\ وفاصل\t"},
                               now=T0 + timedelta(seconds=n))  # fmt: skip
    return Source(db, files, ids)


def _source(conn: Connection, tenant_id: UUID, user_id: UUID) -> None:
    """مصدر مجلد في وسط جرده، بملف مجرود ومؤشر (T-410)."""
    made = sources.insert(conn, tenant_id, "وثائق", "documents", "مجلد", "إقرار", user_id, T0)
    assert made is not None
    sources.start(conn, sources.load(conn, tenant_id, made), user_id, T0)
    sources.Paths(conn, tenant_id, made).add(
        ("رابط",), 1, "refused", "link", None, None, None, None, 1, T0)  # fmt: skip
    sources.advance(conn, tenant_id, sources.load(conn, tenant_id, made), 1, ("رابط",))
