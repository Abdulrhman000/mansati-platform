"""منفذ تقرير المحفظة (C27، T-207): المسارات المعتمدة لكل إجراء وأرقام خطواتها."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.shared.tenancy import Connection
from app.zero_bureaucracy import record, triage_record
from app.zero_bureaucracy.triage import effective_paths
from app.zero_bureaucracy.view import frozen_baseline

FIGURES = ("processing_minutes", "waiting_minutes", "repetitions")


@dataclass(frozen=True)
class ApprovedStep:
    index: int
    """موضع الخطوة في مدخلات سجل الفرز، وهي مرتبة برقمها."""
    step_no: int
    title_ar: str | None
    path: str
    figures: Mapping[str, Mapping[str, Any]]
    decision_id: UUID


@dataclass(frozen=True)
class ApprovedWork:
    procedure_id: UUID
    title_ar: str | None
    version: int
    current: bool
    """المسارات على آخر خط أساس مجمّد."""
    record_id: UUID | None
    steps: tuple[ApprovedStep, ...]
    unapproved: tuple[tuple[UUID, int, str, str], ...] = ()
    """ما لم يُعتمد في آخر فرز: (القرار، رقم الخطوة، المسار، الحالة)."""


def approved_work(conn: Connection, tenant_id: UUID) -> dict[str, ApprovedWork]:
    """رمز الإجراء ← مساراته المعتمدة. ``conn`` داخل ``tenant_scope``، والمستدعي يصرّح للمستخدم."""
    out = {}
    for code, row in sorted(record.procedures(conn).items()):
        newest = frozen_baseline(conn, tenant_id, row.id)
        if newest is None:
            continue
        paths = effective_paths(conn, row.id)
        version = paths[0]["baseline_version"] if paths else newest["version"]
        base = frozen_baseline(conn, tenant_id, row.id, version) or newest
        order = sorted(s["step_no"] for s in base["steps"])
        by_no = {s["step_no"]: s for s in base["steps"]}
        steps = tuple(
            ApprovedStep(order.index(p["step_no"]), p["step_no"], by_no[p["step_no"]]["title_ar"],
                         p["path"], {m: by_no[p["step_no"]][m] for m in FIGURES},
                         UUID(p["decision_id"]))
            for p in sorted(paths, key=lambda p: p["step_no"])
        )  # fmt: skip
        out[code] = ApprovedWork(row.id, newest["title_ar"], version, version == newest["version"],
                                 UUID(paths[0]["decision_record_id"]) if paths else None,
                                 steps, _unapproved(conn, row.id))  # fmt: skip
    return out


def _unapproved(conn: Connection, procedure_id: UUID) -> tuple[tuple[UUID, int, str, str], ...]:
    run = triage_record.latest_runs(conn, procedure_id).get(procedure_id)
    found = [] if run is None else triage_record.decisions(conn, run.id)
    return tuple((d.id, d.step_no, d.path, d.status) for d in found if d.status != "approved")
