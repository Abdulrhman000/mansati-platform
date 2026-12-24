"""قارئ صندوق الاعتماد في اختبارات السياقات المالكة: ما ينتظر فاعلاً، وكم سجله هو."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

from app.commercial.api import LicenseState


def waiting(db, service, who, key: str | None = None) -> tuple[list[dict[str, Any]], int]:
    """الخدمة تُنادى مباشرة، فتُضاف حالة الترخيص التي يضيفها ``current_subject``."""
    who = replace(who, license_state=LicenseState.ACTIVE)
    with db.app_conn() as conn:
        found = service.awaiting(conn, who)
        found = found if key is None else found[key]
        return found.items, found.own


def ids(found: tuple[list[dict[str, Any]], int]) -> tuple[set[str], int]:
    return {i["id"] for i in found[0]}, found[1]
