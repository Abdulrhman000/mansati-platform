"""عملية العامل (``worker``): نبض الحياة (T-002) وطابور المهام والجدولة الدائمة (C13، T-008).

وخطوات قبل الحجز: فحص صحة OPA محدود المعدل، وتفريغ سجل قرارات العامل والاحتفاظ به
(C21؛ T-018h، T-018i).

كل دورة: نبض حياة في ملف، ثم خطوة الطابور (``app.audit.jobs.JobWorker``): إدراج مواعيد الجداول
المستحقة ومهام توصيل الأحداث (C18، T-013) وتنفيذ مهمة واحدة، بحالة الرخصة (``LicenseService``،
Q-71): العامل يحتاج متغيرات الرخصة نفسها لـ ``api``.
ومهمة ``framework.extract_document`` (T-104-cont) بخدمة الأطر وبوابة النماذج، تُبنى عند أول مهمة
(``_framework_extraction``) فلا يمنع إعداد البوابة إقلاع العامل؛ تعذّر بنائها يعيد المهمة لاحقاً.
ومهمة ``drafting.generate`` (T-111) بخدمة الصياغة وبوابة النماذج، بالطريقة نفسها.
ومهمتا ``maturity.watch_delegations`` و ``maturity.score_agents`` بجدول لكل جهة (T-208-cont).
وتصدير أحداث التدقيق إلى SIEM الجهة (``audit.siem_deliver``، T-210).
والحذف المعتمد لما مضت مدته، دفعات (``audit.retention_delete``، T-213-cont).
وخطوات تشغيل المهام ``work.run_step`` (T-421).
ومهمة ``engines.run`` والمشتركون في الأحداث من ``app/subscribers.py`` (T-108).
إن نُفذت مهمة تبدأ الدورة التالية فوراً، وإلا انتظر العامل فاصل الاستطلاع.
``--check`` لفحص الصحة في الحاوية. مدد النبض من متغيرات البيئة الموثقة في ``.env.example``، ومدد
الطابور من ``config/defaults.toml`` (P-01)، لا ثوابت في الكود.
"""

from __future__ import annotations

import os
import signal
import sys
import threading
from collections.abc import Callable
from typing import Any

from app.shared.heartbeat import WorkerConfig, WorkerConfigError, is_healthy, run

__all__ = ["WorkerConfig", "WorkerConfigError", "is_healthy", "main", "run"]


def main(argv: list[str]) -> int:  # pragma: no cover - غلاف العملية
    config = WorkerConfig.from_env(os.environ)
    if "--check" in argv:
        return 0 if is_healthy(config) else 1
    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    from app import subscribers
    from app.audit.events import BUS, EVENTS, dispatch_in
    from app.audit.events.retry import BlockedRetry
    from app.audit.jobs import REGISTRY, JobSettings, JobWorker
    from app.audit.siem import delivery as siem
    from app.commercial.api import LicenseService
    from app.policy import decision_log
    from app.policy.health import HealthCheck
    from app.shared.db import DbSettings

    settings = JobSettings.from_defaults()
    BUS.install(REGISTRY)
    licensing = LicenseService.from_env()  # الرخصة لكل مهمة بفئتها (Q-71)
    subscribers.install(EVENTS)  # كل مشترك في مكان واحد (Q-206)
    subscribers.configure_engines(licensing)  # مهمة engines.run (Q-150)
    from app.audit.retention import runs as retention

    retention.configure(subscribers.streams)  # الحذف المعتمد بعد مدته (T-213-cont)
    log_settings = decision_log.WriterSettings.from_defaults()
    pre_steps = [
        dispatch_in(BUS, REGISTRY, settings),
        BlockedRetry(BUS, REGISTRY, settings).step,  # التيار المتوقف بلا حدث جديد (T-027b)
        HealthCheck.from_defaults().step,  # OPA: حدث واحد لكل نافذة تعذّر (T-018i)
        decision_log.flush_step(log_settings),  # قرارات العامل نفسه (T-018h)
        decision_log.purge_step(log_settings),
        siem.step_from(licensing, REGISTRY, settings),  # تصدير التدقيق إلى SIEM الجهة (T-210)
    ]
    from app.evidence.api import install_carry

    install_carry()  # نقل الأدلة عند نشر نسخة إطار (Q-275)، حين يضم العقد evidence.carried
    from app.framework.api import configure, gateway_ready

    if gateway_ready():  # نوع المهمة في عقد model-invocation (1.2.0)
        configure(_framework_extraction(licensing))
    from app.drafting.jobs import configure as configure_drafting

    configure_drafting(_drafting(licensing))  # drafting.generate (T-111)
    from app.maturity.api import configure_jobs

    configure_jobs(licensing)  # فحص التفويض والدرجة المجدولة (T-208-cont)
    from app.studio import api as studio

    if studio.gateway_ready():
        studio.configure(_studio_proposals(licensing))
    from app.work.api import configure as configure_runs

    configure_runs(_runs(licensing))  # work.run_step (T-421)
    jobs = JobWorker(DbSettings.from_env("app").connect, REGISTRY, settings, licensing=licensing,
                     pre_steps=pre_steps)  # fmt: skip
    try:
        run(config, stop, jobs.step, jobs.settings.poll_interval_seconds)
    finally:
        jobs.close()
    return 0


def _gateway(licensing: Any, capabilities: Any) -> Any:  # pragma: no cover - غلاف
    """بوابة النماذج بفحص صلة الوكيل بإجرائه (T-205-link)."""
    from app.model_gateway.api import ModelGateway
    from app.shared.db import DbSettings
    from app.studio.api import AgentProcedures

    links = AgentProcedures(DbSettings.from_env("app").connect)
    return ModelGateway.from_env(licensing, capabilities, links=links)


def _framework_extraction(licensing: Any) -> Callable[[], Any]:  # pragma: no cover - غلاف
    """خدمة الأطر بمستخرج بوابة النماذج (C9) ومخزن الملفات، تُبنى مرة عند أول طلب."""
    built: list[Any] = []

    def provider() -> Any:
        if not built:
            from app.framework.api import FrameworkService, FrameworkSettings, GatewayExtractor
            from app.integration.api import AbsentFileStore, FileImport, ImportLimits
            from app.policy.api import CapabilityService

            capabilities = CapabilityService.from_env(licensing)
            gateway = _gateway(licensing, capabilities)
            settings = FrameworkSettings.from_defaults()
            files = FileImport(ImportLimits.from_defaults(), AbsentFileStore(), capabilities)
            extractor = GatewayExtractor(gateway, settings.max_tokens)
            built.append(FrameworkService(files, settings, extractor))
        return built[0]

    return provider


def _drafting(licensing: Any) -> Callable[[], Any]:  # pragma: no cover - غلاف
    """خدمة الصياغة ببوابة النماذج (C9)، تُبنى مرة عند أول مهمة."""
    built: list[Any] = []

    def provider() -> Any:
        if not built:
            from app.drafting.base import DraftSettings, Ports
            from app.drafting.service import DraftingService
            from app.evidence.api import EvidenceService, EvidenceSettings, LedgerLookup
            from app.identity.api import TenantMarkets
            from app.integration.api import AbsentFileStore, FileImport, ImportLimits
            from app.policy.api import CapabilityService
            from app.shared.db import DbSettings

            db = DbSettings.from_env("app")
            capabilities = CapabilityService.from_env(licensing)
            files = FileImport(ImportLimits.from_defaults(), AbsentFileStore(), capabilities)
            ports = Ports(EvidenceService(files, EvidenceSettings.from_defaults()),
                          LedgerLookup(db.connect), TenantMarkets(db),
                          gateway=_gateway(licensing, capabilities),
                          connect=db.connect, licences=licensing)  # fmt: skip
            built.append(DraftingService(ports, DraftSettings.from_defaults()))
        return built[0]

    return provider


def _runs(licensing: Any) -> Callable[[], Any]:  # pragma: no cover - غلاف
    """خطوات تشغيل المهام (T-421): مصدر الوكيل والمسارات المسجلة، تُبنى مرة عند أول مهمة."""
    built: list[Any] = []

    def provider() -> Any:
        if not built:
            from app.agents.api import AgentRegistry, LoaderSettings, SkillCatalog
            from app.maturity.api import lapse_code
            from app.policy.api import CapabilityService
            from app.studio.api import StudioAgents
            from app.work.api import RunPorts, StepPorts

            registry = AgentRegistry(SkillCatalog.load(), CapabilityService.from_env(licensing),
                                     LoaderSettings.from_defaults())  # fmt: skip
            built.append(StepPorts(RunPorts(StudioAgents(registry, lapse=lapse_code)), licensing))
        return built[0]

    return provider


def _studio_proposals(licensing: Any) -> Callable[[], Any]:  # pragma: no cover - غلاف
    """خدمة المصنع لمقترح الميثاق (T-114): بوابة النماذج وبوابة النص، تُبنى مرة عند أول مهمة."""
    built: list[Any] = []

    def provider() -> Any:
        if not built:
            from app.agents.api import AgentRegistry, LoaderSettings, SkillCatalog
            from app.identity.api import TenantMarkets
            from app.policy.api import CapabilityService
            from app.shared.config import load_defaults
            from app.shared.db import DbSettings
            from app.studio import api as studio

            capabilities = CapabilityService.from_env(licensing)
            tokens = int(load_defaults()["studio.proposal.max_tokens"].value)
            gateway = _gateway(licensing, capabilities)
            registry = AgentRegistry(SkillCatalog.load(), capabilities,
                                     LoaderSettings.from_defaults())  # fmt: skip
            built.append(studio.StudioService(
                registry, studio.StudioSettings.from_defaults(),
                proposer=studio.GatewayProposer(gateway, tokens),
                gate=studio.text_gate(TenantMarkets(DbSettings.from_env("app")))))  # fmt: skip
        return built[0]

    return provider


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main(sys.argv[1:]))
