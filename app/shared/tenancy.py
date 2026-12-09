"""نطاق المستأجر لكل معاملة (C1، T-006a).

العزل بين المستأجرين في PostgreSQL بسياسات Row Level Security تقرأ ``app.tenant_id``
(migrations/0002). هذا السياق يفتح معاملة ويضبط الإعداد محلياً لها فقط (``set_config(..., true)``)،
فيزول بانتهائها ولا يتسرب إلى استخدام لاحق للاتصال.

``tenant_id`` يأتي من الجلسة دائماً، لا من طلب العميل (02 C1: ``current_tenant()``).
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any
from uuid import UUID

import psycopg

Connection = psycopg.Connection[tuple[Any, ...]]


@contextmanager
def tenant_scope(conn: Connection, tenant_id: UUID) -> Iterator[Connection]:
    """معاملة يرى فيها الاتصال بيانات ``tenant_id`` وحده ولا يكتب إلا له."""
    with conn.transaction():
        conn.execute("SELECT set_config('app.tenant_id', %s, true)", (str(tenant_id),))
        yield conn
