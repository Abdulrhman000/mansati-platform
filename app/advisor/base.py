"""ما تشترك فيه خطوات الاستشاري (C23، T-115): الرفض والإعدادات والمنافذ."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol
from uuid import UUID

from app.agents.api import AgentRegistry
from app.evidence.api import EvidenceService
from app.gap_engine.api import GapService
from app.organization.api import OrgService
from app.policy.api import CapabilityDecision
from app.shared.config import Setting, load_defaults


class AdvisorRejected(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    """``kind``: ``invalid`` (422) أو ``conflict`` (409) أو ``forbidden`` (403)."""

    def __init__(self, code: str, message: str, kind: str = "conflict", **extra: Any) -> None:
        super().__init__(message)
        self.code, self.message, self.kind, self.extra = code, message, kind, extra


@dataclass(frozen=True)
class AdvisorSettings:
    min_spread: int
    """أقل عدد وحدات متأثرة أو بنود متكررة تُعد معه قضية."""
    max_findings: int
    """أقصى مقترحات من تشغيل مهارة واحد؛ وما زاد يُذكر عدده ولا يُحذف بصمت."""
    trend_periods: int

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> AdvisorSettings:
        s = load_defaults() if settings is None else settings
        return cls(int(s["advisor.issues.min_spread"].value),
                   int(s["advisor.skills.max_findings"].value),
                   int(s["gap_engine.effectiveness.periods"].value))  # fmt: skip


class CapabilityPort(Protocol):
    def capability_check(self, tenant_id: UUID, name: str) -> CapabilityDecision: ...


@dataclass(frozen=True)
class Ports:
    evidence: EvidenceService
    gaps: GapService
    org: OrgService
    agents: AgentRegistry
    capabilities: CapabilityPort
