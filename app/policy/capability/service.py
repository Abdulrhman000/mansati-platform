"""خدمة القدرات: ``capability_check`` و ``quota_check`` والعتبة وسقوف التوكنز ولوحة المفاتيح
(C15، S1، G-04؛ T-014b).

المصادر: حالة الرخصة من ``LicenseService.status()`` (ذاكرتها المؤقتة ثوانٍ، C11)، والكتالوج الموقع
المحمَّل عند الإقلاع (``from_env`` يرفع ``CatalogInvalid`` فلا يقلع التطبيق)، وصفوف
``policy.capability_settings`` للمستأجر تحت RLS. القرار نفسه في ``entitlement.py`` (حتمي).

**لوحة المفاتيح (``update``)** ضمن حدود الباقة والرخصة: القدرة مستحقة ومذكورة في الباقة، ونمط
التفعيل من أنماطها، والسقف لا يتجاوز سقف الرخصة والباقة، وقاعدة العتبة مع نمط ``threshold``
وحده. والرخصة تسمح بالكتابة (``expired`` و ``clock_rollback`` ← رفض).

**التدقيق (Q-127، ``audit-event`` 1.9.0)** في معاملة التغيير نفسها:
- ``capability.updated``: حدث واحد لكل تعديل غيّر شيئاً فعلاً، تفاصيله أسماء الحقول المتغيرة
  (لا قيم السقف والعتبة) و ``activation`` و ``enabled`` بعده. تعديل لا يغيّر شيئاً ← لا كتابة ولا حدث.
- ``capability.threshold_activated``: حدث لكل قدرة أطلقتها قراءة عبرت عتبتها، تفاصيله المقياس
  والاتجاه والعتبة والقراءة المرصودة.
"""

from __future__ import annotations

import os
from collections.abc import Callable, Mapping
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, Protocol
from uuid import UUID

from app.audit.api import Actor, append
from app.commercial.api import LicenseStatus, Operation
from app.policy.authorize import Subject
from app.policy.capability.catalog import TierCatalog, canonical_activation, load_catalog
from app.policy.capability.entitlement import (
    Decision,
    Entitlements,
    Setting,
    ThresholdRule,
    Trigger,
    capability_decision,
    quota_decision,
    resolve,
    threshold_activations,
    token_budgets,
)
from app.shared.db import DbSettings
from app.shared.tenancy import Connection, tenant_scope

CHANGEABLE = ("enabled", "activation", "monthly_token_cap", "threshold")
SYSTEM_ACTOR = Actor(type="system", id="policy.capability")
_SELECT = (
    "SELECT name, enabled, activation, monthly_token_cap, threshold_metric, threshold_direction,"
    " threshold_value FROM policy.capability_settings WHERE tenant_id = %s"
)
_UPSERT = (
    "INSERT INTO policy.capability_settings (tenant_id, name, enabled, activation,"
    " monthly_token_cap, threshold_metric, threshold_direction, threshold_value, updated_by,"
    " updated_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
    " ON CONFLICT (tenant_id, name) DO UPDATE SET enabled = EXCLUDED.enabled,"
    " activation = EXCLUDED.activation, monthly_token_cap = EXCLUDED.monthly_token_cap,"
    " threshold_metric = EXCLUDED.threshold_metric,"
    " threshold_direction = EXCLUDED.threshold_direction,"
    " threshold_value = EXCLUDED.threshold_value, updated_by = EXCLUDED.updated_by,"
    " updated_at = EXCLUDED.updated_at"
)


class LicenseStatusSource(Protocol):
    def status(self) -> LicenseStatus: ...


class CapabilityRefused(Exception):  # noqa: N818 - رفض بقرار لا خطأ
    """تعديل خارج حدود الباقة أو الرخصة. ``code`` ثابت، و ``invalid`` = قيمة مرفوضة (422)."""

    def __init__(self, code: str, *, invalid: bool = False, upgrade_tier: str | None = None):
        super().__init__(code)
        self.code, self.invalid, self.upgrade_tier = code, invalid, upgrade_tier


def utcnow() -> datetime:
    return datetime.now(UTC)


def read_settings(conn: Connection, tenant_id: UUID) -> dict[str, Setting]:
    rows = conn.execute(_SELECT, (tenant_id,)).fetchall()
    return {
        row[0]: Setting(
            row[1],
            canonical_activation(row[2]),
            row[3],
            None if row[4] is None else ThresholdRule(row[4], row[5], Decimal(row[6])),
        )  # fmt: skip
        for row in rows
    }


class CapabilityService:
    def __init__(
        self,
        catalog: TierCatalog,
        licensing: LicenseStatusSource,
        db: DbSettings,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self.catalog, self._licensing, self._db, self._clock = catalog, licensing, db, clock

    @classmethod
    def from_env(
        cls,
        licensing: LicenseStatusSource,
        env: Mapping[str, str] | None = None,
        db: DbSettings | None = None,
    ) -> CapabilityService:
        """الكتالوج أولاً: توقيع غير صالح ← ``CatalogInvalid`` قبل أي اتصال (لا إقلاع)."""
        env = os.environ if env is None else env
        catalog = load_catalog(env)
        return cls(catalog, licensing, db or DbSettings.from_env("app", env))

    def entitlements(self, conn: Connection, tenant_id: UUID) -> Entitlements:
        """في معاملة المستأجر (``tenant_scope``) على ``conn``."""
        return resolve(self._licensing.status(), tenant_id, self.catalog,
                       read_settings(conn, tenant_id))  # fmt: skip

    def _current(self, tenant_id: UUID) -> Entitlements:
        with self._db.connect() as conn, tenant_scope(conn, tenant_id):
            return self.entitlements(conn, tenant_id)

    def capability_check(
        self,
        tenant_id: UUID,
        name: str,
        trigger: Trigger = "on_demand",
        signal: tuple[str, Decimal] | None = None,
        *,
        subject: Subject | None = None,
    ) -> Decision:
        """``subject`` اختياري (Q-189): الفاعل البشري الذي طلب الفحص يُسجَّل في سجل القرارات."""
        return capability_decision(self._current(tenant_id), self.catalog, name, trigger, signal,
                                   subject=subject)  # fmt: skip

    def quota_check(
        self, tenant_id: UUID, kind: str, amount: int, *, used: int, subject: Subject | None = None
    ) -> Decision:
        """``used`` العدد الحالي من سياقه (الوكلاء النشطون في C16، المستخدمون في C1...).
        ``subject`` اختياري كما في ``capability_check`` (Q-189)."""
        ent = resolve(self._licensing.status(), tenant_id, self.catalog, {})
        return quota_decision(ent, self.catalog, kind, amount, used, subject=subject)

    def threshold_activations(
        self,
        tenant_id: UUID,
        observations: Mapping[str, Decimal],
        actor: Actor = SYSTEM_ACTOR,
    ) -> list[str]:
        """القدرات التي أطلقتها القراءات، بحدث ``capability.threshold_activated`` لكل منها."""
        with self._db.connect() as conn, tenant_scope(conn, tenant_id):
            ent = self.entitlements(conn, tenant_id)
            fired = threshold_activations(ent, self.catalog, observations)
            for name in fired:
                rule = ent.capabilities[name].threshold
                assert rule is not None  # noqa: S101 - لا إطلاق بلا قاعدة
                details = {
                    "metric": rule.metric,
                    "direction": rule.direction,
                    "threshold": str(rule.value),
                    "observed": str(observations[rule.metric]),
                }
                append(conn, tenant_id=tenant_id, actor=actor,
                       action="capability.threshold_activated", resource_type="capability",
                       resource_id=name, details=details, now=self._clock())  # fmt: skip
        return fired

    def token_budgets(
        self, tenant_id: UUID, department_id: str | None, capability: str | None
    ) -> list[tuple[str, str, int]]:
        return list(token_budgets(self._current(tenant_id), department_id, capability))

    def update(
        self,
        conn: Connection,
        tenant_id: UUID,
        actor: Actor,
        name: str,
        changes: Mapping[str, Any],
    ) -> Entitlements:
        """يعدّل صف لوحة المفاتيح ضمن الحدود ويعيد الاستحقاق بعده. في ``tenant_scope``.
        ``actor`` مستخدم (``id`` معرّفه، يُحفظ في ``updated_by``)."""
        unknown = set(changes) - set(CHANGEABLE)
        if unknown:
            raise CapabilityRefused("unknown_field", invalid=True)
        ent = self.entitlements(conn, tenant_id)
        if ent.problem is not None:
            raise CapabilityRefused(ent.problem)
        if Operation.WRITE.value not in ent.operations:
            raise CapabilityRefused(f"license_{ent.license_state}")
        if name in ent.outside_tier or name not in ent.capabilities:
            decision = capability_decision(ent, self.catalog, name)
            raise CapabilityRefused(decision.reason, upgrade_tier=decision.upgrade_tier)
        current = ent.capabilities[name]
        enabled = changes.get("enabled", current.enabled)
        activation = canonical_activation(changes.get("activation", current.activation))
        stored = read_settings(conn, tenant_id).get(name)  # السقف المخزن لا الفعلي بعد القص
        cap = changes.get("monthly_token_cap", stored.monthly_token_cap if stored else None)
        rule = changes.get("threshold", current.threshold)
        if "activation" in changes and activation != "threshold" and "threshold" not in changes:
            rule = None
        if activation not in current.activations:
            raise CapabilityRefused("activation_outside_tier", invalid=True)
        if cap is not None and current.cap_ceiling is not None and cap > current.cap_ceiling:
            raise CapabilityRefused("cap_above_tier", invalid=True)
        if (activation == "threshold") != (rule is not None):
            raise CapabilityRefused("threshold_rule", invalid=True)
        before = (current.enabled, current.activation,
                  stored.monthly_token_cap if stored else None, current.threshold)  # fmt: skip
        after = (enabled, activation, cap, rule)
        changed = [f for f, old, new in zip(CHANGEABLE, before, after, strict=True) if old != new]
        if not changed:
            return ent
        now = self._clock()
        conn.execute(
            _UPSERT,
            (tenant_id, name, enabled, activation, cap,
             *((rule.metric, rule.direction, rule.value) if rule else (None, None, None)),
             UUID(actor.id), now),
        )  # fmt: skip
        details = {"fields": changed, "activation": activation, "enabled": enabled}
        append(conn, tenant_id=tenant_id, actor=actor, action="capability.updated",
               resource_type="capability", resource_id=name, details=details, now=now)  # fmt: skip
        return self.entitlements(conn, tenant_id)
