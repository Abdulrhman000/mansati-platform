"""قاطع دائرة لكل محول (C9 §المرونة، T-009c؛ DS-10.R027، DS-10.R031).

الحالات:
- ``closed``: الاستدعاء مسموح. كل فشل يُسجَّل بوقته، وما خرج من النافذة
  (``model_gateway.breaker.window_seconds``) يُهمل. بلوغ العتبة (``failure_threshold``) ← ``open``.
- ``open``: لا استدعاء حتى تمضي ``open_seconds`` من الفتح؛ البوابة تنتقل إلى المحول التالي.
- ``half_open``: بعد مدة الفتح يُسمح باستدعاء تجريبي **واحد**؛ نجاحه ← ``closed`` وتُمسح الأخطاء،
  وفشله ← ``open`` من جديد لمدة كاملة.

الساعة محقونة، والحالة في ذاكرة العملية (لكل عامل قاطعه)، محمية بقفل لأن الخيوط قد تتشارك البوابة.
"""

from __future__ import annotations

import threading
from collections import deque
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from app.shared.config import Setting, load_defaults

Clock = Callable[[], datetime]


class BreakerState(StrEnum):
    CLOSED = "closed"
    OPEN = "open"
    HALF_OPEN = "half_open"


@dataclass(frozen=True)
class BreakerSettings:
    failure_threshold: int
    window: timedelta
    open_for: timedelta

    def __post_init__(self) -> None:
        if self.failure_threshold < 1:
            raise ValueError("عتبة القاطع يجب أن تكون موجبة")
        if self.window <= timedelta(0) or self.open_for <= timedelta(0):
            raise ValueError("نافذة القاطع ومدة فتحه يجب أن تكونا موجبتين")

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> BreakerSettings:
        settings = load_defaults() if settings is None else settings

        def value(key: str) -> int | float:
            return settings[f"model_gateway.breaker.{key}"].value

        return cls(
            failure_threshold=int(value("failure_threshold")),
            window=timedelta(seconds=value("window_seconds")),
            open_for=timedelta(seconds=value("open_seconds")),
        )


class CircuitBreaker:
    def __init__(self, settings: BreakerSettings, clock: Clock) -> None:
        self._settings, self._clock = settings, clock
        self._lock = threading.Lock()
        self._failures: deque[datetime] = deque()
        self._opened_at: datetime | None = None
        self._trial_in_flight = False

    def _state(self, now: datetime) -> BreakerState:
        if self._opened_at is None:
            return BreakerState.CLOSED
        if now < self._opened_at + self._settings.open_for:
            return BreakerState.OPEN
        return BreakerState.HALF_OPEN

    @property
    def state(self) -> BreakerState:
        with self._lock:
            return self._state(self._clock())

    def retry_at(self) -> datetime | None:
        """متى يُسمح بالمحاولة التجريبية إن كان مفتوحاً، وإلا ``None``."""
        with self._lock:
            if self._state(self._clock()) is not BreakerState.OPEN or self._opened_at is None:
                return None
            return self._opened_at + self._settings.open_for

    def allow(self) -> bool:
        """هل يُستدعى المحول الآن؟ في ``half_open`` يحجز الاستدعاء التجريبي الوحيد."""
        with self._lock:
            state = self._state(self._clock())
            if state is BreakerState.CLOSED:
                return True
            if state is BreakerState.HALF_OPEN and not self._trial_in_flight:
                self._trial_in_flight = True
                return True
            return False

    def release(self) -> None:
        """يعيد التجربة المحجوزة بلا حكم على المحول: انقطع الاستدعاء بخطأ ليس منه (فقد الحجز، أو
        تعذر كتابة السجل). بلا ذلك يبقى المحول مغلقاً حتى إعادة تشغيل العملية."""
        with self._lock:
            self._trial_in_flight = False

    def record_success(self) -> None:
        with self._lock:
            self._failures.clear()
            self._opened_at = None
            self._trial_in_flight = False

    def record_failure(self) -> None:
        with self._lock:
            now = self._clock()
            if self._state(now) is not BreakerState.CLOSED:
                self._opened_at, self._trial_in_flight = now, False
                return
            self._failures.append(now)
            while self._failures and self._failures[0] <= now - self._settings.window:
                self._failures.popleft()
            if len(self._failures) >= self._settings.failure_threshold:
                self._opened_at = now
                self._failures.clear()


class BreakerBoard:
    """قاطع لكل اسم محول، يُنشأ عند أول حاجة."""

    def __init__(self, settings: BreakerSettings, clock: Clock) -> None:
        self._settings, self._clock = settings, clock
        self._lock = threading.Lock()
        self._breakers: dict[str, CircuitBreaker] = {}

    def get(self, adapter: str) -> CircuitBreaker:
        with self._lock:
            breaker = self._breakers.get(adapter)
            if breaker is None:
                breaker = self._breakers[adapter] = CircuitBreaker(self._settings, self._clock)
            return breaker
