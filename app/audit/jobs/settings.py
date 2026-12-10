"""إعدادات الطابور والجدولة من ``config/defaults.toml`` (P-01؛ C13، T-008)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.shared.config import Setting, load_defaults


@dataclass(frozen=True)
class JobSettings:
    lease_seconds: int
    poll_interval_seconds: float
    max_attempts: int
    backoff_base_seconds: float
    backoff_max_seconds: float
    max_catchup_slots: int
    due_batch: int
    max_lease_seconds: int
    license_deferral_seconds: int

    def __post_init__(self) -> None:
        for name in ("lease_seconds", "max_attempts", "max_catchup_slots", "due_batch",
                     "license_deferral_seconds"):  # fmt: skip
            if getattr(self, name) < 1:
                raise ValueError(f"إعداد الطابور {name} يجب أن يكون موجباً")
        for name in ("poll_interval_seconds", "backoff_base_seconds"):
            if getattr(self, name) <= 0:
                raise ValueError(f"إعداد الطابور {name} يجب أن يكون موجباً")
        if self.backoff_max_seconds < self.backoff_base_seconds:
            raise ValueError("سقف التراجع أصغر من أساسه")
        if self.max_lease_seconds < self.lease_seconds:
            raise ValueError("سقف الإيجار الإجمالي أصغر من الإيجار")

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> JobSettings:
        settings = load_defaults() if settings is None else settings

        def value(key: str) -> int | float:
            return settings[f"jobs.{key}"].value

        return cls(
            lease_seconds=int(value("lease_seconds")),
            poll_interval_seconds=float(value("poll_interval_seconds")),
            max_attempts=int(value("max_attempts")),
            backoff_base_seconds=float(value("backoff.base_seconds")),
            backoff_max_seconds=float(value("backoff.max_seconds")),
            max_catchup_slots=int(value("schedule.max_catchup_slots")),
            due_batch=int(value("schedule.due_batch")),
            max_lease_seconds=int(value("max_lease_seconds")),
            license_deferral_seconds=int(value("license_deferral_seconds")),
        )

    def backoff_seconds(self, attempt: int) -> float:
        """تراجع أسي حتمي بعد المحاولة رقم ``attempt`` (من 1): base × 2^(attempt − 1) بسقف."""
        exponent = min(max(attempt, 1) - 1, 62)
        return float(min(self.backoff_base_seconds * (2**exponent), self.backoff_max_seconds))
