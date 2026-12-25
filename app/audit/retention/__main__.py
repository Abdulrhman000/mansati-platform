"""أمر المشغّل: محو ملفات الأدلة التي زالت سجلاتها (C12، T-213-cont).

    python -m app.audit.retention sweep-files

بدور التطبيق من ``MANSATI_DB_*``، والمجلد من ``MANSATI_FILES_DIR``. يُشغَّل يومياً حيث يُركَّب مجلد
الملفات للكتابة. المخرجات أعداد فقط.
"""

from __future__ import annotations

import sys
from datetime import UTC, datetime

import psycopg

from app.audit.retention import files, store
from app.integration.api import ConnectorError, FileStore
from app.shared.db import DbConfigError, DbSettings


def main(argv: list[str]) -> int:
    if argv != ["sweep-files"]:
        print("الاستعمال: python -m app.audit.retention sweep-files")
        return 2
    if not store.wired():
        print("لم يتم: عقد audit-event لا يضم أحداث الاحتفاظ بعد")
        return 1
    try:
        removed, kept = files.sweep(
            DbSettings.from_env("app"), FileStore.from_env(), datetime.now(UTC)
        )
    except (ConnectorError, DbConfigError) as exc:
        print(f"لم يتم: {exc}")
        return 1
    except (psycopg.Error, OSError) as exc:
        print(f"لم يتم: {type(exc).__name__}")
        return 1
    print(f"ملفات مُحيت: {removed}، وبقيت لأن لها سجلاً جديداً: {kept}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(main(sys.argv[1:]))
