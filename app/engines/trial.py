"""المحرك التجريبي ``trial.weighted_sum`` (C17، T-015d؛ DS-01.R005، DS-10.R004).

يثبت المنفذ S4 من طرفه إلى طرفه (التحقق، والبصمتان، وسجل القرار، وإعادة الإنتاج) قبل محركات V1.0
الفعلية في T-107. ليس ``coverage.weighted``: لا معايير ولا أدلة، بل مجموع موزون عام بـ ``Decimal``:

- المدخل: بنود بمفتاح وقيمة ووزن غير سالب، ومجموع الأوزان موجب، والمفاتيح فريدة.
- المخرج: المجموع الموزون، ومجموع الأوزان، والمتوسط الموزون، ومساهمة كل بند مرتبة تنازلياً ثم
  بالمفتاح.
- مفاتيح التبرير: مفاتيح البنود بترتيب مساهمتها.

الحساب في سياق ``Decimal`` معزول بدقة ثابتة وتقريب ثابت، فلا يتأثر بإعداد السياق العام للعملية.
الدقة والتقريب جزء من تعريف المحرك: تغييرهما إصدار جديد له.
"""

from __future__ import annotations

from decimal import ROUND_HALF_EVEN, Context, Decimal, localcontext
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

from app.engines.port import Engine, EngineResult

# دقة Python الافتراضية لـ Decimal (28 رقماً معنوياً) وتقريب المصرفي، مثبتان للمحرك.
DECIMAL_CONTEXT = Context(prec=28, rounding=ROUND_HALF_EVEN)
ItemKey = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_.:-]{1,100}$")]
Amount = Annotated[Decimal, Field(allow_inf_nan=False)]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Item(_Model):
    key: ItemKey
    value: Amount
    weight: Annotated[Decimal, Field(ge=0, allow_inf_nan=False)]


class WeightedSumInputs(_Model):
    items: Annotated[list[Item], Field(min_length=1)]

    @model_validator(mode="after")
    def _check(self) -> WeightedSumInputs:
        keys = [item.key for item in self.items]
        if len(set(keys)) != len(keys):
            raise ValueError("مفاتيح البنود يجب أن تكون فريدة")
        if sum((item.weight for item in self.items), Decimal(0)) <= 0:
            raise ValueError("مجموع الأوزان يجب أن يكون موجباً")
        return self


class Contribution(_Model):
    key: ItemKey
    contribution: Amount


class WeightedSumOutput(_Model):
    total: Amount
    weight_sum: Amount
    weighted_mean: Amount
    contributions: list[Contribution]


class WeightedSum(Engine[WeightedSumInputs, WeightedSumOutput]):
    engine_id = "trial.weighted_sum"
    version = "1.0.0"
    determinism = "exact"
    inputs_model = WeightedSumInputs
    outputs_model = WeightedSumOutput

    def compute(
        self, inputs: WeightedSumInputs, seed: int | None
    ) -> EngineResult[WeightedSumOutput]:
        with localcontext(DECIMAL_CONTEXT):
            parts = [(item.key, item.value * item.weight) for item in inputs.items]
            total = sum((part for _, part in parts), Decimal(0))
            weight_sum = sum((item.weight for item in inputs.items), Decimal(0))
            mean = total / weight_sum
        ranked = sorted(parts, key=lambda kv: (-kv[1], kv[0]))
        output = WeightedSumOutput(
            total=total,
            weight_sum=weight_sum,
            weighted_mean=mean,
            contributions=[Contribution(key=k, contribution=c) for k, c in ranked],
        )
        return EngineResult(output, tuple(k for k, _ in ranked))
