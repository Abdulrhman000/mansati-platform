"""فحص التفويض وحساب الدرجة في مواعيد الجهة، على طابور ``audit.jobs`` (C24، C13؛ T-208-cont، Q-336
البندان 10 و 11).

- ``maturity.watch_delegations``: يرفع لمشرف كل وكيل على L3 أو أعلى سقط تفويضه اقتراحاً مفتوحاً.
- ``maturity.score_agents``: درجة كل وكيل منشور بآخر سياسة معتمدة للجهة. لا وزن ولا عتبة من هنا.

الجدولان يُنشآن مرة لكل جهة عند اعتماد سياستها (``schedules.py``): لا درجة ولا L3 قبلها. وفئة
المهمتين ``other``: تتوقفان مع الرخصة المنتهية كما يتوقف تشغيل الوكلاء، وتعودان من أول موعد بعد
التجديد.
"""

from __future__ import annotations

from typing import Any

from app.audit.api import register_job
from app.maturity.gate import MaturityService
from app.maturity.schedules import SCORES, WATCH, NoPayload
from app.policy.api import Subject

_licences: Any = None


class MaturityNotConfigured(RuntimeError):  # noqa: N818 - اسم الحالة
    """العامل لم يحقن حالة الرخصة بعد؛ المهمة تُعاد لاحقاً."""


def configure(licensing: Any) -> None:
    global _licences
    _licences = licensing


def _system(ctx: Any) -> tuple[MaturityService, Subject]:
    if _licences is None:
        raise MaturityNotConfigured("بوابة النضج غير مهيأة في العامل")
    system = Subject.for_system(ctx.tenant_id, _licences.state_for(ctx.tenant_id))
    return MaturityService(clock=lambda: ctx.now), system


def watch(ctx: Any, payload: NoPayload) -> None:
    service, system = _system(ctx)
    service.watch_delegations(ctx.conn, system)


def score(ctx: Any, payload: NoPayload) -> None:
    service, system = _system(ctx)
    service.score_all(ctx.conn, system, ctx.extend_lease)


register_job(WATCH, NoPayload, watch, max_attempts=3)
register_job(SCORES, NoPayload, score, max_attempts=3)
