"""إعدادات تصدير SIEM من ``config/defaults.toml`` (P-01؛ C10، T-210)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, fields

from app.shared.config import Setting, load_defaults

MIN_MESSAGE_BYTES = 6144
"""أصغر حد يسع الحقول الثابتة كلها بأطول قيمها (``message.py``)."""


@dataclass(frozen=True)
class SiemSettings:
    batch_events: int
    batch_bytes: int
    max_message_bytes: int
    connect_timeout_seconds: int
    send_timeout_seconds: int
    backoff_base_seconds: int
    backoff_max_seconds: int
    breaker_failures: int
    report_interval_seconds: int
    failure_report_interval_seconds: int
    dispatch_batch: int

    def __post_init__(self) -> None:
        for item in fields(self):
            if getattr(self, item.name) < 1:
                raise ValueError(f"إعداد التصدير audit.siem.{item.name} يجب أن يكون موجباً")
        if self.max_message_bytes < MIN_MESSAGE_BYTES:
            raise ValueError(f"حد الرسالة أصغر من {MIN_MESSAGE_BYTES}: لا يسع الحقول الثابتة")
        if self.backoff_max_seconds < self.backoff_base_seconds:
            raise ValueError("سقف تراجع التصدير أصغر من أساسه")

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> SiemSettings:
        found = load_defaults() if settings is None else settings
        return cls(**{f.name: int(found[f"audit.siem.{f.name}"].value) for f in fields(cls)})

    def retry_after(self, failures: int) -> int:
        """ثواني الانتظار بعد ``failures`` إخفاقات متتالية: أسية بسقف، والسقف للقاطع المفتوح."""
        if failures >= self.breaker_failures:
            return self.backoff_max_seconds
        exponent = min(max(failures, 1) - 1, 30)
        return min(self.backoff_base_seconds * 1 << exponent, self.backoff_max_seconds)
