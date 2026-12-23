"""بطاقة تبرير القرار بلغة بشرية (C26، T-206؛ DS-05.R004، G-08): سطران: لماذا، وكيف يخدمك.

- **المصدر:** مسار خطوة من الفرز (C25)، أو مقترح من صندوق الاستشاري (C23)، لمن يقرأ الاقتراح نفسه.
  البطاقة تُبنى عند القراءة من سجل القرار، فلا نسخة تتقادم ولا كتابة.
- **لماذا:** أسباب المحرك بعباراتها الثابتة، ثم الأرقام. لا رقم بلا دليل معتمد: كل رقم يمر بالمدقق
  الرقمي نفسه، وما لا يجتازه لا يظهر، ويظهر في ``missing`` أنه ناقص ولماذا، بلا قيمته.
- **كيف يخدمك:** بسجل المتلقي من مصفوفة C26. نص ثابت من ``justifications.json`` بلا وعد بوفر.
- بلا نموذج: ``llm_assisted`` هنا ``false``. والبطاقة شرح لا قرار.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from decimal import Decimal
from functools import lru_cache
from pathlib import Path
from typing import Any
from uuid import UUID

from app.advisor.api import AdvisorService
from app.drafting.api import (
    EvidenceLookup,
    GateOutcome,
    MarketNotSet,
    TenantMarkets,
    number_reason,
    run_gates,
)
from app.engines.api import EngineHub, v1_hub
from app.measurement.api import figure_links
from app.organization.api import current_graph
from app.policy.api import Resource, Subject, require
from app.register.choice import RegisterChoice, RegisterUnresolved, audience_of, choose
from app.register.tenant import MatrixConflict, tenant_matrix
from app.shared.tenancy import Connection, tenant_scope
from app.zero_bureaucracy.api import read_step_proposal

TEXTS_PATH = Path(__file__).resolve().parents[2] / "config" / "register" / "justifications.json"
DOCUMENT_TYPE = "justification_card"
STEP, PROPOSAL = "zb-decision", "advisor-proposal"
MISSING = {
    "not_recorded": "الرقم غير مسجل في خط الأساس",
    "estimated": "الرقم تقدير وليس قياساً، فلا يُعرض سبباً",
    "without_evidence": "الرقم بلا دليل معتمد مربوط به",
    "no_numbers": "الاقتراح لا يستند إلى رقم مسجل؛ سببه الوصفي في سجل القرار",
    "saving_not_measured": "لا يُذكر وفر متوقع: يُقاس الوفر بعد تطبيق المسار",
    "superseded": "صدر بعد هذا الاقتراح فرز أو خط أساس أحدث؛ راجع الأحدث قبل الحكم",
    "reason_not_described": "سبب مسجل بلا وصف في البطاقة؛ تفصيله في سجل القرار",
}


@dataclass(frozen=True)
class Number:
    key: str
    value: str
    evidence: tuple[str, ...]
    unit_ar: str = ""
    period: str | None = None


@dataclass
class Draft:
    """مادة البطاقة قبل الصياغة، من أي مصدر."""

    proposal_ar: str
    status: str
    situation: str
    register: str | None
    """سجل يقترحه المصدر، ويُستعمل حين لا يُذكر المتلقي."""
    serves: Mapping[str, str]
    record_id: str
    reasons: list[tuple[str, str]] = field(default_factory=list)
    numbers: list[Number] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    missing: list[dict[str, str | None]] = field(default_factory=list)

    def lacks(self, code: str, about: str | None = None, message: str | None = None) -> None:
        self.missing.append(
            {"code": code, "about": about, "message_ar": message or MISSING.get(code, "")}
        )


@lru_cache(maxsize=1)
def load_texts(path: Path = TEXTS_PATH) -> dict[str, Any]:
    texts: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return texts


class CardService:
    def __init__(
        self, lookup: EvidenceLookup, markets: TenantMarkets, advisor: AdvisorService | None,
        hub: EngineHub | None = None,
    ) -> None:  # fmt: skip
        self._lookup, self._markets, self._advisor = lookup, markets, advisor
        self._hub = hub or v1_hub()

    def card(
        self, conn: Connection, subject: Subject, kind: str, subject_id: UUID,
        reader_code: str | None = None, audience_level: str | None = None,
    ) -> dict[str, Any]:  # fmt: skip
        with tenant_scope(conn, subject.tenant_id):
            draft = (self._step if kind == STEP else self._proposal)(conn, subject, subject_id)
            choice = self._choice(conn, subject, draft, reader_code, audience_level)
        try:
            return self._written(subject.tenant_id, kind, subject_id, draft, choice)
        except MarketNotSet as exc:
            raise MatrixConflict("market_not_set", str(exc)) from exc

    def _choice(
        self, conn: Connection, subject: Subject, draft: Draft, reader_code: str | None,
        audience_level: str | None,
    ) -> RegisterChoice:  # fmt: skip
        if reader_code is not None and audience_level is not None:
            raise RegisterUnresolved("audience_conflict", "حدد المتلقي برمزه أو بمستواه، لا بهما")
        level = audience_level or draft.register
        if reader_code is not None:
            require(subject, "org.read", Resource("org_graph", subject.tenant_id))
            level = audience_of(current_graph(conn, subject.tenant_id), reader_code)
        return choose(DOCUMENT_TYPE, audience_level=level, situation=draft.situation,
                      matrix=tenant_matrix(conn))  # fmt: skip

    # --- المصادر ---

    def _step(self, conn: Connection, subject: Subject, decision_id: UUID) -> Draft:
        found, texts = read_step_proposal(conn, subject, decision_id, self._hub), load_texts()
        path = texts["paths"][found.path]
        draft = Draft(f"{path['label_ar']}.", found.status, "request", None, path["serves"],
                      str(found.decision_record_id))  # fmt: skip
        for code in found.because:
            if code in texts["reasons"]:
                draft.reasons.append((code, texts["reasons"][code]))
            else:
                draft.lacks("reason_not_described", code)
        links = figure_links(conn, found.procedure_id, found.baseline_version)
        for name, figure in found.figures.items():
            linked = links.get((found.step_no, name))
            if figure["basis"] != "measured":
                draft.lacks("estimated" if figure["basis"] == "estimated" else "not_recorded", name)
            elif linked is None:
                draft.lacks("without_evidence", name)
            else:
                draft.numbers.append(Number(name, _plain(figure["value"]), (str(linked),),
                                            figure["unit_ar"]))  # fmt: skip
        draft.lacks("saving_not_measured")
        if not found.current:
            draft.lacks("superseded")
        return draft

    def _proposal(self, conn: Connection, subject: Subject, proposal_id: UUID) -> Draft:
        if self._advisor is None:
            raise MatrixConflict("advisor_unavailable", "خدمة الاستشاري غير مهيأة")
        doc = self._advisor.proposal(conn, subject, proposal_id)
        group = "gap" if doc["kind"].startswith("gap_") else doc["kind"]
        draft = Draft(doc["action_ar"], doc["status"], doc["situation"], doc["suggested_register"],
                      load_texts()["proposals"][group], doc["decision_record_id"],
                      [(doc["code"], doc["title_ar"])], evidence=list(doc["evidence_item_ids"]),
                      )  # fmt: skip
        for fact in doc["facts"]:
            if not fact["evidence_item_ids"]:
                draft.lacks("without_evidence", fact["key"])
                continue
            draft.numbers.append(Number(fact["key"], fact["value"],
                                        tuple(fact["evidence_item_ids"]), period=fact["period"],
                                        ))  # fmt: skip
        if not doc["facts"]:
            draft.lacks("no_numbers")
        if doc["status"] == "superseded":
            draft.lacks("superseded")
        return draft

    # --- الصياغة ---

    def _written(
        self, tenant: UUID, kind: str, subject_id: UUID, draft: Draft, choice: RegisterChoice
    ) -> dict[str, Any]:
        shown, lines = self._proved(tenant, draft)
        why = " ".join([f"السبب المسجل: {'، و'.join(t for _, t in draft.reasons)}.", *lines])
        serves = draft.serves[choice.register]
        for text in (draft.proposal_ar, why, serves):
            if self._gates(tenant, text).next_state != "awaiting_review":
                raise MatrixConflict("card_blocked", "نص البطاقة لا يجتاز بوابات النص، فلا تُعرض")
        cited = [i for n in shown for i in n["evidence_item_ids"]]
        return {
            "kind": kind, "id": str(subject_id), "status": draft.status,
            "proposal_ar": draft.proposal_ar, "why_ar": why, "serves_you_ar": serves,
            "reasons": [{"code": c, "text_ar": t} for c, t in draft.reasons],
            "numbers": shown, "missing": draft.missing,
            "sources": {"decision_record_id": draft.record_id,
                        "evidence_item_ids": list(dict.fromkeys([*cited, *draft.evidence]))},
            "register": choice.register, "situation": choice.situation,
            "register_matrix": {"source": choice.matrix_source, "version": choice.matrix_version},
            "llm_assisted": False, "requires_human_approval": True,
        }  # fmt: skip

    def _gates(self, tenant: UUID, text: str) -> GateOutcome:
        return run_gates(tenant, text, self._lookup, self._markets)

    def _proved(self, tenant: UUID, draft: Draft) -> tuple[list[dict[str, Any]], list[str]]:
        """الأرقام التي اجتازت المدقق الرقمي وجملها. ``checked`` = طابقت قيمة مهيكلة في الدليل؛ وإلا
        فدليلها ملف معتمد يطابقه إنسان."""
        labels, shown, lines = load_texts()["numbers"], [], []
        for n in draft.numbers:
            marks = "".join(f"[[EV:{i}]]" for i in n.evidence)
            line = f"{labels[n.key]} {n.value}{' ' if n.unit_ar else ''}{n.unit_ar} {marks}."
            found = self._gates(tenant, line).provenance
            if found.blocked:
                for reason in _reasons(found.findings):
                    draft.lacks("not_provable", n.key, reason)
                continue
            lines.append(line)
            shown.append({"key": n.key, "label_ar": labels[n.key], "value": n.value,
                          "unit_ar": n.unit_ar or None, "period": n.period,
                          "evidence_item_ids": list(n.evidence), "checked": not found.findings,
                          })  # fmt: skip
        return shown, lines


def _reasons(findings: Iterable[Any]) -> list[str]:
    return list(dict.fromkeys(number_reason(f) for f in findings if f.severity == "block"))


def _plain(value: Any) -> str:
    number = Decimal(str(value))
    whole = number == number.to_integral_value()
    return format(number.quantize(Decimal(1)) if whole else number.normalize(), "f")
