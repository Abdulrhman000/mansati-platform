"""أمر المشغّل لخروج الجهة (C12، T-213-cont). الدليل: ``README.md`` هنا.

    python -m app.audit.tenant_exit export --tenant <معرّف> --request <معرّف> --to <مجلد جديد>
    python -m app.audit.tenant_exit check <مجلد التصدير> --key <المفتاح العام.pem>
    python -m app.audit.tenant_exit plan --tenant <معرّف> --request <معرّف>
    python -m app.audit.tenant_exit delete --tenant <معرّف> --request <معرّف> \\
        --confirm <معرّف الجهة النصي> --certificate <ملف جديد>
    python -m app.audit.tenant_exit certificate --tenant <معرّف> --request <معرّف>

``plan`` يعرض ولا يكتب. ``delete`` لا رجعة فيه. التصدير بدور التطبيق، والحذف بدور المالك، ومفتاح
التوقيع من ``MANSATI_AUDIT_EXPORT_KEY_FILE``. رمز الخروج: 0 تم، و 1 رُفض أو فشل، و 3 تم ومعه ملاحظات.
"""

from __future__ import annotations

import argparse
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import psycopg

from app.audit.export import ExportKeyMissing, ExportSigner
from app.audit.tenant_exit import deletion, export, store, verify_export
from app.integration.store import FILES_DIR_ENV
from app.shared.config import ConfigError
from app.shared.crypto import CryptoError, KeyConfigError, key_provider
from app.shared.db import DbConfigError, DbSettings
from app.shared.tenancy import tenant_scope


def _files() -> Path:
    found = os.environ.get(FILES_DIR_ENV, "")
    if not found:
        raise store.ExitRefused("files_missing", f"{FILES_DIR_ENV} غير مضبوط")
    return Path(found)


def _export(options: argparse.Namespace, now: datetime) -> int:
    found = export.create(DbSettings.from_env("app"), options.tenant, options.request, options.to,
                          _files(), key_provider(), ExportSigner.from_env(), now)  # fmt: skip
    print(f"تصدير سليم: {len(found['tables'])} جدولاً، و {found['rows']} صفاً،"
          f" و {found['evidence']} دليلاً، و {found['events']} حدث تدقيق")  # fmt: skip
    print("المجلد غير مشفر: انقله إلى الجهة بطريق محمي ثم احذفه من هنا")
    for note in found["notes"]:
        print(f"ملاحظة: {note}")
    return 3 if found["notes"] else 0


def _plan(options: argparse.Namespace, now: datetime) -> int:
    found = deletion.plan(DbSettings.from_env("owner"), options.tenant, options.request, _files(),
                          key_provider(), now)  # fmt: skip
    print(f"الجهة {found.slug}: {sum(found.tables.values())} صفاً في {len(found.tables)} جدولاً،"
          f" و {found.files} ملفاً ({found.bytes} بايت)")  # fmt: skip
    for name, rows in found.tables.items():
        print(f"  {name}: {rows}")
    for _, message in found.refusals:
        print(f"يمنع الحذف: {message}")
    return 1 if found.refusals else 0


def _delete(options: argparse.Namespace, now: datetime) -> int:
    signer, path = ExportSigner.from_env(), options.certificate
    if path.exists() or not path.parent.is_dir():
        raise store.ExitRefused("target_exists", "ملف الشهادة موجود من قبل، أو مجلده غير موجود")
    token, found = deletion.run(DbSettings.from_env("owner"), options.tenant, options.request,
                                options.confirm, _files(), key_provider(), signer,
                                lambda: datetime.now(UTC))  # fmt: skip
    path.write_text(token + "\n", "ascii")
    removed = found["removed"]
    print(f"زالت بيانات الجهة: {removed['rows']} صفاً، و {removed['files']} ملفاً، ومفتاحها")
    print(f"الشهادة: {path.name}، بالمفتاح {signer.kid}. تبقى نسخة منها في سجل الطلب")
    for item in found["remains"]:
        print(f"باقٍ: {item['reason_ar']}")
    return 0


def _stored(options: argparse.Namespace, now: datetime) -> int:
    """نسخة من الشهادة المحفوظة، إن ضاع ملفها."""
    db = DbSettings.from_env("owner")
    with db.connect() as conn, tenant_scope(conn, options.tenant):
        found = store.find(conn, options.tenant, options.request)
    if found.certificate is None:
        raise store.ExitRefused("no_certificate", "لا شهادة لهذا الطلب")
    print(found.certificate)
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="app.audit.tenant_exit", description="تصدير جهة وحذفها")
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("export", "plan", "delete", "certificate"):
        command = commands.add_parser(name)
        command.add_argument("--tenant", type=UUID, required=True)
        command.add_argument("--request", type=UUID, required=True)
        if name == "export":
            command.add_argument("--to", type=Path, required=True)
        if name == "delete":
            command.add_argument("--confirm", required=True)
            command.add_argument("--certificate", type=Path, required=True)
    return parser


def main(argv: list[str]) -> int:
    if argv[:1] == ["check"]:
        return verify_export.main(argv[1:])
    options, now = _parser().parse_args(argv), datetime.now(UTC)
    try:
        commands = {"export": _export, "plan": _plan, "delete": _delete, "certificate": _stored}
        return commands[options.command](options, now)
    except (store.ExitRefused, ExportKeyMissing, DbConfigError, KeyConfigError, ConfigError) as exc:
        print(f"لم يتم: {exc}")
    except CryptoError:
        print("لم يتم: مفتاح الجهة أو حقل مشفر لا يُفتح")
    except psycopg.Error as exc:  # نص الخطأ قد يحمل قيمة من صف: يُعرض رمزه وحده
        print(f"لم يتم: خطأ قاعدة البيانات {type(exc).__name__} ({exc.sqlstate})")
    except OSError as exc:
        print(f"لم يتم: تعذر الوصول إلى ملف أو مجلد ({type(exc).__name__})")
    return 1


if __name__ == "__main__":  # pragma: no cover
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    sys.exit(main(sys.argv[1:]))
