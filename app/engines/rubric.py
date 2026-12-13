"""محرك تقييم المسطرة ``maturity.rubric`` (C17، T-107؛ DS-06.R004، DS-01.R006، DS-10.R004).

**المسطرة بيانات** من محرك الأطر (T-104/T-105): الخصائص والنطاقات والسقوف والنجوم والمستويات كما
حفظتها نسخة الإطار أو حزمتها (``framework.api.Rubric``)، تُفحص بفحص الإطار نفسه (``check_rubric``)،
ولا رقم منها في هذا الملف. الحساب بدوال الإطار نفسها (``apply_caps`` و ``band_for``)، فلا تعريفان.

**الحساب:**
1. درجة كل خاصية (0–100) بأدلتها المعتمدة؛ الدرجة الموجبة بلا دليل مرفوضة (CLAUDE.md §3.1).
2. السقوف: الخاصية المحدودة لا تتجاوز ما يحدّها (مثل «A تحدّ B و C»)، ويُذكر من حدّها.
3. نطاق كل خاصية ونطاق الدرجة الكلية (آخر نطاق بلغت بدايته).
4. الدرجة الكلية ``weighted_mean`` على الدرجات بعد السقوف: بأوزان ممررة، أو متساوية إن لم تُمرَّر.
5. النجوم: أعلى مستوى بلغت الدرجة أدناه؛ والمستوى: أعلى مستوى بلغت الدرجة درجته.

**الأوزان المؤقتة (Q-268):** الأوزان المتساوية الافتراضية، أو أوزان حزمة تطلب تأكيد المالك
(``owner_confirmation_required``)، تجعل النتيجة ``provisional``: لا تُنشر درجة معتمدة عليها قبل
التأكيد. والنطاقان None و All كما رمّزتهما الحزمة (Q-269) دون تفسير هنا.

**المعادلات (Q-271، Q-272):** ``aggregation`` اليوم ``weighted_mean`` وحده. معادلة
``rubric.formula`` المحفوظة بيانات يقيّمها محرك صيغ T-105-cont؛ حين يقرّها عقد
``framework-criterion`` 1.4.0 تُضاف قيمة هنا تفوّض إليه، لا مقيّم ثانٍ في هذا الملف.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from app.engines.numbers import (
    EvidenceIds,
    Fixed,
    Frozen,
    Key,
    Score,
    Weight,
    score,
    sorted_by,
    union,
    weighted_mean,
)
from app.engines.port import Engine, EngineResult
from app.framework.api import Rubric, apply_caps, band_for, check_rubric

AttrCode = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._-]{1,20}$")]
Label = Annotated[str, StringConstraints(min_length=1, max_length=300)]


class AttributeIn(Frozen):
    code: AttrCode
    label_ar: Label


class BandIn(Frozen):
    code: AttrCode
    label_ar: Label
    low: Score
    high: Score


class CapIn(Frozen):
    by: AttrCode
    capped: AttrCode


class StarIn(Frozen):
    stars: Annotated[int, Field(ge=0, le=7)]
    min_score: Score
    label_ar: Label | None = None


class LevelIn(Frozen):
    code: AttrCode
    label_ar: Label
    score: Score
    description_ar: Annotated[str, StringConstraints(max_length=1000)] | None = None


class RubricIn(Frozen):
    attributes: list[AttributeIn] = Field(default_factory=list)
    bands: list[BandIn] = Field(default_factory=list)
    caps: list[CapIn] = Field(default_factory=list)
    stars: list[StarIn] = Field(default_factory=list)
    levels: list[LevelIn] = Field(default_factory=list)

    def to_rubric(self) -> Rubric:
        return Rubric.from_dict(self.model_dump(mode="json"))

    @model_validator(mode="after")
    def _valid(self) -> RubricIn:
        issues = check_rubric(self.to_rubric(), None, lambda part, index: (part, index))
        if issues:
            raise ValueError("مسطرة غير صالحة: " + "؛ ".join(i.message for i in issues))
        return self


class AttributeScore(Frozen):
    attribute: AttrCode
    score: Score
    evidence_item_ids: EvidenceIds = Field(default_factory=list)

    @model_validator(mode="after")
    def _cited(self) -> AttributeScore:
        if self.score > 0 and not self.evidence_item_ids:
            raise ValueError(f"درجة الخاصية {self.attribute} الموجبة بلا دليل معتمد")
        return self


class AttributeWeight(Frozen):
    attribute: AttrCode
    weight: Weight


class RubricInputs(Frozen):
    scope: Key
    rubric: RubricIn
    scores: Annotated[list[AttributeScore], Field(min_length=1), sorted_by("attribute")]
    weights: Annotated[list[AttributeWeight], sorted_by("attribute")] = Field(default_factory=list)
    owner_confirmation_required: bool = False
    aggregation: Literal["weighted_mean"] = "weighted_mean"

    @model_validator(mode="after")
    def _consistent(self) -> RubricInputs:
        scored = [s.attribute for s in self.scores]
        known = {a.code for a in self.rubric.attributes}
        if known and set(scored) != known:
            raise ValueError("الدرجات لكل خصائص المسطرة وحدها")
        if self.weights:
            if [w.attribute for w in self.weights] != scored:
                raise ValueError("الأوزان لكل خاصية مقيّمة")
            if sum((w.weight for w in self.weights), Decimal(0)) <= 0:
                raise ValueError("مجموع الأوزان يجب أن يكون موجباً")
        return self


class AttributeOut(Frozen):
    attribute: AttrCode
    raw: Fixed
    score: Fixed
    capped_by: AttrCode | None
    band: AttrCode | None
    weight: Fixed
    evidence_item_ids: EvidenceIds


class RubricOutput(Frozen):
    scope: Key
    score: Fixed
    band: AttrCode | None
    stars: int | None
    level: AttrCode | None
    weights_rule: Literal["stated", "equal"]
    provisional: bool
    attributes: list[AttributeOut]
    evidence_item_ids: EvidenceIds


class MaturityRubric(Engine[RubricInputs, RubricOutput]):
    engine_id = "maturity.rubric"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = RubricInputs
    outputs_model = RubricOutput

    def compute(self, inputs: RubricInputs, seed: int | None) -> EngineResult[RubricOutput]:
        rubric = inputs.rubric.to_rubric()
        raw = {s.attribute: s.score for s in inputs.scores}
        capped = apply_caps(rubric, raw)
        weights = {w.attribute: w.weight for w in inputs.weights} or dict.fromkeys(raw, Decimal(1))
        total = weighted_mean((weights[a], capped[a]) for a in sorted(raw)) or Decimal(0)
        keys: list[str] = []
        attributes = []
        for s in inputs.scores:
            by = _capped_by(rubric, raw, capped, s.attribute)
            if by is not None:
                keys.append(f"cap:{by}>{s.attribute}")
            band = band_for(rubric, capped[s.attribute])
            attributes.append(AttributeOut(
                attribute=s.attribute, raw=score(s.score), score=score(capped[s.attribute]),
                capped_by=by, band=None if band is None else band.code,
                weight=score(weights[s.attribute]), evidence_item_ids=s.evidence_item_ids,
            ))  # fmt: skip
        band = band_for(rubric, total)
        stars = max((st.stars for st in rubric.stars if st.min_score <= total), default=None)
        reached = [lv for lv in rubric.levels if lv.score <= total]
        level = max(reached, key=lambda lv: (lv.score, lv.code)) if reached else None
        rule: Literal["stated", "equal"] = "stated" if inputs.weights else "equal"
        provisional = inputs.owner_confirmation_required or rule == "equal"
        keys += [f"band:{band.code}"] if band is not None else []
        keys += [f"stars:{stars}"] if stars is not None else []
        keys += ["provisional"] if provisional else []
        output = RubricOutput(
            scope=inputs.scope, score=score(total), band=None if band is None else band.code,
            stars=stars, level=None if level is None else level.code, weights_rule=rule,
            provisional=provisional, attributes=attributes,
            evidence_item_ids=union(s.evidence_item_ids for s in inputs.scores),
        )  # fmt: skip
        return EngineResult(output, tuple(keys))


def _capped_by(
    rubric: Rubric, raw: dict[str, Decimal], capped: dict[str, Decimal], attribute: str
) -> str | None:
    """أول خاصية (بالرمز) يساوي سقفُها درجةَ الخاصية بعد أن خفّضها السقف."""
    if capped[attribute] >= raw[attribute]:
        return None
    bys = sorted(c.by for c in rubric.caps if c.capped == attribute and c.by in capped)
    return next((b for b in bys if capped[b] == capped[attribute]), None)
