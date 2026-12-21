"""فحص المسودة كاملة بالبوابات (C6 ← C7، T-111؛ CLAUDE.md §3.1 و §3.2؛ CR-004 البندان 3 و 4).

كل نص يصل إلى قارئ يمر بالبوابة الحتمية والمدقق الرقمي وبوابة جملة الحكم: النص، والسطر الملخص،
وخطوات الاستدلال، وأجزاء الادعاء التي كتبها النموذج. التوصية لا تُصدر حكماً، فتمر بلا طلب ادعاء.
ملاحظة خارج النص الرئيس تحمل موضعها في رسالتها، وإزاحتها ``null`` (العقد يصف ``text_ar`` وحده).

لا كتابة هنا ولا قرار: أفضل حالة ``awaiting_review``.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from typing import Any
from uuid import UUID

from app.drafting.api import EvidenceLookup, GateOutcome, TenantMarkets, run_gates, tenant_market
from app.drafting.output import MARKS
from app.drafting.record import ClaimRow
from app.drafting.text_gate.judgement import (
    ClaimBasis,
    JudgementReport,
    References,
    check_judgement,
)
from app.drafting.text_gate.numbers import MARKER
from app.drafting.text_gate.ruleset import Market

TG_UNREADABLE, TG_REFUSED = "TG-040", "TG-041"
_MESSAGE_MAX = 500


@dataclass(frozen=True)
class Content:
    """ما يُفحص ويُحفظ: مستويا الشرح الأول والثاني، والنص."""

    text_ar: str
    summary_ar: str
    steps: tuple[Mapping[str, Any], ...]


@dataclass(frozen=True)
class Assessment:
    status: str
    market: Market
    ruleset_version: str
    evidence_digest: str
    document: dict[str, Any]
    """حقول ``draft-section`` الناتجة عن الفحص."""


@dataclass(frozen=True)
class _Fixed:
    """السوق المقروء مرة لكل فحص، فلا يتغير بين أجزاء المسودة."""

    value: str

    def market(self, tenant_id: UUID) -> str:
        return self.value


def finding(code: str, message: str, start: int | None = None, end: int | None = None,
            severity: str = "block") -> dict[str, Any]:  # fmt: skip
    return {"rule_id": code, "severity": severity, "message_ar": message[:_MESSAGE_MAX],
            "offset": start, "end_offset": end, "pack_rule_id": None, "category": None,
            "alternative_ar": None, "needs_review": severity == "warn"}  # fmt: skip


def cited_evidence(content: Content, claims: Sequence[ClaimRow]) -> frozenset[UUID]:
    """كل دليل تستند إليه المسودة: وسومها، ومراجع خطواتها، وأدلة ادعاءاتها."""
    texts = [content.text_ar, content.summary_ar, *(str(s["text_ar"]) for s in content.steps)]
    texts += [v for c in claims for v in c.text.values()]
    raw = [m.group(2) for t in texts for m in MARKER.finditer(t) if m.group(1) == "EV"]
    raw += [r["id"] for s in content.steps for r in s["refs"] if r["kind"] == "evidence_item"]
    found = {e for c in claims for e in c.evidence_item_ids}
    for value in raw:
        try:
            found.add(UUID(value))
        except ValueError:
            continue  # تحجبه البوابة (TG-034)
    return frozenset(found)


def digest(lookup: EvidenceLookup, tenant_id: UUID, ids: Collection[UUID]) -> str:
    """بصمة حالات الأدلة وقيمها؛ يتغير أي منها فتُعلَّم المسودة ``evidence_changed``."""
    facts = lookup.facts(tenant_id, ids) if ids else {}
    state = [
        [str(i), facts[i].status if i in facts else "missing",
         sorted((facts[i].values or ()) if i in facts else ())]
        for i in sorted(ids)
    ]  # fmt: skip
    return hashlib.sha256(json.dumps(state, separators=(",", ":")).encode()).hexdigest()


def references(
    claims: Sequence[ClaimRow], approved: Collection[UUID], records: Collection[UUID],
    improved: Collection[UUID] = (),
) -> References:  # fmt: skip
    """ادعاء فقد أحد أدلته اعتماده يصير بلا درجة: درجته حُسبت على سند لم يعد قائماً. ``improved``:
    الادعاءات التي أثبت سجل قرارها تحسناً مقيساً."""
    bases = {
        c.id: ClaimBasis(c.proof_degree if set(c.evidence_item_ids) <= set(approved) else None,
                         c.entity_covered, c.id in improved)
        for c in claims
    }  # fmt: skip
    return References(bases, frozenset(approved),
                      frozenset(records) | {c.decision_record_id for c in claims})  # fmt: skip


class _Run:
    def __init__(
        self, tenant_id: UUID, lookup: EvidenceLookup, market: Market, refs: References
    ) -> None:
        self._tenant, self._lookup, self._refs = tenant_id, lookup, refs
        self._markets = _Fixed(market)
        self.findings: list[dict[str, Any]] = []
        self.judgement_blocked = self.numbers_blocked = False

    def check(
        self, text: str, where: str | None = None, *, require_claim: bool = True
    ) -> tuple[GateOutcome, JudgementReport]:
        gates = run_gates(self._tenant, text, self._lookup, self._markets)
        judged = check_judgement(text, self._refs, require_claim=require_claim)
        items = gates.gate_findings()
        items += [finding(f.code, f.message_ar, f.start, f.end, f.severity)
                  for f in judged.findings]  # fmt: skip
        if where is not None:  # بنود الحكم البشري (TG-005) تُذكر مرة، مع النص الرئيس
            items = [{**i, "offset": None, "end_offset": None,
                      "message_ar": f"{where}: {i['message_ar']}"[:_MESSAGE_MAX]}
                     for i in items if i["rule_id"] != "TG-005"]  # fmt: skip
        self.findings += items
        self.judgement_blocked |= judged.blocked or gates.text.blocked
        self.numbers_blocked |= gates.provenance.blocked
        return gates, judged


def step_text(step: Mapping[str, Any]) -> str:
    """نص الخطوة ومراجعها وسوماً في آخرها، فتُفحص المراجع بالبوابة نفسها."""
    marks = "".join(f"[[{MARKS[r['kind']]}:{r['id']}]]" for r in step["refs"])
    return f"{step['text_ar']} {marks}"


def assess(
    tenant_id: UUID, content: Content, claims: Sequence[ClaimRow], records: Collection[UUID],
    lookup: EvidenceLookup, markets: TenantMarkets, *, improved: Collection[UUID],
) -> Assessment:  # fmt: skip
    market = tenant_market(markets, tenant_id)
    cited = cited_evidence(content, claims)
    facts = lookup.facts(tenant_id, cited) if cited else {}
    approved = {i for i, f in facts.items() if f.status == "approved"}
    run = _Run(tenant_id, lookup, market, references(claims, approved, records, improved))
    gates, judged = run.check(content.text_ar)
    run.check(content.summary_ar, "السطر الملخص")
    for n, step in enumerate(content.steps, start=1):
        run.check(step_text(step), f"خطوة الاستدلال {n}")
    for c in claims:
        own = f" [[CL:{c.id}]]"
        run.check(c.text["statement_ar"] + own, f"الادعاء {c.ordinal}")
        run.check(c.text["assessment_ar"] + own, f"تقييم الادعاء {c.ordinal}")
        run.check(c.text["recommendation_ar"], f"توصية الادعاء {c.ordinal}", require_claim=False)
    status = ("gate_failed" if run.judgement_blocked else
              "provenance_failed" if run.numbers_blocked else "awaiting_review")  # fmt: skip
    sentences = [
        {"offset": s.start, "end_offset": s.end, "kind": s.kind,
         "claim_ids": [str(i) for i in s.claim_ids],
         "evidence_item_ids": [str(i) for i in s.evidence_item_ids],
         "decision_record_ids": [str(i) for i in s.decision_record_ids]}
        for s in judged.sentences
    ]  # fmt: skip
    return Assessment(
        status, market, f"{gates.ruleset_version}+judgement-v{judged.terms_version}",
        digest(lookup, tenant_id, cited),
        {"text_ar": content.text_ar, "summary_ar": content.summary_ar,
         "reasoning_steps": [dict(s) for s in content.steps], "sentences": sentences,
         "citations": gates.citations(), "gate_findings": run.findings,
         "review_rule_ids": gates.review_rule_ids()},
    )  # fmt: skip
