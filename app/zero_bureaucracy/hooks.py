"""خطاف زوال المسار (Q-335 البند 5، T-208): فرز جديد أو خط أساس أحدث لإجراء."""

from __future__ import annotations

from collections.abc import Callable
from uuid import UUID

from app.policy.api import Subject
from app.shared.tenancy import Connection

PathHook = Callable[[Connection, Subject, UUID], None]
_hooks: dict[str, PathHook] = {}


def on_path_change(name: str, hook: PathHook) -> None:
    """يعمل في معاملة الفرز أو التجميد نفسها، داخل ``tenant_scope``؛ واحد لكل اسم. خطأ فيه يلغي
    التغيير، فلا يزول مسار بلا تنبيه."""
    _hooks[name] = hook


def path_changed(conn: Connection, subject: Subject, procedure_id: UUID) -> None:
    for hook in list(_hooks.values()):
        hook(conn, subject, procedure_id)
