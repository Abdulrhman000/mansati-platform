"""قوالب المجالات للمصنع (C22، T-114؛ DS-03.R007، DS-03.R008، DS-03.R009): بيانات تُراجَع بـ PR في
``config/studio/``، لا كود يكتبها ولا تتغير وقت التشغيل.

**قاعدة 80/15/5 مفروضة بنيةً عند التحميل** (فشل مغلق ``BlueprintInvalid``):

- **بُعد ثابت**: ``dimensions`` المشتركة وأبعاد المجال. لا يُسأل عنه العميل أبداً، فلا يوجد سؤال
  بمعرّف بُعد ثابت. حالته ضمن 80% المغطاة آلياً ما لم تسلمها قاعدته إلى إنسان (``outcome``).
- **سؤال سياسة** (15%): من 3 إلى 5 أسئلة (إعداد ``studio.explorer.*``)، كل منها اختيار من متعدد
  وله إجابة موصى بها من خياراته نفسها، تُعتمد بضغطة.
- **غير مغطى** (5%): حالة ``dimension = null`` يكشفها التشغيل الجاف وتُسأل عنها مرة واحدة.

كل بُعد وسؤال يظهر في حالة واحدة على الأقل، فلا قاعدة بلا اختبار. ``angle`` زاوية النظر (تشغيل،
ومخاطر، وتجربة، ونظام) للعرض؛ تحليل DS-03.R010 المتعدد الجولات ليس هنا.
"""

from __future__ import annotations

import json
import unicodedata
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError

from app.framework.api import Grant, default_registry, grant_issues, skill_grants
from app.shared.config import Setting, load_defaults

STUDIO_DIR = Path(__file__).resolve().parents[2] / "config" / "studio"

Ident = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{1,39}$")]
Text = Annotated[str, StringConstraints(min_length=2, max_length=300, strip_whitespace=True)]
Angle = Literal["operations", "risk", "experience", "legal"]
Outcome = Literal["auto", "review", "escalate"]


class BlueprintInvalid(ValueError):
    """قالب مخالف: لا إقلاع للمصنع به."""


class _Closed(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Dimension(_Closed):
    id: Ident
    title_ar: Text
    rule_ar: Text
    angle: Angle
    outcome: Outcome = "auto"
    """``auto`` لما تفرضه المنصة وحدها ولو كان منعاً؛ وقاعدة تسلم الحالة إلى إنسان ``review`` أو
    ``escalate``."""


class Option(_Closed):
    id: Ident
    label_ar: Text
    rule_ar: Text
    outcome: Literal["review", "escalate"]


class Question(_Closed):
    id: Ident
    title_ar: Text
    angle: Angle
    text_ar: Text
    recommended: Ident
    options: tuple[Option, ...] = Field(min_length=2, max_length=5)

    def option(self, option_id: str) -> Option | None:
        return next((o for o in self.options if o.id == option_id), None)


class Case(_Closed):
    id: Ident
    title_ar: Text
    dimension: Ident | None


class Subtask(_Closed):
    id: Ident
    title_ar: Text


class ReferenceGrant(_Closed):
    """مرجع مسموح لوكلاء المجال وأغراضه، من سجل المراجع (T-119)."""

    reference_id: str
    purposes: tuple[str, ...] = Field(min_length=1)

    def grant(self) -> Grant:
        return Grant(self.reference_id, frozenset(self.purposes))


class Specialist(_Closed):
    """متخصص بمهارة استشارية واحدة، يطلبه إنسان للفرقة. مراجعه مراجع مهارته، بلا أداة ولا صلاحية
    تخصه."""

    key: Ident
    name_ar: Text
    goal_ar: Text
    skill: str


class TeamTemplate(_Closed):
    """مهارات الفرقة من الكتالوج المعتمد: الاستشاري (``macro``) والمتخصص (``micro``)."""

    pack: Ident
    code_prefix: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2,6}$")]
    macro: tuple[str, ...] = Field(min_length=1)
    micro: tuple[str, ...] = Field(min_length=1)
    specialists: tuple[Specialist, ...] = ()


class Universal(_Closed):
    version: str
    dimensions: tuple[Dimension, ...] = Field(min_length=1)
    cases: tuple[Case, ...] = Field(min_length=1)


class Domain(_Closed):
    id: Ident
    version: str
    name_ar: Text
    keywords_ar: tuple[Text, ...] = Field(min_length=1)
    persona_ar: Text
    steps_ar: tuple[Text, ...] = Field(min_length=1)
    failure_criteria_ar: tuple[Text, ...] = Field(min_length=1)
    subtasks: tuple[Subtask, ...] = Field(min_length=1)
    dimensions: tuple[Dimension, ...]
    questions: tuple[Question, ...]
    cases: tuple[Case, ...]
    team: TeamTemplate | None
    """``None``: لا مهارات معتمدة للمجال في الكتالوج بعد؛ الميثاق يُكتب ولا تُبنى فرقة."""
    references: tuple[ReferenceGrant, ...] = ()
    """القائمة القصوى لوكلاء المجال؛ مجال بلا قائمة لا يُعطى وكلاؤه مرجعاً."""


@dataclass(frozen=True)
class ExplorerLimits:
    min_questions: int
    max_questions: int

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> ExplorerLimits:
        s = load_defaults() if settings is None else settings
        return cls(int(s["studio.explorer.min_questions"].value),
                   int(s["studio.explorer.max_questions"].value))  # fmt: skip


@dataclass(frozen=True)
class Blueprint:
    """المجال ومعه الأبعاد والحالات المشتركة."""

    domain: Domain
    version: str
    builtin: tuple[Dimension, ...]
    cases: tuple[Case, ...]

    @property
    def id(self) -> str:
        return self.domain.id

    def question(self, question_id: str) -> Question | None:
        return next((q for q in self.domain.questions if q.id == question_id), None)


def compose(universal: Universal, domain: Domain, limits: ExplorerLimits) -> Blueprint:
    builtin = (*universal.dimensions, *domain.dimensions)
    cases = (*universal.cases, *domain.cases)
    policy = [q.id for q in domain.questions]
    classes = [d.id for d in builtin] + policy
    problems = []
    if len(set(classes)) != len(classes):
        problems.append("بُعد في أكثر من فئة: البُعد الثابت لا يُسأل عنه")
    if not limits.min_questions <= len(policy) <= limits.max_questions:
        problems.append(f"الأسئلة خارج {limits.min_questions}..{limits.max_questions}")
    problems += [f"{q.id}: الإجابة الموصى بها ليست من الخيارات" for q in domain.questions
                 if q.option(q.recommended) is None]  # fmt: skip
    problems += [f"{q.id}: خيار مكرر" for q in domain.questions
                 if len({o.id for o in q.options}) != len(q.options)]  # fmt: skip
    if len({c.id for c in cases}) != len(cases):
        problems.append("حالة مكررة")
    if len({t.id for t in domain.subtasks}) != len(domain.subtasks):
        problems.append("مهمة فرعية مكررة")
    covered = {c.dimension for c in cases if c.dimension is not None}
    if covered - set(classes):
        problems.append(f"حالات لأبعاد غير معرّفة: {', '.join(sorted(covered - set(classes)))}")
    if set(classes) - covered:
        problems.append(f"أبعاد بلا حالة: {', '.join(sorted(set(classes) - covered))}")
    problems += _reference_problems(domain)
    if problems:
        raise BlueprintInvalid(f"قالب {domain.id}: " + "؛ ".join(problems))
    return Blueprint(domain, f"{universal.version}+{domain.version}", builtin, cases)


def _reference_problems(domain: Domain) -> list[str]:
    grants = [r.grant() for r in domain.references]
    problems = grant_issues(grants)
    rows = default_registry().rows
    problems += [f"المرجع {g.reference_id} ليس لمجال {domain.id} في السجل" for g in grants
                 if g.reference_id in rows and domain.id not in rows[g.reference_id].domains
                 ]  # fmt: skip
    offered = {g.reference_id: g.purposes for g in grants}
    specialists = () if domain.team is None else domain.team.specialists
    if len({s.key for s in specialists}) != len(specialists):
        problems.append("متخصص مكرر")
    for s in specialists:
        wider = [g for g in skill_grants(s.skill)
                 if not g.purposes <= offered.get(g.reference_id, frozenset())]  # fmt: skip
        if wider or not skill_grants(s.skill):
            problems.append(f"مراجع المتخصص {s.key} خارج قائمة المجال أو غير محددة")
    return problems


def load(
    root: Path = STUDIO_DIR, limits: ExplorerLimits | None = None
) -> dict[str, Blueprint]:  # fmt: skip
    limits = limits or ExplorerLimits.from_defaults()
    out: dict[str, Blueprint] = {}
    try:
        universal = Universal.model_validate(_read(root / "universal.json"))
        for path in sorted((root / "blueprints").glob("*.json")):
            domain = Domain.model_validate(_read(path))
            if domain.id != path.stem:
                raise BlueprintInvalid(f"{path.name}: المعرّف لا يطابق اسم الملف")
            out[domain.id] = compose(universal, domain, limits)
    except (OSError, ValidationError, json.JSONDecodeError) as exc:
        raise BlueprintInvalid(f"قالب غير صالح: {exc}") from exc
    if not out:
        raise BlueprintInvalid("لا قوالب مجالات")
    return out


def _read(path: Path) -> object:
    return json.loads(path.read_text(encoding="utf-8"))


_FOLD = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ى": "ي", "ة": "ه", "ـ": None})


def fold(text: str) -> str:
    """توحيد الهمزات والتاء المربوطة وحذف التشكيل للمطابقة وحدها، لا للعرض."""
    plain = "".join(c for c in unicodedata.normalize("NFKC", text) if not unicodedata.combining(c))
    return plain.translate(_FOLD)


_PREFIXES = ("", "ال", "و", "وال", "ب", "بال", "ل", "لل", "ف")


def classify(goal: str, blueprints: Mapping[str, Blueprint]) -> list[str]:
    """مجالات الهدف مرتبة بعدد كلماتها المطابقة: أول عنصر وحده في الصدارة وإلا القائمة كلها.

    حتمي بلا نموذج: كلمة كاملة بعد نزع سابقة شائعة. التعادل أو غياب المطابقة قرار للإنسان."""
    words = "".join(c if c.isalnum() else " " for c in fold(goal)).split()
    joined = f" {' '.join(words)} "
    scores: dict[str, int] = {}
    for key, bp in blueprints.items():
        hits = sum(any(f" {p}{fold(k)} " in joined for p in _PREFIXES)
                   for k in bp.domain.keywords_ar)  # fmt: skip
        if hits:
            scores[key] = hits
    top = max(scores.values(), default=0)
    return sorted(k for k, v in scores.items() if v == top)


def subtasks_of(blueprint: Blueprint, chosen: Sequence[str] | None) -> list[Subtask]:
    """مهام الفرقة الفرعية من القائمة المغلقة؛ ``None`` = كلها. معرّف خارجها ← ``KeyError``."""
    known = {t.id: t for t in blueprint.domain.subtasks}
    return [known[i] for i in dict.fromkeys(chosen or known)]
