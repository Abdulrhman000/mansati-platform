"""فحص صحة OPA الدوري في العامل (C21 "OPA غير متاح ← رفض وحدث تنبيه"؛ DS-11.R010؛ T-018i).

- **محدود المعدل:** خطوة في العامل (``JobWorker.pre_steps``) تسأل المحرك مرة كل
  ``policy.health.interval_seconds`` على الأكثر، لا كل دورة ولا كل قرار.
- **السؤال:** قرار ``authz`` لفاعل النظام على ``PROBE_ACTION`` (أول ما يحتاجه العامل لتشغيل مهمة)،
  بالمحرك نفسه الذي يخدم ``authorize()`` وبلا تسجيل في سجل القرارات (ليس قراراً لمستأجر).
- **حدث واحد لكل نافذة تعذّر:** أول فحص فاشل يفتح نافذة، ويكتب ``policy.engine_unavailable``
  (``audit-event`` 1.13.0) في سجل تدقيق كل مستأجر لم يُبلَّغ بعد في هذه النافذة، بالتفاصيل
  ``{code, action}``. الفحوص الفاشلة بعدها لا تكتب شيئاً (عدا مستأجر أُنشئ أثناء النافذة).
  أول فحص ناجح يغلق النافذة بسطر سجل استعادة. لا شيء يُكتب والمحرك سليم.
- إعادة تشغيل العامل أثناء النافذة تفتح نافذة جديدة (الحالة في الذاكرة) `[افتراض]`.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from app.audit.api import Actor, append
from app.policy import authorize as az
from app.policy.opa import PolicyFailure
from app.shared.config import load_defaults
from app.shared.tenancy import Connection, tenant_scope

ACTION = "policy.engine_unavailable"
PROBE_ACTION = "job.run.read"
ACTOR = Actor(type="system", id="policy.health")
_log = logging.getLogger("mansati.policy.health")


def probe() -> str | None:
    """``None`` إن قرر المحرك، وإلا رمز التعذّر (``FAILURE_CODES``)."""
    subject = az.Subject.for_system(az.SYSTEM_USER_ID, None)
    document = az._input(subject, PROBE_ACTION, az.Resource("job", az.SYSTEM_USER_ID), {})
    try:
        result = az._current_engine().decide(document)
        az._decision(result, PROBE_ACTION)
    except PolicyFailure as exc:
        return exc.code
    except Exception:
        _log.exception("policy health probe raised")
        return "policy_error"
    return None


class HealthCheck:
    def __init__(
        self,
        interval_seconds: float,
        check: Callable[[], str | None] = probe,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.interval_seconds, self._check, self._monotonic = interval_seconds, check, monotonic
        self._next: float | None = None
        self.outage: str | None = None
        """رمز تعذّر النافذة المفتوحة؛ ``None`` = المحرك سليم."""
        self._notified: set[UUID] = set()

    @classmethod
    def from_defaults(cls) -> HealthCheck:
        return cls(float(load_defaults()["policy.health.interval_seconds"].value))

    def step(self, conn: Connection, now: datetime) -> int:
        """خطوة العامل: تعيد عدد الأحداث المكتوبة."""
        tick = self._monotonic()
        if self._next is not None and tick < self._next:
            return 0
        self._next = tick + self.interval_seconds
        code = self._check()
        if code is None:
            if self.outage is not None:
                _log.warning("عاد محرك السياسات بعد تعذّر (%s)", self.outage)
            self.outage, self._notified = None, set()
            return 0
        if self.outage is None:
            _log.error("محرك السياسات متعذّر: %s", code)
            self.outage = code
        return self._notify(conn, now)

    def _notify(self, conn: Connection, now: datetime) -> int:
        written = 0
        try:
            tenants = [row[0] for row in conn.execute("SELECT policy.tenant_ids()").fetchall()]
            for tenant_id in (t for t in tenants if t not in self._notified):
                with tenant_scope(conn, tenant_id):
                    details = {"code": self.outage, "action": PROBE_ACTION}
                    append(conn, tenant_id=tenant_id, actor=ACTOR, action=ACTION,
                           resource_type="policy_engine", outcome="failure", details=details,
                           now=now)  # fmt: skip
                self._notified.add(tenant_id)
                written += 1
        except Exception:  # يُعاد في الفحص التالي لمن لم يُبلَّغ؛ لا يوقف العامل
            _log.exception("تعذّرت كتابة حدث تعذّر محرك السياسات")
        return written
