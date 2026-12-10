"""أمر ``certify`` لأداة G2: درجات المراجع ← نجاح أو إخفاق لكل محول ونموذج (T-010؛ DS-05.R007).

- **العتبة** من ``config/defaults.toml`` (``g2.*``) ومصدرها mvp-acceptance A4: الفقرة ناجحة إن كان
  متوسط معاييرها الخمسة ≥ ``pass_score``، والسجل ناجح إن نجح ≥ ``pass_ratio`` من فقراته. الحساب
  بكسور دقيقة، فالحد نفسه ناجح. سجل بأقل من ``min_paragraphs`` فقرة (04-roadmap G2) ←
  ``insufficient``.
- **صف بلا نص** (رفض أو تعذر في ``run``) فقرة لم تنجح: لا تنازل (P-09).
- **المرشح** ناجح إن نجحت كل سجلاته المقيَّمة، وراسب إن رسب أي منها، وإلا ``insufficient``.
- **لا كتابة:** الأمر يطبع التغيير الدقيق في ``config/model-routing.yaml`` ولا يكتبه؛ الاعتماد قرار
  بشري (CLAUDE.md §3.3، §3.4)، ويطبقه إنسان بمراجعة وإيداع.
"""

from __future__ import annotations

import csv
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Literal

from app.model_gateway.g2.run import COLUMNS, RUBRIC
from app.model_gateway.routing import ChainEntry, RoutingConfig
from app.shared.config import Setting, load_defaults

Outcome = Literal["pass", "fail", "insufficient"]
OUTCOME_AR: Mapping[str, str] = {"pass": "ناجح", "fail": "راسب", "insufficient": "غير كافٍ"}


class ScoresError(ValueError):
    """ملف درجات ناقص أو غير صالح: لا حكم."""


@dataclass(frozen=True)
class Threshold:
    score_min: int
    score_max: int
    pass_score: Fraction
    pass_ratio: Fraction
    min_paragraphs: int

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> Threshold:
        settings = load_defaults() if settings is None else settings

        def value(key: str) -> Fraction:
            return Fraction(str(settings[f"g2.{key}"].value))

        return cls(
            int(value("score_min")),
            int(value("score_max")),
            value("pass_score"),
            value("pass_ratio"),
            int(value("min_paragraphs")),
        )


@dataclass(frozen=True)
class Verdict:
    entry: ChainEntry
    register: str
    paragraphs: int
    passed: int
    outcome: Outcome


def read_scores(path: Path) -> list[dict[str, str]]:
    try:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
            if missing:
                raise ScoresError(f"أعمدة ناقصة: {', '.join(missing)}")
            return list(reader)
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise ScoresError(f"تعذرت قراءة ملف الدرجات: {path.name}") from exc


def _row_passes(row: Mapping[str, str], line: int, threshold: Threshold) -> bool:
    if row["status"] != "generated":
        return False
    scores: list[int] = []
    for criterion in RUBRIC:
        raw = (row[criterion] or "").strip()
        if not raw.isdecimal() or not threshold.score_min <= int(raw) <= threshold.score_max:
            raise ScoresError(
                f"السطر {line}: درجة '{criterion}' ناقصة أو خارج "
                f"{threshold.score_min}..{threshold.score_max}"
            )
        scores.append(int(raw))
    return Fraction(sum(scores), len(scores)) >= threshold.pass_score


def evaluate(rows: Sequence[Mapping[str, str]], threshold: Threshold) -> list[Verdict]:
    if not rows:
        raise ScoresError("ملف الدرجات بلا صفوف")
    groups: dict[tuple[ChainEntry, str], dict[str, bool]] = defaultdict(dict)
    for line, row in enumerate(rows, start=2):  # السطر 1 العناوين
        key = (ChainEntry(row["adapter"], row["model"]), row["register"])
        if row["paragraph_id"] in groups[key]:
            raise ScoresError(f"السطر {line}: فقرة مكررة للمرشح والسجل نفسيهما")
        groups[key][row["paragraph_id"]] = _row_passes(row, line, threshold)
    verdicts: list[Verdict] = []
    for (entry, register), results in groups.items():
        total, passed = len(results), sum(results.values())
        outcome: Outcome
        if total < threshold.min_paragraphs:
            outcome = "insufficient"
        elif Fraction(passed, total) >= threshold.pass_ratio:
            outcome = "pass"
        else:
            outcome = "fail"
        verdicts.append(Verdict(entry, register, total, passed, outcome))
    return verdicts


def candidate_outcomes(verdicts: Iterable[Verdict]) -> dict[ChainEntry, Outcome]:
    by_entry: dict[ChainEntry, set[Outcome]] = defaultdict(set)
    for verdict in verdicts:
        by_entry[verdict.entry].add(verdict.outcome)
    result: dict[ChainEntry, Outcome] = {}
    for entry, outcomes in by_entry.items():
        if "fail" in outcomes:
            result[entry] = "fail"
        elif outcomes == {"pass"}:
            result[entry] = "pass"
        else:
            result[entry] = "insufficient"
    return result


def proposed_changes(
    outcomes: Mapping[ChainEntry, Outcome], routing: RoutingConfig
) -> list[tuple[ChainEntry, bool, bool]]:
    """``(المرشح، القيمة الحالية، المقترحة)`` حيث تختلف فقط؛ ``insufficient`` لا يغير شيئاً."""
    known = set(routing.candidates())
    unknown = sorted(f"{e.adapter}/{e.model}" for e in outcomes if e not in known)
    if unknown:
        raise ScoresError(f"مرشح غير معرّف في ملف التوجيه: {', '.join(unknown)}")
    changes: list[tuple[ChainEntry, bool, bool]] = []
    for entry, outcome in outcomes.items():
        if outcome == "insufficient":
            continue
        current, target = routing.model(entry).g2_certified, outcome == "pass"
        if current != target:
            changes.append((entry, current, target))
    return changes


def _yaml_bool(value: bool) -> str:
    return "true" if value else "false"


def render_report(
    verdicts: Sequence[Verdict], changes: Sequence[tuple[ChainEntry, bool, bool]]
) -> str:
    lines = ["النتيجة لكل محول ونموذج وسجل (الفقرات الناجحة / المقيَّمة):"]
    for v in sorted(verdicts, key=lambda v: (v.entry.adapter, v.entry.model, v.register)):
        lines.append(
            f"  {v.entry.adapter}/{v.entry.model}  {v.register}: {v.passed}/{v.paragraphs}"
            f"  ← {OUTCOME_AR[v.outcome]}"
        )
    for entry, outcome in candidate_outcomes(verdicts).items():
        lines.append(f"المرشح {entry.adapter}/{entry.model}: {OUTCOME_AR[outcome]}")
    if not changes:
        lines.append("لا تغيير مقترح في config/model-routing.yaml.")
        return "\n".join(lines)
    lines.append(
        "التغيير المقترح في config/model-routing.yaml (لم تكتبه الأداة؛ الاعتماد قرار بشري "
        "يطبقه إنسان بمراجعة وإيداع):"
    )
    for entry, current, target in changes:
        lines += [
            "adapters:",
            f"  {entry.adapter}:",
            "    models:",
            f"      {entry.model}:",
            f"        g2_certified: {_yaml_bool(target)}  # كانت {_yaml_bool(current)}",
        ]
    return "\n".join(lines)
