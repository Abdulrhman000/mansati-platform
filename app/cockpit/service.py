"""غرفة القيادة نموذج قراءة (C30، T-211؛ DS-08): كل قسم من خدمة سياقه بصلاحية القارئ، بلا جدول ولا
كتابة ولا حساب خارج المحركات."""

from __future__ import annotations

from collections.abc import Callable, Collection
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.cockpit import atlas, cards, whatif
from app.cockpit.base import NOT_READY, CockpitConflict, CockpitInvalid, Ports, section
from app.cockpit.inbox import inbox
from app.engines.api import EngineHub, v1_hub
from app.evidence.api import EvidenceInvalid, period_bounds
from app.framework.api import FrameworkNotFound, PublishedFramework, published_frameworks
from app.identity.api import local_day
from app.policy.api import Resource, Subject, require
from app.shared.tenancy import Connection, tenant_scope


class CockpitService:
    def __init__(
        self, ports: Ports, hub: EngineHub | None = None,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
    ) -> None:  # fmt: skip
        self.ports, self.hub, self._clock = ports, hub or v1_hub(clock=clock), clock

    def cards(
        self, conn: Connection, subject: Subject, period: str | None = None
    ) -> dict[str, Any]:
        """``period``: شهر أو ربع أو نصف أو سنة؛ والافتراضي السنة الحالية بتوقيت الجهة."""
        p = self.ports
        with tenant_scope(conn, subject.tenant_id):
            today = local_day(conn, subject.tenant_id, self._clock())
            period = period or f"{today.year:04d}"
            try:
                first, last = period_bounds(period)
            except EvidenceInvalid as exc:
                raise CockpitInvalid("invalid_period", exc.message) from None
            return {
                "period": period, "from": first.isoformat(), "to": last.isoformat(),
                "open": last >= today,
                "returns": section(
                    lambda: cards.returns(p.ledger, conn, subject, first, last),  # type: ignore[arg-type]
                    p.ledger),
                "readiness": section(lambda: {"frameworks": [
                    cards.readiness(p.gaps, conn, subject, fw)  # type: ignore[arg-type]
                    for fw in self._frameworks(conn, subject)]}, p.gaps),
            }  # fmt: skip

    def map(self, conn: Connection, subject: Subject) -> dict[str, Any]:
        p = self.ports
        with tenant_scope(conn, subject.tenant_id):
            seen = atlas.seen(conn, subject)
            gaps = section(lambda: atlas.gaps(p.gaps, conn, subject, seen,  # type: ignore[arg-type]
                                              self._frameworks(conn, subject)), p.gaps)  # fmt: skip
            agents = section(lambda: atlas.agents(p.agents, conn, subject, seen),  # type: ignore[arg-type]
                             p.agents)  # fmt: skip
            return {
                "units": atlas.units(seen, gaps, agents), "partial": seen.partial,
                "hidden_ar": atlas.HIDDEN if seen.partial else None,
                "states": [{"state": k, "label_ar": v} for k, v in atlas.STATES.items()],
                **{k: {n: v for n, v in s.items() if n != "by_unit"}
                   for k, s in (("gaps", gaps), ("agents", agents))},
            }  # fmt: skip

    def ripple(self, conn: Connection, subject: Subject, unit_id: UUID) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            seen = atlas.seen(conn, subject)
        return atlas.ripple(self.hub, _system(subject), seen, unit_id)

    def what_if_readiness(
        self, conn: Connection, subject: Subject, framework_id: UUID, chosen: Collection[UUID]
    ) -> dict[str, Any]:
        with tenant_scope(conn, subject.tenant_id):
            fw = next((f for f in self._frameworks(conn, subject) if f.id == framework_id), None)
            if fw is None:
                raise FrameworkNotFound("لا إطار منشوراً بهذا المعرّف")
            if self.ports.gaps is None:
                raise CockpitConflict("not_ready", NOT_READY)
            return whatif.readiness(self.ports.gaps, conn, subject, fw, chosen)

    def inbox(self, conn: Connection, subject: Subject) -> dict[str, Any]:
        return inbox(self.ports, conn, subject)

    @staticmethod
    def _frameworks(conn: Connection, subject: Subject) -> list[PublishedFramework]:
        require(subject, "framework.published.read", Resource("framework", subject.tenant_id))
        return published_frameworks(conn)


def _system(subject: Subject) -> Subject:
    return Subject.for_system(subject.tenant_id, subject.license_state)
