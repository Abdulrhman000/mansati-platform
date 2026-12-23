"""محرك فرز الخطوات ``triage.ladder``: التشخيص ثم سلّم المسارات الثمانية (C17 ← C25، T-202؛
DS-04.R003، DS-04.R006، T-200 §4 ZB-2 و ZB-3).

**المدخل:** نسخة قواعد (``RuleSet``)، وخطوات خط أساس مجمّد بأرقامها، وما سجله المحلل عن كل خطوة
(``Facts``). الوحدة هنا خطوة، وتقابل سطر «الإجراء» في أداة المالك، والإجراء يقابل «الخدمة» [افتراض].

**ثلاث حالات لا اثنتان:** كل شرط ``True`` أو ``False`` أو ``None`` (مدخل ناقص). الناقص يظهر باسمه،
ولا يصير صفراً ولا درجة، ولا يُقرأ «لا ينطبق».

**السلّم:** أول مسار منطبق بالترتيب الثابت. ومسار أدنى لم يُحسم لنقص مدخل يوقف السلّم عنده: لا يُقترح
أعلى منه قبل حسمه. الفعل البشري الملزم نظاماً يمنع الأتمتة والوكيل وحدهما، وما يُدّعى منه بلا مرجع
مكتوب مدخل ناقص. وكذلك الاستباقية بلا سند ومالك، والاستبدال بلا مرجع للبديل.

**الناتج اقتراح.** لا يسري منه شيء قبل اعتماد إنسان في السياق المالك.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable
from decimal import Decimal, localcontext
from typing import Annotated, Literal

from pydantic import Field

from app.engines.numbers import CONTEXT, HUNDRED, ZERO, Amount, Frozen, sorted_by
from app.engines.port import Engine, EngineResult
from app.engines.triage_rules import (
    PATHS,
    STEP_PATTERNS,
    ComplexityField,
    Path,
    Pattern,
    PatternRule,
    RuleSet,
    Text,
    Value,
    Waste,
)

MINUTES_PER_DAY = 1440
"""الانتظار زمن تقويمي (Q-328 البند 6)."""
Count = Annotated[int, Field(ge=0, le=10**7)]
Grade = Annotated[Decimal, Field(ge=0, le=5, allow_inf_nan=False)]
Verdict = tuple[bool | None, tuple[str, ...]]
"""الحكم، وأسبابه إن كان محسوماً، أو مدخلاته الناقصة إن كان ``None``."""


class Figure(Frozen):
    value: Annotated[Amount, Field(ge=0)]
    basis: Literal["measured", "estimated"]


class Items(Frozen):
    """قائمة محصورة في خط الأساس: عددها، وما فيه الدلالة منها، وما لم تُعرف دلالته."""

    total: Count
    flagged: Count
    unknown: Count


class Digital(Frozen):
    digitised: bool
    screens: Count | None = None
    fields: Count | None = None
    back_approvals: Count | None = None
    manual_interventions: Count | None = None
    data_rerequests: Count | None = None
    systems: Count | None = None


class Readiness(Frozen):
    data: Grade | None = None
    integration: Grade | None = None
    systems: Grade | None = None
    organisation: Grade | None = None
    approvals: Grade | None = None
    change: Grade | None = None


class HumanAct(Frozen):
    kind: Literal["none", "physical_inspection", "personal_judgement", "personal_presence"]
    reference_ar: Text | None = None


class Replacement(Frozen):
    available: bool
    alternative_ar: Text | None = None
    reference_ar: Text | None = None


class LifeEvent(Frozen):
    applies: bool
    event_ar: Text | None = None
    legal_basis_ar: Text | None = None
    owner_ar: Text | None = None


class Facts(Frozen):
    """ما يسجله المحلل عن خطوة وليس في خط الأساس. الغائب ناقص، لا صفر."""

    touchpoints: Count | None = None
    entities: Count | None = None
    reentries: Count | None = None
    exception_rate: Annotated[Decimal, Field(ge=0, le=1, allow_inf_nan=False)] | None = None
    maturity: Annotated[int, Field(ge=0, le=6)] | None = None
    pattern: Pattern | Literal["none"] | None = None
    """نمط وصف الخطوة كما أكده المحلل، أو ``none``."""
    digital: Digital | None = None
    readiness: Readiness = Readiness()
    human_act: HumanAct | None = None
    replacement: Replacement | None = None
    life_event: LifeEvent | None = None
    fixed_pattern: bool | None = None
    clear_rules: bool | None = None
    acceptable_risk: bool | None = None
    reversibility: Literal["reversible", "partial", "irreversible"] | None = None


class StepIn(Frozen):
    step_no: Annotated[int, Field(ge=1)]
    title_ar: str | None
    performer: Literal["customer", "employee", "unspecified"] = "unspecified"
    documents: Items | None
    approvals: Items | None
    processing_minutes: Figure | None
    waiting_minutes: Figure | None
    repetitions: Figure | None
    facts: Facts = Facts()


class LadderInputs(Frozen):
    ruleset: RuleSet
    annual_volume: Figure | None
    steps: Annotated[list[StepIn], Field(min_length=1), sorted_by("step_no")]


class PatternOut(Frozen):
    code: Pattern
    waste: Waste
    state: Literal["fired", "clear", "suggested", "missing"]
    missing: list[str]


class Rung(Frozen):
    path: Path
    state: Literal["applies", "no", "missing"]
    because: list[str]
    missing: list[str]


class StepOut(Frozen):
    step_no: int
    patterns: list[PatternOut]
    complexity: str | None
    complexity_missing: list[str]
    ladder: list[Rung]
    outcome: Literal["path", "missing", "further_analysis", "abolished"]
    path: Path | None
    blocked_at: Path | None
    """أدنى مسار لم يُحسم، حين يكون الناتج ``missing``."""
    estimated: list[str]
    """أرقام مقدّرة دخلت الحكم."""


class Measured(Frozen):
    """رقم محسوب، أو ``null`` بخطواته الناقصة."""

    value: str | None
    missing_steps: list[int]


class LadderOutput(Frozen):
    steps: list[StepOut]
    effort: dict[str, Measured]
    """الجهد بأبعاده الأربعة (T-200 §3)؛ احترافية الموظف بلا مدخل فهي ناقصة دائماً."""
    measures: dict[str, Measured]
    """مقاييس الأسبقية لـ ``triage.mcda``."""


def _least(value: Decimal | int | None, name: str, limit: Value, key: str) -> Verdict:
    """``value ≥ limit``."""
    missing = [n for n, v in ((name, value), (f"ruleset.{key}", limit.value)) if v is None]
    if missing or value is None or limit.value is None:
        return None, tuple(missing)
    return value >= limit.value, (name,)


def _any(found: Iterable[Verdict]) -> Verdict:
    found = list(found)
    fired = tuple(k for state, keys in found if state for k in keys)
    if fired:
        return True, fired
    missing = tuple(k for state, keys in found if state is None for k in keys)
    return (None, missing) if missing else (False, ())


def _all(found: Iterable[Verdict]) -> Verdict:
    """شرط واحد غير متحقق يكفي للنفي ولو نقص غيره."""
    found = list(found)
    failed = tuple(k for state, keys in found if state is False for k in keys)
    if failed:
        return False, failed
    missing = tuple(k for state, keys in found if state is None for k in keys)
    return (None, missing) if missing else (True, tuple(k for _, keys in found for k in keys))


def _flag(value: bool | None, name: str) -> Verdict:
    return value, (name,)


class _Procedure:
    """سياق الإجراء: القواعد، والنمط المقترح لكل خطوة، وعدد تكرار كل نمط فيه."""

    def __init__(self, inputs: LadderInputs) -> None:
        self.rules, self.volume = inputs.ruleset, inputs.annual_volume
        self.t = inputs.ruleset.thresholds
        phrases = sorted(self.rules.dictionary, key=lambda p: p.priority)
        self.suggested: dict[int, Pattern | None] = {}
        for s in inputs.steps:
            title = (s.title_ar or "").casefold()
            hits = (p.pattern for p in phrases if p.phrase.casefold() in title)
            self.suggested[s.step_no] = next(hits, None) if s.facts.pattern is None else None
        self.confirmed = Counter(s.facts.pattern for s in inputs.steps)

    # --- الأنماط ---

    def pattern(self, rule: PatternRule, s: StepIn) -> PatternOut:
        if rule.code in STEP_PATTERNS:
            state, missing = self._described(rule, s)
        else:
            verdict, missing = self._measured(rule, s)
            state = "missing" if verdict is None else "fired" if verdict else "clear"
        shown = list(missing) if state in ("missing", "suggested") else []
        return PatternOut(code=rule.code, waste=rule.waste, state=state, missing=shown)

    def _described(
        self, rule: PatternRule, s: StepIn
    ) -> tuple[Literal["fired", "clear", "suggested", "missing"], tuple[str, ...]]:
        """القاموس يقترح فقط، وعباراته ليست كاملة: ما لم يؤكده المحلل ناقص، ولو لم يُقترح له نمط."""
        code, limit = s.facts.pattern, rule.threshold.value
        if code is None:
            hit = self.suggested[s.step_no] == rule.code
            return "suggested" if hit else "missing", ("pattern",)
        if code != rule.code:
            return "clear", ()
        if limit is None:
            return "missing", (f"ruleset.{rule.code}",)
        if self.confirmed[code] >= limit:
            return "fired", ()
        open_steps = self.confirmed[None]  # قد يبلغ بها العدد حده
        return ("missing", ("pattern",)) if self.confirmed[code] + open_steps >= limit else (
            "clear", ())  # fmt: skip

    def _measured(self, rule: PatternRule, s: StepIn) -> Verdict:
        f, limit, code = s.facts, rule.threshold, rule.code
        if code == "WP-01":
            return self._listed(s.documents, limit, "documents", code)
        if code == "WP-02":
            return self._listed(s.approvals, limit, "approvals", code)
        if code == "WP-03":
            return self._waiting(s, limit)
        if code == "WP-04":
            return _least(f.touchpoints, "touchpoints", limit, code)
        if code == "WP-05":
            ceiling = self.t.unused_automation_maturity_max
            return _all((
                _least(f.readiness.data, "readiness.data", limit, code),
                _most(f.maturity, "maturity", ceiling, "unused_automation_maturity_max"),
            ))  # fmt: skip
        if code == "WP-06":
            if f.exception_rate is None or limit.value is None:
                return _least(f.exception_rate, "exception_rate", limit, code)
            return f.exception_rate > limit.value, ("exception_rate",)
        if code == "WP-07":
            return _least(f.reentries, "reentries", limit, code)
        return _least(f.entities, "entities", limit, code)

    @staticmethod
    def _listed(items: Items | None, limit: Value, name: str, code: str) -> Verdict:
        if items is None or limit.value is None:
            return _least(None if items is None else items.flagged, name, limit, code)
        if items.flagged >= limit.value:
            return True, (name,)
        if items.flagged + items.unknown >= limit.value:
            return None, (f"{name}.detail",)
        return False, (name,)

    def _waiting(self, s: StepIn, limit: Value) -> Verdict:
        """نسبة المعالجة إلى زمن العمل في أيام الانتظار، أو أيام الانتظار وحدها إن غابت المعالجة."""
        if s.waiting_minutes is None:
            return None, ("waiting_minutes",)
        days = s.waiting_minutes.value / MINUTES_PER_DAY
        if s.processing_minutes is None:
            return _least(days, "waiting_minutes", self.t.waiting_days, "waiting_days")
        hours = self.t.hours_per_day.value
        if limit.value is None or not hours:
            return None, ("ruleset.WP-03",)
        if days == 0:
            return False, ("waiting_minutes",)
        return s.processing_minutes.value / (days * hours * 60) < limit.value, ("waiting_minutes",)

    # --- التعقيد الرقمي ---

    def complexity(self, s: StepIn) -> tuple[Decimal | None, tuple[str, ...]]:
        """الدرجة، أو ``None`` بما ينقصها. خطوة غير مرقمنة درجتها ``None`` بلا نقص."""
        d = s.facts.digital
        if d is None:
            return None, ("digital",)
        if not d.digitised:
            return None, ()
        total, missing = ZERO, []
        for term in self.rules.complexity:
            field: ComplexityField = term.field
            value: int | None = getattr(d, field)
            if value is None:
                missing.append(f"digital.{field}")
            else:
                total += min(term.cap, max(ZERO, value - term.offset) * term.multiplier)
        return (None, tuple(missing)) if missing else (min(HUNDRED, total), ())

    # --- المسارات ---

    def rung(self, path: Path, s: StepIn, patterns: list[PatternOut]) -> Verdict:
        driven = {r.code for r in self.rules.patterns if r.drives == path}
        fired: list[Verdict] = [
            (None, tuple(p.missing)) if p.state in ("missing", "suggested")
            else (p.state == "fired", (p.code,))
            for p in patterns if p.code in driven
        ]  # fmt: skip
        if path == "simplify":
            fired.append(self._too_complex(s))
        if path == "replace":
            return self._replace(s.facts.replacement)
        if path == "proactive":
            return self._proactive(s.facts.life_event)
        if path == "automate_deterministic":
            return _all((self._no_human_act(s.facts.human_act), *self._ready(s.facts)))
        if path == "agentic_handoff":
            return self._agent(s.facts)
        return _any(fired)

    def _too_complex(self, s: StepIn) -> Verdict:
        value, missing = self.complexity(s)
        if value is None:
            return (None, missing) if missing else (False, ())
        limit = self.t.simplify_complexity
        return _least(value, "digital", limit, "simplify_complexity")

    def _cited(self, text: str | None) -> bool | None:
        """مرجع مكتوب بالطول الأدنى، أو ``None`` إن غاب أو قصر."""
        limit = self.t.reference_chars.value
        return True if text is not None and limit is not None and len(text) >= limit else None

    def _replace(self, r: Replacement | None) -> Verdict:
        if r is None or not r.available:
            return (None, ("replacement",)) if r is None else (False, ("replacement",))
        return _all((
            _flag(True if r.alternative_ar else None, "replacement.alternative_ar"),
            _flag(self._cited(r.reference_ar), "replacement.reference_ar"),
        ))  # fmt: skip

    def _proactive(self, e: LifeEvent | None) -> Verdict:
        if e is None or not e.applies:
            return (None, ("life_event",)) if e is None else (False, ("life_event",))
        return _all((
            _flag(True if e.event_ar else None, "life_event.event_ar"),
            _flag(self._cited(e.legal_basis_ar), "life_event.legal_basis_ar"),
            _flag(True if e.owner_ar else None, "life_event.owner_ar"),
        ))  # fmt: skip

    def _no_human_act(self, h: HumanAct | None) -> Verdict:
        if h is None:
            return None, ("human_act",)
        if h.kind == "none":
            return True, ("human_act",)
        cited = self._cited(h.reference_ar)
        return (False, ("human_act",)) if cited else (None, ("human_act.reference_ar",))

    def _ready(self, f: Facts) -> tuple[Verdict, Verdict]:
        grades = [g for _, g in f.readiness if g is not None]
        enough, missing = _least(len(grades), "readiness", self.t.readiness_dimensions,
                                 "readiness_dimensions")  # fmt: skip
        ready: Verdict = (None, missing or ("readiness",))
        if enough:
            mean = sum(grades, ZERO) / len(grades)
            ready = _least(mean, "readiness", self.t.auto_readiness, "auto_readiness")
        return ready, _most(f.maturity, "maturity", self.t.auto_maturity_max, "auto_maturity_max")

    def _agent(self, f: Facts) -> Verdict:
        """الشروط الستة كلها (E8). القرار غير القابل للرجوع لا يصل وكيلاً."""
        volume = None if self.volume is None else self.volume.value
        reversible = None if f.reversibility is None else f.reversibility == "reversible"
        return _all((
            self._no_human_act(f.human_act),
            _least(volume, "annual_volume", self.t.agent_volume, "agent_volume"),
            _flag(f.fixed_pattern, "fixed_pattern"), _flag(f.clear_rules, "clear_rules"),
            _least(f.readiness.data, "readiness.data", self.t.agent_data_readiness,
                   "agent_data_readiness"),
            _flag(f.acceptable_risk, "acceptable_risk"), _flag(reversible, "reversibility"),
        ))  # fmt: skip

    # --- الخطوة ---

    def step(self, s: StepIn) -> StepOut:
        patterns = [self.pattern(rule, s) for rule in self.rules.patterns]
        ladder = []
        for path in PATHS:
            verdict, keys = self.rung(path, s, patterns)
            unique = list(dict.fromkeys(keys))
            open_ = verdict is None
            ladder.append(Rung(
                path=path, state="missing" if open_ else "applies" if verdict else "no",
                because=[] if open_ else unique, missing=unique if open_ else [],
            ))  # fmt: skip
        complexity, missing = self.complexity(s)
        first = next((r for r in ladder if r.state != "no"), None)
        gone = s.facts.maturity == 6  # أُلغي أو دُمج: لا علاج
        outcome: Literal["path", "missing", "further_analysis", "abolished"]
        if gone or first is None:
            outcome, first = "abolished" if gone else "further_analysis", None
        else:
            outcome = "path" if first.state == "applies" else "missing"
        return StepOut(
            step_no=s.step_no, patterns=patterns, ladder=ladder, outcome=outcome,
            complexity=None if complexity is None else _plain(complexity),
            complexity_missing=list(missing),
            path=first.path if first is not None and outcome == "path" else None,
            blocked_at=first.path if first is not None and outcome == "missing" else None,
            estimated=[] if first is None else self._estimated(s, first),
        )  # fmt: skip

    def _estimated(self, s: StepIn, reached: Rung) -> list[str]:
        used = {"waiting_minutes": s.waiting_minutes, "processing_minutes": s.processing_minutes}
        if reached.path == "agentic_handoff":
            used["annual_volume"] = self.volume
        return [k for k, f in used.items() if f is not None and f.basis == "estimated"]


def _most(value: Decimal | int | None, name: str, limit: Value, key: str) -> Verdict:
    """``value ≤ limit``."""
    if value is None or limit.value is None:
        return _least(value, name, limit, key)
    return value <= limit.value, (name,)


def _plain(value: Decimal) -> str:
    return format(round(value, 2).normalize(), "f") if value else "0"


def _total(parts: list[tuple[int, Decimal | int | None]]) -> Measured:
    missing = [no for no, v in parts if v is None]
    value = None if missing else _plain(sum((Decimal(v) for _, v in parts if v is not None), ZERO))
    return Measured(value=value, missing_steps=missing)


def _minutes(s: StepIn, *figures: Figure | None) -> Decimal | None:
    if s.repetitions is None or any(f is None for f in figures):
        return None
    return sum((f.value for f in figures if f is not None), ZERO) * s.repetitions.value


def _effort(steps: list[StepIn]) -> dict[str, Measured]:
    customer = {"customer": 1, "employee": 0}
    return {
        "speed_minutes": _total([(s.step_no, _minutes(s, s.processing_minutes, s.waiting_minutes))
                                 for s in steps]),
        "customer_steps": _total([(s.step_no, customer.get(s.performer)) for s in steps]),
        "documents": _total([(s.step_no, None if s.documents is None else s.documents.total)
                             for s in steps]),
        "touchpoints": _total([(s.step_no, s.facts.touchpoints) for s in steps]),
        "staff_professionalism": _total([(s.step_no, None) for s in steps]),
    }  # fmt: skip


def _measures(
    p: _Procedure, steps: list[StepIn], out: list[StepOut], effort: dict[str, Measured]
) -> dict[str, Measured]:
    fired: list[tuple[int, Decimal | int | None]] = []
    for o in out:
        open_ = any(x.state in ("missing", "suggested") for x in o.patterns)
        fired.append((o.step_no, None if open_ else sum(x.state == "fired" for x in o.patterns)))
    count = _total(fired)
    distinct = {x.code for o in out for x in o.patterns if x.state == "fired"}
    share = _plain(HUNDRED * len(distinct) / len(p.rules.patterns))
    parts = [(effort[k], limit.value) for k, limit in (
        ("customer_steps", p.t.minutes_per_step), ("touchpoints", p.t.minutes_per_visit),
        ("documents", p.t.minutes_per_document))]  # fmt: skip
    missing = sorted({no for m, _ in parts for no in m.missing_steps})
    unit = None
    if not missing and all(limit is not None for _, limit in parts):
        unit = sum((Decimal(m.value or 0) * (limit or ZERO) for m, limit in parts), ZERO)
    volume = None if p.volume is None else p.volume.value
    yearly = None if unit is None or volume is None else unit * volume
    return {
        "fired_patterns": count,
        "pattern_share": count.model_copy(update={"value": None if count.value is None else share}),
        "annual_volume": _measure(volume, []),
        "customer_minutes": _measure(unit, missing),
        "customer_minutes_yearly": _measure(yearly, missing),
        "processing_minutes": _total([(s.step_no, _minutes(s, s.processing_minutes))
                                      for s in steps]),
    }  # fmt: skip


def _measure(value: Decimal | None, missing: list[int]) -> Measured:
    return Measured(value=None if value is None else _plain(value), missing_steps=missing)


class TriageLadder(Engine[LadderInputs, LadderOutput]):
    engine_id = "triage.ladder"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = LadderInputs
    outputs_model = LadderOutput

    def compute(self, inputs: LadderInputs, seed: int | None) -> EngineResult[LadderOutput]:
        with localcontext(CONTEXT):
            procedure = _Procedure(inputs)
            ordered = sorted(inputs.steps, key=lambda s: s.step_no)
            steps = [procedure.step(s) for s in ordered]
            effort = _effort(ordered)
            measures = _measures(procedure, ordered, steps, effort)
        keys = tuple(f"step:{s.step_no}:{s.path or s.outcome}" for s in steps)
        return EngineResult(LadderOutput(steps=steps, effort=effort, measures=measures), keys)
