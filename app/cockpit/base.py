"""ما تشترك فيه أقسام غرفة القيادة (C30، T-211): المنافذ، والرقم بمصدره، والقسم الغائب بسببه."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from app.advisor.api import AdvisorRejected, AdvisorService
from app.agents.api import AgentRegistry
from app.evidence.api import EvidenceConflict, EvidenceService
from app.gap_engine.api import GapConflict, GapService
from app.maturity.api import MaturityConflict, MaturityService
from app.measurement.api import LedgerService, RoiConflict
from app.policy.api import PermissionDenied
from app.register.api import MatrixConflict
from app.studio.api import StudioRejected, StudioService
from app.zero_bureaucracy.api import ZbConflict

NOT_PERMITTED = "ليس في صلاحيتك أو نطاقك، فلا يُعرض هنا"
NOT_READY = "الخدمة غير مهيأة في هذا التثبيت"
CONFLICTS = (AdvisorRejected, EvidenceConflict, GapConflict, MatrixConflict, MaturityConflict,
             RoiConflict, StudioRejected, ZbConflict)  # fmt: skip


class CockpitInvalid(ValueError):  # noqa: N818 - اسم الحالة
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code, self.message = code, message


class CockpitConflict(CockpitInvalid):
    """الطلب صحيح ولا يُحسب الآن: الحال أو نطاق القارئ لا يسمح."""


@dataclass(frozen=True)
class Ports:
    """خدمات السياقات المالكة كما هي، بصلاحياتها. ما لا يصدّره سياقه نوعه ``Any`` ويمرره ``main``."""

    ledger: LedgerService | None = None
    gaps: GapService | None = None
    agents: AgentRegistry | None = None
    evidence: EvidenceService | None = None
    advisor: AdvisorService | None = None
    maturity: MaturityService | None = None
    studio: StudioService | None = None
    drafting: Any = None
    triage: Any = None
    maturity_policy: Any = None
    rnd_policy: Any = None
    register: Any = None
    knowledge: Any = None
    holders: Any = None
    frameworks: Any = None
    siem: Any = None
    retention: Any = None
    tenant_exit: Any = None


def section(read: Callable[[], dict[str, Any]], ready: object = True) -> dict[str, Any]:
    """القسم بما فيه، أو غائباً بسببه: قسم لا يُقرأ لا يُسقط غيره، ولا يظهر صفراً."""
    if ready is None:
        return {"available": False, "reason_ar": NOT_READY}
    try:
        return {"available": True, "reason_ar": None, **read()}
    except PermissionDenied as exc:
        state = exc.decision.license_state
        return {"available": False,
                "reason_ar": NOT_PERMITTED if state is None else exc.decision.reason}  # fmt: skip
    except CONFLICTS as exc:
        return {"available": False, "reason_ar": exc.message}


def figure(
    key: str, label: str, value: Any, unit: str, basis: str, basis_ar: str, *,
    reason: str | None = None, entries: Sequence[str] = (), record: dict[str, Any] | None = None,
    evidence: Sequence[str] = (),
) -> dict[str, Any]:  # fmt: skip
    """رقم وما يثبته: قيود الدفتر، أو سجل القرار. بلا مصدر محتسب ``null`` بسببه."""
    if value is None and reason is None or value is not None and not entries and record is None:
        raise ValueError(f"رقم بلا مصدر ولا سبب: {key}")
    return {"key": key, "label_ar": label, "value": None if value is None else str(value),
            "unit_ar": unit, "basis": basis, "basis_ar": basis_ar,
            "reason_ar": reason if value is None else None, "entry_ids": list(entries),
            "record": record, "evidence_item_ids": sorted(set(evidence))}  # fmt: skip
