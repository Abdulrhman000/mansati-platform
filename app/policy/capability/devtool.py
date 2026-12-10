"""أداة توقيع كتالوج الباقات للتطوير (T-014a): ``python -m app.policy.capability.devtool``.

مثل أداة رخصة التطوير (T-007d): تولّد زوج مفاتيح Ed25519 جديداً، وتوقّع به ملفات
``config/tiers/*.yaml`` الحالية بوسم ``development``، وتكتب التوقيع (الافتراضي
``config/tiers/catalog.sig``، خارج git)، وتطبع ``MANSATI_TIER_CATALOG_DEV_PUBLIC_KEY``.
المفتاح الخاص لا يُحفظ ولا يُطبع. لا تنتج شيئاً يُقبل في الإنتاج: ترفض العمل خارج
``development`` و ``test``، ومفتاحها ليس المفتاح الإنتاجي، والإنتاج يرفض وسم
``development``. توقيع الإنتاج أداة لدى المالك.
"""

from __future__ import annotations

import argparse
import os
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.commercial.api import encode_public_key, sign
from app.policy.capability.catalog import (
    CATALOG_TYPE,
    DEV_PUBLIC_KEY_ENV,
    SIGNATURE_NAME,
    TIERS_DIR,
    CatalogInvalid,
    digest,
    parse_catalog,
    read_files,
)

DEV_ENVIRONMENTS = frozenset({"development", "test"})


def sign_catalog(
    private_key: Ed25519PrivateKey, files: Mapping[str, bytes], environment: str
) -> str:
    """يوقّع بصمات الملفات بعد التحقق من صلاحيتها (لا يُوقَّع كتالوج لا يُحلَّل)."""
    parse_catalog(files)
    payload = {"catalog": "tiers", "environment": environment, "files": digest(files)}
    return sign(private_key, payload, CATALOG_TYPE)


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(prog="app.policy.capability.devtool", description=__doc__)
    parser.add_argument("--tiers", type=Path, default=TIERS_DIR)
    parser.add_argument("--out", type=Path, default=None, help="ملف التوقيع الناتج")
    args = parser.parse_args(argv)
    if env.get("MANSATI_ENVIRONMENT", "") not in DEV_ENVIRONMENTS:
        print("أداة توقيع الكتالوج لا تعمل إلا في development أو test", file=sys.stderr)
        return 1
    key = Ed25519PrivateKey.generate()
    try:
        token = sign_catalog(key, read_files(args.tiers), "development")
    except CatalogInvalid as exc:
        print(f"لم يُوقَّع الكتالوج: {exc}", file=sys.stderr)
        return 1
    out = args.out or args.tiers / SIGNATURE_NAME
    out.write_text(token + "\n", encoding="utf-8")
    print(f"كُتب توقيع التطوير إلى {out}")
    print(f"{DEV_PUBLIC_KEY_ENV}={encode_public_key(key.public_key())}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
