"""إعدادات عمود الأحداث من ``config/defaults.toml`` (P-01؛ C18، T-013، T-027b)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.shared.config import Setting, load_defaults


@dataclass(frozen=True)
class EventSettings:
    deliver_batch: int
    dispatch_batch: int
    retry_interval_seconds: float
    """أقل فاصل بين جولتي فحص التيارات المتوقفة في العامل الواحد (``retry.py``)."""
    retry_backoff_base_seconds: float
    retry_backoff_max_seconds: float

    def __post_init__(self) -> None:
        for name in ("deliver_batch", "dispatch_batch", "retry_interval_seconds",
                     "retry_backoff_base_seconds", "retry_backoff_max_seconds"):  # fmt: skip
            if getattr(self, name) <= 0:
                raise ValueError(f"إعداد الأحداث {name} يجب أن يكون موجباً")
        if self.retry_backoff_max_seconds < self.retry_backoff_base_seconds:
            raise ValueError("سقف تراجع إعادة التيار أقل من أساسه")

    def retry_delay_seconds(self, rounds: int) -> float:
        """المهلة بعد ``rounds`` جولة فشلت عند الموضع نفسه: أسية بسقف."""
        exponent = min(max(rounds - 1, 0), 32)
        delay: float = self.retry_backoff_base_seconds * 2**exponent
        return min(delay, self.retry_backoff_max_seconds)

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> EventSettings:
        settings = load_defaults() if settings is None else settings
        return cls(
            deliver_batch=int(settings["events.deliver_batch"].value),
            dispatch_batch=int(settings["events.dispatch_batch"].value),
            retry_interval_seconds=float(settings["events.retry_interval_seconds"].value),
            retry_backoff_base_seconds=float(settings["events.retry_backoff_base_seconds"].value),
            retry_backoff_max_seconds=float(settings["events.retry_backoff_max_seconds"].value),
        )
