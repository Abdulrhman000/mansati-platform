"""مخطط PostgreSQL لكل سياق (01: "لكل سياق وحدة بمخطط PostgreSQL خاص").

يولّد سكربت التهيئة الذي ينفذه ``postgres`` عند أول تشغيل لقاعدة فارغة:

    python -m app.shared.db_schemas > docker/postgres/initdb/01-context-schemas.sql

الجداول والصلاحيات تأتي من الهجرات المرقّمة في migrations/ (app/shared/migrate.py، T-005).
"""

from __future__ import annotations

import sys
from collections.abc import Iterable

from app.shared.context import ContextInfo, discover_contexts

HEADER = (
    "-- مُولَّد من app/shared/db_schemas.py؛ لا تعدّله يدوياً.\n"
    "-- مخطط لكل سياق محدد (01 §1). لا يقرأ سياق جداول سياق آخر.\n"
)


def render_schema_sql(contexts: Iterable[ContextInfo]) -> str:
    lines = [HEADER]
    for context in contexts:
        lines.append(
            f'CREATE SCHEMA IF NOT EXISTS "{context.db_schema}";'
            f"  -- {context.number}: {context.name}\n"
        )
    return "".join(lines)


def main() -> None:  # pragma: no cover - غلاف سطر أوامر
    # بايتات UTF-8 صريحة: لا يعتمد الناتج على ترميز الطرفية (Windows).
    sys.stdout.buffer.write(render_schema_sql(discover_contexts()).encode("utf-8"))


if __name__ == "__main__":  # pragma: no cover
    main()
