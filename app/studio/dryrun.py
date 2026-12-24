"""التشغيل الجاف وتقرير 80/15/5 (C22 الخطوتان 3 و 4، T-114؛ DS-03.R009، DS-09.R003).

``simulate`` دالة نقية: لا اتصال قاعدة ولا بوابة نماذج ولا محرك في توقيعها، فلا أثر جانبي ممكن منها.
كل حالة تُصنَّف وتُسجَّل خطوات الوكيل **المنوية** عليها من مهارات فريقه بترتيب الدورة، و
``executed`` دائماً ``false``.

- **حالة القالب:** بُعد ثابت ← ``outcome`` قاعدته (``auto`` ما لم تسلم الحالة إلى إنسان)، وهي
  محسومة بالقاعدة فلا تمنع التقديم؛ سؤال سياسة ← نتيجة الخيار الذي اختاره الإنسان؛ بلا بُعد ←
  ``escalate`` حتى يقرر الإنسان.
- **حالة تاريخية** (معيار من آخر تشغيل فجوات): مُقاس بلا فجوة ← ``auto``؛ فيه فجوات ← ``review``؛
  غير مُقاس ← ``escalate``.
- **سجل سابق** (``past``، مسودة دراسة T-209-cont): المقبول ← ``review``؛ والمرفوض أو المتوقف ←
  ``escalate`` حتى يقرر الإنسان. تصنيف للسجل المحفوظ، لا إعادة تشغيل للوكيل عليه.

**النسب** تُقاس على عدد الحالات ولا تُفرض على البيانات: ``within_targets`` = المغطى آلياً ≥ الهدف
**و** المُصعَّد ≤ الهدف (المقارنة بالأعداد الصحيحة لا بالنسبة المقرّبة). الخروج عنها يلزمه إقرار مسبب
من معتمد الإدارة، والحالة المُصعَّدة بلا قرار بشري تمنع التقديم.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from app.agents.api import SkillManifest, Team
from app.shared.config import Setting, load_defaults
from app.studio.blueprints import Blueprint

OUTCOMES = ("auto", "review", "escalate")
DECISIONS = {"review": "يعرض الوكيل هذه الحالة على المسؤول قبل أي إجراء",
             "stop": "يتوقف الوكيل عند هذه الحالة ويحيلها إلى المسؤول"}  # fmt: skip
RECOMMENDED = "review"
STOP_AR = "يتوقف ويسأل المسؤول"


@dataclass(frozen=True)
class SafetyTargets:
    auto_min: int
    escalate_max: int

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> SafetyTargets:
        s = load_defaults() if settings is None else settings
        return cls(int(s["studio.safety_net.auto_min_percent"].value),
                   int(s["studio.safety_net.escalate_max_percent"].value))  # fmt: skip


@dataclass(frozen=True)
class CriterionFact:
    """حقيقة معيار من تشغيل الفجوات: ``member`` المسؤول عنه في الخطة."""

    code: str
    measured: bool
    gaps: int
    member: str


def _intended(skill: SkillManifest) -> dict[str, Any]:
    action = (f"تشغيل المحرك الحتمي {skill.engine_ref}" if skill.kind == "deterministic"
              else "صياغة مقترح يُعرض على المراجع")  # fmt: skip
    return {"skill": skill.id, "stage": skill.stage, "action_ar": action,
            "requires_human_approval": skill.requires_human_approval}  # fmt: skip


def _case(
    case_id: str, title: str, source: str, member: str, dimension: str | None, outcome: str,
    rule: str, resolved: bool, teams: Mapping[str, Team],
) -> dict[str, Any]:  # fmt: skip
    steps = [_intended(s) for s in teams[member].skills]
    if outcome == "auto":  # ما يحتاج اعتماداً بشرياً ليس تغطية آلية
        steps = [s for s in steps if not s["requires_human_approval"]]
    if outcome == "escalate":
        steps = []
    return {"id": case_id, "title_ar": title, "source": source, "member": member,
            "dimension": dimension, "outcome": outcome, "rule_ar": rule, "resolved": resolved,
            "intended_actions": steps, "executed": False}  # fmt: skip


def simulate(
    blueprint: Blueprint, answers: Mapping[str, str], decisions: Mapping[str, str],
    teams: Mapping[str, Team], targets: SafetyTargets, facts: Sequence[CriterionFact] = (),
    past: Mapping[str, tuple[str, bool]] | None = None,
) -> dict[str, Any]:  # fmt: skip
    """``teams`` بترتيب الخطة؛ حالات القالب على آخر عضو فيها (المتخصص حيث وُجد). كل إجابة مطلوبة:
    سؤال بلا إجابة ← ``KeyError`` (الخدمة تفحصه قبلها)."""
    builtin = {d.id: d for d in blueprint.builtin}
    subject = list(teams)[-1]
    cases = []
    verdict: tuple[str, str, bool]
    for case in blueprint.cases:
        question = blueprint.question(case.dimension) if case.dimension else None
        if case.dimension in builtin:
            fixed = builtin[case.dimension]
            verdict = (fixed.outcome, fixed.rule_ar, True)
        elif question is not None:
            option = question.option(answers[question.id])
            if option is None:
                raise KeyError(question.id)
            verdict = (option.outcome, option.rule_ar, True)
        else:
            verdict = _decided(decisions.get(case.id), "حالة لا تغطيها قاعدة ولا إجابة")
        outcome, rule, resolved = verdict
        cases.append(_case(case.id, case.title_ar, "synthetic", subject, case.dimension, outcome,
                           rule, resolved, teams))  # fmt: skip
    for fact in facts:
        case_id = f"criterion_{fact.code}"
        if not fact.measured:
            verdict = _decided(decisions.get(case_id), "معيار بلا متطلبات أدلة مُقاسة")
        elif fact.gaps:
            verdict = ("review", "فجوات مفتوحة تُعرض مسوداتها ومعالجتها على المراجع", True)
        else:
            verdict = ("auto", "المعيار مُقاس من أدلة معتمدة بلا فجوة مفتوحة", True)
        outcome, rule, resolved = verdict
        cases.append(_case(case_id, f"المعيار {fact.code}", "historical", fact.member, None,
                           outcome, rule, resolved, teams))  # fmt: skip
    for case_id, (title, settled) in (past or {}).items():
        verdict = (
            ("review", "نتيجة سابقة راجعها إنسان، ومثلها يُعرض على المراجع", True)
            if settled
            else _decided(decisions.get(case_id), "سجل سابق يحتاج قرارك في مثله")
        )
        outcome, rule, resolved = verdict
        cases.append(_case(case_id, title, "historical", subject, None, outcome, rule, resolved,
                           teams))  # fmt: skip
    return report(cases, targets, blueprint)


def _decided(choice: str | None, reason: str) -> tuple[str, str, bool]:
    if choice is None:
        return "escalate", reason, False
    return ("review" if choice == "review" else "escalate"), DECISIONS[choice], True


def percent(part: int, whole: int) -> str:
    value = Decimal(part * 100) / Decimal(whole)
    return str(value.quantize(Decimal("0.1"), ROUND_HALF_UP))


def report(
    cases: Sequence[dict[str, Any]], targets: SafetyTargets, blueprint: Blueprint
) -> dict[str, Any]:  # fmt: skip
    total = len(cases)
    counts = Counter(c["outcome"] for c in cases)
    dimensions = len(blueprint.builtin) + len(blueprint.domain.questions)
    return {
        "execution_mode": "dry_run", "executed": False, "total": total,
        "counts": {o: counts[o] for o in OUTCOMES},
        "shares_percent": {o: percent(counts[o], total) for o in OUTCOMES},
        "targets_percent": {"auto_min": targets.auto_min, "escalate_max": targets.escalate_max},
        "within_targets": counts["auto"] * 100 >= targets.auto_min * total
        and counts["escalate"] * 100 <= targets.escalate_max * total,
        "builtin_dimension_percent": percent(len(blueprint.builtin), dimensions),
        "unresolved": [c["id"] for c in cases if not c["resolved"]],
        "cases": list(cases),
    }  # fmt: skip
