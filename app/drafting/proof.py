"""محرك درجة الإثبات ``claim.proof`` (C6 خلف S4، T-111؛ CR-004 البند 3؛ DS-01.R004، DS-01.R005).

حتمي بلا نموذج لغوي: يقرأ أدلة الادعاء **المعتمدة الحالية** وقيم مؤشراتها، ويعيد أعلى درجة تسندها.
الدرجات سلم تراكمي؛ درجة لم تتحقق توقف ما بعدها، والنموذج لا يقترح درجة ولا يرفعها:

| الدرجة | القاعدة |
|---|---|
| ``exists`` | دليل معتمد واحد على الأقل |
| ``applied`` | مؤشر معتمد له قيمة مقيسة على الأقل، ما لم يثبت أنه لا يتحسن ولم يبلغ مستهدفه (CJ-004، Q-324)؛ الوثيقة وحدها لا تثبت التطبيق |
| ``effective`` | المؤشر نفسه تحسن في آخر ``trend_periods`` فترات، أو بلغت آخر قيمة له مستهدفه ولو لم يتحسن (قاعدة ``gap.detect``، Q-297 البند 3) |
| ``results`` | المؤشر نفسه له خط أساس ومستهدف، وآخر قيمة بلغت المستهدف |
| ``attributed_impact`` | لا تُمنح آلياً: نسبة الأثر إلى الجهة تحتاج منهجية يقرها إنسان [افتراض] |

ادعاء بلا دليل معتمد: ``degree = null``، والبوابة تحجب كل جملة تستند إليه.

**الفاعلية ليست تحسناً:** سبب خطوة ``effective`` يفرق بين ``improving`` (كل مؤشراتها تحسنت) و
``some_improving`` (بعضها) و ``target_reached`` (لا تحسن مقيساً). ``measured_improvement`` تقرؤه من مخرج
سجل القرار لبوابة جملة الحكم، ومنه سجلات 1.0.0 التي كانت الفاعلية فيها تحسناً دائماً.
"""  # noqa: E501 - جدول القواعد

from __future__ import annotations

from collections.abc import Callable, Mapping
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import Field, model_validator

from app.engines.api import (
    Amount,
    Engine,
    EngineHub,
    EngineResult,
    EvidenceIds,
    Frozen,
    Key,
    sorted_by,
    union,
)
from app.gap_engine.api import KpiValue, gap_hub, improved, reached

Degree = Literal["exists", "applied", "effective", "results", "attributed_impact"]
DEGREES: tuple[Degree, ...] = ("exists", "applied", "effective", "results", "attributed_impact")
Reason = Literal[
    "approved_evidence", "no_approved_evidence", "measured_values", "no_measured_values",
    "improving", "some_improving", "target_reached", "not_improving", "too_few_periods",
    "target_met", "target_not_met", "no_baseline_or_target", "attribution_needs_human_method",
]  # fmt: skip
IMPROVEMENT = frozenset({"improving", "some_improving"})


class ProofKpi(Frozen):
    evidence_item_id: UUID
    direction: Literal["higher_is_better", "lower_is_better"]
    has_baseline: bool
    target: Amount | None = None
    values: Annotated[list[KpiValue], sorted_by("period")] = Field(default_factory=list)


class ProofInputs(Frozen):
    claim_key: Key
    evidence_item_ids: EvidenceIds = Field(default_factory=list)
    """أدلة الادعاء المعتمدة الحالية وحدها؛ يصفيها المستدعي من سجل الأدلة."""
    kpis: Annotated[list[ProofKpi], sorted_by("evidence_item_id")] = Field(default_factory=list)
    trend_periods: int = Field(ge=2, le=20)

    @model_validator(mode="after")
    def _known(self) -> ProofInputs:
        if not {k.evidence_item_id for k in self.kpis} <= set(self.evidence_item_ids):
            raise ValueError("مؤشر ليس من أدلة الادعاء")
        return self


class ProofStep(Frozen):
    degree: Degree
    met: bool
    reason: Reason
    evidence_item_ids: EvidenceIds


class ProofOutput(Frozen):
    claim_key: Key
    degree: Degree | None
    steps: list[ProofStep]
    """درجات السلم بالترتيب حتى أول درجة لم تتحقق."""


def measured_improvement(output: Mapping[str, Any]) -> bool:
    """هل أثبت مخرج ``claim.proof`` تحسناً مقيساً، لا بلوغ المستهدف وحده؟ يقرأ 1.0.0 وما بعدها."""
    return any(s["degree"] == "effective" and s["met"] and s["reason"] in IMPROVEMENT
               for s in output["steps"])  # fmt: skip


def _ladder(inputs: ProofInputs) -> list[ProofStep]:
    steps: list[ProofStep] = []

    def step(degree: Degree, found: list[UUID], yes: Reason, no: Reason) -> bool:
        steps.append(ProofStep(degree=degree, met=bool(found), reason=yes if found else no,
                               evidence_item_ids=found))  # fmt: skip
        return bool(found)

    ids = list(inputs.evidence_item_ids)
    if not step("exists", ids, "approved_evidence", "no_approved_evidence"):
        return steps
    measured = [k for k in inputs.kpis if k.values]
    trend = [(k, improved(k.direction, k.values, inputs.trend_periods)) for k in measured]
    good = [(k, up) for k, up in trend if up or reached(k.direction, k.target, k.values)]
    held = [k.evidence_item_id for k, up in trend if up is not False or (k, up) in good]
    if not step("applied", held, "measured_values",
                "not_improving" if measured else "no_measured_values"):  # fmt: skip
        return steps
    ups = [bool(up) for _, up in good]
    yes: Reason = ("improving" if all(ups) else "some_improving" if any(ups) else
                   "target_reached")  # fmt: skip
    no: Reason = "not_improving" if any(up is False for _, up in trend) else "too_few_periods"
    if not step("effective", [k.evidence_item_id for k, _ in good], yes, no):
        return steps
    aimed = [k for k, _ in good if k.has_baseline and k.target is not None]
    met = [k.evidence_item_id for k in aimed if reached(k.direction, k.target, k.values)]
    if step("results", met, "target_met", "target_not_met" if aimed else "no_baseline_or_target"):
        step("attributed_impact", [], "approved_evidence", "attribution_needs_human_method")
    return steps


class ClaimProof(Engine[ProofInputs, ProofOutput]):
    engine_id = "claim.proof"
    version = "1.2.0"  # 1.2.0: مؤشر لا يتحسن ولم يبلغ مستهدفه لا يثبت التطبيق (CJ-004)
    determinism = "exact"
    inputs_model = ProofInputs
    outputs_model = ProofOutput

    def compute(self, inputs: ProofInputs, seed: int | None) -> EngineResult[ProofOutput]:
        steps = _ladder(inputs)
        reached = [s for s in steps if s.met]
        degree = reached[-1].degree if reached else None
        output = ProofOutput(claim_key=inputs.claim_key, degree=degree, steps=steps)
        cited = union(s.evidence_item_ids for s in reached)
        return EngineResult(output, tuple(f"evidence:{i}" for i in cited))


def drafting_hub(clock: Callable[[], datetime] | None = None) -> EngineHub:
    """محركات V1.0 و ``gap.detect`` ومعها ``claim.proof`` (المحرك في سياقه، كما ``gap_hub``)."""
    hub = gap_hub(clock)
    hub.register(ClaimProof())
    return hub
