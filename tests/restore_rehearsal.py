"""تجربة استعادة بزمن مقيس (A10، T-213): من خادم PostgreSQL إلى خادم آخر نظيف.

    python -m tests.restore_rehearsal <منفذ الأصل> <منفذ الهدف> <مجلد عمل فارغ> [خيارات الحجم]

البيانات مصطنعة تُولَّد هنا، والقاعدتان مؤقتتان تُحذفان في النهاية. مستخدم الخادمين وكلمة مروره من
``MANSATI_TEST_DB_ADMIN_*``. الزمن المقيس لهذا الحجم على هذا الجهاز، ولا يصف حجم جهة حقيقية.

زمن الاستعادة هنا: فتح الملف كله، ثم الهجرات والبيانات والفحص، ثم دور التطبيق، ثم أول كتابة به.
ولا يشمل تجهيز الخادم ولا إحضار النسخة ولا المفتاح ولا تشغيل بقية الخدمات.
"""

from __future__ import annotations

import argparse
import os
import secrets
import sys
import time
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

from app.audit.api import Actor, append, check_chain
from app.audit.backup import service
from app.shared import crypto, migrate
from app.shared.config import load_defaults
from app.shared.db import DbSettings
from app.shared.tenancy import tenant_scope
from tests.backup_helpers import empty_database, fill


def _server(port: int) -> DbSettings:
    env = os.environ
    return DbSettings("127.0.0.1", port, env["MANSATI_TEST_DB_ADMIN_DB"],
                      env["MANSATI_TEST_DB_ADMIN_USER"], env["MANSATI_TEST_DB_ADMIN_PASSWORD"],
                      5)  # fmt: skip


def _size(db: DbSettings) -> int:
    with db.connect() as conn:
        row = conn.execute("SELECT pg_database_size(current_database())").fetchone()
    assert row is not None
    return int(str(row[0]))


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("source_port", type=int)
    parser.add_argument("target_port", type=int)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--tenants", type=int, default=3)
    parser.add_argument("--events", type=int, default=50_000)
    parser.add_argument("--documents", type=int, default=300)
    parser.add_argument("--document-bytes", type=int, default=1_000_000)
    options = parser.parse_args(argv)
    keys = options.folder / "master.keys"
    crypto.add_local_key(keys)
    os.environ.update(MANSATI_ENVIRONMENT="test", MANSATI_LOCAL_MASTER_FILE=str(keys))
    provider, backups = crypto.key_provider(), options.folder / "backups"
    backups.mkdir()
    with (empty_database(_server(options.source_port)) as origin,
          empty_database(_server(options.target_port)) as target):  # fmt: skip
        source = fill(origin, options.folder / "files", tenants=options.tenants,
                      events=options.events, documents=options.documents,
                      document_bytes=options.document_bytes)  # fmt: skip
        print(f"database_bytes={_size(origin)}")
        started = time.monotonic()
        made = service.create(origin, backups, source.files, provider, datetime.now(UTC))
        files = made.manifest["files"]
        print(f"rows={made.rows} files={files['count']} file_bytes={files['bytes']}")
        print(f"backup_bytes={made.size_bytes}")
        print(f"backup_seconds={time.monotonic() - started:.1f}")
        started = time.monotonic()
        done = service.restore(target, made.path, options.folder / "restored", provider,
                               datetime.now(UTC))  # fmt: skip
        app = replace(target, user=f"{target.dbname}_app", password=secrets.token_urlsafe(24))
        try:
            with target.connect() as conn:
                migrate.ensure_login_role(conn, app.user, app.password, target.user)
            tenant = source.tenants[0]
            with app.connect() as conn, tenant_scope(conn, tenant):
                actor = Actor("system", "rehearsal")
                append(conn, tenant_id=tenant, actor=actor, action="user.updated",
                       resource_type="user", resource_id="1", details={})  # fmt: skip
            seconds = time.monotonic() - started
            with app.connect() as conn, tenant_scope(conn, tenant):
                assert check_chain(conn, tenant).intact
        finally:
            with target.connect() as conn:
                conn.execute(f'DROP OWNED BY "{app.user}"')
                conn.execute(f'DROP ROLE IF EXISTS "{app.user}"')
        limit = load_defaults()["backup.rto_hours"].value * 3600
        print(f"restore_seconds={seconds:.1f} limit_seconds={limit} warnings={len(done.warnings)}")
    return 0 if seconds <= limit and not done.warnings else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
