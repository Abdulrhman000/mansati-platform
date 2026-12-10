"""مصفوفة تكافؤ C15 لـ T-018e: كل باقة × كل قدرة وموصل × أنماط التفعيل × المطلقات والعتبة × حالات
الرخصة ومخالفاتها، والحصص تحت الحد وعنده وفوقه. الحَكَم ``legacy_*`` (نص Python قبل Rego حرفياً).

تستعملها ``tests/unit/test_capability_parity.py`` (المحرك الافتراضي) و
``tests/integration/test_capability_opa_parity.py`` (OPA حقيقي دفعة واحدة).
"""

from __future__ import annotations

from collections.abc import Iterator
from decimal import Decimal
from typing import Any
from uuid import UUID

from app.commercial.api import LicenseState
from app.policy.capability.catalog import TIERS_DIR, parse_catalog, read_files
from app.policy.capability.entitlement import (
    QUOTA_KINDS,
    Entitlements,
    Setting,
    ThresholdRule,
    resolve,
)
from tests.capability_helpers import BIG, licence_status, tier_entitlement

CATALOG = parse_catalog(read_files(TIERS_DIR))
TIERS = [t.tier for t in CATALOG.ordered()]
TENANT, OTHER = UUID(int=7), UUID(int=8)
FEATURES = sorted({f.name for t in CATALOG.tiers.values() for f in t.features})
CONNECTORS = sorted({c for t in CATALOG.tiers.values() for c in t.connectors})
NAMES = [*FEATURES, *(f"connector.{c}" for c in CONNECTORS), "unknown.thing", "connector.none"]
MODES = ("lean", "on_demand", "scheduled", "threshold")
RULES = tuple(ThresholdRule("csat", d, Decimal("80")) for d in ("below", "above"))  # type: ignore[arg-type]
SIGNALS: list[tuple[str, tuple[str, Decimal] | None]] = [
    ("on_demand", None),
    ("schedule", None),
    ("threshold", None),
    ("threshold", ("csat", Decimal("79.999"))),
    ("threshold", ("csat", Decimal("80.000"))),
    ("threshold", ("csat", Decimal("80.001"))),
    ("threshold", ("latency", Decimal("1000"))),
]
TIGHT = {"max_users": 5, "max_active_agents": 3, "max_monthly_tokens": 7}


def _licences(tier: str) -> Iterator[tuple[str, dict[str, Any] | None, UUID]]:
    spec = CATALOG.tiers[tier]
    base = tier_entitlement(CATALOG, tier)
    yield "base", base, TENANT
    yield "all_features", base | {
        "capabilities": [{"name": n, "activation": "lean"} for n in FEATURES]}, TENANT  # fmt: skip
    yield "no_packs", base | {"enabled_packs": []}, TENANT
    yield "tight", base | {"quotas": TIGHT}, TENANT
    yield "no_claims", None, TENANT
    yield "other_tenant", base, OTHER
    modes = ("on_premise", "dedicated_cloud", "shared_cloud", "air_gapped")
    outside = [d for d in modes if d not in spec.deployment]
    if outside:
        yield "deployment_outside", base | {"deployment_mode": outside[0]}, TENANT
    if spec.packs.max_enabled is not None:
        yield "packs_exceed", base | {"enabled_packs": list(CATALOG.packs())}, TENANT


def entitlements(settings: bool = True) -> Iterator[tuple[str, Entitlements]]:
    """كل باقة × رخصة × حالة؛ وإعدادات لوحة المفاتيح (كل نمط × تفعيل × اتجاه عتبة) على الرخصة
    الأساسية بكل حالة (أنماط غيرها لا تصل إلى قرار القدرة: المخالفة أو الحالة ترفض قبلها)."""
    for tier in TIERS:
        for label, licence, tenant in _licences(tier):
            for state in LicenseState:
                status = licence_status(licence, tenant, state)
                variants = _settings(licence) if settings and label == "base" else [("default", {})]
                for key, chosen in variants:
                    ent = resolve(status, TENANT, CATALOG, chosen)
                    yield f"{tier}/{label}/{state.value}/{key}", ent


def _settings(licence: dict[str, Any] | None) -> Iterator[tuple[str, dict[str, Setting]]]:
    yield "default", {}
    names = [c["name"] for c in (licence or {}).get("capabilities", [])]
    for mode in MODES:
        for enabled in (True, False):
            rules = RULES if mode == "threshold" else (None,)
            for rule in rules:
                key = f"{mode}/{enabled}/{rule.direction if rule else '-'}"
                yield key, {n: Setting(enabled, mode, 1234, rule) for n in names}  # type: ignore[arg-type]


def quota_cases(ent: Entitlements) -> Iterator[tuple[str, int, int]]:
    """لكل نوع: تحت الحد وعنده وفوقه (بمطلوب 1)، ومطلوب صفر، وحد غير محدود بمستهلك كبير."""
    for kind in QUOTA_KINDS:
        limit = ent.quotas.get(kind) if ent.problem is None else 7
        if limit is None:
            yield kind, 1, BIG
            continue
        for used in {max(limit - 2, 0), max(limit - 1, 0), limit, limit + 1}:
            yield kind, 1, used
        yield kind, 0, limit
