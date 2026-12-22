"""حالة المسودة المحسوبة وقت القراءة (C6): ما كُتب فيها، وإبطالها، وأعلام تغيّر أدلتها أو إطارها."""

from __future__ import annotations

from uuid import UUID

from app.drafting import record
from app.drafting.assess import Content, cited_evidence, digest, numbers_in
from app.drafting.base import Base
from app.drafting.record import ClaimRow, DraftRow
from app.framework.api import published
from app.shared.tenancy import Connection


class DraftState(Base):
    def _invalidated(self, tenant: UUID, row: DraftRow) -> bool:
        return row.invalidated_at is not None or self.ports.markets.market(tenant) != row.market

    @staticmethod
    def _written(conn: Connection, tenant: UUID, row: DraftRow) -> tuple[Content, list[ClaimRow]]:
        stored = record.content(conn, tenant, row.id)
        steps = tuple(stored["reasoning_steps"])
        content = Content(stored["text_ar"], stored["summary_ar"], steps)
        return content, record.claims(conn, tenant, row.id)

    @staticmethod
    def _gap_records(conn: Connection, tenant: UUID, row: DraftRow) -> set[UUID]:
        """سجلات قرار فجوات البند في لقطة المسودة: يجوز للنص أن يشير إليها."""
        return {UUID(g["decision_record_id"]) for g in record.context(conn, tenant, row.id)["gaps"]}

    def _flags(self, conn: Connection, tenant: UUID, row: DraftRow) -> list[str]:
        flags = []
        if row.evidence_digest is not None:
            content, claims = self._written(conn, tenant, row)
            cited, numbers = cited_evidence(content, claims), numbers_in(content, claims)
            if digest(self.ports.lookup, tenant, cited, numbers) != row.evidence_digest:
                flags.append("evidence_changed")
        if published(conn, row.framework_id)[0].version_id != row.framework_version_id:
            flags.append("framework_changed")
        return flags
