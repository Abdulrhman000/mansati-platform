"""استهلاك النماذج المربوط بوكيل أو إجراء (C9، T-205-cost؛ DS-07.R003، Q-332).

الصلة ما كتبه المستدعي لحظة الاستدعاء (``CallContext.agent_id`` و ``procedure_id``). ما لا صلة له
يُعدّ ولا يُنسب: لا توزيع بتقدير. والممنوع قبل المحول لم يستهلك شيئاً فلا يدخل. الأيام بتوقيت الجهة.
كل دالة هنا لسياق يصرّح للمستخدم بنفسه، على اتصاله داخل ``tenant_scope``.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from app.shared.tenancy import Connection

_PERIOD = (
    " FROM model_gateway.invocations WHERE status IN ('success', 'error', 'timeout')"
    " AND started_at >= %(first)s::date - 2 AND started_at < %(last)s::date + 3"
    " AND identity.local_day(tenant_id, started_at) BETWEEN %(first)s AND %(last)s"
)
"""الحدان الأوسع بيومين للفهرس وحده؛ اليوم بتوقيت الجهة هو الذي يحكم."""


@dataclass(frozen=True)
class LinkedCall:
    id: UUID
    adapter_class: str
    tokens: int | None
    """المدخلة والمخرجة معاً؛ ``None`` إن لم يُبلغ المحول أحدهما، فلا يُكمَّل بصفر."""
    cost: Decimal | None
    currency: str | None
    input_tokens: int | None
    output_tokens: int | None
    model: str
    """``المحول/النموذج``: مفتاح سعره المعتمد في دفتر القياس."""


@dataclass(frozen=True)
class Unattributed:
    unlinked: int
    """بلا وكيل ولا إجراء."""
    agent_only: int
    """بوكيل وبلا إجراء: لا يُنسب إلى إجراء من إجراءات الوكيل."""


def linked_calls(
    conn: Connection, field: Literal["agent_id", "procedure_id"], value: UUID, first: date,
    last: date,
) -> list[LinkedCall]:  # fmt: skip
    rows = conn.execute(
        "SELECT id, adapter_class, input_tokens::bigint + output_tokens, cost, currency,"
        " input_tokens, output_tokens, adapter_name || '/' || model" + _PERIOD
        + (" AND agent_id = %(value)s" if field == "agent_id" else " AND procedure_id = %(value)s")
        + " ORDER BY id",
        {"first": first, "last": last, "value": value},
    )  # fmt: skip
    return [LinkedCall(*r) for r in rows.fetchall()]


def model_ran(conn: Connection, procedure_id: UUID) -> bool:
    """هل شُغّل نموذج لهذا الإجراء في أي يوم؟ الدالة نفسها يفرض بها ``migrations/0064``."""
    row = conn.execute("SELECT measurement.model_ran(identity.current_tenant(), %s)",
                       (procedure_id,)).fetchone()  # fmt: skip
    return row is not None and bool(row[0])


def unattributed(conn: Connection, first: date, last: date) -> Unattributed:
    row = conn.execute(
        "SELECT count(*) FILTER (WHERE agent_id IS NULL), count(*) FILTER (WHERE agent_id IS NOT"
        " NULL)" + _PERIOD + " AND procedure_id IS NULL",
        {"first": first, "last": last},
    ).fetchone()  # fmt: skip
    assert row is not None  # noqa: S101 - صف تجميع واحد دائماً
    return Unattributed(row[0], row[1])
