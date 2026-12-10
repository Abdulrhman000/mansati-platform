"""خدمة الرخصة: التحقق عند الإقلاع وقبل القرار، ومنع إرجاع الساعة، والتجديد الحي (C11؛ T-007c).

- **الإقلاع:** ``ensure_bootable()`` يرفع ``LicenseInvalid`` لأي رخصة غير صالحة (لا إقلاع).
- **القرار:** ``check(operation, tenant_id)`` يعيد الحالة من ذاكرة مؤقتة مدتها
  ``licensing.cache_ttl`` ثوانٍ، وبعدها يعيد قراءة الرخصة من القاعدة والتحقق منها. فالتجديد من
  عملية يصل غيرها (``api`` و ``worker``) خلال ثوانٍ دون إعادة تشغيل، والتحقق أحدث من
  "كل ساعة" في C11.
- **الساعة (DS-12.R001):** كل تحقق يقدّم ``last_seen_at`` في القاعدة ولا يرجعه (trigger في 0011).
  الآن أقدم منه بأكثر من السماحية ← ``clock_rollback``.
- **التجديد:** ``install()`` يتحقق من الرمز الجديد ثم يلحقه؛ الرخصة الحالية تبقى إن رُفض.
  رخصة أقدم إصداراً من الحالية مرفوضة (لا رجوع إلى رخصة سابقة بحدود أوسع).

**التدقيق (audit-event 1.4.0، بلا أنواع جديدة):**
- كل انتقال حالة يُكتب مرة واحدة للتثبيت كله (``last_state`` في القاعدة):
  ``active`` ← ``license.validated``، و ``grace`` و ``expired`` ← ``license.expired``، و
  ``clock_rollback`` ← ``license.clock_rollback``، في سلسلة مستأجر الرخصة.
- التثبيت ← ``license.validated`` (``success``، أو ``failure`` بـ ``details.reason`` في سلسلة مستأجر
  من حاول التثبيت).
- رخصة غير مقروءة (لا مستأجر موثوق) ← سجل التطبيق فقط.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

from app.audit.api import Actor, append
from app.commercial.licensing.claims import read_license
from app.commercial.licensing.signing import LicenseInvalid, TrustedKeys
from app.commercial.licensing.state import (
    LicenseState,
    LicenseStatus,
    LicensingSettings,
    Operation,
    evaluate,
)
from app.shared.db import DbSettings
from app.shared.tenancy import Connection, tenant_scope

LOG = logging.getLogger(__name__)
SYSTEM_ACTOR = Actor(type="system", id="commercial.licensing")
TRANSITION_ACTIONS: Mapping[LicenseState, str] = {
    LicenseState.ACTIVE: "license.validated",
    LicenseState.GRACE: "license.expired",
    LicenseState.EXPIRED: "license.expired",
    LicenseState.CLOCK_ROLLBACK: "license.clock_rollback",
}


_SNAPSHOT = (
    "SELECT i.installation_id, i.last_seen_at, i.last_state, l.token "
    "FROM commercial.installation i LEFT JOIN LATERAL "
    "(SELECT token FROM commercial.licenses ORDER BY seq DESC LIMIT 1) l ON true"
)
_SNAPSHOT_LOCKED = _SNAPSHOT + " FOR UPDATE OF i"


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class Snapshot:
    installation_id: UUID
    last_seen_at: datetime | None
    last_state: str | None
    token: str | None


@dataclass(frozen=True)
class LicenseDecision:
    allowed: bool
    state: LicenseState
    reason: str


class LicenseDenied(PermissionError):
    def __init__(self, decision: LicenseDecision) -> None:
        super().__init__(decision.reason)
        self.decision = decision


def read_snapshot(conn: Connection, *, lock: bool = False) -> Snapshot:
    row = conn.execute(_SNAPSHOT_LOCKED if lock else _SNAPSHOT).fetchone()
    if row is None:  # pragma: no cover - الهجرة 0011 تدرج الصف
        raise RuntimeError("commercial.installation فارغ: طبّق الهجرات")
    return Snapshot(row[0], row[1], row[2], row[3])


def assess(
    token: str | None,
    snapshot: Snapshot,
    now: datetime,
    trusted: TrustedKeys,
    settings: LicensingSettings,
) -> LicenseStatus:
    """حالة الرمز على هذا التثبيت الآن (حتمية؛ لا قاعدة ولا ساعة مخفية)."""
    try:
        claims = read_license(token or "", trusted, snapshot.installation_id)
    except LicenseInvalid as exc:
        return LicenseStatus(LicenseState.INVALID, exc.code, str(exc), now)
    return evaluate(claims, now, snapshot.last_seen_at, settings)


def _details(status: LicenseStatus, **extra: str | None) -> dict[str, str | None]:
    details: dict[str, str | None] = {"state": status.state.value, "reason": status.reason}
    if status.claims is not None:
        details["license_id"] = str(status.claims.license_id)
        details["valid_until"] = status.claims.valid_until.isoformat()
    if status.grace_ends_at is not None:
        details["grace_ends_at"] = status.grace_ends_at.isoformat()
    return details | extra


def _audit(
    conn: Connection,
    tenant_id: UUID,
    action: str,
    actor: Actor,
    details: Mapping[str, str | None],
    outcome: str = "success",
) -> None:
    with tenant_scope(conn, tenant_id):
        append(
            conn,
            tenant_id=tenant_id,
            actor=actor,
            action=action,
            resource_type="license",
            resource_id=details.get("license_id"),
            outcome="failure" if outcome == "failure" else "success",
            details=details,
        )


class LicenseService:
    """الواجهة التي يسألها ``capability`` (T-014) و ``authorize`` ووسيط الإنفاذ."""

    def __init__(
        self,
        db: DbSettings,
        trusted: TrustedKeys,
        settings: LicensingSettings,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self._db, self._trusted, self._settings, self._clock = db, trusted, settings, clock
        self._lock = threading.Lock()
        self._cached: LicenseStatus | None = None

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> LicenseService:
        trusted = TrustedKeys.from_env(env)  # المفاتيح أولاً: إعداد رخصة خاطئ يُرفض قبل أي اتصال
        return cls(DbSettings.from_env("app", env), trusted, LicensingSettings.from_defaults())

    def refresh(self) -> LicenseStatus:
        with self._lock, self._db.connect() as conn:
            now = self._clock()
            with conn.transaction():
                snapshot = read_snapshot(conn, lock=True)
                status = assess(snapshot.token, snapshot, now, self._trusted, self._settings)
                if status.state is not LicenseState.CLOCK_ROLLBACK:
                    conn.execute(
                        "UPDATE commercial.installation SET last_seen_at = "
                        "GREATEST(COALESCE(last_seen_at, %s), %s)",
                        (now, now),
                    )
                self._record_transition(conn, snapshot, status)
            self._cached = status
            return status

    def _record_transition(
        self, conn: Connection, snapshot: Snapshot, status: LicenseStatus
    ) -> None:
        if snapshot.last_state == status.state.value:
            return
        conn.execute("UPDATE commercial.installation SET last_state = %s", (status.state.value,))
        action = TRANSITION_ACTIONS.get(status.state)
        if status.claims is None or action is None:
            LOG.warning("رخصة غير صالحة على هذا التثبيت: %s", status.reason)
            return
        extra: dict[str, str | None] = {"previous_state": snapshot.last_state}
        if status.state is LicenseState.CLOCK_ROLLBACK and snapshot.last_seen_at is not None:
            extra["last_seen_at"] = snapshot.last_seen_at.isoformat()
            extra["observed_at"] = status.checked_at.isoformat()
        details = _details(status, **extra)
        _audit(conn, status.claims.tenant_id, action, SYSTEM_ACTOR, details)

    def status(self) -> LicenseStatus:
        cached, now = self._cached, self._clock()
        if (
            cached is not None
            and cached.checked_at <= now < cached.checked_at + self._settings.cache_ttl
        ):
            return cached
        return self.refresh()

    def ensure_bootable(self) -> LicenseStatus:
        """عند الإقلاع: رخصة غير صالحة ← ``LicenseInvalid`` فلا يقلع التطبيق (C11)."""
        status = self.refresh()
        if status.state is LicenseState.INVALID:
            raise LicenseInvalid(status.reason, status.message)
        return status

    def check(self, operation: Operation, tenant_id: UUID) -> LicenseDecision:
        status = self.status()
        if status.claims is not None and status.claims.tenant_id != tenant_id:
            return LicenseDecision(False, status.state, "المستأجر غير مشمول بالرخصة")
        if not status.permits(operation):
            return LicenseDecision(False, status.state, status.message)
        return LicenseDecision(True, status.state, status.message)

    def state_for(self, tenant_id: UUID) -> LicenseState:
        """حالة الرخصة لمستأجر (سمة ``Subject.license_state`` لـ ``authorize()``، Q-59). مستأجر
        غير مستأجر الرخصة ← ``invalid`` (لا رخصة له)."""
        status = self.status()
        if status.claims is not None and status.claims.tenant_id != tenant_id:
            return LicenseState.INVALID
        return status.state

    def require(self, operation: Operation, tenant_id: UUID) -> None:
        decision = self.check(operation, tenant_id)
        if not decision.allowed:
            raise LicenseDenied(decision)

    def installation_id(self) -> UUID:
        with self._db.connect() as conn:
            return read_snapshot(conn).installation_id

    def install(self, token: str, actor: Actor, tenant_id: UUID) -> LicenseStatus:
        """تثبيت رخصة جديدة أو تجديدها دون إعادة تشغيل. ``tenant_id`` مستأجر من يثبّت."""
        with self._lock, self._db.connect() as conn:
            now = self._clock()
            with conn.transaction():
                snapshot = read_snapshot(conn, lock=True)
                status = assess(token, snapshot, now, self._trusted, self._settings)
                rejection = self._rejection(snapshot, status, tenant_id, now)
                if rejection is not None:
                    details: dict[str, str | None] = {"state": "invalid", "reason": rejection.code}
                    _audit(conn, tenant_id, "license.validated", actor, details, "failure")
                else:
                    claims = status.claims
                    assert claims is not None  # noqa: S101 - الحالة غير invalid
                    conn.execute(
                        "INSERT INTO commercial.licenses (license_id, tenant_id, token) "
                        "VALUES (%s, %s, %s)",
                        (claims.license_id, claims.tenant_id, token.strip()),
                    )
                    conn.execute(
                        "UPDATE commercial.installation SET last_state = %s", (status.state.value,)
                    )
                    details = _details(
                        status, previous_state=snapshot.last_state, event="installed"
                    )
                    _audit(conn, claims.tenant_id, "license.validated", actor, details)
            if rejection is not None:
                raise rejection
            self._cached = None
            return status

    def _rejection(
        self, snapshot: Snapshot, status: LicenseStatus, tenant_id: UUID, now: datetime
    ) -> LicenseInvalid | None:
        if status.state is LicenseState.INVALID:
            return LicenseInvalid(status.reason, status.message)
        claims = status.claims
        assert claims is not None  # noqa: S101 - كل حالة غير invalid تحمل مطالبات
        if claims.tenant_id != tenant_id:
            return LicenseInvalid("wrong_tenant", "الرخصة لمستأجر آخر")
        current = assess(snapshot.token, snapshot, now, self._trusted, self._settings).claims
        if current is not None and claims.issued_at < current.issued_at:
            return LicenseInvalid("older_license", "الرخصة أقدم إصداراً من الرخصة الحالية")
        return None
