"""قراءة سجل التدقيق لـ ``GET /audit`` (C10، T-020؛ DS-11.R013، DS-11.R003): صفحات بالمؤشر وحجب.

- **صفحات بالمؤشر (keyset):** الترتيب بـ ``seq`` وحده (فريد في سلسلة المستأجر)، والمؤشر آخر ``seq``
  في الصفحة؛ فالصفحة نفسها تعود بالأحداث نفسها مهما أُلحق بعدها، ولا تكرار ولا فجوة بين الصفحات.
- **المرشحات:** الإجراء، والفاعل (``actor.id`` ونوعه)، والمورد (نوعه ومعرّفه)، ومدى زمني نصف مفتوح
  ``[since, until)`` على ``occurred_at``.
- **الحجب بالحساسية:** الحقول الموسومة ``personal`` أو ``confidential`` في عقد ``audit-event``
  (والمتداخل يرث وسم أبيه، عقود البيانات README) تُستبدل بـ ``MASK`` ما لم يملك الفاعل
  ``audit.personal.read``. القيم التعدادية (``actor.type``) فئة لا هوية فتبقى. الحدث المحجوب لا
  تطابق تجزئته محتواه، فالتحقق من السلسلة بـ ``POST /audit/verify``
  أو بالتصدير الكامل لا بهذه القراءة.
- الاتصال داخل ``tenant_scope`` للمستأجر (RLS): لا يُرى حدث مستأجر آخر حتى لو طُلب.
"""

from __future__ import annotations

import copy
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from typing import Any, Literal
from uuid import UUID

from app.audit.log import Connection, _row_to_event
from app.shared.contracts import load_schema

MASK = "***"
MASKED_SENSITIVITIES = frozenset({"personal", "confidential"})
Order = Literal["asc", "desc"]
_COLUMNS = (
    "seq, id, tenant_id, occurred_at, actor, action, resource, outcome, details, prev_hash, hash"
)


@dataclass(frozen=True)
class AuditFilter:
    action: str | None = None
    actor_id: str | None = None
    actor_type: str | None = None
    resource_type: str | None = None
    resource_id: str | None = None
    since: datetime | None = None
    until: datetime | None = None


@dataclass(frozen=True)
class Page:
    items: list[dict[str, Any]]
    next_cursor: int | None
    masked: bool


def _walk(schema: Mapping[str, Any], path: tuple[str, ...], inherited: str | None) -> Iterator[
    tuple[str, ...]
]:  # fmt: skip
    for name, prop in schema.get("properties", {}).items():
        sensitivity = prop.get("x-sensitivity", inherited)
        here = (*path, name)
        if "properties" in prop:
            yield from _walk(prop, here, sensitivity)
        elif sensitivity in MASKED_SENSITIVITIES and "enum" not in prop:
            yield here


@cache
def masked_paths() -> tuple[tuple[str, ...], ...]:
    """مسارات الحقول المحجوبة من عقد ``audit-event`` نفسه، لا قائمة في الكود."""
    return tuple(_walk(load_schema("audit-event"), (), None))


def mask_event(event: Mapping[str, Any]) -> dict[str, Any]:
    """نسخة من الحدث بحقولها الحساسة ``MASK``؛ الحقل الغائب أو ``null`` يبقى كما هو."""
    out = copy.deepcopy(dict(event))
    for path in masked_paths():
        node: Any = out
        for key in path[:-1]:
            node = node.get(key) if isinstance(node, dict) else None
        if isinstance(node, dict) and node.get(path[-1]) is not None:
            node[path[-1]] = MASK
    return out


def list_events(
    conn: Connection,
    tenant_id: UUID,
    flt: AuditFilter,
    *,
    limit: int,
    cursor: int | None = None,
    order: Order = "desc",
    unmask: bool = False,
) -> Page:
    """صفحة من سلسلة المستأجر بعد ``cursor`` (حصرياً) بالترتيب المطلوب. ``conn`` في
    ``tenant_scope`` للمستأجر."""
    where: list[str] = ["tenant_id = %s"]
    params: list[object] = [tenant_id]
    for clause, value in (
        ("action = %s", flt.action),
        ("actor->>'id' = %s", flt.actor_id),
        ("actor->>'type' = %s", flt.actor_type),
        ("resource->>'type' = %s", flt.resource_type),
        ("resource->>'id' = %s", flt.resource_id),
        ("occurred_at >= %s", flt.since),
        ("occurred_at < %s", flt.until),
        ("seq < %s" if order == "desc" else "seq > %s", cursor),
    ):
        if value is not None:
            where.append(clause)
            params.append(value)
    direction = "DESC" if order == "desc" else "ASC"
    sql = (
        f"SELECT {_COLUMNS} FROM audit.events WHERE {' AND '.join(where)}"  # noqa: S608 - ثوابت
        f" ORDER BY seq {direction} LIMIT %s"
    )
    rows = conn.execute(sql, (*params, limit + 1)).fetchall()
    events = [_row_to_event(row) for row in rows[:limit]]
    next_cursor = int(events[-1]["seq"]) if len(rows) > limit else None  # type: ignore[call-overload]
    items = events if unmask else [mask_event(e) for e in events]
    return Page(items, next_cursor, not unmask)


def head(conn: Connection, tenant_id: UUID) -> tuple[int, str] | None:
    """رأس سلسلة المستأجر ``(seq, hash)``، أو ``None`` إن كانت فارغة."""
    row = conn.execute(
        "SELECT seq, hash FROM audit.events WHERE tenant_id = %s ORDER BY seq DESC LIMIT 1",
        (tenant_id,),
    ).fetchone()
    return None if row is None else (int(row[0]), str(row[1]))
