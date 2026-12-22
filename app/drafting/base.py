"""أساس خدمة الصياغة (C6، T-111): المنافذ والإعدادات والصلاحية والحجب خلف العقد والتدقيق."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol
from uuid import UUID

from app.audit.api import Actor, append
from app.commercial.api import LicenseState
from app.drafting.api import EvidenceLookup, TenantMarkets
from app.drafting.proof import drafting_hub, measured_improvement
from app.drafting.record import ClaimRow
from app.engines.api import EngineHub
from app.evidence.api import EvidenceService
from app.gap_engine.api import GapService
from app.policy.api import Resource, Subject
from app.shared.config import Setting, load_defaults
from app.shared.contracts import UnknownContractError, load_schema
from app.shared.tenancy import Connection

RESOURCE = "draft"
TASK_TYPE = "draft_subcriterion"
CLASSIFICATION = "confidential"
"""عناوين الأدلة ووصفها وقيمها ``confidential`` في عقودها، فلا يصل السياق إلى نموذج مستضاف
(CLAUDE.md §3.7)."""


class DraftingUnavailable(RuntimeError):
    """العامل بلا بوابة نماذج أو اتصال أو رخصة: المهمة تُعاد لاحقاً."""


class DraftConflict(Exception):  # noqa: N818 - اسم الحالة
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


class DraftInvalid(ValueError):  # noqa: N818 - رفض بقرار
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


class OrgReader(Protocol):
    """``OrgService.graph`` من سياق الهيكل: وحدات الجهة النشطة بمعرّفاتها."""

    def graph(self, conn: Connection, subject: Subject) -> dict[str, Any]: ...


class Gateway(Protocol):
    """``ModelGateway.generate``: الطريق الوحيد إلى النموذج."""

    def generate(
        self, task_type: str, messages: Sequence[Any], max_tokens: int,
        data_classification: Any, register: str | None, *, ctx: Any,
    ) -> Any: ...  # fmt: skip


class LicenseStates(Protocol):
    def state_for(self, tenant_id: UUID) -> LicenseState: ...


@dataclass(frozen=True)
class DraftSettings:
    max_tokens: int
    pending_retry_seconds: int
    trend_periods: int
    max_evidence: int
    critic_max_tokens: int
    critic_max_notes: int

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> DraftSettings:
        s = load_defaults() if settings is None else settings
        return cls(int(s["drafting.max_tokens"].value),
                   int(s["drafting.pending_retry_seconds"].value),
                   int(s["gap_engine.effectiveness.periods"].value),
                   int(s["evidence.context.max_items"].value),
                   int(s["drafting.critic.max_tokens"].value),
                   int(s["drafting.critic.max_notes"].value))  # fmt: skip


@dataclass(frozen=True)
class Ports:
    """ما يحقنه الإقلاع. ``gateway`` و ``connect`` و ``licences`` للعامل وحده."""

    evidence: EvidenceService
    lookup: EvidenceLookup
    markets: TenantMarkets
    org: OrgReader | None = None
    gaps: GapService | None = None
    gateway: Gateway | None = None
    connect: Callable[[], Connection] | None = None
    licences: LicenseStates | None = None


def audit_wired(action: str) -> bool:
    return action in load_schema("audit-event")["properties"]["action"]["enum"]


def wired() -> bool:
    """هل ضُم ``claim`` و ``draft-section`` 1.3.0؟"""
    try:
        load_schema("claim")
    except UnknownContractError:
        return False
    return {"register", "sentences", "invalidated"} <= set(
        load_schema("draft-section")["properties"]
    )


def _utcnow() -> datetime:
    return datetime.now(UTC)


class Base:
    def __init__(
        self, ports: Ports, settings: DraftSettings, *, hub: EngineHub | None = None,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:  # fmt: skip
        self.ports, self.settings, self._clock = ports, settings, clock
        self.hub = hub or drafting_hub(clock)

    @staticmethod
    def _contracts() -> None:
        if not wired():
            raise DraftConflict("contract_pending", "عقود الصياغة وسجل الادعاء بانتظار الاعتماد")

    @staticmethod
    def _resource(subject: Subject, key: str | None, draft_id: UUID | None = None) -> Resource:
        return Resource(RESOURCE, subject.tenant_id, None if draft_id is None else str(draft_id),
                        criterion_id=key)  # fmt: skip

    def _improved(
        self, conn: Connection, system: Subject, claims: Sequence[ClaimRow]
    ) -> frozenset[UUID]:
        """الادعاءات التي أثبت سجل قرارها تحسناً مقيساً (Q-297): من السجل نفسه عند أول فحص والتحرير
        والاعتماد، فلا نسخة ثانية تختلف عنه. سجل محرك أو ادعاء آخر: لا."""
        records = [(c, self.hub.get(conn, system, c.decision_record_id)) for c in claims]
        return frozenset(
            c.id for c, r in records
            if r.engine_id == "claim.proof" and r.output["claim_key"] == str(c.id)
            and measured_improvement(r.output)
        )  # fmt: skip

    def _audit(
        self, conn: Connection, tenant_id: UUID, actor: Actor, action: str, draft_id: UUID | None,
        details: Mapping[str, object], outcome: Any = "success",
    ) -> None:  # fmt: skip
        if audit_wired(action):
            append(conn, tenant_id=tenant_id, actor=actor, action=action, resource_type=RESOURCE,
                   resource_id=None if draft_id is None else str(draft_id), outcome=outcome,
                   details=details, now=self._clock())  # fmt: skip


def user(subject: Subject, ip: str | None) -> Actor:
    return Actor(type="user", id=str(subject.user_id), ip=ip)
