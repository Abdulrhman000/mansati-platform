"""فحص التفويض وحساب الدرجة في مواعيد الجهة، على طابور ``audit.jobs`` (C24، C13؛ T-208-cont، Q-336
البندان 10 و 11).

- ``maturity.watch_delegations``: يرفع لمشرف كل وكيل على L3 أو أعلى سقط تفويضه اقتراحاً مفتوحاً.
- ``maturity.score_agents``: درجة كل وكيل منشور بآخر سياسة معتمدة للجهة. لا وزن ولا عتبة من هنا.
- ``maturity.scan_signals`` (T-209): إشارات البحث والتطوير الأربع بلا نموذج، ومعها مشترك
  ``framework.published`` الذي يرصد فروق النسخة فور نشرها.

الجدولان يُنشآن مرة لكل جهة عند اعتماد سياستها (``schedules.py``): لا درجة ولا L3 قبلها. وفئة
المهمتين ``other``: تتوقفان مع الرخصة المنتهية كما يتوقف تشغيل الوكلاء، وتعودان من أول موعد بعد
التجديد.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.audit.api import register_job, subscribe_in
from app.framework.api import PUBLISHED_EVENT
from app.maturity.base import RND_EVENTS, wired
from app.maturity.gate import MaturityService
from app.maturity.rnd import RndService
from app.maturity.schedules import SCORES, SIGNALS, WATCH, NoPayload
from app.policy.api import Subject

SUBSCRIBER = "maturity.framework_signal"
_licences: Any = None


class MaturityNotConfigured(RuntimeError):  # noqa: N818 - اسم الحالة
    """العامل لم يحقن حالة الرخصة بعد؛ المهمة تُعاد لاحقاً."""


def configure(licensing: Any) -> None:
    global _licences
    _licences = licensing


def _subject(ctx: Any) -> Subject:
    if _licences is None:
        raise MaturityNotConfigured("بوابة النضج غير مهيأة في العامل")
    return Subject.for_system(ctx.tenant_id, _licences.state_for(ctx.tenant_id))


def _system(ctx: Any) -> tuple[MaturityService, Subject]:
    return MaturityService(clock=lambda: ctx.now), _subject(ctx)


def watch(ctx: Any, payload: NoPayload) -> None:
    service, system = _system(ctx)
    service.watch_delegations(ctx.conn, system)


def score(ctx: Any, payload: NoPayload) -> None:
    service, system = _system(ctx)
    service.score_all(ctx.conn, system, ctx.extend_lease)


def scan(ctx: Any, payload: NoPayload) -> None:
    RndService(clock=lambda: ctx.now).scan_scheduled(ctx.conn, _subject(ctx), ctx.extend_lease)


def on_published(ctx: Any, event: Any) -> None:
    """إعادة التسليم لا تفتح دراسة ثانية: مفتاحها الوكيل والإطار والنسخة."""
    if not wired(*RND_EVENTS):
        return
    made, system = event.payload, _subject(ctx)
    RndService(clock=lambda: ctx.now).framework_published(
        ctx.conn, system, UUID(made.framework_id), made.version_no)  # fmt: skip


def install(registry: Any) -> None:
    subscribe_in(registry, SUBSCRIBER, (PUBLISHED_EVENT,), on_published)


register_job(SIGNALS, NoPayload, scan, max_attempts=3)
register_job(WATCH, NoPayload, watch, max_attempts=3)
register_job(SCORES, NoPayload, score, max_attempts=3)
