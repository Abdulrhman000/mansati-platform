"""سطر أوامر النسخ والاستعادة، بدور مالك القاعدة (C12، T-213). الدليل: ``README.md`` هنا.

    python -m app.audit.backup create <مجلد النسخ>
    python -m app.audit.backup check <ملف النسخة>
    python -m app.audit.backup latest <مجلد النسخ>
    python -m app.audit.backup prune <مجلد النسخ> [--apply]
    python -m app.audit.backup restore <ملف النسخة> --database <قاعدة فارغة> --files <مجلد فارغ>

الاتصال من ``MANSATI_DB_*`` بدور المالك، والمفتاح من مزود المفاتيح، ومجلد الأدلة من
``MANSATI_FILES_DIR``. لا سر في الأوامر ولا في المخرجات: أعداد وأوقات ورموز فقط.
رمز الخروج: 0 تم، و 1 فشل أو رُفض، و 3 تم ومعه ما يحتاج مراجعة.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path

import psycopg

from app.audit.backup import service
from app.audit.backup.archive import BackupError
from app.shared.config import load_defaults
from app.shared.crypto import KeyConfigError, KeyProvider, key_provider
from app.shared.db import DbConfigError, DbSettings
from app.shared.migrate import MigrationError

REVIEW = 3


def _show(title: str, report: service.Report, started: float) -> int:
    files = report.manifest["files"]
    print(f"{title}: {report.backup_id}، أُخذت {report.created_at.isoformat()}")
    print(f"الهجرة {report.migration}، والجداول {len(report.manifest['tables'])}،"
          f" والصفوف {report.rows}، والملفات {files['count']} ({files['bytes']} بايت)،"
          f" وحجم النسخة {report.size_bytes} بايت")  # fmt: skip
    print(f"الزمن: {time.monotonic() - started:.1f} ث")
    for text in report.warnings:
        print(f"للمراجعة، والخلل من القاعدة الأصلية: {text}")
    return REVIEW if report.warnings else 0


def _unaudited(report: service.Report) -> None:
    if not report.audited:
        print("لم يُكتب حدث تدقيق: عقد audit-event لا يضم أحداث النسخ بعد")


def _latest(directory: Path, provider: KeyProvider, now: datetime) -> int:
    limit = timedelta(hours=load_defaults()["backup.rpo_hours"].value)
    found, unreadable = service.newest(directory, provider)
    if unreadable:
        print(f"ملفات نسخ لا تُفتح: {unreadable}")
    if found is None:
        print("لا نسخة في المجلد")
        return 1
    age = now - found.created_at
    hours = age.total_seconds() / 3600
    print(f"أحدث نسخة: {found.backup_id}، عمرها {hours:.1f} ساعة، والحد {limit}")
    return 0 if age <= limit else 1


def _prune(options: argparse.Namespace, provider: KeyProvider, now: datetime) -> int:
    days = load_defaults()["backup.retention_days"]
    found = service.prune(options.path, provider, days, now, apply=options.apply,
                          held=lambda: service.any_hold(DbSettings.from_env("owner")))  # fmt: skip
    print(f"نسخ أقدم من {days.value} يوماً: {found.expired}، وحُذف منها {found.deleted}")
    if found.kept_newest:
        print("أحدث نسخة مضت مدتها أيضاً وبقيت: النسخ متوقف")
    if found.unreadable:
        print(f"ملفات نسخ لا تُفتح ولم تُمس: {found.unreadable}")
    if found.refusal:
        print(f"لا حذف: {found.refusal}")
    return 1 if found.kept_newest or (options.apply and found.refusal) else 0


def _run(options: argparse.Namespace) -> int:
    started, now, provider = time.monotonic(), datetime.now(UTC), key_provider()
    if options.command == "latest":
        return _latest(options.path, provider, now)
    if options.command == "prune":
        return _prune(options, provider, now)
    if options.command == "check":
        with options.path.open("rb") as handle:
            return _show("نسخة سليمة", service.check(handle, options.path, provider), started)
    db = DbSettings.from_env("owner")
    if options.command == "create":
        source = os.environ.get("MANSATI_FILES_DIR", "")
        report = service.create(db, options.path, Path(source) if source else None, provider, now)
        print(f"الملف: {report.path.name}")
        code = _show("نسخة جديدة", report, started)
    else:
        target = replace(db, dbname=options.database)
        report = service.restore(target, options.path, options.files, provider, now)
        code = _show("استعادة تامة من النسخة", report, started)
        print(f"جلسات أُنهيت: {report.sessions_ended}")
    _unaudited(report)
    return code


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="app.audit.backup", description="نسخ المنصة واستعادتها")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("create", "check", "latest", "prune", "restore"):
        command = commands.add_parser(name)
        command.add_argument("path", type=Path)
        if name == "prune":
            command.add_argument("--apply", action="store_true")
        if name == "restore":
            command.add_argument("--database", required=True)
            command.add_argument("--files", type=Path, required=True)
    return parser


def main(argv: list[str]) -> int:
    options = _parser().parse_args(argv)
    try:
        return _run(options)
    except (BackupError, DbConfigError, KeyConfigError, MigrationError) as exc:
        print(f"لم يتم: {exc}")
    except psycopg.Error as exc:  # نص الخطأ قد يحمل قيمة من صف: يُعرض رمزه وحده
        print(f"لم يتم: خطأ قاعدة البيانات {type(exc).__name__} ({exc.sqlstate})")
    except OSError as exc:
        print(f"لم يتم: تعذر الوصول إلى ملف أو مجلد ({type(exc).__name__})")
    return 1


if __name__ == "__main__":  # pragma: no cover
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(main(sys.argv[1:]))
