"""حد معدل بنافذة ثابتة في ذاكرة العملية (T-026a، Q-108؛ DS-11.R004) للنقاط العامة بلا مصادقة.

المفتاح عنوان العميل (``client_ip``، خلف الوكلاء الموثوقين فقط). الحالة لكل عملية API: مع عدة عمال
يتضاعف السقف الفعلي بعددهم [افتراض: عملية واحدة في Compose V1.0]. عدد المفاتيح محدود
(``max_keys``)، فطوفان عناوين لا يستنزف الذاكرة: عند الامتلاء تُحذف النوافذ المنتهية، وإن بقي ممتلئاً
يُرفض المفتاح الجديد (فشل مغلق لنقطة لا تحمل سراً).
"""

from __future__ import annotations

import math
import threading
from collections.abc import Callable
from datetime import datetime, timedelta


class RateLimiter:
    def __init__(
        self,
        limit: int,
        window: timedelta,
        clock: Callable[[], datetime],
        max_keys: int = 10_000,
    ) -> None:
        if limit < 1 or window <= timedelta(0):
            raise ValueError("حد المعدل والنافذة موجبان")
        self.limit, self.window, self._clock, self._max_keys = limit, window, clock, max_keys
        self._windows: dict[str, tuple[datetime, int]] = {}
        self._lock = threading.Lock()

    def hit(self, key: str) -> int | None:
        """يسجّل طلباً؛ ``None`` إن قُبل، وإلا الثواني حتى تنتهي النافذة (``Retry-After``)."""
        now = self._clock()
        with self._lock:
            start, count = self._windows.get(key, (now, 0))
            if now - start >= self.window:
                start, count = now, 0
            if key not in self._windows and len(self._windows) >= self._max_keys:
                self._windows = {k: v for k, v in self._windows.items()
                                 if now - v[0] < self.window}  # fmt: skip
                if len(self._windows) >= self._max_keys:
                    return math.ceil(self.window.total_seconds())
            if count >= self.limit:
                return max(1, math.ceil((start + self.window - now).total_seconds()))
            self._windows[key] = (start, count + 1)
            return None
