"""كتالوج الباقات الموقع ``config/tiers/*.yaml`` (C15، M51، DS-12.R014، DS-12.R015؛ T-014a).

**البيانات:** ملف لكل باقة باسمها (``core.yaml`` ...)، وحقولها ``max_active_agents`` و
``enabled_packs`` (``packs``) و ``connectors`` و ``deployment`` و ``features`` و ``token_budget``.
القيم الافتراضية من M51 (15 / 50 / غير محدود) تُعدَّل في الملفات بلا كود؛ ``null`` = غير محدود.
أي مفتاح غير معروف أو مكرر أو نوع خاطئ ← ``CatalogInvalid`` (فشل مغلق، Q-79).

**التوقيع (نموذج ثقة الرخصة، ADR-001 §5):** ``catalog.sig`` رمز JWS بـ Ed25519 من نوع
``mansati-tier-catalog+jwt``، حمولته بصمة sha256 لكل ملف باقة وبيئة التوقيع. المفتاح الإنتاجي هو
المفتاح العام المضمّن للرخص (``config/licensing/production_public_key.pem``)؛ مفتاح التطوير من
``MANSATI_TIER_CATALOG_DEV_PUBLIC_KEY`` مرفوض في الإنتاج، وكتالوج موقع للتطوير مرفوض فيه ولو وقّعه
مفتاح موثوق. ملف زائد أو ناقص أو معدَّل ← لا إقلاع. البايتات تُقرأ مرة واحدة: ما يُتحقق من بصمته هو
ما يُحلَّل.

``version`` (``tier_catalog_version``) = sha256 لقائمة الملفات وبصماتها مرتبة، فلا ينسى أحد رفعه.
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal

import yaml
from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    StrictInt,
    StrictStr,
    ValidationError,
)

from app.commercial.api import LicenseConfigError, LicenseInvalid, TrustedKeys, verify

TIERS_DIR = Path(__file__).resolve().parents[3] / "config" / "tiers"
SIGNATURE_NAME = "catalog.sig"
CATALOG_TYPE = "mansati-tier-catalog+jwt"
DEV_PUBLIC_KEY_ENV = "MANSATI_TIER_CATALOG_DEV_PUBLIC_KEY"
SIGNATURE_FILE_ENV = "MANSATI_TIER_CATALOG_SIGNATURE_FILE"
PAYLOAD_KEYS = frozenset({"catalog", "environment", "files"})
TIER_IDS = ("pilot", "core", "gov", "sovereign")  # تعداد tier في عقد capability-entitlement

TierId = Literal["pilot", "core", "gov", "sovereign"]
Activation = Literal["lean", "on_demand", "scheduled", "threshold"]
ACTIVATION_ALIASES = {"always": "lean"}  # Q-129: اسم مهجور يُقرأ ``lean``، ولا يُكتب أبداً


def canonical_activation(value: Any) -> Any:
    """``always`` (مهجور، Q-129) ← ``lean`` عند القراءة؛ ما عداه كما هو ليتحقق منه المستدعي."""
    return ACTIVATION_ALIASES.get(value, value) if isinstance(value, str) else value


ActivationIn = Annotated[Activation, BeforeValidator(canonical_activation)]
Deployment = Literal["on_premise", "dedicated_cloud", "shared_cloud", "air_gapped"]
Name = Annotated[StrictStr, Field(pattern=r"^[a-z][a-z0-9_.]{2,80}$")]
Slug = Annotated[StrictStr, Field(pattern=r"^[a-z][a-z0-9_]{1,40}$")]
Limit = Annotated[StrictInt, Field(ge=0)] | None


class CatalogInvalid(Exception):  # noqa: N818 - مثل LicenseInvalid
    """كتالوج غير صالح أو توقيع مرفوض: لا إقلاع (فشل مغلق). ``code`` رمز ثابت."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)  # القيم المفردة Strict*


class Feature(_Strict):
    name: Name
    activations: Annotated[tuple[ActivationIn, ...], Field(min_length=1)]


class Packs(_Strict):
    allowed: Annotated[tuple[Slug, ...], Field(min_length=1)]
    max_enabled: Annotated[StrictInt, Field(ge=1)] | None


class TokenBudget(_Strict):
    monthly_tokens: Limit
    department_monthly_tokens: Limit
    capability_monthly_tokens: Limit


class Tier(_Strict):
    tier: TierId
    rank: Annotated[StrictInt, Field(ge=0)]
    name_ar: Annotated[StrictStr, Field(min_length=1, max_length=100)]
    max_active_agents: Annotated[StrictInt, Field(ge=1)] | None
    max_users: Annotated[StrictInt, Field(ge=1)] | None
    packs: Packs
    connectors: tuple[Slug, ...]
    deployment: Annotated[tuple[Deployment, ...], Field(min_length=1)]
    features: tuple[Feature, ...]
    token_budget: TokenBudget

    def feature(self, name: str) -> Feature | None:
        return next((f for f in self.features if f.name == name), None)


@dataclass(frozen=True)
class TierCatalog:
    version: str
    tiers: Mapping[str, Tier]

    def ordered(self) -> list[Tier]:
        return sorted(self.tiers.values(), key=lambda t: t.rank)

    def packs(self) -> frozenset[str]:
        """كل معرّفات الحزم في الكتالوج: قدرة تبدأ بأحدها تتطلب حزمتها مفعّلة."""
        return frozenset(p for t in self.tiers.values() for p in t.packs.allowed)


class _UniqueKeyLoader(yaml.SafeLoader):  # type: ignore[misc]  # yaml بلا أنواع
    pass


def _unique_mapping(loader: _UniqueKeyLoader, node: yaml.MappingNode) -> dict[Any, Any]:
    keys = [loader.construct_object(k) for k, _ in node.value]
    if len(keys) != len(set(keys)):
        raise CatalogInvalid("duplicate_key", "مفتاح مكرر في ملف باقة")
    mapping: dict[Any, Any] = loader.construct_mapping(node, deep=True)
    return mapping


_UniqueKeyLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _unique_mapping)


def digest(files: Mapping[str, bytes]) -> dict[str, str]:
    return {name: hashlib.sha256(data).hexdigest() for name, data in sorted(files.items())}


def catalog_version(hashes: Mapping[str, str]) -> str:
    lines = "".join(f"{name}\0{h}\n" for name, h in sorted(hashes.items()))
    return "sha256:" + hashlib.sha256(lines.encode("utf-8")).hexdigest()


def read_files(directory: Path) -> dict[str, bytes]:
    return {path.name: path.read_bytes() for path in sorted(directory.glob("*.yaml"))}


def parse_tier(name: str, data: bytes) -> Tier:
    try:
        document = yaml.load(data.decode("utf-8"), Loader=_UniqueKeyLoader)  # noqa: S506
        tier = Tier.model_validate(document)
    except (yaml.YAMLError, UnicodeDecodeError) as exc:
        raise CatalogInvalid("malformed", f"{name}: ليس YAML صالحاً") from exc
    except ValidationError as exc:
        fields = sorted({".".join(map(str, e["loc"])) or "." for e in exc.errors()})
        raise CatalogInvalid(
            "invalid_tier", f"{name}: حقول غير صالحة: {', '.join(fields)}"
        ) from exc
    if name != f"{tier.tier}.yaml":
        raise CatalogInvalid("invalid_tier", f"{name}: اسم الملف لا يطابق الباقة {tier.tier}")
    names = [f.name for f in tier.features]
    if len(names) != len(set(names)) or any(len(set(f.activations)) != len(f.activations)
                                            for f in tier.features):  # fmt: skip
        raise CatalogInvalid("invalid_tier", f"{name}: قدرة أو نمط تفعيل مكرر")
    return tier


def parse_catalog(files: Mapping[str, bytes]) -> TierCatalog:
    tiers: dict[str, Tier] = {
        t.tier: t for t in (parse_tier(n, d) for n, d in sorted(files.items()))
    }
    if not tiers:
        raise CatalogInvalid("empty", "كتالوج الباقات فارغ")
    if len({t.rank for t in tiers.values()}) != len(tiers):
        raise CatalogInvalid("invalid_tier", "ترتيب الباقات (rank) مكرر")
    return TierCatalog(catalog_version(digest(files)), tiers)


def verify_signature(files: Mapping[str, bytes], token: str, trusted: TrustedKeys) -> None:
    """التوقيع والبيئة وتطابق الملفات بصمةً بصمة؛ أي مخالفة ← ``CatalogInvalid``."""
    try:
        kid, payload = verify(token, trusted, CATALOG_TYPE)
    except LicenseInvalid as exc:
        raise CatalogInvalid(exc.code, f"توقيع كتالوج الباقات مرفوض: {exc}") from exc
    if set(payload) != PAYLOAD_KEYS or payload["catalog"] != "tiers":
        raise CatalogInvalid("malformed", "حمولة توقيع الكتالوج غير مقبولة")
    if trusted.environment == "production" and (
        payload["environment"] != "production" or kid != trusted.production_kid
    ):
        raise CatalogInvalid("development_catalog", "كتالوج موقع للتطوير لا يُقبل في الإنتاج")
    if payload["files"] != digest(files):
        raise CatalogInvalid("tampered", "ملفات الباقات لا تطابق التوقيع (زائد أو ناقص أو معدَّل)")


def trusted_keys(env: Mapping[str, str], production_key_path: Path | None = None) -> TrustedKeys:
    kwargs = {} if production_key_path is None else {"production_key_path": production_key_path}
    try:
        return TrustedKeys.load(
            env.get("MANSATI_ENVIRONMENT", ""), dev_public_key=env.get(DEV_PUBLIC_KEY_ENV), **kwargs
        )
    except LicenseConfigError as exc:
        raise CatalogInvalid("key_config", f"مفاتيح كتالوج الباقات: {exc}") from exc


def load_catalog(
    env: Mapping[str, str],
    directory: Path = TIERS_DIR,
    production_key_path: Path | None = None,
) -> TierCatalog:
    """عند الإقلاع: يقرأ الملفات والتوقيع ويتحقق ثم يحلّل. ``env`` متغيرات البيئة."""
    trusted = trusted_keys(env, production_key_path)
    override = env.get(SIGNATURE_FILE_ENV)
    if override and trusted.environment == "production":
        raise CatalogInvalid("key_config", f"{SIGNATURE_FILE_ENV} مرفوض في الإنتاج")
    signature = Path(override) if override else directory / SIGNATURE_NAME
    try:
        token = signature.read_text(encoding="utf-8")
    except OSError as exc:
        raise CatalogInvalid("missing", f"توقيع كتالوج الباقات غير موجود: {signature}") from exc
    files = read_files(directory)
    verify_signature(files, token, trusted)
    return parse_catalog(files)
