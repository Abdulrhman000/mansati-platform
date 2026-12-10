"""أداة رخصة التطوير (T-007d): ``python -m app.commercial.licensing.devtool``.

لمرة واحدة: تولّد زوج مفاتيح Ed25519 جديداً، وتوقّع به رخصة ``environment = "development"``، وتكتب
الرخصة إلى ملف، وتطبع المفتاح العام لـ ``MANSATI_LICENSE_DEV_PUBLIC_KEY``. **المفتاح الخاص لا يُحفظ
ولا يُطبع**؛ رخصة جديدة = تشغيل جديد ومفتاح جديد.

لا تنتج شيئاً يُقبل في الإنتاج، بثلاثة حواجز مستقلة:
1. ترفض العمل إلا في ``MANSATI_ENVIRONMENT`` = ``development`` أو ``test``؛
2. مفتاحها مولَّد للتو فلا يطابق المفتاح الإنتاجي المضمّن، و ``TrustedKeys`` يرفض مفتاح التطوير
   في الإنتاج؛
3. الرخصة موسومة ``development``، والإنتاج يرفض هذا الوسم ولو وقّعها مفتاح موثوق.

الاستحقاق من ``config/licensing/dev_entitlement.json`` (قيم تطوير لا افتراضات منصة)
أو من ``--entitlement``، ويُكمَّل بمعرّف الرخصة والمستأجر والانتهاء ثم يُغلَّف بعقد ``license-claims``.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.commercial.licensing.claims import parse_claims
from app.commercial.licensing.signing import (
    DEV_PUBLIC_KEY_ENV,
    LicenseInvalid,
    encode_public_key,
    sign,
)

DEV_ENTITLEMENT_PATH = (
    Path(__file__).resolve().parents[3] / "config" / "licensing" / "dev_entitlement.json"
)
DEV_ENVIRONMENTS = frozenset({"development", "test"})


class DevToolRefused(RuntimeError):
    """أداة التطوير لا تعمل في هذه البيئة."""


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def build_payload(
    entitlement: Mapping[str, Any],
    *,
    tenant_id: UUID,
    installation_id: UUID,
    valid_days: int,
    now: datetime,
    grace_days: int | None = None,
) -> dict[str, Any]:
    """حمولة ``license-claims``: الغلاف ومعه ``entitlement`` من ملف الاستحقاق ومعرّفاته وانتهائه."""
    ent = dict(entitlement) | {
        "license_id": str(uuid4()),
        "tenant_id": str(tenant_id),
        "valid_until": _iso(now + timedelta(days=valid_days)),
    }
    if grace_days is not None:
        ent["grace_period_days"] = grace_days
    payload = {
        "installation_id": str(installation_id),
        "environment": "development",
        "issued_at": _iso(now),
        "valid_from": _iso(now),
        "entitlement": ent,
    }
    parse_claims(payload)  # تفشل هنا لا عند التثبيت
    return payload


def issue(payload: Mapping[str, Any], environment: str) -> tuple[str, str]:
    """يعيد ``(الرخصة، المفتاح العام)``. يرفض خارج التطوير والاختبار."""
    if environment not in DEV_ENVIRONMENTS:
        raise DevToolRefused("أداة رخصة التطوير لا تعمل إلا في development أو test")
    private_key = Ed25519PrivateKey.generate()
    return sign(private_key, payload), encode_public_key(private_key.public_key())


def parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="app.commercial.licensing.devtool", description=__doc__)
    parser.add_argument("--tenant-id", type=UUID, required=True)
    parser.add_argument("--installation-id", type=UUID, required=True, help="من: info")
    parser.add_argument("--valid-days", type=int, required=True)
    parser.add_argument("--grace-days", type=int, default=None)
    parser.add_argument("--entitlement", type=Path, default=DEV_ENTITLEMENT_PATH)
    parser.add_argument("--out", type=Path, required=True, help="ملف الرخصة الناتج")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    env = os.environ if env is None else env
    args = parse_args(argv)
    try:
        entitlement = json.loads(args.entitlement.read_text(encoding="utf-8"))
        payload = build_payload(
            entitlement,
            tenant_id=args.tenant_id,
            installation_id=args.installation_id,
            valid_days=args.valid_days,
            grace_days=args.grace_days,
            now=datetime.now(UTC),
        )
        token, public_key = issue(payload, env.get("MANSATI_ENVIRONMENT", ""))
    except (OSError, ValueError, LicenseInvalid, DevToolRefused) as exc:
        print(f"لم تُصدر رخصة: {exc}", file=sys.stderr)
        return 1
    args.out.write_text(token + "\n", encoding="utf-8")
    print(f"كُتبت رخصة التطوير {payload['entitlement']['license_id']} إلى {args.out}")
    print(f"{DEV_PUBLIC_KEY_ENV}={public_key}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
