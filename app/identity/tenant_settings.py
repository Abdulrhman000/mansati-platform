"""إعدادات المستأجر (Q-75، Q-83؛ T-014-cont): المنطقة الزمنية واعتماد المحولات السيادية.

- القراءة ``settings.read`` والتعديل ``settings.manage`` (``system_admin``) عبر ``authorize()``،
  ومعهما حالة الرخصة (Q-59). كل دالة داخل ``tenant_scope`` يفتحه المستدعي (RLS على
  ``identity.tenants``): لا يرى مستأجر إعدادات غيره ولا يعدّلها.
- ``timezone``: اسم IANA من قاعدة tzdata (القائمة نفسها التي يقبلها ``cron.load_zone``) أو
  ``None`` = UTC؛ منطقة الجداول الجديدة
  الافتراضية (``schedules._zone_name``). الجداول القائمة تحتفظ بمنطقتها.
- ``sovereign_adapters``: أسماء محولات ``sovereign_private`` التي اعتمدها المستأجر صراحة (CLAUDE.md
  §3.7)؛ البوابة تقرؤها (``SovereignApprovals``) بدل ``approved_tenants`` في ملف التوجيه.
- كل تعديل غيّر شيئاً ← ``tenant.settings_updated`` (``audit-event`` 1.9.0) بأسماء الحقول المتغيرة؛
  تعديل لا يغيّر شيئاً ← لا كتابة ولا حدث.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from typing import Any
from uuid import UUID
from zoneinfo import available_timezones

from app.audit.api import Actor, append
from app.policy.api import Resource, Subject, require
from app.shared.db import DbSettings
from app.shared.tenancy import Connection, tenant_scope

FIELDS = ("timezone", "sovereign_adapters")
MAX_SOVEREIGN_ADAPTERS = 20  # قيد migrations/0021
_ADAPTER_NAME = re.compile(r"^[a-z][a-z0-9_-]{0,49}$")  # اسم المحول في model-routing.yaml


@cache
def _zones() -> frozenset[str]:
    return frozenset(available_timezones())


class SettingsInvalid(ValueError):
    """قيمة إعداد مرفوضة (422)."""


@dataclass(frozen=True)
class TenantSettings:
    timezone: str | None
    sovereign_adapters: tuple[str, ...]


def _resource(subject: Subject) -> Resource:
    return Resource("tenant_settings", subject.tenant_id, str(subject.tenant_id))


def read(conn: Connection, tenant_id: UUID) -> TenantSettings:
    """بلا ``authorize`` لمستهلكي النظام (البوابة)؛ في ``tenant_scope``."""
    row = conn.execute(
        "SELECT timezone, sovereign_adapters FROM identity.tenants WHERE id = %s", (tenant_id,)
    ).fetchone()
    if row is None:
        return TenantSettings(None, ())
    return TenantSettings(row[0], tuple(row[1]))


def get_settings(conn: Connection, subject: Subject) -> TenantSettings:
    require(subject, "settings.read", _resource(subject))
    return read(conn, subject.tenant_id)


def _normalize(changes: Mapping[str, Any]) -> dict[str, Any]:
    unknown = set(changes) - set(FIELDS)
    if unknown:
        raise SettingsInvalid(f"إعدادات غير قابلة للتعديل: {', '.join(sorted(unknown))}")
    values = dict(changes)
    zone = values.get("timezone")
    if zone is not None and zone not in _zones():
        raise SettingsInvalid(f"منطقة زمنية غير معروفة في قاعدة IANA: {zone!r}")
    if "sovereign_adapters" in values:
        names = values["sovereign_adapters"]
        if not isinstance(names, list | tuple) or len(names) > MAX_SOVEREIGN_ADAPTERS:
            raise SettingsInvalid(f"المحولات المعتمدة قائمة حتى {MAX_SOVEREIGN_ADAPTERS} اسماً")
        if not all(isinstance(n, str) and _ADAPTER_NAME.match(n) for n in names):
            raise SettingsInvalid("اسم محول غير صالح")
        values["sovereign_adapters"] = tuple(sorted(set(names)))
    return values


def update_settings(
    conn: Connection, subject: Subject, changes: Mapping[str, Any], actor: Actor
) -> tuple[TenantSettings, list[str]]:
    """يعيد الإعدادات بعد التعديل وأسماء الحقول التي تغيرت فعلاً."""
    require(subject, "settings.manage", _resource(subject))
    values = _normalize(changes)
    current = read(conn, subject.tenant_id)
    new = TenantSettings(
        values.get("timezone", current.timezone),
        values.get("sovereign_adapters", current.sovereign_adapters),
    )
    changed = [f for f in FIELDS if getattr(new, f) != getattr(current, f)]
    if not changed:
        return current, []
    conn.execute(
        "UPDATE identity.tenants SET timezone = %s, sovereign_adapters = %s WHERE id = %s",
        (new.timezone, list(new.sovereign_adapters), subject.tenant_id),
    )
    append(conn, tenant_id=subject.tenant_id, actor=actor, action="tenant.settings_updated",
           resource_type="tenant_settings", resource_id=str(subject.tenant_id),
           details={"fields": changed})  # fmt: skip
    return new, changed


class SovereignApprovals:
    """المحولات السيادية المعتمدة لمستأجر (Q-83): ما تسأله البوابة قبل كل مدخل
    ``sovereign_private``."""

    def __init__(self, db: DbSettings) -> None:
        self._db = db

    def approved(self, tenant_id: UUID) -> frozenset[str]:
        with self._db.connect() as conn, tenant_scope(conn, tenant_id):
            return frozenset(read(conn, tenant_id).sovereign_adapters)
