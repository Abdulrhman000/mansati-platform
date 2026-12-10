"""إعدادات عمود الأحداث من ``config/defaults.toml`` (P-01؛ C18، T-013)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.shared.config import Setting, load_defaults


@dataclass(frozen=True)
class EventSettings:
    deliver_batch: int
    dispatch_batch: int

    def __post_init__(self) -> None:
        for name in ("deliver_batch", "dispatch_batch"):
            if getattr(self, name) < 1:
                raise ValueError(f"إعداد الأحداث {name} يجب أن يكون موجباً")

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> EventSettings:
        settings = load_defaults() if settings is None else settings
        return cls(
            deliver_batch=int(settings["events.deliver_batch"].value),
            dispatch_batch=int(settings["events.dispatch_batch"].value),
        )
