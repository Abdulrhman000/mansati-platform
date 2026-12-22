"""بوابة جملة الحكم: لا حكم بلا ``claim_id``، ولا عبارة أعلى من درجة إثباته (C7، T-111؛ CR-004
البند 3؛ DS-01.R004، DS-05.R008).

النص يُقسم إلى جمل، ولكل جملة وسومها: ``[[EV:<uuid>]]`` دليل، و ``[[DR:<uuid>]]`` سجل قرار، و
``[[CL:<uuid>]]`` ادعاء. الأحكام (كلها تحجب إلا TG-035):

- ``TG-030`` جملة حكم بلا ``claim_id``. جملة الحكم: فيها عبارة من ``judgement-terms.yaml``، أو لا
  إسناد لها أصلاً (فشل مغلق: ما لا يُعرف مصدره يُعامل حكماً).
- ``TG-031`` وسم ادعاء غير صالح أو ليس من ادعاءات هذه المسودة.
- ``TG-032`` عبارة تتطلب درجة أعلى من درجة أضعف ادعاء مُسنَد إليه في الجملة.
- ``TG-033`` عبارة تعمم على الجهة كلها، وأدلة الادعاء لا تغطي كل إداراتها.
- ``TG-034`` وسم دليل ليس معتمداً في هذه المسودة، أو سجل قرار ليس من سجلاتها.
- ``TG-035`` جملة مُسنَدة إلى دليل أو سجل بلا ادعاء ولا عبارة حكم، أو عنوان: يؤكد المراجع أنها
  واقعة لا حكم.
- ``TG-036`` ادعاء بلا درجة إثبات (لا دليل معتمد له).
- ``TG-037`` عبارة تحسن، والادعاء بلغ درجتها ببلوغ المستهدف لا بتحسن مقيس (Q-297 البند 3).

حتمية: قائمة العبارات بيانات، والدرجة من محرك ``claim.proof``. لا إعادة كتابة.
"""

from __future__ import annotations

import re
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

import yaml

from app.drafting.text_gate.matcher import Kind, Pattern, compile_pattern
from app.drafting.text_gate.normalize import normalize
from app.drafting.text_gate.numbers import MARKER, mask_markers
from app.drafting.text_gate.ruleset import CONFIG_DIR, RulesetError, _UniqueKeyLoader

DEGREES = ("exists", "applied", "effective", "results", "attributed_impact")
DEGREE_AR = {
    "exists": "موجود", "applied": "مطبق", "effective": "فعال", "results": "نتائج",
    "attributed_impact": "أثر منسوب",
}  # fmt: skip
TERMS_PATH = CONFIG_DIR / "judgement-terms.yaml"
FORMAT_VERSION = 1
_IMPROVEMENT = "measured_improvement"
_FIELDS = {"degree", "entity_wide", "patterns"}
TG_NO_CLAIM, TG_BAD_CLAIM, TG_OVER_DEGREE = "TG-030", "TG-031", "TG-032"
TG_ENTITY_WIDE, TG_BAD_REFERENCE, TG_FACT, TG_UNPROVEN = "TG-033", "TG-034", "TG-035", "TG-036"
TG_NOT_IMPROVED = "TG-037"
_END = re.compile(r"[!?؟؛\n]|(?<![0-9٠-٩۰-۹])\.|\.(?![0-9٠-٩۰-۹])")
_LIST_MARKER = re.compile(r"\s*[0-9٠-٩۰-۹]{1,2}\.")
_TRAILING = re.compile(r"(?:[^\S\n]*\[\[[^\]\n]*\]\])+")
_ANY_MARKER = re.compile(r"\[\[([^\]\n]*)\]\]")
SentenceKind = Literal["judgement", "fact", "heading"]


@dataclass(frozen=True)
class Term:
    degree: str
    entity_wide: bool
    pattern: Pattern
    measured_improvement: bool = False
    """عبارة تحسن: لا يكفيها بلوغ المستهدف."""


@dataclass(frozen=True)
class Terms:
    version: int
    items: tuple[Term, ...]

    def find(self, text: str) -> list[tuple[int, int, Kind, Term]]:
        view = normalize(text, loose=True)
        return [
            (*view.span(start, end), kind, term)
            for term in self.items
            for start, end, kind in term.pattern.finditer(view.text)
        ]


@dataclass(frozen=True)
class ClaimBasis:
    """ما تعرفه البوابة عن ادعاء من ادعاءات المسودة."""

    degree: str | None
    entity_covered: bool = False
    """هل تغطي أدلته المعتمدة كل إدارات الجهة؟ مجهول = لا."""
    improved: bool = False
    """هل أثبت ``claim.proof`` تحسناً مقيساً لأحد مؤشراته؟ مجهول = لا."""


@dataclass(frozen=True)
class References:
    """ما يجوز للنص أن يشير إليه: ادعاءات المسودة، وأدلتها المعتمدة الآن، وسجلات قرارها."""

    claims: Mapping[UUID, ClaimBasis] = field(default_factory=dict)
    evidence: frozenset[UUID] = frozenset()
    records: frozenset[UUID] = frozenset()


@dataclass(frozen=True)
class Sentence:
    start: int
    end: int
    kind: SentenceKind
    claim_ids: tuple[UUID, ...]
    evidence_item_ids: tuple[UUID, ...]
    decision_record_ids: tuple[UUID, ...]


@dataclass(frozen=True)
class JudgementFinding:
    code: str
    start: int
    end: int
    message_ar: str
    severity: Literal["block", "warn"] = "block"


@dataclass(frozen=True)
class JudgementReport:
    sentences: tuple[Sentence, ...]
    findings: tuple[JudgementFinding, ...]
    terms_version: int

    @property
    def blocked(self) -> bool:
        return any(f.severity == "block" for f in self.findings)


def parse_terms(document: Any) -> Terms:
    if not isinstance(document, dict) or document.get("format_version") != FORMAT_VERSION:
        raise RulesetError("صيغة ملف عبارات الحكم غير مدعومة")
    version, entries = document.get("version"), document.get("terms")
    if not isinstance(version, int) or not isinstance(entries, list) or not entries:
        raise RulesetError("ملف عبارات الحكم بلا إصدار أو بلا عبارات")
    items: list[Term] = []
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) - {_IMPROVEMENT} != _FIELDS:
            raise RulesetError("مدخل عبارات الحكم بحقول degree و entity_wide و patterns، ومعها"
                               f" {_IMPROVEMENT} اختيارياً")  # fmt: skip
        patterns, improvement = entry["patterns"], entry.get(_IMPROVEMENT, False)
        if not isinstance(improvement, bool):
            raise RulesetError(f"{_IMPROVEMENT} قيمة true أو false")
        if entry["degree"] not in DEGREES or not isinstance(entry["entity_wide"], bool):
            raise RulesetError("درجة إثبات غير معروفة في عبارات الحكم")
        if not isinstance(patterns, list) or not all(isinstance(p, str) for p in patterns):
            raise RulesetError("patterns قائمة نصوص")
        items += [Term(entry["degree"], entry["entity_wide"], compile_pattern(p, loose=True),
                       improvement) for p in patterns]  # fmt: skip
    return Terms(version, tuple(items))


@lru_cache(maxsize=1)
def load_terms(path: Path = TERMS_PATH) -> Terms:
    # محمّل آمن يرفض المفاتيح المكررة (مشتق من SafeLoader)
    return parse_terms(yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader))  # noqa: S506


def split_sentences(text: str) -> Iterator[tuple[int, int]]:
    """مديات الجمل. الوسوم بعد علامة النهاية على السطر نفسه تتبع الجملة قبلها. جزء بلا حرف ولا رقم
    ولا وسم ليس جملة."""
    masked = mask_markers(text)
    start = 0
    while start < len(text):
        item = _LIST_MARKER.match(masked, start)  # رقم بند القائمة جزء من جملته
        match = _END.search(masked, item.end() if item else start)
        end = match.end() if match else len(text)
        if match and match.group(0) != "\n":
            trailing = _TRAILING.match(text, end)
            end = trailing.end() if trailing else end
        body = text[start:end]
        if any(c.isalnum() for c in body):
            lead = len(body) - len(body.lstrip())
            yield start + lead, start + len(body.rstrip())
        start = end


def _uuid(raw: str) -> UUID | None:
    try:
        value = UUID(raw)
    except ValueError:
        return None
    return value if str(value) == raw.lower() else None


def _marks(text: str, start: int, end: int) -> tuple[dict[str, list[UUID]], list[tuple[str, str]]]:
    """المعرّفات بنوع الوسم، والوسوم التي لا تُقرأ (نوع مجهول أو معرّف غير صالح)."""
    found: dict[str, list[UUID]] = {"CL": [], "EV": [], "DR": []}
    bad: list[tuple[str, str]] = []
    for any_mark in _ANY_MARKER.finditer(text, start, end):
        known = MARKER.fullmatch(any_mark.group(0))
        value = _uuid(known.group(2)) if known else None
        if known is None or value is None:
            bad.append((known.group(1) if known else "", any_mark.group(0)))
        elif value not in found[known.group(1)]:
            found[known.group(1)].append(value)
    return found, bad


def check_judgement(
    text: str, refs: References, *, require_claim: bool = True, terms: Terms | None = None
) -> JudgementReport:
    """يفحص كل جملة. ``require_claim=False`` لنص لا يصدر حكماً (التوصية): الوسوم والعبارات لا
    تُطلب، والوسوم الموجودة تُفحص."""
    terms = terms or load_terms()
    hits = terms.find(mask_markers(text))
    sentences: list[Sentence] = []
    findings: list[JudgementFinding] = []
    for start, end in split_sentences(text):
        marks, bad = _marks(text, start, end)

        def add(code: str, message: str, at: tuple[int, int] = (start, end),
                severity: Literal["block", "warn"] = "block") -> None:  # fmt: skip
            findings.append(JudgementFinding(code, *at, message, severity))

        for kind, raw in bad:
            code = TG_BAD_CLAIM if kind == "CL" else TG_BAD_REFERENCE
            add(code, f"وسم إسناد غير صالح: «{raw}»")
        for claim in marks["CL"]:
            if claim not in refs.claims:
                add(TG_BAD_CLAIM, f"الادعاء {claim} ليس من ادعاءات هذه المسودة")
            elif refs.claims[claim].degree is None:
                add(TG_UNPROVEN, f"الادعاء {claim} بلا دليل معتمد يسنده")
        for name, values, allowed in (("الدليل", marks["EV"], refs.evidence),
                                      ("سجل القرار", marks["DR"], refs.records)):  # fmt: skip
            for value in values:
                if value not in allowed:
                    add(TG_BAD_REFERENCE, f"{name} {value} ليس من أسانيد هذه المسودة المعتمدة")
        inside = [h for h in hits if h[0] < end and h[1] > start]
        heading = text[start:end].startswith("#")
        cited = bool(marks["EV"] or marks["DR"])
        judged = bool(marks["CL"] or inside or not (cited or heading))
        sentences.append(Sentence(start, end, "judgement" if judged else
                                  "heading" if heading and not cited else "fact",
                                  tuple(marks["CL"]), tuple(marks["EV"]),
                                  tuple(marks["DR"])))  # fmt: skip
        if not require_claim:
            continue
        if not marks["CL"]:
            if judged:
                shown = f": «{text[inside[0][0] : inside[0][1]]}»" if inside else ""
                add(TG_NO_CLAIM, f"جملة حكم بلا claim_id{shown}")
            else:
                add(TG_FACT, "جملة بلا ادعاء: يؤكد المراجع أنها واقعة لا حكم", severity="warn")
            continue
        bases = [refs.claims[c] for c in marks["CL"] if c in refs.claims]
        _wording(text, inside, bases, add)
    return JudgementReport(tuple(sentences), tuple(findings), terms.version)


def _wording(
    text: str, hits: Collection[tuple[int, int, Kind, Term]], bases: list[ClaimBasis], add: Any
) -> None:
    """العبارة لا تتجاوز أضعف ادعاء في جملتها. المطابقة الجزئية تُرفع للمراجعة ولا تمر بصمت."""
    ranks = [DEGREES.index(b.degree) for b in bases if b.degree is not None]
    if not ranks:
        return  # الادعاء نفسه محجوب (TG-031 أو TG-036)
    seen: set[tuple[str, int]] = set()
    for start, end, kind, term in sorted(hits, key=lambda h: (h[0], h[2] != "exact", -h[1])):
        severity = "block" if kind == "exact" else "warn"
        shown = f"«{text[start:end]}»"
        if DEGREES.index(term.degree) > min(ranks) and (TG_OVER_DEGREE, start) not in seen:
            seen.add((TG_OVER_DEGREE, start))
            add(TG_OVER_DEGREE,
                f"العبارة {shown} تتطلب درجة «{DEGREE_AR[term.degree]}»، والأدلة المعتمدة تثبت"
                f" «{DEGREE_AR[DEGREES[min(ranks)]]}» فقط", (start, end), severity)  # fmt: skip
        elif (term.measured_improvement and not all(b.improved for b in bases)
              and not {(TG_OVER_DEGREE, start), (TG_NOT_IMPROVED, start)} & seen):  # fmt: skip
            seen.add((TG_NOT_IMPROVED, start))
            add(TG_NOT_IMPROVED,
                f"العبارة {shown} تتطلب تحسناً مقيساً، والأدلة المعتمدة لا تثبته؛ بلوغ المستهدف وحده"
                " ليس تحسناً", (start, end), severity)  # fmt: skip
        uncovered = term.entity_wide and not all(b.entity_covered for b in bases)
        if uncovered and (TG_ENTITY_WIDE, start) not in seen:
            seen.add((TG_ENTITY_WIDE, start))
            add(TG_ENTITY_WIDE,
                f"العبارة {shown} تعمم على الجهة كلها، وأدلة الادعاء لا تغطي كل إداراتها",
                (start, end), severity)  # fmt: skip
