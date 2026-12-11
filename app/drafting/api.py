"""الواجهة العامة لسياق الصياغة: البوابة الحتمية والمدقق الرقمي (C7، T-109).

DS-05.R002، DS-05.R003، DS-01.R004، DS-10.R018. يستدعيها خط الصياغة (C6، T-111) بعد كل توليد
وبعد كل تحرير (``PATCH /drafts/{id}/text`` يعيد البوابات)، والتصدير (C8) قبل الإخراج.

``run_gates`` لا يكتب شيئاً ولا يغيّر حالة: يعيد الحالة التالية المقترحة لآلة الحالات
(``gate_failed`` أو ``provenance_failed`` أو ``awaiting_review``) والملاحظات والإسنادات بشكل عقد
``draft-section``. حدث التدقيق يكتبه المستدعي مع انتقال الحالة. لا ``approved`` من هنا أبداً:
أفضل حالة ``awaiting_review``، والاعتماد قرار بشري (CLAUDE.md §3.4).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal
from uuid import UUID

from app.drafting.text_gate.findings import Finding
from app.drafting.text_gate.gate import GateReport, default_gate
from app.drafting.text_gate.provenance import (
    EvidenceFacts,
    EvidenceLookup,
    NumberFinding,
    NumericAuditor,
    ProvenanceReport,
)
from app.shared.config import Setting

__all__ = [
    "EvidenceFacts",
    "EvidenceLookup",
    "GateOutcome",
    "GateReport",
    "ProvenanceReport",
    "check_text",
    "run_gates",
]

NextState = Literal["gate_failed", "provenance_failed", "awaiting_review"]
TG_REVIEW_RULES = "TG-005"
_MESSAGE_MAX = 500
_PC_MESSAGES = {
    "PC-001": "رقم بلا وسم إسناد إلى دليل معتمد",
    "PC-002": "وسم إسناد بمعرّف دليل غير صالح",
    "PC-003": "الدليل المُسنَد إليه غير موجود في هذا المستأجر",
    "PC-004": "الدليل المُسنَد إليه غير معتمد",
    "PC-005": "الدليل معتمد بلا قيم مهيكلة: طابِق الرقم بالدليل يدوياً",
    "PC-006": "قيمة الرقم لا تطابق قيم الدليل",
}


def _cut(message: str) -> str:
    return message if len(message) <= _MESSAGE_MAX else message[: _MESSAGE_MAX - 1] + "…"


def _gate_message(finding: Finding) -> str:
    return _cut(f"{finding.rule_id} ({finding.category}): «{finding.text}». "
                f"البديل المقترح: {finding.alternative or 'يُراجع في سياقه'}")  # fmt: skip


def _number_message(finding: NumberFinding) -> str:
    return _cut(f"{_PC_MESSAGES[finding.code]}: «{finding.text}»")


@dataclass(frozen=True)
class GateOutcome:
    text: GateReport
    provenance: ProvenanceReport

    @property
    def next_state(self) -> NextState:
        if self.text.blocked:
            return "gate_failed"
        if self.provenance.blocked:
            return "provenance_failed"
        return "awaiting_review"

    def gate_findings(self) -> list[dict[str, Any]]:
        """``draft-section.gate_findings``: ملاحظات البوابة ثم المدقق، ثم قواعد الحكم البشري."""
        items: list[dict[str, Any]] = [
            {"rule_id": f.code, "severity": f.severity, "message_ar": _gate_message(f),
             "offset": f.start} for f in self.text.findings
        ]  # fmt: skip
        items += [
            {"rule_id": f.code, "severity": f.severity, "message_ar": _number_message(f),
             "offset": f.start} for f in self.provenance.findings
        ]  # fmt: skip
        if self.text.review_rules:
            ids = "، ".join(self.text.review_rules)
            message = f"قواعد في الحزمة تحتاج حكماً بشرياً ({len(self.text.review_rules)}): {ids}"
            items.append(
                {"rule_id": TG_REVIEW_RULES, "severity": "warn",
                 "message_ar": _cut(message), "offset": None}
            )  # fmt: skip
        return items

    def citations(self) -> list[dict[str, Any]]:
        """``draft-section.citations``: لكل رقم ودليل مُسنَد إليه، ونتيجة المدقق."""
        return [
            {"number_text": c.number_text, "offset": c.offset,
             "evidence_item_id": str(c.evidence_item_id), "verified": c.verified}
            for c in self.provenance.citations
        ]  # fmt: skip


def check_text(text: str) -> GateReport:
    """البوابة الحتمية وحدها (عبارات الحزمة، والادعاءات المطلقة، والبنية)."""
    return default_gate().check(text)


def run_gates(
    tenant_id: UUID,
    text: str,
    lookup: EvidenceLookup,
    settings: dict[str, Setting] | None = None,
) -> GateOutcome:
    """البوابة الحتمية ثم المدقق الرقمي على النص نفسه، بأدلة المستأجر وحده."""
    auditor = NumericAuditor.from_defaults(lookup, settings)
    return GateOutcome(check_text(text), auditor.audit(tenant_id, text))
