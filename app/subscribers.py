"""سجل المشتركين في أحداث النطاق (C18، S5؛ Q-206، Q-284 البند 9؛ T-108؛ DS-10.R003).

خارج السياقات كـ ``app/worker.py``: المكان الوحيد الذي تُركَّب فيه مشتركات السياقات. يستورده العامل
(يوزع ويوصل) وأداة المشغّل (``app/events_cli.py``: تعرض تيار المشترك وتتخطاه)، فيريان القائمة نفسها.
مشترك جديد: دالة ``install(registry)`` في سياقه، وسطر في ``INSTALLERS``.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.advisor import radar
from app.engines import jobs
from app.gap_engine import subscriber as gap_subscriber
from app.gap_engine.api import gap_hub
from app.maturity import jobs as maturity_jobs

INSTALLERS: tuple[Callable[[Any], None], ...] = (
    gap_subscriber.install,
    radar.install,
    maturity_jobs.install,
)


def install(registry: Any) -> None:
    """مرة واحدة لكل سجل؛ التكرار يرفضه السجل نفسه."""
    for installer in INSTALLERS:
        installer(registry)


def configure_engines(licensing: Any) -> None:
    """مهمة ``engines.run`` بكل محركات V1.0 ومعها محركا الفجوات،
    ورادار الفجوات (C23) بالمركز نفسه."""
    hub = gap_hub()
    jobs.configure(hub, licensing)
    radar.configure(hub, licensing)
    maturity_jobs.configure(licensing)  # فروق نسخة الإطار (T-209)


class _Names:
    """يجمع أسماء المشتركين وأنواعهم من دوال التركيب نفسها، بلا تسجيل في سجل العملية."""

    def __init__(self) -> None:
        self.found: dict[str, tuple[str, ...]] = {}

    def subscribe(self, name: str, event_types: tuple[str, ...], handler: object) -> None:
        self.found[name] = tuple(event_types)


def streams() -> dict[str, tuple[str, ...]]:
    """كل مشترك وأنواع أحداثه. الاحتفاظ (T-213-cont) لا يحذف حدثاً لم يصل أحدهم."""
    names = _Names()
    install(names)
    return names.found
