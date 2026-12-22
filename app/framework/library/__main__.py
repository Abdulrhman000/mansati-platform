"""أوامر مشغّل المكتبة (T-120، CR-005 البند 2): ``python -m app.framework.library <أمر>``. بلا شبكة.

- ``pack --folder <مجلد> --mapping <خريطة.json> --out <مجلد جديد>``: حزمة مشفرة. الخريطة
  ``{"files": [{"path", "release", "reference_id"?, "edition"?, "language"?, "text"?}]}``،
  و ``text`` ملف نص لملف مصوّر: ``{"pages": [{"page": 1, "text": "..."}], "covers": "all"|"listed",
  "source": "ocr"|"transcribed", "prepared_by", "reviews": [{"reviewer", "date"}, ...],
  "text_sha256", "file_sha256"}``
  بمراجعَين مختلفَين غير مُعِدّه.
  ``listed``: يحل النص محل صفحاته وحدها، والباقي يُستخرج ويُفحص.
- ``fingerprint --text <ملف نص> --file <أصله>``: قيمتا ``text_sha256`` و ``file_sha256``، بلا مفتاح.
  النص يُعتمد مرة عند ``pack``، ولا تلزم مراجعة جديدة إلا إن تغيّر هو أو أصله.
- ``install --pack <مجلد>``: يفتحها ويستبدل الفهرس بدور المالك (بيئة خدمة ``migrate``).

المفتاح ملف من ``--key-file`` أو ``MANSATI_LIBRARY_KEY_FILE``، ولا يُطبع. المخرجات معرّفات
مراجع وأعداد وأرقام ملفات في البيان، بلا اسم ملف ولا نص.
الخروج: 0 تم، و 2 تم وبعض الملفات لم يُفهرس، و 1 رفض.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from datetime import UTC, datetime
from pathlib import Path

import psycopg

from app.framework.library import index, pack
from app.shared.db import DbConfigError, DbSettings
from app.shared.tenancy import Connection

KEY_ENV = "MANSATI_LIBRARY_KEY_FILE"
Connect = Callable[[], Connection]


def _parse(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="app.framework.library",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(dest="command", required=True)
    make = commands.add_parser("pack", help="بناء حزمة مشفرة")
    make.add_argument("--folder", type=Path, required=True)
    make.add_argument("--mapping", type=Path, required=True)
    make.add_argument("--out", type=Path, required=True)
    load = commands.add_parser("install", help="فتح حزمة واستبدال الفهرس")
    load.add_argument("--pack", type=Path, required=True)
    mark = commands.add_parser("fingerprint", help="بصمة نص مجهّز ليعتمدها مراجعوه")
    mark.add_argument("--text", type=Path, required=True)
    mark.add_argument("--file", type=Path, required=True)
    for command in (make, load):
        command.add_argument("--key-file", type=Path)
    return parser.parse_args(argv)


def _key(args: argparse.Namespace, env: Mapping[str, str]) -> bytes:
    path = args.key_file or (Path(env[KEY_ENV]) if env.get(KEY_ENV) else None)
    if path is None:
        raise pack.PackInvalid(f"مسار ملف المفتاح مطلوب: --key-file أو {KEY_ENV}")
    return pack.read_key(path)


def _pack(args: argparse.Namespace, key: bytes) -> int:
    try:
        mapping = args.mapping.read_bytes()
    except OSError:
        raise pack.PackInvalid("تعذرت قراءة ملف الخريطة") from None
    made = pack.build(args.folder, mapping, args.out, key, pack.PackLimits.from_defaults(),
                      datetime.now(UTC).date())  # fmt: skip
    print(f"حُزم {len(made.manifest.files)} ملفاً")
    for number in made.unchecked:
        print(f"السطر رقم {number}: لم تُقارن صفحات نصه بالملف الأصلي، فليس PDF يُفتح ضمن الحدود")
    left = pack.unlisted(args.folder, mapping)
    if left:
        print(f"في المجلد {left} ملفاً لا تذكره الخريطة، فلم يُحزم")
    return 0


def _fingerprint(args: argparse.Namespace) -> int:
    try:
        data = args.text.read_bytes()
        with args.file.open("rb") as handle:
            original = hashlib.file_digest(handle, "sha256").hexdigest()
    except OSError:
        raise pack.PackInvalid("تعذرت قراءة ملف النص أو الملف الأصلي") from None
    print(f"text_sha256: {pack.text_fingerprint(data)}")
    print(f"file_sha256: {original}")
    return 0


def _install(args: argparse.Namespace, key: bytes, env: Mapping[str, str],
             connect: Connect | None) -> int:  # fmt: skip
    documents, report = index.read(args.pack, key, env.get("MANSATI_ENVIRONMENT", ""))
    with (connect or DbSettings.from_env("owner", env).connect)() as conn:
        index.replace(conn, documents)
    print(f"فُهرس {len(report.documents)} مرجعاً واستُبدل الفهرس السابق")
    for d in report.documents:
        kind = f"، منها {d.approved} من نص معتمد" if d.approved else ""
        print(f"- {d.reference_id} ({d.edition}، {d.language}): صفحات {d.pages}{kind}")
        if d.left_out:
            print(f"  لم تُفهرس صفحات بلا نص كافٍ: {pack.ranges(d.left_out)}")
    for number, code in report.skipped:
        print(f"- لم يُفهرس الملف رقم {number}: {report.reason_ar(number, code)} ({code})")
    return 2 if report.skipped else 0


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None,
         connect: Connect | None = None) -> int:  # fmt: skip
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stderr.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    args, env = _parse(argv), os.environ if env is None else env
    try:
        if args.command == "fingerprint":
            return _fingerprint(args)
        key = _key(args, env)
        return _pack(args, key) if args.command == "pack" else _install(args, key, env, connect)
    except (pack.PackInvalid, DbConfigError) as exc:
        print(f"رُفض: {exc}", file=sys.stderr)
    except psycopg.Error as exc:  # رسالة القاعدة قد تحمل قيمة من الصف
        print(f"رُفض: خطأ قاعدة البيانات {exc.sqlstate or 'اتصال'}", file=sys.stderr)
    except OSError as exc:  # رسالة النظام تحمل اسم الملف
        print(f"رُفض: خطأ في الملفات ({type(exc).__name__})", file=sys.stderr)
    return 1


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
