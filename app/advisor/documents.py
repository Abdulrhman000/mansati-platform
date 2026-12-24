"""وثيقة ``proposal`` 1.0.0 (مقترح T-115؛ C23، DS-03.R018) والسجل المقترح.

``wired`` يحجب الاستشاري كله حتى يضم المعماري العقد وإجراءات التدقيق
(``.pr/phase-a-advisor-contracts.md``).

**البيانات الشخصية:** هوية من قرر ``***`` لغير صاحب القرار ومن لا يملك ``org.personal.read``. من طلب
تشغيل المهارة لا يظهر في الوثيقة.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any
from uuid import UUID

from app.advisor.record import Decision, Proposal
from app.advisor.texts import AWAITING_REVIEW, SUGGESTED_PLACE, VERSION_NOTES, action, title
from app.register.api import choose
from app.shared.contracts import UnknownContractError, load_schema, validate

CONTRACT = "proposal"
MASK = "***"
ACTIONS = frozenset(
    {"advisor.proposals_raised", "advisor.proposal_decided", "advisor.skill_run"}
)  # fmt: skip
_FIELD = "framework_change"
DOCUMENT_TYPE = "early_warning_report"
AUDIENCE = {"micro": "department_head", "macro": "top_leadership"}
"""قارئ المقترح بعدسته: مدير الوحدة لما يخصها، والقيادة العليا لما يعبر الوحدات [افتراض]."""


def wired() -> bool:
    try:
        load_schema(CONTRACT)
    except UnknownContractError:
        return False
    return set(load_schema("audit-event")["properties"]["action"]["enum"]) >= ACTIONS


def wired_versions() -> bool:
    """إغلاق مقترح بند محذوف وعلامة البند المتغير: ``proposal`` 1.1.0 (T-209-cont)."""
    actions = load_schema("audit-event")["properties"]["action"]["enum"]
    return "advisor.proposals_closed" in actions and _FIELD in load_schema(CONTRACT)["properties"]


def _framework_change(p: Proposal, changed_in: int | None) -> dict[str, Any] | None:
    state, number = ("removed", p.closed_version_no) if p.closed_reason else (
        "changed", changed_in)  # fmt: skip
    if number is None:
        return None
    return {"state": state, "version_no": number, "note_ar": VERSION_NOTES[state]}


def register_for(lens: str) -> tuple[str, str]:
    """(السجل، الموقف) من مصفوفة C26؛ لا سجل يُخترع هنا."""
    choice = choose(DOCUMENT_TYPE, audience_level=AUDIENCE[lens])
    return choice.register, choice.situation


def stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _text(value: UUID | None) -> str | None:
    return None if value is None else str(value)


def view(
    tenant_id: UUID, p: Proposal, decisions: Sequence[Decision], *, present: bool | None,
    reader: UUID, unmask: bool, changed_in: int | None = None,
) -> dict[str, Any]:  # fmt: skip
    document = {
        "id": str(p.id), "tenant_id": str(tenant_id), "kind": p.kind, "code": p.code,
        "skill_id": p.skill_id, "lens": p.lens, "status": p.status,
        "title_ar": title(p.kind, p.code),
        "action_ar": AWAITING_REVIEW if p.detail.get("suspended") else
        SUGGESTED_PLACE if p.detail.get("suggested") else action(p.code),
        "subject_id": str(p.subject_id), "framework_id": _text(p.framework_id),
        "criterion_key": p.criterion_key, "node_code": p.node_code, "unit_id": _text(p.unit_id),
        "severity": p.severity, "previous_severity": p.detail.get("previous_severity"),
        "reason": p.detail.get("reason"), "period": p.detail.get("period"),
        "sources": p.detail.get("sources", []), "facts": p.detail.get("facts", []),
        "evidence_item_ids": [str(i) for i in p.evidence_item_ids],
        "decision_record_id": str(p.decision_record_id), "engine_id": p.engine_id,
        "engine_version": p.engine_version, "suggested_register": p.suggested_register,
        "situation": p.situation, "llm_assisted": False, "requires_human_approval": True,
        "still_observed": present, "supersedes": _text(p.supersedes),
        "superseded_by": _text(p.superseded_by), "created_at": stamp(p.created_at),
        "updated_at": stamp(p.updated_at),
        "decisions": [
            {"decision": d.decision, "reason": d.reason, "decided_at": stamp(d.decided_at),
             "decided_by": str(d.decided_by) if unmask or d.decided_by == reader else MASK}
            for d in decisions],
    }  # fmt: skip
    if wired_versions():
        document[_FIELD] = _framework_change(p, changed_in)
    validate(CONTRACT, document)
    return document
