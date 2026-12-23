"""إعدادات المستأجر (Q-75، Q-83، Q-242، Q-310؛ T-014-cont، T-109-cont2، T-119-cont): المنطقة
الزمنية، واعتماد المحولات السيادية، والسوق، واختصاص الجهة.

- القراءة ``settings.read`` والتعديل ``settings.manage`` (``system_admin``) عبر ``authorize()``،
  ومعهما حالة الرخصة (Q-59). كل دالة داخل ``tenant_scope`` يفتحه المستدعي (RLS على
  ``identity.tenants``): لا يرى مستأجر إعدادات غيره ولا يعدّلها.
- ``timezone``: اسم IANA من قاعدة tzdata (القائمة نفسها التي يقبلها ``cron.load_zone``) وتعرفه قاعدة
  البيانات أيضاً (Q-293 البند 1: ``evidence.lock_day`` يحسب بها يوم القفل)، أو ``None`` = UTC؛ منطقة
  الجداول الجديدة الافتراضية (``schedules._zone_name``). الجداول القائمة تحتفظ بمنطقتها.
- ``sovereign_adapters``: أسماء محولات ``sovereign_private`` التي اعتمدها المستأجر صراحة (CLAUDE.md
  §3.7)؛ البوابة تقرؤها (``SovereignApprovals``) بدل ``approved_tenants`` في ملف التوجيه.
- ``market``: سوق المستأجر ``ae`` أو ``sa`` (Q-242)؛ يُضبط عند التأهيل (``create_tenant``) وتقرؤه
  بوابة النص (``TenantMarkets``) فلا يمرره أحد يدوياً. لا يُمحى بعد ضبطه، و ``None`` لمستأجر قائم
  قبل الهجرة 0035 لم يضبطه مديره بعد (والبوابة ترفض العمل له).
- ``entity_jurisdiction``: اختصاص الجهة المكاني ``uae_federal`` أو ``abu_dhabi`` أو ``dubai``، أو
  ``None`` = غير محدد ويجوز الرجوع إليه (Q-310). يحكم أي دليل يصح أن تنتج عنه مخالفة. من لا يملك
  ``settings.read`` يقرؤه مع الإطار وسجل المراجع والفجوات (``entity_jurisdiction()``).
- ``digits``: صورة الأرقام في ملفات التصدير (C8، T-113؛ CLAUDE.md §5): ``western`` افتراضاً أو
  ``arabic_indic``.
- كل تعديل غيّر شيئاً ← ``tenant.settings_updated`` (``audit-event`` 1.9.0) بأسماء الحقول المتغيرة؛
  تعديل لا يغيّر شيئاً ← لا كتابة ولا حدث. وتغيير السوق أو الاختصاص يحمل في الحدث نفسه القيمتين قبله
  وبعده (``market: {"from", "to"}``) لأنه يغيّر ما تحجبه البوابة أو ما يُعد مخالفة.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from functools import cache
from typing import Any
from uuid import UUID
from zoneinfo import available_timezones

from psycopg.errors import InvalidParameterValue

from app.audit.api import Actor, append
from app.policy.api import Resource, Subject, require
from app.shared.db import DbSettings
from app.shared.tenancy import Connection, tenant_scope

FIELDS = ("timezone", "sovereign_adapters", "market", "entity_jurisdiction", "digits")
DIGITS = ("western", "arabic_indic")  # قيد migrations/0051
MARKETS = ("ae", "sa")  # قيد migrations/0035، ومثله ``Market`` في ``app.drafting.api``
JURISDICTIONS = ("uae_federal", "abu_dhabi", "dubai")  # قيد migrations/0050، ومثله سجل المراجع
MAX_SOVEREIGN_ADAPTERS = 20  # قيد migrations/0021
MarketHook = Callable[[Connection, UUID, Actor, str | None, str | None], None]
_market_hooks: dict[str, MarketHook] = {}
_ADAPTER_NAME = re.compile(r"^[a-z][a-z0-9_-]{0,49}$")  # اسم المحول في model-routing.yaml


@cache
def _zones() -> frozenset[str]:
    return frozenset(available_timezones())


def on_market_change(name: str, hook: MarketHook) -> None:
    """خطاف يعمل في معاملة تغيير السوق نفسها بعد حدثه (T-111، Q-285: إبطال المسودات)؛ واحد لكل
    اسم. خطأ فيه يلغي التغيير كله. يتلقى السوق قبل التغيير وبعده."""
    _market_hooks[name] = hook


class SettingsInvalid(ValueError):
    """قيمة إعداد مرفوضة (422)."""


@dataclass(frozen=True)
class TenantSettings:
    timezone: str | None
    sovereign_adapters: tuple[str, ...]
    market: str | None = None
    entity_jurisdiction: str | None = None
    digits: str = "western"


@dataclass(frozen=True)
class TenantProfile:
    """ما تحتاجه ملفات التصدير من المستأجر: اسمه (DS-12.R006) وصورة أرقامه ومنطقته."""

    name: str
    digits: str
    timezone: str | None


def _resource(subject: Subject) -> Resource:
    return Resource("tenant_settings", subject.tenant_id, str(subject.tenant_id))


def read(conn: Connection, tenant_id: UUID) -> TenantSettings:
    """بلا ``authorize`` لمستهلكي النظام (البوابة)؛ في ``tenant_scope``."""
    row = conn.execute(
        "SELECT timezone, sovereign_adapters, market, entity_jurisdiction, digits"
        " FROM identity.tenants WHERE id = %s",
        (tenant_id,),
    ).fetchone()
    if row is None:
        return TenantSettings(None, ())
    return TenantSettings(row[0], tuple(row[1]), row[2], row[3], row[4])


def entity_jurisdiction(conn: Connection, tenant_id: UUID) -> str | None:
    """اختصاص الجهة لمستهلكي النظام (الإطار والفجوات)، في ``tenant_scope``؛ ``None``: غير محدد."""
    return read(conn, tenant_id).entity_jurisdiction


def local_day(conn: Connection, tenant_id: UUID, moment: datetime) -> date:
    """يوم ``moment`` بمنطقة المستأجر الزمنية، في ``tenant_scope``؛ بلا منطقة: UTC. تحسبه القاعدة
    (الهجرة 0059)، فيوم الكود هو يوم مشغّلاتها."""
    row = conn.execute("SELECT identity.local_day(%s, %s)", (tenant_id, moment)).fetchone()
    assert row is not None  # noqa: S101 - دالة قياسية: صف واحد دائماً
    day: date = row[0]
    return day


def profile(conn: Connection, tenant_id: UUID) -> TenantProfile:
    """بلا ``authorize`` لمستهلكي النظام (التصدير)؛ في ``tenant_scope``."""
    row = conn.execute(
        "SELECT name, digits, timezone FROM identity.tenants WHERE id = %s", (tenant_id,)
    ).fetchone()
    if row is None:
        raise LookupError("المستأجر غير موجود")
    return TenantProfile(*row)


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
    if "market" in values:
        check_market(values["market"])
    entity = values.get("entity_jurisdiction")
    if entity is not None and entity not in JURISDICTIONS:
        raise SettingsInvalid(
            "اختصاص الجهة uae_federal (اتحادية) أو abu_dhabi (أبوظبي) أو dubai (دبي)، أو فارغ"
            f" (غير محدد)، لا {entity!r}"
        )
    if "digits" in values and values["digits"] not in DIGITS:
        raise SettingsInvalid(f"صورة الأرقام واحدة من: {'، '.join(DIGITS)}")
    return values


def _known_to_database(conn: Connection, zone: str) -> None:
    """يجرب PostgreSQL المنطقة كما يستعملها ``evidence.lock_day``: نسخة tzdata فيه قد تختلف عن نسخة
    التطبيق، فيُرفض عند الحفظ ما كان سيُحسب بـ UTC بصمت."""
    try:
        with conn.transaction():  # نقطة حفظ: الخطأ لا يُفسد معاملة المستدعي
            conn.execute("SELECT now() AT TIME ZONE %s::text", (zone,))
    except InvalidParameterValue as exc:
        raise SettingsInvalid(
            f"المنطقة الزمنية {zone!r} لا تعرفها قاعدة البيانات؛ اختر اسماً مكافئاً تعرفه"
            " (مثل Asia/Dubai أو Asia/Riyadh)"
        ) from exc


def check_market(market: object) -> str:
    """السوق ``ae`` أو ``sa``، ولا قيمة فارغة: لا يُفترض سوق ولا يُمحى (Q-242)."""
    if market not in MARKETS:
        raise SettingsInvalid(f"السوق يكون ae (الإمارات) أو sa (السعودية)، لا {market!r}")
    return market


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
        values.get("market", current.market),
        values.get("entity_jurisdiction", current.entity_jurisdiction),
        values.get("digits", current.digits),
    )
    changed = [f for f in FIELDS if getattr(new, f) != getattr(current, f)]
    if not changed:
        return current, []
    if "timezone" in changed and new.timezone is not None:
        _known_to_database(conn, new.timezone)
    conn.execute(
        "UPDATE identity.tenants SET timezone = %s, sovereign_adapters = %s, market = %s,"
        " entity_jurisdiction = %s, digits = %s WHERE id = %s",
        (
            new.timezone,
            list(new.sovereign_adapters),
            new.market,
            new.entity_jurisdiction,
            new.digits,
            subject.tenant_id,
        ),
    )
    details: dict[str, Any] = {"fields": changed}
    for f in ("market", "entity_jurisdiction"):
        if f in changed:
            details[f] = {"from": getattr(current, f), "to": getattr(new, f)}
    append(conn, tenant_id=subject.tenant_id, actor=actor, action="tenant.settings_updated",
           resource_type="tenant_settings", resource_id=str(subject.tenant_id),
           details=details)  # fmt: skip
    if "market" in changed:
        for hook in _market_hooks.values():
            hook(conn, subject.tenant_id, actor, current.market, new.market)
    return new, changed


class SovereignApprovals:
    """المحولات السيادية المعتمدة لمستأجر (Q-83): ما تسأله البوابة قبل كل مدخل
    ``sovereign_private``."""

    def __init__(self, db: DbSettings) -> None:
        self._db = db

    def approved(self, tenant_id: UUID) -> frozenset[str]:
        with self._db.connect() as conn, tenant_scope(conn, tenant_id):
            return frozenset(read(conn, tenant_id).sovereign_adapters)


class TenantMarkets:
    """سوق المستأجر من إعداده (Q-242): ما تسأله بوابة النص (``app.drafting.api.TenantMarkets``)
    بدل سوق يمرره المستدعي. ``None`` = لم يُضبط بعد."""

    def __init__(self, db: DbSettings) -> None:
        self._db = db

    def market(self, tenant_id: UUID) -> str | None:
        with self._db.connect() as conn, tenant_scope(conn, tenant_id):
            return read(conn, tenant_id).market
