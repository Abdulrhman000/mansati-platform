"""إعدادات واجهات سجل التدقيق من ``config/defaults.toml`` (P-01؛ C10، T-020)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from app.shared.config import Setting, load_defaults


@dataclass(frozen=True)
class AuditApiSettings:
    page_default: int
    page_max: int
    verify_sync_max_events: int
    verify_sync_max_seconds: float
    export_max_events: int

    def __post_init__(self) -> None:
        for name in ("page_default", "page_max", "verify_sync_max_events", "export_max_events"):
            if getattr(self, name) < 1:
                raise ValueError(f"إعداد التدقيق audit.api.{name} يجب أن يكون موجباً")
        if self.verify_sync_max_seconds <= 0:
            raise ValueError("إعداد التدقيق audit.api.verify_sync_max_seconds يجب أن يكون موجباً")
        if self.page_default > self.page_max:
            raise ValueError("حجم الصفحة الافتراضي أكبر من سقفه")

    @classmethod
    def from_defaults(cls, settings: Mapping[str, Setting] | None = None) -> AuditApiSettings:
        settings = load_defaults() if settings is None else settings

        def value(key: str) -> int | float:
            return settings[f"audit.api.{key}"].value

        return cls(
            page_default=int(value("page_default")),
            page_max=int(value("page_max")),
            verify_sync_max_events=int(value("verify_sync_max_events")),
            verify_sync_max_seconds=float(value("verify_sync_max_seconds")),
            export_max_events=int(value("export_max_events")),
        )
