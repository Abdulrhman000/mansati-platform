"""أداة تشغيل الرخصة على التثبيت (T-007d): ``python -m app.commercial.licensing <أمر>``.

- ``info``: معرّف التثبيت (يرسله العميل إلى المالك ليصدر رخصته) وحالة الرخصة الحالية.
- ``install <ملف> --tenant-id <معرّف>``: يثبّت رخصة أو يجددها، كالواجهة ``PUT /admin/license``؛
  يلزم قبل أول إقلاع لـ ``api`` لأنه لا يقلع بلا رخصة صالحة.

بدور التطبيق ومتغيرات البيئة نفسها لـ ``api``.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path
from uuid import UUID

from app.audit.api import Actor
from app.commercial.licensing.service import LicenseService
from app.commercial.licensing.signing import LicenseConfigError, LicenseInvalid

CLI_ACTOR = Actor(type="system", id="commercial.licensing.cli")


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="app.commercial.licensing", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("info", help="معرّف التثبيت وحالة الرخصة")
    install = commands.add_parser("install", help="تثبيت رخصة أو تجديدها")
    install.add_argument("path", type=Path)
    install.add_argument("--tenant-id", type=UUID, required=True, help="مستأجر الرخصة")
    return parser.parse_args(argv)


def run(service: LicenseService, args: argparse.Namespace) -> int:
    try:
        if args.command == "info":
            status = service.status()
        else:
            token = args.path.read_text(encoding="utf-8")
            status = service.install(token, CLI_ACTOR, args.tenant_id)
    except (LicenseInvalid, LicenseConfigError, OSError) as exc:
        print(f"رُفضت الرخصة: {exc}", file=sys.stderr)
        return 1
    print(f"معرّف التثبيت: {service.installation_id()}")
    print(f"حالة الرخصة: {status.state.value} ({status.message})")
    if status.claims is not None:
        print(f"تنتهي في: {status.claims.valid_until.isoformat()}")
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    args = parse_args(argv)
    try:
        service = LicenseService.from_env()
    except LicenseConfigError as exc:
        print(f"إعداد الرخصة غير صالح: {exc}", file=sys.stderr)
        return 1
    return run(service, args)


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
