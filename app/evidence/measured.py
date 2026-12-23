"""منفذ الأرقام المقيسة لدفتر القياس (C4 ← C31، T-205؛ Q-328 البند 10): ما يُحتسب من الأدلة الآن،
وقيمة مؤشر في فترة بدليليها. قراءة من السجل نفسه، لا نسخ. كل دالة داخل ``tenant_scope`` للمستدعي."""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from app.evidence import record
from app.evidence.base import RESOURCE
from app.evidence.record import counted_sql
from app.organization.api import unit_path
from app.policy.api import Resource, Subject, require
from app.shared.tenancy import Connection


@dataclass(frozen=True)
class CountedItem:
    """دليل معتمد يُحتسب الآن: لا بديل حل محله، ولا تعارض مفتوح، ولا مراجعة معلقة."""

    id: UUID
    kind: str
    criterion_key: str
    unit_id: UUID | None
    sha256: str | None
    decided_at: datetime


@dataclass(frozen=True)
class KpiPoint:
    value: Decimal
    unit: str
    direction: str
    evidence_item_ids: tuple[UUID, ...]
    """دليل السلسلة ودليل مصدر القيمة. المستدعي يتحقق أن كليهما محتسب."""


def counted_items(conn: Connection, ids: Collection[UUID]) -> dict[UUID, CountedItem]:
    """المحتسب وحده من ``ids``؛ ما غاب عن الناتج لا يُسند إليه رقم."""
    rows = conn.execute(
        "SELECT i.id, i.kind, i.criterion_key, i.unit_id, i.sha256, i.decided_at"  # noqa: S608
        f" FROM evidence.items i WHERE i.id = ANY(%s) AND {counted_sql('i')}",
        (list(ids),),
    ).fetchall()
    return {r[0]: CountedItem(*r) for r in rows}


def require_readable(conn: Connection, subject: Subject, items: Collection[CountedItem]) -> None:
    """لا يُسند رقم إلى دليل لا يقرؤه الفاعل (``evidence.read`` بنطاق كل دليل)."""
    for i in items:
        path = None if i.unit_id is None else unit_path(conn, i.unit_id)
        require(subject, "evidence.read", Resource(RESOURCE, subject.tenant_id, str(i.id),
                                                   i.criterion_key, path))  # fmt: skip


def kpi_point(conn: Connection, series_id: UUID, period: str) -> KpiPoint | None:
    found = record.series_many(conn, [series_id])
    items = record.series_items(conn, [series_id])
    for _, at, value, source in record.values(conn, [series_id]):
        if found and items and at == period:
            return KpiPoint(Decimal(value), found[0].unit, found[0].direction,
                            (items[0].id, source))  # fmt: skip
    return None
