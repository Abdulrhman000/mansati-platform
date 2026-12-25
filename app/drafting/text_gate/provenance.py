"""المدقق الرقمي: لا رقم بلا ``evidence_item_id`` لدليل ``approved`` (C7، T-109).

CLAUDE.md §3.1، DS-01.R004 (الرقم غير الناتج عن محرك يُرفض)، DS-10.R018 (التحقق قبل التسليم).

كل رقم في النص يتبعه وسم ``[[EV:<uuid>]]`` (عقد draft-section: «بعد كل رقم»): قبل الرقم التالي،
وقبل نهاية الجملة، وفي حدود ``text_gate.citation_max_gap_chars`` محرفاً. وسوم متتالية تُسند
الرقم نفسه إلى أكثر من دليل، وكلها يجب أن تكون معتمدة. الأحكام (كلها تحجب إلا PC-005 و PC-007):

- ``PC-001`` رقم بلا وسم إسناد.
- ``PC-002`` وسم ``EV`` ليس معرّفاً صالحاً.
- ``PC-003`` الدليل غير موجود في المستأجر (أو في مستأجر آخر: لا يُرى أصلاً).
- ``PC-004`` الدليل ليس ``approved``، أو الرقم نفسه محل تعارض بين مصدرين أو خسر قراره (``refused``).
- ``PC-005`` الدليل معتمد بلا قيم مهيكلة (ملف)، فالقيمة لا تُطابَق آلياً: مراجعة بشرية.
- ``PC-006`` قيمة الرقم لا تطابق قيم الدليل بعد التطبيع.
- ``PC-007`` عدد مكتوب بالحروف ليس نسبة، ولا يسنده وسم إلى دليل معتمد يطابقه: تنبيه لا يحجب
  (T-214-cont). والنسبة المكتوبة بالحروف رقم كغيرها.

وسم ``[[DR:…]]`` لا يكفي لإسناد رقم: القاعدة الصلبة تطلب دليلاً معتمداً (Q-232).
**الأسماء ذات الأرقام (Q-231):** رقم يقع كله داخل اسم من ``config/text_gate/numeric-names.yaml``
(«رؤية 2030»، «ISO 9001») لا يطلب إسناداً ويُعاد في ``exempted`` ليراه المراجع؛ ويبقى حداً
لما قبله، فوسم بعد الاسم لا يُسند رقماً قبله.
**قراءة الأدلة منفذ:** سجل الأدلة (C4، T-106) يقدّم ``EvidenceLookup``؛ لا SQL هنا.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Mapping
from dataclasses import dataclass, field
from typing import Literal, Protocol
from uuid import UUID

from app.drafting.text_gate.numbers import (
    MARKER,
    NumberToken,
    find_number_words,
    find_numbers,
)
from app.drafting.text_gate.numeric_names import NumericNames, load_names
from app.shared.config import Setting, load_defaults

PC_UNCITED = "PC-001"
PC_BAD_MARKER = "PC-002"
PC_UNKNOWN = "PC-003"
PC_NOT_APPROVED = "PC-004"
PC_VALUE_UNVERIFIED = "PC-005"
PC_MISMATCH = "PC-006"
PC_IN_WORDS = "PC-007"
MAX_NUMBER_TEXT = 50  # عقد draft-section
GAP_SETTING = "text_gate.citation_max_gap_chars"
_SENTENCE_END = re.compile(r"[.!?؟؛\n]")


@dataclass(frozen=True)
class EvidenceFacts:
    """ما يلزم المدقق من الدليل: حالته، وقيمه المهيكلة المطبعة إن وُجدت (سلسلة مؤشر)."""

    id: UUID
    status: str
    values: frozenset[str] | None = None
    refused: Mapping[str, str] = field(default_factory=dict)
    """قيمة مطبعة ← سبب رفضها ولو كان الدليل معتمداً (``disputed`` أو ``not_adopted``)."""
    name: str | None = None
    """الاسم الساري لمؤشر أُعيدت تسميته بقرار تعارض."""


class EvidenceLookup(Protocol):
    def facts(self, tenant_id: UUID, ids: Collection[UUID]) -> Mapping[UUID, EvidenceFacts]:
        """الأدلة الموجودة من ``ids`` في المستأجر وحده؛ ما لا يوجد يُحذف من النتيجة."""
        ...


@dataclass(frozen=True)
class Citation:
    number_text: str
    offset: int
    evidence_item_id: UUID
    verified: bool


@dataclass(frozen=True)
class NumberFinding:
    code: str
    start: int
    end: int
    text: str
    evidence_item_id: UUID | None
    severity: Literal["block", "warn"]
    needs_review: bool
    status: str | None = None
    """حالة الدليل التي رُفض بها الرقم (PC-004)."""


@dataclass(frozen=True)
class ProvenanceReport:
    numbers: tuple[NumberToken, ...]
    citations: tuple[Citation, ...]
    findings: tuple[NumberFinding, ...]
    exempted: tuple[NumberToken, ...] = ()  # أرقام داخل اسم مستثنى (Q-231)

    @property
    def blocked(self) -> bool:
        return any(f.severity == "block" for f in self.findings)


def _finding(
    code: str, token: NumberToken, evidence: UUID | None = None, status: str | None = None
) -> NumberFinding:
    warn = code in (PC_VALUE_UNVERIFIED, PC_IN_WORDS)
    return NumberFinding(code, token.start, token.end, token.text, evidence,
                         "warn" if warn else "block", warn, status)  # fmt: skip


class NumericAuditor:
    def __init__(
        self, lookup: EvidenceLookup, max_gap_chars: int, names: NumericNames | None = None
    ) -> None:
        if max_gap_chars < 0:
            raise ValueError("حد المسافة بين الرقم ووسمه سالب")
        self._lookup = lookup
        self._max_gap = max_gap_chars
        self._names = names

    @classmethod
    def from_defaults(
        cls, lookup: EvidenceLookup, settings: dict[str, Setting] | None = None
    ) -> NumericAuditor:
        settings = load_defaults() if settings is None else settings
        return cls(lookup, int(settings[GAP_SETTING].value), load_names())

    def _markers(self, text: str, token: NumberToken, limit: int) -> list[re.Match[str]]:
        """وسوم الرقم: تبدأ بعده، قبل الرقم التالي ونهاية الجملة، وفي حدود المسافة."""
        found: list[re.Match[str]] = []
        cursor = token.end
        for marker in MARKER.finditer(text, token.end, limit):
            between = text[cursor : marker.start()]
            if found:
                if between.strip():  # الوسوم المتتالية متجاورة، وما بعدها لرقم آخر
                    break
            elif len(between) > self._max_gap or _SENTENCE_END.search(between):
                break
            found.append(marker)
            cursor = marker.end()
        return [m for m in found if m.group(1) == "EV"]

    def audit(self, tenant_id: UUID, text: str) -> ProvenanceReport:
        tokens = [t for t in find_numbers(text) if t.kind != "list_marker"]
        spans = self._names.spans(text) if self._names else []
        exempted = [t for t in tokens if any(s <= t.start and t.end <= e for s, e in spans)]
        bound: list[tuple[NumberToken, list[str]]] = []
        for index, token in enumerate(tokens):
            if token in exempted:
                continue
            limit = tokens[index + 1].start if index + 1 < len(tokens) else len(text)
            bound.append((token, [m.group(2) for m in self._markers(text, token, limit)]))
        worded: list[tuple[NumberToken, list[str]]] = []
        for token in find_number_words(text):
            limit = next((t.start for t in tokens if t.start >= token.end), len(text))
            worded.append((token, [m.group(2) for m in self._markers(text, token, limit)]))
        wanted = {UUID(raw) for _, raws in [*bound, *worded] for raw in raws if _is_uuid(raw)}
        facts = self._lookup.facts(tenant_id, wanted) if wanted else {}
        citations: list[Citation] = []
        findings: list[NumberFinding] = []
        for token, raws in bound:
            if not raws:
                findings.append(_finding(PC_UNCITED, token))
            for raw in raws:
                if not _is_uuid(raw):
                    findings.append(_finding(PC_BAD_MARKER, token))
                    continue
                evidence = UUID(raw)
                known = facts.get(evidence)
                code = _verdict(token, known)
                if code:
                    why = None
                    if code == PC_NOT_APPROVED and known is not None:
                        why = known.refused.get(token.value, known.status)
                    findings.append(_finding(code, token, evidence, why))
                verified = code in (None, PC_VALUE_UNVERIFIED)
                citations.append(
                    Citation(token.text[:MAX_NUMBER_TEXT], token.start, evidence, verified)
                )
        for token, raws in worded:
            proved = [_is_uuid(raw) and _verdict(token, facts.get(UUID(raw))) is None
                      for raw in raws]  # fmt: skip
            if not proved or not all(proved):
                findings.append(_finding(PC_IN_WORDS, token))
        findings.sort(key=lambda f: f.start)
        return ProvenanceReport(tuple(tokens), tuple(citations), tuple(findings), tuple(exempted))


def _is_uuid(raw: str) -> bool:
    try:
        return str(UUID(raw)) == raw.lower()
    except ValueError:
        return False


def _verdict(token: NumberToken, facts: EvidenceFacts | None) -> str | None:
    if facts is None:
        return PC_UNKNOWN
    if facts.status != "approved" or token.value in facts.refused:
        return PC_NOT_APPROVED
    if facts.values is None:
        return PC_VALUE_UNVERIFIED
    return None if token.value in facts.values else PC_MISMATCH
