"""محرك تقييم المسطرة ``maturity.rubric`` (C17، T-107؛ DS-06.R004، DS-01.R006، DS-10.R004).

**المسطرة بيانات** من محرك الأطر (T-104/T-105): الخصائص والنطاقات والسقوف والنجوم والمستويات كما
حفظتها نسخة الإطار أو حزمتها (``framework.api.Rubric``)، تُفحص بفحص الإطار نفسه (``check_rubric``)،
ولا رقم منها في هذا الملف. الحساب بدوال الإطار نفسها (``apply_caps`` و ``band_for``)، فلا تعريفان.

**الحساب:**
1. درجة كل خاصية (0–100) بأدلتها المعتمدة؛ الدرجة الموجبة بلا دليل مرفوضة (CLAUDE.md §3.1).
2. السقوف: الخاصية المحدودة لا تتجاوز ما يحدّها (مثل «A تحدّ B و C»)، ويُذكر من حدّها.
3. نطاق كل خاصية ونطاق الدرجة الكلية (آخر نطاق بلغت بدايته).
4. الدرجة الكلية ``weighted_mean`` على الدرجات بعد السقوف: بأوزان ممررة. بلا أوزان: لا درجة كلية
   ولا نطاق لها ولا نجوم ولا مستوى، وتبقى درجة كل خاصية بعد سقفها (``weights_rule = "unpublished"``،
   منذ 1.1.0: لا أوزان متساوية مخترعة، T-105-cont2). خاصية واحدة وحدها درجتها هي الكلية.
5. النجوم: أعلى مستوى بلغت الدرجة أدناه؛ والمستوى: أعلى مستوى بلغت الدرجة درجته.

**النتيجة المؤقتة (Q-268):** غياب الأوزان المنشورة، أو أوزان حزمة تطلب تأكيد المالك
(``owner_confirmation_required``)، يجعل النتيجة ``provisional``: لا تُنشر درجة معتمدة عليها قبل
التأكيد. والنطاقان None و All كما رمّزتهما الحزمة (Q-269) دون تفسير هنا.

**المعادلة (Q-271، Q-272؛ T-105-cont):** مسطرة بمعادلة (``rubric.formula``) تُحسب بـ
``aggregation = "formula"``: ``multiplier × Σ(الوزن × الدرجة) ÷ divisor``، والمعاملات والمقياس
والخطوة من بيانات الإطار، والوزن نسبة من مجموع الأوزان. الدرجات على مقياس المعادلة (مثل 0–4) لا من
0 إلى 100، فلا نطاق لكل خاصية، ولا مستوى للدرجة الكلية (المستويات تصف نقاط المقياس)؛ والنطاقات
والنجوم على الدرجة الكلية (0–100). ``framework_inputs`` يبني المدخلات من نسخة الإطار بأوزان بنودها.
الأبعاد (``dimensions``) تجميع عرض لا يدخل الحساب.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from decimal import Decimal, localcontext
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import (
    Field,
    SerializerFunctionWrapHandler,
    StringConstraints,
    model_serializer,
    model_validator,
)

from app.engines.numbers import (
    CONTEXT,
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
from app.framework.api import Draft, Rubric, apply_caps, band_for, check_rubric, leaf_weights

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


class DimensionIn(Frozen):
    code: AttrCode
    label_ar: Label
    label_en: Label | None = None
    attributes: Annotated[list[AttrCode], Field(min_length=1)]


class FormulaIn(Frozen):
    kind: Literal["weighted_sum"]
    multiplier: Score
    divisor: Score
    scale_min: Score
    scale_max: Score
    step: Score | None = None


class RubricIn(Frozen):
    attributes: list[AttributeIn] = Field(default_factory=list)
    bands: list[BandIn] = Field(default_factory=list)
    caps: list[CapIn] = Field(default_factory=list)
    stars: list[StarIn] = Field(default_factory=list)
    levels: list[LevelIn] = Field(default_factory=list)
    dimensions: list[DimensionIn] = Field(default_factory=list)
    formula: FormulaIn | None = None

    @model_serializer(mode="wrap")
    def _dump(self, handler: SerializerFunctionWrapHandler) -> dict[str, Any]:
        """ما لم يُذكر من ``dimensions`` و ``formula`` لا يدخل اللقطة: بصمات السجلات السابقة ثابتة
        (A2)."""
        data: dict[str, Any] = handler(self)
        for name in ("dimensions", "formula"):
            if not data.get(name):
                data.pop(name, None)
        return data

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
    aggregation: Literal["weighted_mean", "formula"] = "weighted_mean"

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
        formula = self.rubric.to_rubric().formula
        if (self.aggregation == "formula") != (formula is not None):
            raise ValueError("مسطرة بمعادلة تُحسب بها، وبلا معادلة بالمتوسط الموزون")
        if formula is not None:
            if not self.weights:
                raise ValueError("المعادلة تتطلب أوزان الإطار")
            if not all(formula.on_scale(s.score) for s in self.scores):
                raise ValueError("درجة ليست على مقياس المعادلة")
        return self


class AttributeOut(Frozen):
    attribute: AttrCode
    raw: Fixed
    score: Fixed
    capped_by: AttrCode | None
    band: AttrCode | None
    weight: Fixed | None
    evidence_item_ids: EvidenceIds


class RubricOutput(Frozen):
    scope: Key
    score: Fixed | None
    band: AttrCode | None
    stars: int | None
    level: AttrCode | None
    weights_rule: Literal["stated", "unpublished", "single"]
    provisional: bool
    attributes: list[AttributeOut]
    evidence_item_ids: EvidenceIds


class MaturityRubric(Engine[RubricInputs, RubricOutput]):
    engine_id = "maturity.rubric"
    version = "1.1.0"
    determinism = "exact"
    inputs_model = RubricInputs
    outputs_model = RubricOutput

    def compute(self, inputs: RubricInputs, seed: int | None) -> EngineResult[RubricOutput]:
        rubric = inputs.rubric.to_rubric()
        raw = {s.attribute: s.score for s in inputs.scores}
        capped = apply_caps(rubric, raw)
        weights = {w.attribute: w.weight for w in inputs.weights}
        total: Decimal | None = None
        if weights:
            total = weighted_mean((weights[a], capped[a]) for a in sorted(raw)) or Decimal(0)
        elif len(raw) == 1:
            total = capped[inputs.scores[0].attribute]
        formula = rubric.formula
        if formula is not None and total is not None:
            with localcontext(CONTEXT):
                total = formula.multiplier * total / formula.divisor
        keys: list[str] = []
        attributes = []
        for s in inputs.scores:
            by = _capped_by(rubric, raw, capped, s.attribute)
            if by is not None:
                keys.append(f"cap:{by}>{s.attribute}")
            band = None if formula is not None else band_for(rubric, capped[s.attribute])
            attributes.append(AttributeOut(
                attribute=s.attribute, raw=score(s.score), score=score(capped[s.attribute]),
                capped_by=by, band=None if band is None else band.code,
                weight=score(weights[s.attribute]) if weights else None,
                evidence_item_ids=s.evidence_item_ids,
            ))  # fmt: skip
        band = None if total is None else band_for(rubric, total)
        stars = max((st.stars for st in rubric.stars
                     if total is not None and st.min_score <= total), default=None)  # fmt: skip
        reached = [lv for lv in rubric.levels
                   if formula is None and total is not None and lv.score <= total]  # fmt: skip
        level = max(reached, key=lambda lv: (lv.score, lv.code)) if reached else None
        rule: Literal["stated", "unpublished", "single"] = (
            "stated" if weights else "single" if len(raw) == 1 else "unpublished")  # fmt: skip
        provisional = inputs.owner_confirmation_required or rule == "unpublished"
        keys += [f"formula:{formula.kind}"] if formula is not None else []
        keys += [f"band:{band.code}"] if band is not None else []
        keys += [f"stars:{stars}"] if stars is not None else []
        keys += ["provisional"] if provisional else []
        output = RubricOutput(
            scope=inputs.scope, score=None if total is None else score(total),
            band=None if band is None else band.code,
            stars=stars, level=None if level is None else level.code, weights_rule=rule,
            provisional=provisional, attributes=attributes,
            evidence_item_ids=union(s.evidence_item_ids for s in inputs.scores),
        )  # fmt: skip
        return EngineResult(output, tuple(keys))


def framework_inputs(
    scope: str, draft: Draft, scores: Mapping[str, tuple[Decimal, Iterable[UUID]]], *,
    owner_confirmation_required: bool,
) -> dict[str, Any]:  # fmt: skip
    """مدخلات المحرك لنسخة إطار بمعادلة: المسطرة والمعادلة والأوزان من النسخة نفسها، و ``scores``
    درجة كل بند طرفي وأدلته المعتمدة. بند بلا درجة أو درجة لبند غير طرفي يرفضها المحرك."""
    if draft.rubric is None or draft.rubric.formula is None:
        raise ValueError("نسخة الإطار بلا معادلة درجة")
    leaves = {code: w for code, w in leaf_weights(draft.nodes).items() if w is not None}
    if len(leaves) < len(leaf_weights(draft.nodes)):
        raise ValueError("المعادلة تتطلب أوزاناً منشورة لكل بند، وفي النسخة بنود بلا وزن")
    return {
        "scope": scope, "rubric": draft.rubric.as_dict(), "aggregation": "formula",
        "owner_confirmation_required": owner_confirmation_required,
        "scores": [{"attribute": code, "score": str(value),
                    "evidence_item_ids": [str(i) for i in evidence]}
                   for code, (value, evidence) in scores.items()],
        "weights": [{"attribute": code, "weight": format(weight.normalize(), "f")}
                    for code, weight in leaves.items()],
    }  # fmt: skip


def _capped_by(
    rubric: Rubric, raw: dict[str, Decimal], capped: dict[str, Decimal], attribute: str
) -> str | None:
    """أول خاصية (بالرمز) يساوي سقفُها درجةَ الخاصية بعد أن خفّضها السقف."""
    if capped[attribute] >= raw[attribute]:
        return None
    bys = sorted(c.by for c in rubric.caps if c.capped == attribute and c.by in capped)
    return next((b for b in bys if capped[b] == capped[attribute]), None)
