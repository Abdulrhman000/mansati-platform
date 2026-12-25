"""خطاف نشر فرقة (Q-347 البند 2، T-211-cont): سياق لاحق يعلم بها في معاملة النشر نفسها."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from app.policy.api import Subject
from app.shared.tenancy import Connection

DeployHook = Callable[[Connection, Subject, UUID], None]
_hooks: dict[str, DeployHook] = {}


def on_deployed(name: str, hook: DeployHook) -> None:
    """يعمل داخل ``tenant_scope`` النشر بمعرّف المسودة؛ واحد لكل اسم. خطأ فيه يلغي النشر."""
    _hooks[name] = hook


def deployed(conn: Connection, subject: Subject, build_id: UUID) -> None:
    for hook in list(_hooks.values()):
        hook(conn, subject, build_id)
