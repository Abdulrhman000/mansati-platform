"""ربط سلسلة المؤشر بإجرائها (C31، T-205-cont؛ Q-331 البند 6، DS-07.R003): أي سلسلة تقيس زمن
المعاملة وأيها يعدّها. يعتمد الربط غير من سجله، بصلاحيتي القيد نفسيهما وعلى وحدة الإجراء."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

from app.evidence.api import kpi_series
from app.measurement import base, sources
from app.measurement import record as store
from app.measurement.base import (
    APPROVE,
    LOCK,
    MANAGE,
    READ,
    REJECTIONS,
    SERIES_EVENTS,
    Audited,
    RoiConflict,
    RoiInvalid,
    RoiNotFound,
    cited,
    require_units,
    require_wired,
)
from app.policy.api import Subject
from app.shared.tenancy import Connection, tenant_scope

RESOURCE = "roi_series"
ROLES = {"duration": "hours", "volume": "count"}
_SELECT = (
    "SELECT id, procedure_id, series_id, role, status, created_by, created_at, decided_at,"
    " note_ar, withdrawn_at, withdrawn_note_ar FROM measurement.series_links"
)


@dataclass(frozen=True)
class SeriesLink:
    id: UUID
    procedure_id: UUID
    series_id: UUID
    role: str
    status: str
    created_by: UUID
    created_at: datetime
    decided_at: datetime | None
    note_ar: str | None
    withdrawn_at: datetime | None
    withdrawn_note_ar: str | None

    def view(self) -> dict[str, Any]:
        def when(at: datetime | None) -> str | None:
            return None if at is None else at.isoformat()

        return {
            "id": str(self.id), "procedure_id": str(self.procedure_id),
            "series_id": str(self.series_id), "role": self.role, "status": self.status,
            "created_at": when(self.created_at), "decided_at": when(self.decided_at),
            "note_ar": self.note_ar, "withdrawn_at": when(self.withdrawn_at),
            "withdrawn_note_ar": self.withdrawn_note_ar,
        }  # fmt: skip


def _one(conn: Connection, link_id: UUID) -> SeriesLink | None:
    row = conn.execute(_SELECT + " WHERE id = %s", (link_id,)).fetchone()
    return None if row is None else SeriesLink(*row)


class SeriesLinks(Audited):
    def series(self, conn: Connection, subject: Subject, procedure_id: UUID) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            require_units(conn, subject, READ, sources.procedure_units(conn, subject, procedure_id))
            require_wired(SERIES_EVENTS)
            sources.latest_baseline(conn, subject, procedure_id)
            rows = conn.execute(_SELECT + " WHERE procedure_id = %s ORDER BY created_at, id",
                                (procedure_id,)).fetchall()  # fmt: skip
            return {"procedure_id": str(procedure_id), "items": [SeriesLink(*r).view()
                                                                 for r in rows]}  # fmt: skip

    def link_series(
        self, conn: Connection, subject: Subject, procedure_id: UUID, body: Mapping[str, Any],
        ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                units = sources.procedure_units(conn, subject, procedure_id)
                require_units(conn, subject, MANAGE, units)
                require_wired(SERIES_EVENTS)
                sources.latest_baseline(conn, subject, procedure_id)
                base.only(body, "series_id", "role")
                role, series_id = body.get("role"), base.uuid_field(body, "series_id")
                if not isinstance(role, str) or role not in ROLES:
                    raise RoiInvalid("role", "duration أو volume")
                self._fits(conn, subject, series_id, role)
                link_id = uuid4()
                conn.execute(
                    "INSERT INTO measurement.series_links (tenant_id, id, procedure_id, series_id,"
                    " role, created_by, created_at) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                    (subject.tenant_id, link_id, procedure_id, series_id, role, subject.user_id,
                     self._clock()),
                )  # fmt: skip
                return self._recorded(conn, subject, ip, base.SERIES_LINKED, link_id)
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, "series_link", RESOURCE, None, exc)
            raise

    def decide_series(
        self, conn: Connection, subject: Subject, link_id: UUID, body: Mapping[str, Any],
        status: str, ip: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        """``status``: ``approved`` أو ``rejected`` للمعلق، و ``withdrawn`` للمعتمد. السحب يوقف
        احتساب كل قيد بُني على الربط."""
        try:
            with tenant_scope(conn, subject.tenant_id):
                conn.execute(LOCK, (str(subject.tenant_id),))
                found = _one(conn, link_id)
                units = () if found is None else sources.procedure_units(
                    conn, subject, found.procedure_id)  # fmt: skip
                require_units(conn, subject, APPROVE, units, link_id,
                              None if found is None else found.created_by)  # fmt: skip
                require_wired(SERIES_EVENTS)
                if found is None:
                    raise RoiNotFound("لا ربط بهذا المعرّف")
                if found.status != ("approved" if status == "withdrawn" else "pending"):
                    raise RoiConflict("not_decidable", "حالة الربط لا تسمح بهذا القرار")
                base.only(body, "note_ar")
                note = base.note_field(body, needed=status != "approved")
                if status == "approved":
                    self._fits(conn, subject, found.series_id, found.role)
                prefix, column = ("decided", "note_ar")
                if status == "withdrawn":
                    prefix, column = ("withdrawn", "withdrawn_note_ar")
                conn.execute(
                    f"UPDATE measurement.series_links SET status = %s, {prefix}_by = %s,"  # noqa: S608
                    f" {prefix}_at = %s, {column} = %s WHERE id = %s",
                    (status, subject.user_id, self._clock(), note, link_id),
                )
                return self._recorded(conn, subject, ip, base.SERIES_DECIDED[status], link_id)
        except REJECTIONS as exc:
            self._refused(conn, subject, ip, f"series_{status}", RESOURCE, link_id, exc)
            raise

    @staticmethod
    def _fits(conn: Connection, subject: Subject, series_id: UUID, role: str) -> None:
        """سلسلة معتمدة يقرؤها الفاعل، بوحدة دورها، وليست لإجراء آخر."""
        found = kpi_series(conn, series_id)
        if found is None:
            raise RoiInvalid("series_id", "لا سلسلة مؤشر بهذا المعرّف")
        cited(conn, subject, found.evidence_item_ids)
        if found.unit != ROLES[role] or (
            role == "duration" and found.direction != "lower_is_better"
        ):
            raise RoiInvalid("series_id", sources.SERIES_AR)
        if store.linked(conn, [series_id]):
            raise RoiConflict("series_linked", "السلسلة مربوطة بإجراء؛ اسحب ربطها أولاً",
                              [f"series:{series_id}"])  # fmt: skip

    def _recorded(
        self, conn: Connection, subject: Subject, ip: str | None, event: str, link_id: UUID
    ) -> dict[str, Any]:
        found = _one(conn, link_id)
        assert found is not None  # noqa: S101 - كُتب تحت القفل نفسه
        self._audit(conn, subject, ip, event, RESOURCE, link_id,
                    {"procedure_id": str(found.procedure_id), "series_id": str(found.series_id),
                     "role": found.role})  # fmt: skip
        return found.view()
