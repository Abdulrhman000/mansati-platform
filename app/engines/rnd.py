"""محركات إشارات البحث والتطوير (C24، C17؛ T-209؛ DS-09.R007، DS-09.R009، DS-09.R010).

أربع إشارات بلا نموذج ولا عشوائية، ومدخلاتها سجلات بمعرّفاتها. ``exceeded`` حين تزيد القيمة **فوق**
العتبة، والمساوي لها لا يفتح دراسة. وما لا تكفي سجلاته ``value = null`` بسببه، لا صفر.

| المحرك | القيمة |
|---|---|
| ``drift.detect`` | ارتفاع نسبة الرفض أو التوقف بالنقاط بين فترتين متساويتين متتاليتين للوكيل |
| ``framework.change`` | عدد البنود المتغيرة في معايير الوكيل بين نسختي إطار |
| ``graph.bottleneck`` | عدد الوحدات التي تعتمد على وحدة ينقصها بيان، مباشرة أو عبر غيرها |
| ``peer.compare`` | فرق نسبة القبول بالنقاط بين الوكيل وأفضل قرين له داخل الجهة |

Statsmodels و ruptures و NetworkX و DuckDB و SciPy المسماة في DS-09 غير مقفلة، فالانحراف فرق نسبتين
مع حد أدنى للسجلات، لا اختبار دلالة إحصائية؛ والرسم بحث بالعرض من ``graph.py``.
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal, localcontext
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, Field, model_validator

from app.engines.graph import Graph, bfs, known
from app.engines.maturity import Count, Setting
from app.engines.numbers import CONTEXT, HUNDRED, Fixed, Frozen, Key, Score, score, sorted_by
from app.engines.port import Engine, EngineResult

Unmeasured = Literal["too_few_records", "no_peer"]
Threshold = Annotated[Decimal, Field(ge=0, le=1_000_000_000, allow_inf_nan=False)]
Unique = AfterValidator(lambda v: sorted(set(v)))


class Limit(Setting):
    value: Threshold


class RndPolicy(Frozen):
    """عتبات فتح الدراسة وعتبتا الجدوى (DS-09.R007، DS-09.R010). بيانات الجهة يعتمدها غير من حررها.
    ولا أوزان: معادلة المصدر جمع وطرح بلا وزن."""

    window_days: Count
    min_records: Count
    drift_points: Setting
    framework_nodes: Limit
    dependent_units: Limit
    peer_points: Setting
    net_hours: Limit
    net_amount: Limit


class SignalOutput(Frozen):
    value: Fixed | None
    threshold: Fixed
    exceeded: bool
    reason: Unmeasured | None


def _signal(
    value: Decimal | None, threshold: Decimal, reason: Unmeasured | None
) -> dict[str, object]:
    """المعروض بخانتين هو ما يُقارَن."""
    shown, limit = None if value is None else score(value), score(threshold)
    return {"value": shown, "threshold": limit, "reason": reason,
            "exceeded": shown is not None and Decimal(shown) > Decimal(limit)}  # fmt: skip


def _keys(out: SignalOutput, *more: str) -> tuple[str, ...]:
    return ("exceeded", *more) if out.exceeded else more


class Observation(Frozen):
    """سجل واحد: ``adverse`` مقترح مرفوض، أو تشغيل توقف."""

    id: UUID
    adverse: bool


Observations = Annotated[list[Observation], sorted_by("id")]


def _rate(seen: Sequence[Observation], least: Decimal) -> Decimal | None:
    """نسبة السجلات السلبية من 100، أو ``None`` لما دون الحد الأدنى."""
    if len(seen) < least:
        return None
    with localcontext(CONTEXT):
        return HUNDRED * sum(o.adverse for o in seen) / len(seen)


# --- drift.detect ---


class DriftInputs(Frozen):
    agent_id: UUID
    metric: Literal["rejection", "refusal"]
    before: Observations
    after: Observations
    min_records: Annotated[Decimal, Field(ge=1)]
    threshold: Score

    @model_validator(mode="after")
    def _apart(self) -> DriftInputs:
        if {o.id for o in self.before} & {o.id for o in self.after}:
            raise ValueError("سجل في الفترتين معاً")
        return self


class DriftOutput(SignalOutput):
    rate_before: Fixed | None
    rate_after: Fixed | None


class DriftDetect(Engine[DriftInputs, DriftOutput]):
    engine_id = "drift.detect"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = DriftInputs
    outputs_model = DriftOutput

    def compute(self, inputs: DriftInputs, seed: int | None) -> EngineResult[DriftOutput]:
        a, b = (_rate(s, inputs.min_records) for s in (inputs.before, inputs.after))
        rise = None if a is None or b is None else b - a
        out = DriftOutput.model_validate({
            **_signal(rise, inputs.threshold, "too_few_records" if rise is None else None),
            "rate_before": None if a is None else score(a),
            "rate_after": None if b is None else score(b),
        })  # fmt: skip
        return EngineResult(out, _keys(out, f"metric:{inputs.metric}"))


# --- framework.change ---


class CriterionChange(Frozen):
    criterion: Key
    codes: Annotated[list[Key], Field(min_length=1), Unique]


class FrameworkChangeInputs(Frozen):
    agent_id: UUID
    framework_id: UUID
    framework_code: Key
    from_version: Annotated[int, Field(ge=1)]
    to_version: Annotated[int, Field(ge=2)]
    changes: Annotated[list[CriterionChange], sorted_by("criterion")]
    criteria: Annotated[list[Key], Unique]
    """معايير الوكيل في خطته المنشورة. فارغة: يعمل على الإطار كله."""
    threshold: Threshold


class FrameworkChangeOutput(SignalOutput):
    codes: list[Key]


class FrameworkChange(Engine[FrameworkChangeInputs, FrameworkChangeOutput]):
    engine_id = "framework.change"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = FrameworkChangeInputs
    outputs_model = FrameworkChangeOutput

    def compute(
        self, inputs: FrameworkChangeInputs, seed: int | None
    ) -> EngineResult[FrameworkChangeOutput]:
        mine = [c for c in inputs.changes if not inputs.criteria or c.criterion in inputs.criteria]
        codes = sorted({code for c in mine for code in c.codes})
        out = FrameworkChangeOutput.model_validate(
            {**_signal(Decimal(len(codes)), inputs.threshold, None), "codes": codes}
        )
        return EngineResult(out, _keys(out, *(f"criterion:{c.criterion}" for c in mine)))


# --- graph.bottleneck ---


class BottleneckInputs(Frozen):
    graph: Graph
    """أضلاعه ``needs`` وحدها: من المحتاج إلى من يحتاجه."""
    focus: Key
    missing: Annotated[list[UUID], Field(min_length=1), AfterValidator(lambda v: sorted(set(v)))]
    """سجلات البيانات الناقصة في الوحدة."""
    threshold: Threshold

    @model_validator(mode="after")
    def _known(self) -> BottleneckInputs:
        known(self.graph, [self.focus])
        if any(e.kind != "needs" for e in self.graph.edges):
            raise ValueError("ضلع ليس اعتماداً بين وحدتين")
        return self


class Waiting(Frozen):
    unit: Key
    distance: int


class BottleneckOutput(SignalOutput):
    waiting: list[Waiting]


class GraphBottleneck(Engine[BottleneckInputs, BottleneckOutput]):
    engine_id = "graph.bottleneck"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = BottleneckInputs
    outputs_model = BottleneckOutput

    def compute(self, inputs: BottleneckInputs, seed: int | None) -> EngineResult[BottleneckOutput]:
        g = inputs.graph
        paths = bfs(g.adjacency(reverse=True), inputs.focus, len(g.nodes))
        waiting = sorted((len(p) - 1, unit) for unit, p in paths.items())
        out = BottleneckOutput.model_validate({
            **_signal(Decimal(len(waiting)), inputs.threshold, None),
            "waiting": [{"unit": unit, "distance": far} for far, unit in waiting],
        })  # fmt: skip
        return EngineResult(out, _keys(out, *(f"waiting:{unit}" for _, unit in waiting)))


# --- peer.compare ---


class Performer(Frozen):
    agent_id: UUID
    reviews: Observations


class PeerInputs(Frozen):
    agent: Performer
    peers: Annotated[list[Performer], sorted_by("agent_id")]
    """وكلاء الجهة نفسها في وحدات أخرى من المستوى نفسه، وبالحزمة والمهارات نفسها."""
    min_records: Annotated[Decimal, Field(ge=1)]
    threshold: Score

    @model_validator(mode="after")
    def _others(self) -> PeerInputs:
        if any(p.agent_id == self.agent.agent_id for p in self.peers):
            raise ValueError("الوكيل ليس قريناً لنفسه")
        return self


class PeerOutput(SignalOutput):
    acceptance: Fixed | None
    best_agent_id: UUID | None
    best_acceptance: Fixed | None


class PeerCompare(Engine[PeerInputs, PeerOutput]):
    engine_id = "peer.compare"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = PeerInputs
    outputs_model = PeerOutput

    def compute(self, inputs: PeerInputs, seed: int | None) -> EngineResult[PeerOutput]:
        least = inputs.min_records
        mine = _rate(inputs.agent.reviews, least)
        rated = [(r, p.agent_id) for p in inputs.peers
                 if (r := _rate(p.reviews, least)) is not None]  # fmt: skip
        best = min(rated, key=lambda x: (x[0], str(x[1])), default=None)  # أقل رفضاً
        gap = None if mine is None or best is None else mine - best[0]
        reason: Unmeasured | None = None
        if gap is None:
            reason = "too_few_records" if mine is None else "no_peer"
        out = PeerOutput.model_validate({
            **_signal(gap, inputs.threshold, reason),
            "acceptance": None if mine is None else score(HUNDRED - mine),
            "best_agent_id": None if best is None else best[1],
            "best_acceptance": None if best is None else score(HUNDRED - best[0]),
        })  # fmt: skip
        return EngineResult(out, _keys(out, *([] if best is None else [f"peer:{best[1]}"])))
