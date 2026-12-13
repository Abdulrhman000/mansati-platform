"""تهيئة مستأجر وأول مدير (Q-14، T-006c): ``python -m app.identity.bootstrap``.

خدمة Compose لمرة واحدة (``bootstrap``، profile بالاسم نفسه) بدور التطبيق، بعد ``migrate``::

    docker compose --profile bootstrap run --rm bootstrap \
        --tenant-slug acme --tenant-name "الجهة" --market ae \
        --admin-email admin@acme.test --admin-name "المدير"

``--market`` (``ae`` أو ``sa``) إلزامي بلا قيمة افتراضية (Q-242، T-109-cont2): سوق بوابة النص يُضبط
عند التأهيل، ويغيّره مدير النظام لاحقاً من إعدادات المستأجر وحدها.

لا كلمة مرور في المتغيرات ولا في الوسائط: المدير يُنشأ بدعوة (Q-17)، ورابطها يُطبع في المخرجات
مرة واحدة ليفتحه المدير ويعيّن كلمة المرور و MFA معاً. إعادة التشغيل بالرمز نفسه تفشل ولا تنشئ شيئاً.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from app.identity.users import DuplicateEmail, DuplicateTenant, create_tenant
from app.shared.db import DbSettings


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="app.identity.bootstrap", description=__doc__)
    parser.add_argument("--tenant-slug", required=True, help="الرمز المختصر للمستأجر (للدخول)")
    parser.add_argument("--tenant-name", required=True, help="اسم الجهة")
    parser.add_argument("--market", required=True, choices=("ae", "sa"),
                        help="سوق الجهة لبوابة النص: ae الإمارات، sa السعودية")  # fmt: skip
    parser.add_argument("--admin-email", required=True, help="بريد مدير النظام الأول")
    parser.add_argument("--admin-name", required=True, help="اسم مدير النظام الأول")
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")  # type: ignore[union-attr]
    args = parse_args(argv)
    with DbSettings.from_env("app").connect() as conn:
        try:
            created = create_tenant(
                conn,
                slug=args.tenant_slug,
                name=args.tenant_name,
                admin_email=args.admin_email,
                admin_name=args.admin_name,
                market=args.market,
            )
        except (DuplicateTenant, DuplicateEmail):
            print(f"المستأجر '{args.tenant_slug}' موجود مسبقاً؛ لم يُنشأ شيء.", file=sys.stderr)
            return 1
    invitation = created.invitation
    print(
        f"أُنشئ المستأجر {args.tenant_slug} ({created.tenant_id}) ومدير النظام {created.admin_id}."
    )
    print("رابط الدعوة (يظهر مرة واحدة؛ أضفه إلى عنوان الواجهة):")
    print(invitation.path)
    print(f"ينتهي في: {invitation.expires_at.isoformat()}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
