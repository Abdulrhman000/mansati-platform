"""البوابة الحتمية للنص العربي: العبارات المحظورة والادعاءات المطلقة (C7، T-109).

DS-05.R002 (قائمة العبارات المحظورة، الفحص الحتمي)، DS-05.R003 (المحظورات والمبالغة قبل خروج
أي تقرير)، DS-01.R004 (الفحص حتمي لا يُسأل عنه النموذج).

**تبلّغ ولا تعيد الكتابة:** البديل في الملاحظة اقتراح، والنص يُعاد كما هو. الحكم:

- ``blocked``: مطابقة تامة لعبارة ``banned`` خارج الاقتباس، أو ادعاء مطلق، أو مخالفة بنيوية.
- ``needs_review``: مطابقة لعبارة ``conditional``، أو مطابقة جزئية، أو عبارة داخل اقتباس
  (الحزمة تستثني الاقتباس الحرفي، والإنسان يؤكد أنه اقتباس)، أو بقاء قواعد بلا مفتاح بحث لا
  يحسمها مطابق حتمي (``review_rules``). لا تمرير صامت.
- ``clear``: لا شيء مما سبق. مع حزمة v3 لا يقع، لأن فيها قواعد تحتاج حكماً بشرياً دائماً.

**السوق (Q-230، T-109-cont):** البوابة تُبنى لسوق المستأجر (``ae`` أو ``sa``) فلا تطابق إلا بنود
ذلك السوق وبنود السوقين، والبديل المقترح لبند المسرد هو مقابل السوق نفسه.
**المسرد كاملاً (Q-234):** المقابل المتجنب الذي لا يغطيه بند Q يُرفع ``TG-006`` للمراجعة ولا
يحجب، لأن الحزمة لم تجعله مفتاحاً في أداتها؛ وما غطاه بند في الموضع نفسه لا يتكرر.
**الأنماط الآلية (T-206):** عبارات وإيقاع من ``machine.py`` تضاف إلى ملاحظات الحزمة ولا تخفف منها.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from typing import Literal

from app.drafting.text_gate.findings import Finding, MatchKind, Severity
from app.drafting.text_gate.machine import load_machine, machine_findings
from app.drafting.text_gate.matcher import Kind, Pattern, compile_pattern
from app.drafting.text_gate.normalize import normalize
from app.drafting.text_gate.ruleset import GlossaryTerm, Market, Rule, Ruleset, load_ruleset
from app.drafting.text_gate.structure import structural_findings

Verdict = Literal["blocked", "needs_review", "clear"]
CLAIMS_CATEGORY = "ABS"

# رموز ملاحظات البوابة في عقد draft-section (``^TG-\d{3}$``)
TG_BANNED = "TG-001"
TG_CONDITIONAL = "TG-002"
TG_PARTIAL = "TG-003"
TG_QUOTED = "TG-004"
TG_GLOSSARY = "TG-006"
GLOSSARY_CATEGORY = "Q"
TG_ABSOLUTE = "TG-010"
_QUOTES = {"«": "»", "“": "”"}


@dataclass(frozen=True)
class GateReport:
    ruleset_version: str
    market: Market
    findings: tuple[Finding, ...]
    review_rules: tuple[str, ...]

    @property
    def blocked(self) -> bool:
        return any(f.severity == "block" for f in self.findings)

    @property
    def verdict(self) -> Verdict:
        if self.blocked:
            return "blocked"
        if self.review_rules or any(f.needs_review for f in self.findings):
            return "needs_review"
        return "clear"


def quoted_ranges(text: str) -> list[tuple[int, int]]:
    """مديات الاقتباس: «…» و “…” بالتداخل، و "…" أزواجاً بالترتيب. الاقتباس المفتوح لا يُحسب."""
    ranges: list[tuple[int, int]] = []
    stack: list[tuple[str, int]] = []
    straight: int | None = None
    for index, char in enumerate(text):
        if char in _QUOTES:
            stack.append((_QUOTES[char], index))
        elif stack and char == stack[-1][0]:
            ranges.append((stack.pop()[1], index + 1))
        elif char == '"':
            if straight is None:
                straight = index
            else:
                ranges.append((straight, index + 1))
                straight = None
    return ranges


class TextGate:
    """يطابق قواعد الحزمة لسوق واحد على النص. مُجمَّع مرة واحدة لكل مجموعة قواعد وسوق."""

    def __init__(self, ruleset: Ruleset, market: Market) -> None:
        self.market = market
        self.ruleset = ruleset.for_market(market)
        self._terms = {t.term_en: t for t in self.ruleset.glossary}
        self._compiled: list[tuple[Rule, bool, tuple[Pattern, ...]]] = []
        for rule in self.ruleset.rules:
            loose = not rule.orthographic
            patterns = tuple(compile_pattern(p, loose=loose) for p in rule.patterns)
            self._compiled.append((rule, loose, patterns))
        self._glossary = [
            (term, tuple(compile_pattern(p, loose=True) for p in term.patterns))
            for term in self.ruleset.glossary if term.patterns
        ]  # fmt: skip
        self.review_rules = tuple(r.id for r in self.ruleset.rules if not r.deterministic)

    def check(self, text: str) -> GateReport:
        views = {loose: normalize(text, loose=loose) for loose in (True, False)}
        quotes = quoted_ranges(text)
        found: dict[tuple[str, int, int], Finding] = {}
        for rule, loose, patterns in self._compiled:
            view = views[loose]
            for pattern in patterns:
                for start, end, kind in pattern.finditer(view.text):
                    span = view.span(start, end)
                    if (rule.id, *span) not in found:
                        found[(rule.id, *span)] = self._finding(rule, text, span, kind, quotes)
        ruled = list(found.values())
        terms: dict[tuple[str, int, int], Finding] = {}
        for term, patterns in self._glossary:
            for pattern in patterns:
                for start, end, kind in pattern.finditer(views[True].text):
                    span = views[True].span(start, end)
                    if not any(f.start <= span[0] and span[1] <= f.end for f in ruled):
                        terms[(term.term_en, *span)] = self._term_finding(
                            term, text, span, kind, quotes
                        )
        machine = machine_findings(text, lambda span: _inside(span, quotes), ruled)
        findings = sorted(
            [*_without_shadowed([*ruled, *terms.values()]), *structural_findings(text), *machine],
            key=lambda f: (f.start, f.rule_id),
        )
        version = f"{self.ruleset.version}+machine-v{load_machine().version}"
        return GateReport(version, self.market, tuple(findings), self.review_rules)

    def _alternative(self, rule: Rule) -> str:
        """بديل بند المسرد هو مقابل السوق؛ وإلا بديل الحزمة كما هو."""
        term = self._terms.get(rule.glossary_term or "")
        return (term.preferred(self.market) if term else None) or rule.alternative

    def _term_finding(
        self, term: GlossaryTerm, text: str, span: tuple[int, int], kind: Kind,
        quotes: list[tuple[int, int]],
    ) -> Finding:  # fmt: skip
        start, end = span
        code = TG_GLOSSARY
        match: MatchKind = "exact"
        if kind == "partial":
            code, match = TG_PARTIAL, "partial"
        elif _inside(span, quotes):
            code, match = TG_QUOTED, "quoted"
        return Finding(
            code=code,
            rule_id=term.rule_id or term.term_en,
            category=GLOSSARY_CATEGORY,
            start=start,
            end=end,
            text=text[start:end],
            alternative=term.preferred(self.market) or "",
            severity="warn",
            needs_review=True,
            match=match,
            term_en=term.term_en,
        )

    def _finding(
        self, rule: Rule, text: str, span: tuple[int, int], kind: Kind,
        quotes: list[tuple[int, int]],
    ) -> Finding:  # fmt: skip
        start, end = span
        quoted = _inside(span, quotes)
        claim = rule.category == CLAIMS_CATEGORY
        severity: Severity
        match: MatchKind
        if kind == "partial":
            code, severity, match = TG_PARTIAL, "warn", "partial"
        elif quoted and not claim:
            code, severity, match = TG_QUOTED, "warn", "quoted"
        elif claim:
            code, severity, match = TG_ABSOLUTE, "block", "exact"
        elif rule.status == "banned":
            code, severity, match = TG_BANNED, "block", "exact"
        else:
            code, severity, match = TG_CONDITIONAL, "warn", "exact"
        return Finding(
            code=code,
            rule_id=rule.id,
            category=rule.category,
            start=start,
            end=end,
            text=text[start:end],
            alternative=self._alternative(rule),
            severity=severity,
            needs_review=severity == "warn",
            match=match,
            term_en=rule.glossary_term,
        )


def _inside(span: tuple[int, int], quotes: list[tuple[int, int]]) -> bool:
    return any(q_start < span[0] and span[1] < q_end for q_start, q_end in quotes)


def _without_shadowed(findings: Iterable[Finding]) -> list[Finding]:
    """مطابقة جزئية داخل مطابقة أخرى للقاعدة نفسها (``رائد`` في ``رائدة``) تكرار لا معلومة."""
    items = list(findings)
    return [
        f for f in items
        if f.match != "partial" or not any(
            o is not f and o.rule_id == f.rule_id and o.match != "partial"
            and o.start <= f.start and f.end <= o.end for o in items
        )
    ]  # fmt: skip


@lru_cache(maxsize=2)
def default_gate(market: Market) -> TextGate:
    return TextGate(load_ruleset(), market)
