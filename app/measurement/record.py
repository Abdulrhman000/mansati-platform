"""حفظ المراجع وروابط الأدلة والقيود تحت RLS (C31، T-205؛ migrations/0056). على اتصال المستدعي
داخل ``tenant_scope``. ثبات القيد يحميه محفز القاعدة أيضاً."""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from psycopg.types.json import Jsonb

from app.policy.api import Operation
from app.shared.tenancy import Connection


@dataclass(frozen=True)
class Reference:
    id: UUID
    kind: str
    key: str
    name_ar: str
    value: Decimal
    currency: str
    tolerance: Decimal | None
    source_ar: str
    evidence_item_id: UUID
    effective_from: date
    status: str
    created_by: UUID
    created_at: datetime
    decided_at: datetime | None
    note_ar: str | None
    output_value: Decimal | None = None
    """سعر مليون توكن مخرجة؛ لسعر النموذج وحده."""


@dataclass(frozen=True)
class RoiEntry:
    id: UUID
    kind: str
    request: Mapping[str, Any]
    unit_ids: tuple[UUID, ...]
    procedure_id: UUID | None
    baseline_version: int | None
    reference_id: UUID | None
    from_date: date
    to_date: date
    amount: Decimal | None
    """``None`` لوفر بالساعات وحدها، قبل تكلفة الساعة."""
    low: Decimal | None
    high: Decimal | None
    hours_saved: Decimal | None
    currency: str | None
    evidence_item_ids: tuple[UUID, ...]
    decision_record_id: UUID
    status: str
    created_by: UUID
    created_at: datetime
    decided_at: datetime | None
    note_ar: str | None
    withdrawn_at: datetime | None
    withdrawn_note_ar: str | None
    confidence: str | None = None
    source_entry_id: UUID | None = None
    attribution_record_id: UUID | None = None


_REFERENCE = (
    "SELECT id, kind, key, name_ar, value, currency, tolerance, source_ar, evidence_item_id,"
    " effective_from, status, created_by, created_at, decided_at, note_ar,"
    " output_value FROM measurement.reference_values"
)
_ENTRY = (
    "SELECT id, kind, request, unit_ids, procedure_id, baseline_version, reference_id, from_date,"
    " to_date, amount, low, high, hours_saved, currency, evidence_item_ids, decision_record_id,"
    " status, created_by, created_at, decided_at, note_ar, withdrawn_at, withdrawn_note_ar,"
    " confidence, source_entry_id, attribution_record_id FROM measurement.roi_entries"
)


# --- المراجع ---


def references(conn: Connection) -> list[Reference]:
    rows = conn.execute(_REFERENCE + " ORDER BY kind, key, effective_from, created_at, id")
    return [Reference(*r) for r in rows.fetchall()]


def reference(conn: Connection, reference_id: UUID) -> Reference | None:
    row = conn.execute(_REFERENCE + " WHERE id = %s", (reference_id,)).fetchone()
    return None if row is None else Reference(*row)


def effective(conn: Connection, kind: str, key: str, on: date) -> Reference | None:
    """المعتمد الساري يوم ``on``؛ ولتاريخ السريان نفسه آخر ما اعتُمد."""
    row = conn.execute(
        _REFERENCE + " WHERE kind = %s AND key = %s AND status = 'approved'"
        " AND effective_from <= %s ORDER BY effective_from DESC, decided_seq DESC LIMIT 1",
        (kind, key, on),
    ).fetchone()
    return None if row is None else Reference(*row)


def insert_reference(conn: Connection, tenant_id: UUID, r: Reference) -> None:
    conn.execute(
        "INSERT INTO measurement.reference_values (tenant_id, id, kind, key, name_ar, value,"
        " currency, tolerance, source_ar, evidence_item_id, effective_from, created_by, created_at,"
        " output_value) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (tenant_id, r.id, r.kind, r.key, r.name_ar, r.value, r.currency, r.tolerance, r.source_ar,
         r.evidence_item_id, r.effective_from, r.created_by, r.created_at, r.output_value),
    )  # fmt: skip


def decide_reference(
    conn: Connection, reference_id: UUID, status: str, by: UUID, now: datetime, note: str | None
) -> None:
    conn.execute(
        "UPDATE measurement.reference_values SET status = %s, decided_by = %s, decided_at = %s,"
        " note_ar = %s WHERE id = %s", (status, by, now, note, reference_id)
    )  # fmt: skip


# --- أدلة أرقام خط الأساس ---


def link_figures(
    conn: Connection, tenant_id: UUID, by: UUID, now: datetime, procedure_id: UUID, version: int,
    links: Iterable[tuple[int, str, UUID]],
) -> None:  # fmt: skip
    for step_no, metric, evidence_id in links:
        conn.execute(
            "INSERT INTO measurement.figure_evidence (tenant_id, procedure_id, version, step_no,"
            " metric, evidence_item_id, linked_by, linked_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
            (tenant_id, procedure_id, version, step_no, metric, evidence_id, by, now),
        )


def figure_links(conn: Connection, procedure_id: UUID, version: int) -> dict[tuple[int, str], UUID]:
    rows = conn.execute(
        "SELECT DISTINCT ON (step_no, metric) step_no, metric, evidence_item_id"
        " FROM measurement.figure_evidence WHERE procedure_id = %s AND version = %s"
        " ORDER BY step_no, metric, seq DESC", (procedure_id, version)
    )  # fmt: skip
    return {(r[0], r[1]): r[2] for r in rows.fetchall()}


def linked(conn: Connection, series: Collection[UUID]) -> set[tuple[UUID, UUID, str]]:
    """(الإجراء، السلسلة، الدور) للربط المعتمد الآن من ``series``."""
    rows = conn.execute(
        "SELECT procedure_id, series_id, role FROM measurement.series_links"
        " WHERE status = 'approved' AND series_id = ANY(%s)", (list(series),)
    )  # fmt: skip
    return {(r[0], r[1], r[2]) for r in rows.fetchall()}


# --- القيود ---


def _entry(row: tuple[Any, ...]) -> RoiEntry:
    values = list(row)
    values[3], values[14] = tuple(row[3]), tuple(row[14])
    return RoiEntry(*values)


def entries(conn: Connection) -> list[RoiEntry]:
    rows = conn.execute(_ENTRY + " ORDER BY created_at DESC, id").fetchall()
    return [_entry(r) for r in rows]


def entry(conn: Connection, entry_id: UUID) -> RoiEntry | None:
    row = conn.execute(_ENTRY + " WHERE id = %s", (entry_id,)).fetchone()
    return None if row is None else _entry(row)


def insert_entry(
    conn: Connection, tenant_id: UUID, e: RoiEntry, claims: Iterable[Operation]
) -> None:
    conn.execute(
        "INSERT INTO measurement.roi_entries (tenant_id, id, kind, request, unit_ids, procedure_id,"
        " baseline_version, reference_id, from_date, to_date, amount, low, high, hours_saved,"
        " currency, evidence_item_ids, decision_record_id, created_by, created_at,"
        " confidence, source_entry_id, attribution_record_id)"
        " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        (tenant_id, e.id, e.kind, Jsonb(dict(e.request)), list(e.unit_ids), e.procedure_id,
         e.baseline_version, e.reference_id, e.from_date, e.to_date, e.amount, e.low, e.high,
         e.hours_saved, e.currency, list(e.evidence_item_ids), e.decision_record_id, e.created_by,
         e.created_at, e.confidence, e.source_entry_id, e.attribution_record_id),
    )  # fmt: skip
    for c in claims:
        conn.execute(
            "INSERT INTO measurement.roi_claims (tenant_id, entry_id, operation, from_date,"
            " to_date) VALUES (%s,%s,%s,%s,%s)", (tenant_id, e.id, c.key, c.first, c.last)
        )  # fmt: skip


def decide_entry(
    conn: Connection, entry_id: UUID, status: str, by: UUID, now: datetime, note: str | None
) -> None:
    conn.execute(
        "UPDATE measurement.roi_entries SET status = %s, decided_by = %s, decided_at = %s,"
        " note_ar = %s WHERE id = %s", (status, by, now, note, entry_id)
    )  # fmt: skip


def withdraw_entry(conn: Connection, entry_id: UUID, by: UUID, now: datetime, note: str) -> None:
    conn.execute(
        "UPDATE measurement.roi_entries SET status = 'withdrawn', withdrawn_by = %s,"
        " withdrawn_at = %s, withdrawn_note_ar = %s WHERE id = %s", (by, now, note, entry_id)
    )  # fmt: skip


def counted_claims(conn: Connection, keys: Collection[str]) -> list[Operation]:
    """عمليات القيود المعتمدة بهذه المفاتيح. القيد الموقوف دليله يبقى محجوزاً حتى يُسحب."""
    rows = conn.execute(
        "SELECT c.operation, c.from_date, c.to_date FROM measurement.roi_claims c"
        " JOIN measurement.roi_entries e ON e.id = c.entry_id WHERE e.status = 'approved'"
        " AND c.operation = ANY(%s) ORDER BY 1, 2, 3", (list(keys),)
    )  # fmt: skip
    return [Operation(*r) for r in rows.fetchall()]
