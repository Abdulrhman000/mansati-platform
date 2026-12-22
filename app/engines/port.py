"""منفذ المحركات الحتمية S4: واجهة المحرك والبصمات وحدود الأداء (C17، T-015b؛ DS-01.R009،
DS-10.R004، DS-10.R028).

**المحرك** (``Engine``) دالة صافية من مدخلات بنموذج pydantic إلى مخرجات بنموذج pydantic:
- يعلن ``engine_id`` (``^[a-z][a-z0-9_.]{2,60}$``) و ``version`` (SemVer) و ``determinism``
  (``exact``، أو ``seeded`` للمحاكاة ببذرة تُحفظ) ومخططي المدخلات والمخرجات (``describe()``).
- لا قاعدة ولا شبكة ولا ساعة ولا عشوائية غير البذرة الممررة، ولا نموذج لغوي: أي صياغة تمر ببوابة
  النماذج في السياق المالك بعد القرار، لا داخل المحرك (DS-01.R004: المحرك يقرر، والنموذج يصوغ).
- يعيد المخرجات و ``rationale_keys``: مفاتيح العوامل الحاكمة للقرار، منها تُبنى بطاقات التبرير.

**البصمات:** ``input_hash`` = sha256 لصيغة JSON الثابتة (``canonical_json``) للمدخلات بعد التحقق
بنموذجها، و ``output_hash`` كذلك للمخرجات. الصيغة الثابتة: مفاتيح مرتبة، بلا فراغات، UTF-8، و
``Decimal`` نصاً كما يخرجه pydantic؛ ``NaN`` و ``Infinity`` مرفوضة. فالمدخل نفسه يعطي البصمة نفسها
في كل تشغيل وعلى كل عامل (A2).

**الحدود (02 C17 §ميزانية الأداء، P-01):** حجم المدخلات ومدة الحساب من ``config/defaults.toml``
(``engines.default.*``، ويعلوها ``engines.<engine_id>.*``). ما زاد عن الحجم يُرفض قبل الحساب، وما
تجاوز المدة يُرفض بعده فلا يُحفظ له سجل؛ القطع أثناء الحساب نفسه من إيجار المهمة (C13).
"""

from __future__ import annotations

import hashlib
import json
import re
from abc import ABC, abstractmethod
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, ClassVar, Literal

from pydantic import BaseModel, ValidationError

from app.shared.config import Setting, load_defaults

Determinism = Literal["exact", "seeded"]
TriggeredBy = Literal["user", "pipeline", "schedule", "threshold", "event"]
ENGINE_ID = re.compile(r"^[a-z][a-z0-9_.]{2,60}$")
VERSION = re.compile(r"^\d+\.\d+\.\d+$")
MAX_SEED = 2**63 - 1


class EngineError(Exception):
    """خطأ عام في منفذ المحركات. الرسائل بلا محتوى المدخلات (سري)."""


class UnknownEngine(EngineError):
    """محرك غير مسجل في المركز."""


class InvalidEngineInput(EngineError):
    """مدخلات لا يقبلها نموذج المحرك."""


class InvalidEngineOutput(EngineError):
    """مخرجات لا تطابق نموذج المحرك: عيب في المحرك، لا يُحفظ لها سجل."""


class EngineBudgetExceeded(EngineError):
    """تجاوز حجم المدخلات أو مدة الحساب حد المحرك."""


@dataclass(frozen=True)
class EngineResult[OutputT: BaseModel]:
    output: OutputT
    rationale_keys: tuple[str, ...] = ()


class Engine[InputT: BaseModel, OutputT: BaseModel](ABC):
    """محرك حتمي خلف المنفذ S4. كل مكتبة خوارزمية تدخل محركاً جديداً بهذه الواجهة (DS-01.R009)."""

    engine_id: ClassVar[str]
    version: ClassVar[str]
    determinism: ClassVar[Determinism] = "exact"
    inputs_model: ClassVar[type[BaseModel]]
    outputs_model: ClassVar[type[BaseModel]]

    @abstractmethod
    def compute(self, inputs: InputT, seed: int | None) -> EngineResult[OutputT]:
        """الحساب الصافي. ``seed`` لمحرك ``seeded`` وحده، و ``None`` لمحرك ``exact``."""

    @classmethod
    def describe(cls) -> dict[str, Any]:
        """هوية المحرك ومخططا مدخلاته ومخرجاته (JSON Schema من نموذجيهما)."""
        return {
            "engine_id": cls.engine_id,
            "version": cls.version,
            "determinism": cls.determinism,
            "inputs_schema": cls.inputs_model.model_json_schema(),
            "outputs_schema": cls.outputs_model.model_json_schema(),
        }


def check_engine(engine: Engine[Any, Any]) -> None:
    """يرفض تعريف محرك ناقصاً أو بمعرّف أو إصدار أو حتمية غير صالحة، عند التسجيل لا عند التشغيل."""
    name = type(engine).__name__
    for attr in ("engine_id", "version", "inputs_model", "outputs_model"):
        if not hasattr(engine, attr):
            raise EngineError(f"المحرك {name} لا يعلن {attr}")
    if not ENGINE_ID.match(engine.engine_id):
        raise EngineError(f"معرّف محرك غير صالح: {engine.engine_id!r}")
    if not VERSION.match(engine.version):
        raise EngineError(f"إصدار المحرك {engine.engine_id} ليس SemVer: {engine.version!r}")
    if engine.determinism not in ("exact", "seeded"):
        raise EngineError(f"حتمية غير معروفة للمحرك {engine.engine_id}: {engine.determinism!r}")


def canonical_json(value: Mapping[str, Any]) -> bytes:
    """صيغة JSON الثابتة للبصمة واللقطة: مفاتيح مرتبة، بلا فراغات، UTF-8، بلا NaN."""
    try:
        text = json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        )
    except ValueError as exc:
        raise EngineError("قيمة غير منتهية (NaN أو Infinity) لا بصمة لها") from exc
    return text.encode("utf-8")


def digest(value: Mapping[str, Any]) -> str:
    return hashlib.sha256(canonical_json(value)).hexdigest()


class StatedRefusal(ValueError):  # noqa: N818 - رفض بقرار لا خطأ
    """رفض من مدقق مدخلات برسالة عربية تُعرض كما هي: لا تحمل قيمة من المدخلات، خلاف سائر الأخطاء."""


def _fields(exc: ValidationError) -> str:
    where = ", ".join(sorted({".".join(map(str, e["loc"])) or "." for e in exc.errors()}))
    found = (e.get("ctx", {}).get("error") for e in exc.errors())
    return "؛ ".join([where, *(str(e) for e in found if isinstance(e, StatedRefusal))])


def validate_inputs(engine: Engine[Any, Any], inputs: Mapping[str, Any]) -> BaseModel:
    try:
        return engine.inputs_model.model_validate(dict(inputs))
    except ValidationError as exc:
        raise InvalidEngineInput(f"مدخلات {engine.engine_id} غير صالحة: {_fields(exc)}") from exc


def validate_output(engine: Engine[Any, Any], output: BaseModel) -> dict[str, Any]:
    """المخرجات بصيغة JSON بعد إعادة التحقق بنموذج المحرك (والمحرك يعيد نسخة نموذجه نفسه)."""
    if not isinstance(output, engine.outputs_model):
        raise InvalidEngineOutput(f"المحرك {engine.engine_id} أعاد نوعاً غير نموذج مخرجاته")
    data = output.model_dump(mode="json")
    try:
        engine.outputs_model.model_validate(data)
    except ValidationError as exc:
        raise InvalidEngineOutput(f"مخرجات {engine.engine_id} غير صالحة: {_fields(exc)}") from exc
    return data


@dataclass(frozen=True)
class EngineLimits:
    max_input_bytes: int
    max_seconds: float

    def __post_init__(self) -> None:
        if self.max_input_bytes < 1 or self.max_seconds <= 0:
            raise ValueError("حدود المحرك يجب أن تكون موجبة")


@dataclass(frozen=True)
class EngineSettings:
    """الحد الافتراضي، ومفاتيح كل محرك ``engines.<engine_id>.max_input_bytes`` و ``max_seconds``."""

    default: EngineLimits
    overrides: Mapping[str, Mapping[str, float]] = field(default_factory=dict)

    def limits_for(self, engine_id: str) -> EngineLimits:
        own = self.overrides.get(engine_id, {})
        return EngineLimits(
            max_input_bytes=int(own.get("max_input_bytes", self.default.max_input_bytes)),
            max_seconds=float(own.get("max_seconds", self.default.max_seconds)),
        )

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> EngineSettings:
        settings = load_defaults() if settings is None else settings
        default = EngineLimits(
            max_input_bytes=int(settings["engines.default.max_input_bytes"].value),
            max_seconds=float(settings["engines.default.max_seconds"].value),
        )
        overrides: dict[str, dict[str, float]] = {}
        for key, setting in settings.items():
            if not key.startswith("engines.") or key.startswith("engines.default."):
                continue
            engine_id, _, limit = key.removeprefix("engines.").rpartition(".")
            if limit not in ("max_input_bytes", "max_seconds") or not ENGINE_ID.match(engine_id):
                raise ValueError(f"مفتاح حد محرك غير معروف: {key}")
            overrides.setdefault(engine_id, {})[limit] = float(setting.value)
        return cls(default, overrides)
