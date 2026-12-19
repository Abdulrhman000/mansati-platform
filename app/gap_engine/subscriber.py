"""مشترك محرك الفجوات في ``framework.published`` (C5 ← C18؛ DS-06.R007؛ Q-206؛ T-108).

عند نشر نسخة إطار تُدرج مهمة ``engines.run`` لمحرك ``coverage.weighted``: خط أساس الجاهزية من اليوم
الأول، سجل قرار ``triggered_by = event``. كشف الفجوات نفسه يبقى بطلب إنسان (``gap.run``): يقرأ وثائق
المؤشرات بصلاحية ``evidence.read``، وفاعل النظام لا يملكها [سؤال في وصف الـ PR].
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from app.audit.api import enqueue_job, subscribe_event
from app.engines.api import coverage_inputs
from app.engines.jobs import JOB_TYPE, RunPayload, register_source
from app.evidence.api import EvidenceIndex, IndexSettings
from app.framework.api import PUBLISHED_EVENT, FrameworkPublished, published
from app.gap_engine.sources import own_evidence
from app.shared.tenancy import Connection

SUBSCRIBER = "gap_engine.framework_baseline"
SOURCE = "gap_engine.framework_coverage"


def framework_coverage(conn: Connection, tenant_id: UUID, framework_id: UUID) -> dict[str, Any]:
    """مدخلات التغطية لآخر نسخة منشورة من الإطار، داخل معاملة المستأجر."""
    nodes = published(conn, framework_id)
    index = EvidenceIndex.load(conn, IndexSettings.from_defaults())
    return coverage_inputs(own_evidence(index, nodes[0].framework_code), nodes)


def on_published(ctx: Any, event: Any) -> None:
    payload: FrameworkPublished = event.payload
    job = RunPayload(engine_id="coverage.weighted", source=SOURCE, ref=UUID(payload.framework_id),
                     triggered_by="event")  # fmt: skip
    enqueue_job(ctx.conn, ctx.tenant_id, JOB_TYPE, job, now=ctx.now)


register_source(SOURCE, framework_coverage)


def install(registry: Any) -> None:
    subscribe_event(registry, SUBSCRIBER, (PUBLISHED_EVENT,), on_published)
