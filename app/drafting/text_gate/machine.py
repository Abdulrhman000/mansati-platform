"""أنماط الكتابة الآلية في ``quality.arabic_text_gate`` (C26 و C7، T-206؛ DS-05.R002 و R003؛ L-05).

- ``TG-060``: عبارة آلية ترفض النص. ``TG-061``: عبارة تُعلَّم للمراجع، ومنها المقتبس.
- ``TG-062`` إيقاع رتيب، و ``TG-063`` بدايات متكررة، و ``TG-064`` بنود جامدة: تنبيه دائماً.

كل ملاحظة بسببها وبديل مقترح من ``machine-patterns.yaml``. لا إعادة كتابة. وموضع رصدته الحزمة لا
يتكرر هنا، وملاحظة الحزمة تبقى بحكمها: هذه القواعد تضيف ولا تخفف.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.drafting.text_gate.findings import Finding, Severity
from app.drafting.text_gate.judgement import split_sentences
from app.drafting.text_gate.matcher import Pattern, compile_pattern
from app.drafting.text_gate.normalize import normalize
from app.drafting.text_gate.numbers import mask_markers
from app.drafting.text_gate.ruleset import CONFIG_DIR, RulesetError, _UniqueKeyLoader

MACHINE_PATH = CONFIG_DIR / "machine-patterns.yaml"
FORMAT_VERSION = 1
CATEGORY = "MP"
TG_BLOCKED, TG_FLAGGED = "TG-060", "TG-061"
RHYTHM = {
    "uniform_length": ("TG-062", {"sentences", "max_spread_words", "min_words"}),
    "repeated_opening": ("TG-063", {"sentences"}),
    "rigid_list": ("TG-064", {"items", "min_share_percent"}),
}
_TEXTS = {"reason_ar", "alternative_ar"}
_WORD = re.compile(r"[^\W\d_]+")
_ITEM = re.compile(r"[ \t]*(?:[-*•]|[0-9٠-٩]{1,2}[.)\-])[ \t]*\S")
Span = tuple[int, int]


@dataclass(frozen=True)
class Phrase:
    id: str
    severity: Severity
    reason_ar: str
    alternative_ar: str
    patterns: tuple[Pattern, ...]


@dataclass(frozen=True)
class Rhythm:
    code: str
    limits: Mapping[str, int]
    reason_ar: str
    alternative_ar: str


@dataclass(frozen=True)
class MachineRules:
    version: int
    phrases: tuple[Phrase, ...]
    rhythm: Mapping[str, Rhythm]


def _said(entry: Any, fields: set[str], owner: str) -> Mapping[str, Any]:
    if not isinstance(entry, dict) or set(entry) != fields | _TEXTS:
        raise RulesetError(f"{owner}: حقول القاعدة ناقصة أو زائدة")
    if not all(isinstance(entry[k], str) and entry[k].strip() for k in _TEXTS):
        raise RulesetError(f"{owner}: لكل قاعدة سبب وبديل")
    return entry


def parse_machine(document: Any) -> MachineRules:
    if not isinstance(document, dict) or document.get("format_version") != FORMAT_VERSION:
        raise RulesetError("صيغة ملف الأنماط الآلية غير مدعومة")
    version, given = document.get("version"), document.get("phrases")
    rhythm = document.get("rhythm")
    if not isinstance(version, int) or not isinstance(given, list) or not isinstance(rhythm, dict):
        raise RulesetError("ملف الأنماط الآلية بلا إصدار أو عبارات أو إيقاع")
    phrases: list[Phrase] = []
    for raw in given:
        entry = _said(raw, {"id", "severity", "patterns"}, "phrases")
        code, keys = str(entry["id"]), entry["patterns"]
        if not re.fullmatch(r"MP-\d{2}", code) or code in {p.id for p in phrases}:
            raise RulesetError(f"رمز نمط مكرر أو غير معروف: {code}")
        if entry["severity"] not in ("block", "warn") or not isinstance(keys, list) or not keys:
            raise RulesetError(f"{code}: حكم block أو warn، وعبارة واحدة على الأقل")
        if not all(isinstance(k, str) and k.strip() for k in keys):
            raise RulesetError(f"{code}: عبارات غير صالحة")
        phrases.append(Phrase(code, entry["severity"], entry["reason_ar"], entry["alternative_ar"],
                              tuple(compile_pattern(k, loose=True) for k in keys)))  # fmt: skip
    if set(rhythm) != set(RHYTHM):
        raise RulesetError("قواعد الإيقاع الثلاث كلها لازمة")
    rules = {}
    for name, (code, fields) in RHYTHM.items():
        entry = _said(rhythm[name], fields, name)
        limits = {k: entry[k] for k in fields}
        if not all(type(v) is int and v >= 1 for v in limits.values()):
            raise RulesetError(f"{name}: الحدود أعداد صحيحة موجبة")
        rules[name] = Rhythm(code, limits, entry["reason_ar"], entry["alternative_ar"])
    return MachineRules(version, tuple(phrases), rules)


@lru_cache(maxsize=1)
def load_machine(path: Path = MACHINE_PATH) -> MachineRules:
    # محمّل آمن يرفض المفاتيح المكررة (مشتق من SafeLoader)
    return parse_machine(yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader))  # noqa: S506


def machine_findings(
    text: str, quoted: Callable[[Span], bool], taken: Sequence[Finding],
    rules: MachineRules | None = None,
) -> list[Finding]:  # fmt: skip
    """``taken`` ملاحظات الحزمة: لا تُعاد عبارة رصدتها، إلا عبارة حاجبة رصدت الحزمة موضعها تنبيهاً."""
    rules = rules or load_machine()
    found = [*_phrases(text, rules, quoted, taken)]
    lines = [m for m in re.finditer(r"[^\n]+", text) if _WORD.search(m.group())]
    items = [m.span() for m in lines if _ITEM.match(m.group())]
    prose = [m.span() for m in lines if m.span() not in items]
    for start, end in prose:  # الإيقاع داخل الفقرة الواحدة: البنود متوازية بطبعها
        spans = [(start + a, start + b) for a, b in split_sentences(text[start:end])]
        found += _uniform(text, spans, rules.rhythm["uniform_length"])
        found += _openings(text, spans, rules.rhythm["repeated_opening"])
    return found + _rigid(text, items, rules.rhythm["rigid_list"])


def _phrases(
    text: str, rules: MachineRules, quoted: Callable[[Span], bool], taken: Sequence[Finding]
) -> Iterator[Finding]:
    view = normalize(mask_markers(text), loose=True)
    seen = [(f.start, f.end, f.severity == "block") for f in taken]
    for rule in rules.phrases:  # الحاجب قبل المنبّه في الملف، فلا يتكرر الموضع بحكم أخف
        for pattern in rule.patterns:
            for start, end, kind in pattern.finditer(view.text):
                span = view.span(start, end)
                blocks = rule.severity == "block" and not quoted(span)
                if kind != "exact" or any(
                    a < span[1] and span[0] < b and (held or not blocks) for a, b, held in seen
                ):
                    continue
                seen.append((*span, blocks))
                yield _finding(TG_BLOCKED if blocks else TG_FLAGGED, rule.id, text, span,
                               rule.reason_ar, rule.alternative_ar, blocks)  # fmt: skip


def _finding(
    code: str, rule_id: str, text: str, span: Span, reason: str, alternative: str, blocks: bool
) -> Finding:
    return Finding(
        code=code, rule_id=rule_id, category=CATEGORY, start=span[0], end=span[1],
        text=text[span[0] : span[1]], alternative=alternative,
        severity="block" if blocks else "warn", needs_review=not blocks,
        match="exact" if blocks or code == TG_FLAGGED else "structural", reason=reason,
    )  # fmt: skip


def _words(text: str, span: Span) -> list[str]:
    return _WORD.findall(normalize(mask_markers(text[span[0] : span[1]]), loose=True).text)


def _uniform(text: str, spans: list[Span], rule: Rhythm) -> list[Finding]:
    """أول سلسلة جمل متقاربة الطول في الفقرة."""
    need, spread = rule.limits["sentences"], rule.limits["max_spread_words"]
    sizes = [len(_words(text, s)) for s in spans]
    for i in range(len(spans) - need + 1):
        run = sizes[i : i + need]
        if min(run) >= rule.limits["min_words"] and max(run) - min(run) <= spread:
            return [_shape(text, (spans[i][0], spans[i + need - 1][1]), rule)]
    return []


def _openings(text: str, spans: list[Span], rule: Rhythm) -> list[Finding]:
    need = rule.limits["sentences"]
    first = [(_words(text, s) or [""])[0] for s in spans]
    for i in range(len(spans) - need + 1):
        if first[i] and len(set(first[i : i + need])) == 1:
            return [_shape(text, (spans[i][0], spans[i + need - 1][1]), rule)]
    return []


def _rigid(text: str, items: list[Span], rule: Rhythm) -> list[Finding]:
    total = sum(1 for _ in split_sentences(text))
    if len(items) < rule.limits["items"] or (
        len(items) * 100 < total * rule.limits["min_share_percent"]
    ):
        return []
    return [_shape(text, (items[0][0], items[-1][1]), rule)]


def _shape(text: str, span: Span, rule: Rhythm) -> Finding:
    return _finding(rule.code, rule.code, text, span, rule.reason_ar, rule.alternative_ar, False)
