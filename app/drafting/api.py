"""الواجهة العامة لسياق الصياغة: البوابة الحتمية والمدقق الرقمي (C7، T-109).

DS-05.R002، DS-05.R003، DS-01.R004، DS-10.R018. يستدعيها خط الصياغة (C6، T-111) بعد كل توليد
وبعد كل تحرير (``PATCH /drafts/{id}/text`` يعيد البوابات)، والتصدير (C8) قبل الإخراج.

``run_gates`` لا يكتب شيئاً ولا يغيّر حالة: يعيد الحالة التالية المقترحة لآلة الحالات
(``gate_failed`` أو ``provenance_failed`` أو ``awaiting_review``) والملاحظات والإسنادات بشكل عقد
``draft-section``. حدث التدقيق يكتبه المستدعي مع انتقال الحالة. لا ``approved`` من هنا أبداً:
أفضل حالة ``awaiting_review``، والاعتماد قرار بشري (CLAUDE.md §3.4).

**T-109-cont:** الملاحظات بحقول ``draft-section`` 1.1.0 (``pack_rule_id`` و ``category`` و
``end_offset`` و ``alternative_ar`` و ``needs_review``، و ``review_rule_ids`` في أعلى المسودة)
بدل حشوها في ``message_ar``.

**T-109-cont2 (Q-242):** سوق المستأجر (``ae`` أو ``sa``) تقرؤه البوابة من **إعداد المستأجر**
``market`` عبر منفذ ``TenantMarkets`` (يقدّمه ``app.identity.api``)، ولا يمرره المستدعي: لا معامل
سوق في هذه الواجهة. مستأجر بلا سوق مضبوط ← ``MarketNotSet`` (فشل مغلق، لا سوق مفترض). والمسودة
تحمل ``market`` و ``ruleset_version`` اللذين فُحصت بهما (``draft_fields``، ``draft-section`` 1.2.0
المقترح، خلف العقد).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any, Literal, Protocol
from uuid import UUID

from app.drafting.record import DraftNotFound
from app.drafting.text_gate.findings import Finding
from app.drafting.text_gate.gate import GateReport, default_gate
from app.drafting.text_gate.numbers import MARKER, NumberToken, find_numbers
from app.drafting.text_gate.numeric_names import load_names
from app.drafting.text_gate.provenance import (
    PC_IN_WORDS,
    EvidenceFacts,
    EvidenceLookup,
    NumberFinding,
    NumericAuditor,
    ProvenanceReport,
)
from app.drafting.text_gate.ruleset import MARKETS, Market
from app.shared.config import Setting
from app.shared.contracts import load_schema

__all__ = [
    "DraftNotFound",
    "EvidenceFacts",
    "EvidenceLookup",
    "GateOutcome",
    "GateReport",
    "MARKER",
    "MARKETS",
    "Market",
    "MarketNotSet",
    "ProvenanceReport",
    "NOT_USABLE",
    "NumberToken",
    "NumericAuditor",
    "TenantMarkets",
    "check_text",
    "engine_versions",
    "PC_IN_WORDS",
    "find_numbers",
    "number_reason",
    "run_gates",
    "tenant_market",
]

DRAFT_CONTRACT = "draft-section"
DRAFT_FIELDS = ("market", "ruleset_version")  # draft-section 1.2.0 المقترح
NextState = Literal["gate_failed", "provenance_failed", "awaiting_review"]
TG_REVIEW_RULES = "TG-005"
_MESSAGE_MAX = 500
_PACK_RULE = re.compile(r"[A-R]\d{2}")  # بنود الحزمة في العقد؛ ABS والبنية ليست منها
_PACK_CATEGORY = re.compile(r"[A-R]")
_TG_MESSAGES = {
    "TG-001": "عبارة محظورة في حزمة الأسلوب",
    "TG-002": "عبارة تُراجع في سياقها وفق حزمة الأسلوب",
    "TG-003": "مطابقة جزئية لعبارة في حزمة الأسلوب: تُراجع",
    "TG-004": "عبارة من حزمة الأسلوب داخل اقتباس: يؤكد المراجع أنه اقتباس حرفي",
    "TG-006": "مقابل يُتجنب في المسرد الموحد",
    "TG-010": "ادعاء مطلق",
    "TG-020": "قوس بلا نظير",
    "TG-060": "عبارة آلية",
    "TG-061": "عبارة آلية تُراجع في سياقها",
    "TG-062": "إيقاع رتيب",
    "TG-063": "بدايات متكررة",
    "TG-064": "بنود جامدة",
    "TG-021": "محرف تحكم في الاتجاه داخل النص",
    "TG-022": "محرف خفي أو تالف داخل النص",
}
_PC_MESSAGES = {
    "PC-001": "رقم بلا وسم إسناد إلى دليل معتمد",
    "PC-002": "وسم إسناد بمعرّف دليل غير صالح",
    "PC-003": "الدليل المُسنَد إليه غير موجود في هذا المستأجر",
    "PC-004": "الدليل المُسنَد إليه غير معتمد",
    "PC-005": "الدليل معتمد بلا قيم مهيكلة: طابِق الرقم بالدليل يدوياً",
    "PC-006": "قيمة الرقم لا تطابق قيم الدليل",
    "PC-007": "عدد مكتوب بالحروف: تأكد من مصدره، أو اكتبه رقماً وأسنده إلى دليله",
}

NOT_USABLE = {
    "suspended": "الدليل المُسنَد إليه موقوف حتى يُراجع: تغيّر نص بنده في الإطار",
    "superseded": "حل بديل محل الدليل المُسنَد إليه",
    "disputed": "الرقم محل تعارض بين مصدرين معتمدين، ولا يُستخدم قبل أن يحسمه مراجع يغطي نطاقهما"
    " ولم يقدّم أياً منهما",
    "not_adopted": "حُسم التعارض لصالح مصدر آخر، فهذا الرقم لا يُستخدم",
}
"""PC-004 بسبب الدليل المعتمد الذي لا يُسند إليه: كل حالة برسالتها."""


class TenantMarkets(Protocol):
    """سوق المستأجر من إعداده (Q-242)؛ ``app.identity.api.TenantMarkets`` ينفذه."""

    def market(self, tenant_id: UUID) -> str | None:
        """``ae`` أو ``sa``، أو ``None`` إن لم يُضبط بعد."""
        ...


class MarketNotSet(LookupError):
    """المستأجر بلا سوق مضبوط: البوابة لا تعمل له ولا تفترض سوقاً (Q-242)."""


def tenant_market(markets: TenantMarkets, tenant_id: UUID) -> Market:
    """سوق المستأجر من إعداده، أو ``MarketNotSet``."""
    market = markets.market(tenant_id)
    if market not in MARKETS:
        raise MarketNotSet(
            "سوق المستأجر غير مضبوط في إعداداته؛ يضبطه مدير النظام (ae أو sa) قبل فحص أي نص"
        )
    return market


def _contract_has(field_name: str) -> bool:
    """لا يُكتب في المسودة حقل خارج عقدها (``additionalProperties: false``)."""
    return field_name in load_schema(DRAFT_CONTRACT)["properties"]


def _cut(message: str) -> str:
    return message if len(message) <= _MESSAGE_MAX else message[: _MESSAGE_MAX - 1] + "…"


def _gate_message(finding: Finding) -> str:
    term = f" ({finding.term_en})" if finding.term_en else ""
    reason = f" ({finding.reason})" if finding.reason else ""
    return _cut(f"{_TG_MESSAGES[finding.code]}{term}{reason}: «{finding.text}»")


def _pack(value: str, pattern: re.Pattern[str] = _PACK_RULE) -> str | None:
    return value if pattern.fullmatch(value) else None


def _gate_item(finding: Finding) -> dict[str, Any]:
    return {
        "rule_id": finding.code, "severity": finding.severity,
        "message_ar": _gate_message(finding), "offset": finding.start,
        "end_offset": finding.end, "pack_rule_id": _pack(finding.rule_id),
        "category": _pack(finding.category, _PACK_CATEGORY),
        "alternative_ar": _cut(finding.alternative) if finding.alternative else None,
        "needs_review": finding.needs_review,
    }  # fmt: skip


def number_reason(finding: NumberFinding) -> str:
    """سبب رفض الرقم بلا الرقم نفسه: لمن يذكر النقص ولا يعرض القيمة (بطاقة التبرير، T-206)."""
    return NOT_USABLE.get(finding.status or "", _PC_MESSAGES[finding.code])


def _number_message(finding: NumberFinding) -> str:
    return _cut(f"{number_reason(finding)}: «{finding.text}»")


@dataclass(frozen=True)
class GateOutcome:
    text: GateReport
    provenance: ProvenanceReport
    names_version: int | None = None  # قائمة الأسماء ذات الأرقام التي استعملها المدقق

    @property
    def market(self) -> Market:
        return self.text.market

    @property
    def ruleset_version(self) -> str:
        """إصدار القواعد التي فُحص بها النص: الحزمة والادعاءات المطلقة وقائمة الأسماء."""
        names = "" if self.names_version is None else f"+names-v{self.names_version}"
        return f"{self.text.ruleset_version}{names}"

    def draft_fields(self) -> dict[str, Any]:
        """``draft-section.market`` و ``ruleset_version`` بقدر ما يضمه العقد (1.2.0 المقترح)."""
        values = {"market": self.market, "ruleset_version": self.ruleset_version}
        return {name: values[name] for name in DRAFT_FIELDS if _contract_has(name)}

    @property
    def next_state(self) -> NextState:
        if self.text.blocked:
            return "gate_failed"
        if self.provenance.blocked:
            return "provenance_failed"
        return "awaiting_review"

    def gate_findings(self) -> list[dict[str, Any]]:
        """``draft-section.gate_findings``: ملاحظات البوابة ثم المدقق، ثم قواعد الحكم البشري."""
        items = [_gate_item(f) for f in self.text.findings]
        items += [
            {"rule_id": f.code, "severity": f.severity, "message_ar": _number_message(f),
             "offset": f.start, "end_offset": f.end, "pack_rule_id": None, "category": None,
             "alternative_ar": None, "needs_review": f.needs_review}
            for f in self.provenance.findings
        ]  # fmt: skip
        if self.text.review_rules:
            message = (f"{len(self.text.review_rules)} بنداً في حزمة الأسلوب بلا مفتاح بحث تحتاج "
                       "حكماً بشرياً في كل تقرير؛ رموزها في review_rule_ids")  # fmt: skip
            items.append(
                {"rule_id": TG_REVIEW_RULES, "severity": "warn", "message_ar": message,
                 "offset": None, "end_offset": None, "pack_rule_id": None, "category": None,
                 "alternative_ar": None, "needs_review": True}
            )  # fmt: skip
        return items

    def review_rule_ids(self) -> list[str]:
        """``draft-section.review_rule_ids``: بنود الحزمة بلا مفتاح بحث في سوق المستأجر."""
        return list(self.text.review_rules)

    def citations(self) -> list[dict[str, Any]]:
        """``draft-section.citations``: لكل رقم ودليل مُسنَد إليه، ونتيجة المدقق."""
        return [
            {"number_text": c.number_text, "offset": c.offset,
             "evidence_item_id": str(c.evidence_item_id), "verified": c.verified}
            for c in self.provenance.citations
        ]  # fmt: skip


def check_text(tenant_id: UUID, text: str, markets: TenantMarkets) -> GateReport:
    """البوابة الحتمية وحدها (عبارات الحزمة والمسرد، والادعاءات المطلقة، والبنية) لسوق المستأجر
    من إعداده."""
    return default_gate(tenant_market(markets, tenant_id)).check(text)


def run_gates(
    tenant_id: UUID,
    text: str,
    lookup: EvidenceLookup,
    markets: TenantMarkets,
    *,
    settings: dict[str, Setting] | None = None,
) -> GateOutcome:
    """البوابة الحتمية ثم المدقق الرقمي على النص نفسه، بأدلة المستأجر وحده وسوقه من إعداده."""
    report = check_text(tenant_id, text, markets)
    auditor = NumericAuditor.from_defaults(lookup, settings)
    return GateOutcome(report, auditor.audit(tenant_id, text), load_names().version)


def engine_versions() -> dict[str, str]:
    """إصدار كل محرك في المنصة، ومنها ما يسجله سياقا الفجوات والصياغة، للقطة التشغيل (T-421).
    الاستيراد هنا لا أعلى الملف: سياق الأدلة يستورد هذه الواجهة وهو يُحمَّل."""
    from app.drafting.proof import drafting_hub

    return {e["engine_id"]: e["version"] for e in drafting_hub().catalog()}
