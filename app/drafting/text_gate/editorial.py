"""ملاحظات السبك والترقيم الحتمية (C7، T-112؛ DS-05.R003).

الجزء الحتمي من تمريرة المحرر الذي لا ترصده حزمة الأسلوب. كلها تنبيه ``warn`` لا يحجب:

- ``TG-050`` و ``TG-051``: عبارات من ``editorial-patterns.yaml``. و ``TG-052`` («على التوالي») أُلغي
  بقرار المالك (Q-324) لأنه نبّه على استعمال سليم، ولا يُعاد رمزه لقاعدة أخرى.
- ``TG-053``: نفي مبتور بأسلوب الإنجليزية في آخر الجملة («أنا آكل السمك، أحمد لا»).
- ``TG-054``: علامة ترقيم لاتينية بعد كلمة عربية (بند الحزمة G13)، أو علامة مكررة.

الحد: المبني للمجهول بلا تشكيل («كتب التقرير») لا يعرفه مطابق حتمي؛ يُرصد منه ما ذُكر فاعله بعده،
وصيغة «تم» في الحزمة، والباقي للناقد التحريري والمراجع. لا إعادة كتابة.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml

from app.drafting.text_gate.judgement import split_sentences
from app.drafting.text_gate.matcher import Pattern, compile_pattern
from app.drafting.text_gate.normalize import normalize, normalize_key
from app.drafting.text_gate.numbers import mask_markers
from app.drafting.text_gate.ruleset import CONFIG_DIR, RulesetError, _UniqueKeyLoader

EDITORIAL_PATH = CONFIG_DIR / "editorial-patterns.yaml"
FORMAT_VERSION = 1
TG_ELLIPSIS, TG_PUNCTUATION = "TG-053", "TG-054"
_PACK_PUNCTUATION = "G13"
_FIELDS = {"id", "message_ar", "alternative_ar", "patterns"}
_ID = re.compile(r"TG-05[01]")
_GAP = " … "
"""في عبارة من الملف: كلمة أو كلمتان بين الفعل والباء («يقوم النظام بتحليل»)."""
_NOT_BETWEEN = "من إلى على في عن مع و ثم لا أن بين بينهم بينها بها به"
"""ليس بين الفعل ومصدره: بعدها معنى آخر («تقوم الخطة على برامج»)."""
_NOT_MASDAR = (
    "بين بينهم بينها بينهما بها به بهم بهما بعد بعض بل بلا بدون بدأ بدأت"
    " بدوره بدورها بدورهم بشكل بصورة بسبب"
)
"""ما يبدأ بالباء وليس مصدراً. والمعرّف («بالأساس») لا يُرصد مع الفاصل، تجنباً للتنبيه الخاطئ."""
_ELLIPSIS = re.compile(r"(?:^|[\s،؛,])(?P<word>[^\W\d_]+) لا[\s.!؟?￼]*$")
_NOT_ELLIPSIS = frozenset({"ام", "او", "ان", "الا", "كلا", "لا", "لم", "بلا"})
"""قبل «لا» في آخر الجملة، فتكون تخييراً لا نفياً مبتوراً («حضر أم لا»)."""
_ARABIC = "\u0621-\u064a\u064b-\u065f"
_LATIN_MARK = re.compile(rf"(?<=[{_ARABIC}»)￼])[^\S\n]*(?P<mark>[,;?])(?![0-9٠-٩])")
_REPEATED = re.compile(r"(?P<mark>([،؛؟!])(?:[^\S\n]*\2)+)")
_INSTEAD = {",": "،", ";": "؛", "?": "؟"}


@dataclass(frozen=True)
class EditorialRule:
    id: str
    message_ar: str
    alternative_ar: str
    patterns: tuple[Pattern, ...]


@dataclass(frozen=True)
class EditorialRules:
    version: int
    items: tuple[EditorialRule, ...]


@dataclass(frozen=True)
class EditorialFinding:
    code: str
    start: int
    end: int
    message_ar: str
    alternative_ar: str
    pack_rule_id: str | None = None


def _any_of(words: str) -> str:
    keys = "|".join(re.escape(normalize_key(w, loose=True)) for w in words.split())
    return rf"(?:{keys})(?![^\W\d_])"


def _compile(key: str) -> Pattern:
    verb, gap, tail = key.partition(_GAP)
    if not gap:
        return compile_pattern(key, loose=True)
    if tail != "بـ" or not verb.strip():
        raise RulesetError(f"الفاصل في عبارة السبك لا يأتي إلا بين فعل و «بـ»: {key}")
    head = compile_pattern(verb, loose=True).regex.pattern
    between = rf"(?: (?!{_any_of(_NOT_BETWEEN)})[^\W\d_]+){{1,2}}?"
    masdar = rf"(?!بال|{_any_of(_NOT_MASDAR)})ب(?=[^\W\d_]{{3}})"
    return Pattern(re.compile(f"{head}{between} {masdar}"), needs_end=False, strict_end=False)


def parse_editorial(document: Any) -> EditorialRules:
    if not isinstance(document, dict) or document.get("format_version") != FORMAT_VERSION:
        raise RulesetError("صيغة ملف ملاحظات السبك غير مدعومة")
    version, entries = document.get("version"), document.get("rules")
    if not isinstance(version, int) or not isinstance(entries, list) or not entries:
        raise RulesetError("ملف ملاحظات السبك بلا إصدار أو بلا قواعد")
    items: list[EditorialRule] = []
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != _FIELDS:
            raise RulesetError("قاعدة السبك بحقول id و message_ar و alternative_ar و patterns")
        rule, patterns = entry["id"], entry["patterns"]
        if not _ID.fullmatch(str(rule)) or rule in {i.id for i in items}:
            raise RulesetError(f"رمز قاعدة سبك مكرر أو غير معروف: {rule}")
        if not isinstance(patterns, list) or not patterns or not all(
            isinstance(v, str) and v.strip()
            for v in (*patterns, entry["message_ar"], entry["alternative_ar"])
        ):  # fmt: skip
            raise RulesetError(f"نصوص قاعدة السبك {rule} غير صالحة")
        items.append(EditorialRule(rule, entry["message_ar"], entry["alternative_ar"],
                                   tuple(_compile(p) for p in patterns)))  # fmt: skip
    return EditorialRules(version, tuple(items))


@lru_cache(maxsize=1)
def load_editorial(path: Path = EDITORIAL_PATH) -> EditorialRules:
    # محمّل آمن يرفض المفاتيح المكررة (مشتق من SafeLoader)
    return parse_editorial(yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader))  # noqa: S506


def check_editorial(text: str, rules: EditorialRules | None = None) -> list[EditorialFinding]:
    """ملاحظات النص بإزاحاتها، مرتبة. الوسوم محجوبة فلا تُقرأ كلمات."""
    rules = rules or load_editorial()
    masked = mask_markers(text)
    view = normalize(masked, loose=True)
    found: dict[tuple[str, int], EditorialFinding] = {}
    for rule in rules.items:
        for pattern in rule.patterns:
            for start, end, kind in pattern.finditer(view.text):
                if kind != "exact":
                    continue  # كلمة أخرى تحوي العبارة
                first, last = view.span(start, end)
                found[rule.id, first] = EditorialFinding(
                    rule.id, first, last, f"{rule.message_ar}: «{text[first:last]}»",
                    rule.alternative_ar,
                )  # fmt: skip
    for start, end in split_sentences(text):
        part = normalize(masked[start:end], loose=True)
        match = _ELLIPSIS.search(part.text)
        if match and match["word"] not in _NOT_ELLIPSIS and " " in part.text[: match.start("word")]:
            first, last = part.span(match.start("word"), match.end("word") + len(" لا"))
            found[TG_ELLIPSIS, start + first] = EditorialFinding(
                TG_ELLIPSIS, start + first, start + last,
                "نفي مبتور منقول عن الإنجليزية؛ أكمل الجملة بفعلها:"
                f" «{text[start + first : start + last]}»",
                "أما أحمد فلا يأكله",
            )  # fmt: skip
    for match in _LATIN_MARK.finditer(masked):
        mark = match["mark"]
        found[TG_PUNCTUATION, match.start("mark")] = EditorialFinding(
            TG_PUNCTUATION, *match.span("mark"), f"علامة ترقيم لاتينية في جملة عربية: «{mark}»",
            _INSTEAD[mark], _PACK_PUNCTUATION,
        )  # fmt: skip
    for match in _REPEATED.finditer(masked):
        found[TG_PUNCTUATION, match.start()] = EditorialFinding(
            TG_PUNCTUATION, *match.span(), f"علامة ترقيم مكررة: «{match['mark']}»", match[2]
        )
    return sorted(found.values(), key=lambda f: (f.start, f.code))
