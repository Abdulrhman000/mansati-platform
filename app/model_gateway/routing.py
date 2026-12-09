"""إعداد التوجيه ``config/model-routing.yaml`` (C9، T-009a؛ DS-10.R002، DS-10.R009، DS-10.R014).

الملف يُتحقق منه كاملاً عند التحميل، والفشل مغلق: مفتاح غير معروف، أو مكرر، أو نوع خاطئ، أو مرجع
إلى محول أو نموذج غير معرّف، أو ``task_type`` خارج عقد ``model-invocation`` ← ``RoutingConfigError``
ولا تُستعمل البوابة.

- **المحولات:** اسم فريد لكل نقطة، وفئة من أربع: ``local`` (OpenAI-compatible بعنوان داخلي)، و
  ``sovereign_private`` (نقطة خاصة داخل الدولة يعتمدها المستأجر صراحة)، و ``hosted_public``، و
  ``mock`` (اختبار وتطوير؛ مرفوض في الإنتاج).
- **العنوان:** HTTPS فقط، عدا محول ``local`` يصرّح بـ ``allow_insecure_http`` (شبكة داخلية معزولة).
  لا بيانات دخول ولا استعلام في العنوان.
- **الأسرار:** لا مفتاح في الملف. ``api_key_env`` اسم متغير بيئة (``MANSATI_MODEL_*``) أو
  ``api_key_file`` مسار سر Compose (``/run/secrets/...``)؛ القيمة تُقرأ عند بناء المحول وحده.
- **النماذج:** ``g2_certified`` إلزامي لكل نموذج (P-09، DS-05.R007)؛ ``supports_reasoning_effort``
  يمنع افتراض قدرة لم تُكتشف (DS-10.R002)؛ التكلفة لكل 1000 توكن بعملة الملف.
- **أنواع المهام:** لكل نوع ``fallback_chain`` مرتبة، و ``timeout_seconds``، و ``reasoning_effort``
  (low/medium/high، إلزامي منذ V1.0 وفق DS-10.R014)، و ``arabic_drafting``.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import yaml

from app.shared.contracts import load_schema

ROUTING_PATH = Path(__file__).resolve().parents[2] / "config" / "model-routing.yaml"
REASONING_EFFORTS = ("low", "medium", "high")

_ADAPTER_NAME = re.compile(r"^[a-z][a-z0-9_-]{0,49}$")
_MODEL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:/-]{0,199}$")
_KEY_ENV = re.compile(r"^MANSATI_MODEL_[A-Z0-9_]{1,64}$")
_CURRENCY = re.compile(r"^[A-Z]{3}$")
_TOP = {"version", "currency", "adapters", "task_types"}
_ADAPTER_KEYS = {
    "class",
    "endpoint",
    "allow_insecure_http",
    "api_key_env",
    "api_key_file",
    "approved_tenants",
    "models",
}
_MODEL_KEYS = {
    "g2_certified",
    "supports_reasoning_effort",
    "input_cost_per_1k",
    "output_cost_per_1k",
}
_STEP_KEYS = {"adapter", "model"}
_TASK_KEYS = {"timeout_seconds", "reasoning_effort", "arabic_drafting", "fallback_chain"}


class RoutingConfigError(ValueError):
    """ملف توجيه غير صالح: البوابة لا تعمل به (فشل مغلق)."""


class AdapterClass(StrEnum):
    LOCAL = "local"
    SOVEREIGN_PRIVATE = "sovereign_private"
    HOSTED_PUBLIC = "hosted_public"
    MOCK = "mock"


@dataclass(frozen=True)
class ModelSpec:
    name: str
    g2_certified: bool
    supports_reasoning_effort: bool
    input_cost_per_1k: Decimal
    output_cost_per_1k: Decimal


@dataclass(frozen=True)
class AdapterSpec:
    name: str
    adapter_class: AdapterClass
    endpoint: str | None
    allow_insecure_http: bool
    api_key_env: str | None
    api_key_file: str | None
    approved_tenants: frozenset[UUID]
    models: Mapping[str, ModelSpec]


@dataclass(frozen=True)
class ChainEntry:
    adapter: str
    model: str


@dataclass(frozen=True)
class TaskRoute:
    task_type: str
    timeout_seconds: float
    reasoning_effort: str
    arabic_drafting: bool
    fallback_chain: tuple[ChainEntry, ...]


@dataclass(frozen=True)
class RoutingConfig:
    currency: str
    adapters: Mapping[str, AdapterSpec]
    task_types: Mapping[str, TaskRoute]

    def route(self, task_type: str) -> TaskRoute:
        try:
            return self.task_types[task_type]
        except KeyError:
            raise RoutingConfigError(f"نوع مهمة بلا توجيه: {task_type!r}") from None

    def model(self, entry: ChainEntry) -> ModelSpec:
        return self.adapters[entry.adapter].models[entry.model]

    def candidates(self) -> list[ChainEntry]:
        """كل زوج (محول، نموذج) معرّف: مدخل أداة G2 (T-010) لتقييم كل نموذج."""
        return [ChainEntry(a.name, m) for a in self.adapters.values() for m in a.models]


class _UniqueKeyLoader(yaml.SafeLoader):  # type: ignore[misc]  # yaml بلا أنواع
    """``safe_load`` يرفض المفتاح المكرر بدل أن يأخذ آخر قيمة بصمت."""


def _unique_mapping(loader: _UniqueKeyLoader, node: yaml.MappingNode) -> dict[Any, Any]:
    keys: set[Any] = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node)
        if key in keys:
            raise RoutingConfigError(f"مفتاح مكرر في ملف التوجيه: {key!r}")
        keys.add(key)
    mapping: dict[Any, Any] = loader.construct_mapping(node)
    return mapping


_UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _unique_mapping,
)


def _mapping(value: object, where: str, allowed: set[str], required: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict) or not all(isinstance(k, str) for k in value):
        raise RoutingConfigError(f"{where}: يجب أن يكون جدولاً بمفاتيح نصية")
    unknown = sorted(set(value) - allowed)
    if unknown:
        raise RoutingConfigError(f"{where}: مفاتيح غير معروفة: {', '.join(unknown)}")
    missing = sorted(required - set(value))
    if missing:
        raise RoutingConfigError(f"{where}: مفاتيح ناقصة: {', '.join(missing)}")
    return value


def _bool(value: object, where: str) -> bool:
    if not isinstance(value, bool):
        raise RoutingConfigError(f"{where}: يجب أن يكون true أو false")
    return value


def _number(value: object, where: str, *, positive: bool) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise RoutingConfigError(f"{where}: يجب أن يكون رقماً")
    number = Decimal(str(value))
    if number < 0 or (positive and number == 0) or not number.is_finite():
        raise RoutingConfigError(f"{where}: قيمة خارج المدى: {value!r}")
    return number


def _endpoint(value: object, where: str, adapter_class: AdapterClass, insecure: bool) -> str:
    if not isinstance(value, str):
        raise RoutingConfigError(f"{where}: العنوان يجب أن يكون نصاً")
    parts = urlsplit(value)
    if parts.scheme == "http" and not (insecure and adapter_class is AdapterClass.LOCAL):
        raise RoutingConfigError(f"{where}: HTTP مسموح لمحول local بـ allow_insecure_http فقط")
    if parts.scheme not in ("https", "http") or not parts.hostname:
        raise RoutingConfigError(f"{where}: عنوان غير صالح")
    if parts.username or parts.password or parts.query or parts.fragment:
        raise RoutingConfigError(f"{where}: لا بيانات دخول ولا استعلام في العنوان")
    return value.rstrip("/")


def _model(name: object, raw: object, where: str) -> ModelSpec:
    if not isinstance(name, str) or not _MODEL_NAME.match(name):
        raise RoutingConfigError(f"{where}: اسم نموذج غير صالح: {name!r}")
    spec = _mapping(raw, f"{where}.{name}", _MODEL_KEYS, {"g2_certified"})
    return ModelSpec(
        name=name,
        g2_certified=_bool(spec["g2_certified"], f"{where}.{name}.g2_certified"),
        supports_reasoning_effort=_bool(
            spec.get("supports_reasoning_effort", False), f"{where}.{name}.reasoning"
        ),
        input_cost_per_1k=_number(spec.get("input_cost_per_1k", 0), where, positive=False),
        output_cost_per_1k=_number(spec.get("output_cost_per_1k", 0), where, positive=False),
    )


def _adapter(name: str, raw: object, environment: str) -> AdapterSpec:
    where = f"adapters.{name}"
    if not _ADAPTER_NAME.match(name):
        raise RoutingConfigError(f"{where}: اسم محول غير صالح")
    spec = _mapping(raw, where, _ADAPTER_KEYS, {"class", "models"})
    try:
        adapter_class = AdapterClass(spec["class"])
    except ValueError:
        raise RoutingConfigError(f"{where}: فئة محول غير معروفة: {spec['class']!r}") from None
    if adapter_class is AdapterClass.MOCK and environment == "production":
        raise RoutingConfigError(f"{where}: محول mock مرفوض في الإنتاج")
    insecure = _bool(spec.get("allow_insecure_http", False), f"{where}.allow_insecure_http")
    remote = adapter_class is not AdapterClass.MOCK
    if remote != ("endpoint" in spec):
        raise RoutingConfigError(f"{where}: endpoint إلزامي لكل محول عدا mock، وممنوع لـ mock")
    env_name, key_file = spec.get("api_key_env"), spec.get("api_key_file")
    if env_name is not None and (not isinstance(env_name, str) or not _KEY_ENV.match(env_name)):
        raise RoutingConfigError(f"{where}: api_key_env يجب أن يطابق MANSATI_MODEL_*")
    if key_file is not None and (not isinstance(key_file, str) or not key_file.startswith("/")):
        raise RoutingConfigError(f"{where}: api_key_file مسار مطلق لسر Compose")
    if (env_name or key_file) and (not remote or (env_name and key_file)):
        raise RoutingConfigError(f"{where}: مصدر مفتاح واحد فقط، ولا مفتاح لـ mock")
    tenants = spec.get("approved_tenants", [])
    if tenants and adapter_class is not AdapterClass.SOVEREIGN_PRIVATE:
        raise RoutingConfigError(f"{where}: approved_tenants لمحول sovereign_private وحده")
    if not isinstance(tenants, list):
        raise RoutingConfigError(f"{where}: approved_tenants قائمة معرّفات")
    try:
        approved = frozenset(UUID(str(t)) for t in tenants)
    except ValueError:
        raise RoutingConfigError(f"{where}: معرّف مستأجر غير صالح") from None
    models = spec["models"]
    if not isinstance(models, dict) or not models:
        raise RoutingConfigError(f"{where}.models: جدول نماذج غير فارغ")
    return AdapterSpec(
        name=name,
        adapter_class=adapter_class,
        endpoint=_endpoint(spec["endpoint"], where, adapter_class, insecure) if remote else None,
        allow_insecure_http=insecure,
        api_key_env=env_name,
        api_key_file=key_file,
        approved_tenants=approved,
        models={m: _model(m, raw_model, f"{where}.models") for m, raw_model in models.items()},
    )


def _task(name: str, raw: object, adapters: Mapping[str, AdapterSpec]) -> TaskRoute:
    where = f"task_types.{name}"
    spec = _mapping(raw, where, _TASK_KEYS, _TASK_KEYS)
    effort = spec["reasoning_effort"]
    if effort not in REASONING_EFFORTS:
        raise RoutingConfigError(f"{where}.reasoning_effort: low أو medium أو high")
    chain = spec["fallback_chain"]
    if not isinstance(chain, list) or not chain:
        raise RoutingConfigError(f"{where}.fallback_chain: قائمة غير فارغة")
    entries: list[ChainEntry] = []
    for index, item in enumerate(chain):
        step = _mapping(item, f"{where}.fallback_chain[{index}]", _STEP_KEYS, _STEP_KEYS)
        entry = ChainEntry(str(step["adapter"]), str(step["model"]))
        if entry.adapter not in adapters or entry.model not in adapters[entry.adapter].models:
            raise RoutingConfigError(f"{where}: محول أو نموذج غير معرّف: {entry}")
        if entry in entries:
            raise RoutingConfigError(f"{where}: مدخل مكرر في السلسلة: {entry}")
        entries.append(entry)
    return TaskRoute(
        task_type=name,
        timeout_seconds=float(_number(spec["timeout_seconds"], where, positive=True)),
        reasoning_effort=effort,
        arabic_drafting=_bool(spec["arabic_drafting"], f"{where}.arabic_drafting"),
        fallback_chain=tuple(entries),
    )


def contract_task_types() -> frozenset[str]:
    """أنواع المهام التي يقبلها عقد ``model-invocation``؛ التوجيه لا يعرّف غيرها."""
    properties = load_schema("model-invocation")["properties"]
    return frozenset(properties["task_type"]["enum"])


def parse_routing(document: object, environment: str) -> RoutingConfig:
    top = _mapping(document, "الجذر", _TOP, _TOP)
    if top["version"] != 1:
        raise RoutingConfigError("version: الإصدار المدعوم 1")
    currency = top["currency"]
    if not isinstance(currency, str) or not _CURRENCY.match(currency):
        raise RoutingConfigError("currency: رمز ISO 4217 من ثلاثة أحرف")
    raw_adapters, raw_tasks = top["adapters"], top["task_types"]
    if not isinstance(raw_adapters, dict) or not raw_adapters:
        raise RoutingConfigError("adapters: جدول غير فارغ")
    if not isinstance(raw_tasks, dict) or not raw_tasks:
        raise RoutingConfigError("task_types: جدول غير فارغ")
    adapters = {str(n): _adapter(str(n), spec, environment) for n, spec in raw_adapters.items()}
    unknown = sorted(set(map(str, raw_tasks)) - contract_task_types())
    if unknown:
        raise RoutingConfigError(f"task_types خارج عقد model-invocation: {', '.join(unknown)}")
    tasks = {str(n): _task(str(n), spec, adapters) for n, spec in raw_tasks.items()}
    return RoutingConfig(currency=currency, adapters=adapters, task_types=tasks)


def load_routing(environment: str, path: Path = ROUTING_PATH) -> RoutingConfig:
    """يقرأ ملف التوجيه ويتحقق منه؛ ``environment`` من ``MANSATI_ENVIRONMENT``."""
    try:
        document = yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)  # noqa: S506
    except yaml.YAMLError as exc:
        raise RoutingConfigError(f"ملف التوجيه ليس YAML صالحاً: {path.name}") from exc
    return parse_routing(document, environment)
