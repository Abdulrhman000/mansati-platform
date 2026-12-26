"""مصنع تطبيق FastAPI للواجهة البرمجية (``api``).

كل مسار يُضاف مع سياقه وخلف ``authorize()`` (S10). T-006a: ``/users``؛ T-006b: ``/auth``؛
T-019a: ``/sso/providers``؛ T-007: ``/admin/license``؛ T-014: ``/admin/capabilities``؛
T-014-cont: ``/admin/tenant/settings``؛ T-017: ``/agents``؛ T-020: ``/audit``؛ T-101: ``/org``
(خدمته تُنشأ حين يُضبط مخزن الملفات ``MANSATI_FILES_DIR``، وإلا 503)؛ T-104: ``/frameworks`` (مثله؛
والاستخراج من وثيقة يُدرج مهمة في الطابور ينفذها العامل، ولا يُفعَّل حتى يضم عقد ``model-invocation``
نوع مهمته، T-104-cont)؛ T-105:
``/framework-packs`` بـ ``enabled_packs`` من خدمة القدرات؛ T-106: ``/evidence`` و ``/kpi-series``
(مثل ``/org``)، ومنفذ ``EvidenceLookup`` للمدقق الرقمي في ``app.state.evidence_lookup`` (Q-233).
T-410: ``/sources`` (مصدر المجلد المحلي؛ الجرد نفسه في طابور ``sources`` لا هنا).
T-103: ``/org/lexicon`` و ``/org/lessons`` و ``/org/personas``.
T-115: ``/advisor`` (الصندوق والعدستان والمهارات؛ الرادار نفسه مشترك في العامل).
T-113: ``/frameworks/{id}/exports`` (ملفات DOCX و XLSX).
T-201: ``/zb/procedures`` (حصر الإجراءات وخط الأساس المجمّد؛ مثل ``/org``).
T-202: الفرز وقواعده وقراراته وترتيب الإجراءات تحت ``/zb``.
T-205: دفتر القياس والعائد تحت ``/measurement``.
T-211: غرفة القيادة تحت ``/cockpit``، قراءة من خدمات السياقات كلها.
T-208: بطاقة أداء الوكيل ودرجة نضجه وبوابة ترقيته.
T-420: ``/projects`` و ``/tasks``. T-421: ``/runs`` (سجل التشغيل؛ خطواته مهام في العامل).
T-111: ``/drafts`` (الطلب والقراءة والتحرير والبت؛ الصياغة نفسها مهمة في العامل).
حالة الرخصة لكل مسار عبر ``authorize()`` (Q-59).

الرخصة (C11، T-007): الإقلاع يتحقق منها (``lifespan``)، ورخصة غير صالحة ← لا إقلاع. وكتالوج الباقات
الموقع (C15، T-014) كذلك: توقيع غير صالح ← لا إقلاع.

لا اتصال صادر (CLAUDE.md §3.6):
- صفحات التوثيق التفاعلية معطلة لأنها تحمّل ملفات من CDN خارجي.
- قياس FastAPI المدمج (OpenTelemetry) معطل صراحة، ومعه الإعداد الآلي للمصدّرات
  من متغيرات البيئة (``FASTAPI_OTEL_AUTO_CONFIGURE``)، فلا يُفعّله متغير بيئة.
"""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta
from uuid import UUID

from fastapi import FastAPI
from fastapi.telemetry import TelemetryConfig

from app.advisor.api import AdvisorService, AdvisorSettings
from app.advisor.api import Ports as AdvisorPorts
from app.advisor.routes import router as advisor_router
from app.agents.api import AgentRegistry, LoaderSettings, SkillCatalog
from app.agents.routes import router as agents_router
from app.audit.retention import runs as retention
from app.audit.retention.awaiting import RetentionApprovals
from app.audit.retention.routes import router as retention_router
from app.audit.routes import router as audit_router
from app.audit.siem.awaiting import SiemApprovals
from app.audit.siem.routes import router as siem_router
from app.audit.tenant_exit.awaiting import TenantExitApprovals
from app.audit.tenant_exit.routes import router as tenant_exit_router
from app.cockpit.api import CockpitService
from app.cockpit.api import Ports as CockpitPorts
from app.cockpit.routes import router as cockpit_router
from app.commercial.licensing.routes import router as license_router
from app.commercial.licensing.service import LicenseService
from app.drafting.base import DraftSettings, Ports
from app.drafting.ledger import DraftClaims
from app.drafting.routes import router as drafting_router
from app.drafting.service import DraftingService, invalidate
from app.evidence.api import EvidenceService, EvidenceSettings, LedgerLookup
from app.evidence.conflict_routes import router as conflict_router
from app.evidence.routes import router as evidence_router
from app.framework.api import (
    FrameworkService,
    FrameworkSettings,
    LibraryService,
    LibrarySettings,
    enqueue_extraction,
    gateway_ready,
)
from app.framework.library.routes import router as library_router
from app.framework.routes import router as framework_router
from app.gap_engine.api import GapService, GapSettings
from app.gap_engine.routes import router as gap_router
from app.identity.api import (
    RateLimiter,
    TenantMarkets,
    active_by_email,
    display_names,
    now,
    on_market_change,
)
from app.identity.auth_routes import router as auth_router
from app.identity.routes import router as users_router
from app.identity.sso_routes import router as sso_router
from app.identity.tenant_routes import router as tenant_router
from app.integration.api import (
    ConnectorError,
    FileImport,
    FileStore,
    ImportLimits,
    source_names,
)
from app.integration.sources import roots as source_roots
from app.integration.sources.routes import router as sources_router
from app.integration.sources.service import SourceService
from app.maturity.api import MaturityService, PolicyService, RndPolicyService, lapse_code
from app.maturity.routes import router as maturity_router
from app.measurement.api import LedgerService, RoiSettings
from app.measurement.routes import router as measurement_router
from app.organization.api import OrgService, OrgSettings
from app.organization.holders import HolderService
from app.organization.holders_routes import router as holders_router
from app.organization.knowledge import KnowledgeService, KnowledgeSettings
from app.organization.knowledge_routes import router as knowledge_router
from app.organization.reconciliation_routes import router as reconciliation_router
from app.organization.routes import router as org_router
from app.policy import decision_log
from app.policy.api import CapabilityService
from app.policy.capability.routes import router as capabilities_router
from app.register.api import MatrixService
from app.register.cards import CardService
from app.register.routes import router as register_router
from app.reports.export.routes import router as export_router
from app.reports.export.service import ExportService
from app.reports.export.service import Ports as ExportPorts
from app.reports.premium.routes import router as reports_router
from app.reports.premium.service import ReportService
from app.reports.premium.sources import Sources
from app.shared import http_errors
from app.shared.config import load_defaults
from app.shared.db import DbSettings
from app.studio.api import StudioAgents, StudioService, StudioSettings, on_deployed, text_gate
from app.studio.api import enqueue as enqueue_proposal
from app.studio.routes import router as studio_router
from app.subscribers import streams
from app.work.api import RunPorts
from app.work.people import Directory
from app.work.people_routes import router as people_router
from app.work.routes import router as work_router
from app.zero_bureaucracy.api import (
    BaselineService,
    RulesReviewService,
    ToolImportService,
    TriageService,
    ZbSettings,
    on_path_change,
)
from app.zero_bureaucracy.routes import router as zb_router

TELEMETRY_OFF: TelemetryConfig = {
    "tracing": False,
    "metrics": False,
    "logs": False,
    "operation_spans": False,
    "auto_configure": False,
}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """لا إقلاع بلا رخصة صالحة (C11) ولا بلا كتالوج باقات موقع (C15). الخدمتان تُحقنان في
    ``app.state.licensing`` و ``app.state.capabilities`` للاختبار."""
    if getattr(app.state, "licensing", None) is None:
        app.state.licensing = LicenseService.from_env()
    app.state.licensing.ensure_bootable()
    if getattr(app.state, "capabilities", None) is None:
        db = getattr(app.state, "db_settings", None)
        app.state.capabilities = CapabilityService.from_env(app.state.licensing, db=db)
    if getattr(app.state, "agents", None) is None:  # Manifest مخالف ← LoadRejected فلا إقلاع
        settings = LoaderSettings.from_defaults()
        app.state.agents = AgentRegistry(SkillCatalog.load(), app.state.capabilities, settings)
    if getattr(app.state, "runs", None) is None:  # بدء تشغيل المهام؛ خطواته في العامل (T-421)
        app.state.runs = RunPorts(StudioAgents(app.state.agents, lapse=lapse_code))
    if getattr(app.state, "sources", None) is None:  # ملف جذور تالف ← لا إقلاع
        app.state.sources = SourceService(source_roots.load(), app.state.capabilities)
    if getattr(app.state, "org", None) is None:
        app.state.org = _org_service(app)
    if getattr(app.state, "frameworks", None) is None and app.state.org is not None:
        capabilities = app.state.capabilities
        app.state.frameworks = FrameworkService(
            app.state.org.files, FrameworkSettings.from_defaults(),
            entitlement=lambda conn, tenant: capabilities.entitlements(conn, tenant).packs,
            queue=enqueue_extraction if gateway_ready() else None,
        )  # fmt: skip
    if getattr(app.state, "zero_bureaucracy", None) is None and app.state.org is not None:
        app.state.zero_bureaucracy = BaselineService(app.state.org.files,
                                                     ZbSettings.from_defaults())  # fmt: skip
    if getattr(app.state, "zb_triage", None) is None:
        app.state.zb_triage = TriageService(ZbSettings.from_defaults().max_reported_errors)
    if getattr(app.state, "zb_rules", None) is None:
        app.state.zb_rules = RulesReviewService(ZbSettings.from_defaults().max_reported_errors)
    if getattr(app.state, "zb_tool", None) is None and app.state.org is not None:
        limit = ZbSettings.from_defaults().max_reported_errors
        app.state.zb_tool = ToolImportService(app.state.org.files, limit)
    if getattr(app.state, "measurement", None) is None:
        app.state.measurement = LedgerService(RoiSettings.from_defaults())
    if getattr(app.state, "maturity", None) is None:
        app.state.maturity, app.state.maturity_policy = MaturityService(), PolicyService()
    on_path_change("maturity", app.state.maturity.path_changed)  # مسار زال: تنبيه المشرف (Q-335)
    on_deployed("maturity", app.state.maturity.agent_replaced)  # نُشر بديل: اقتراح (Q-347)
    if getattr(app.state, "register", None) is None:
        app.state.register = MatrixService(_Markets(app))
    if getattr(app.state, "library", None) is None:
        app.state.library = LibraryService(LibrarySettings.from_defaults(),
                                           os.environ.get("MANSATI_ENVIRONMENT", ""))  # fmt: skip
    if getattr(app.state, "evidence", None) is None and app.state.org is not None:
        app.state.evidence = EvidenceService(app.state.org.files, EvidenceSettings.from_defaults())
    if getattr(app.state, "gaps", None) is None and getattr(app.state, "evidence", None):
        app.state.gaps = GapService(
            app.state.evidence, GapSettings.from_defaults(), claims=DraftClaims()
        )
    if getattr(app.state, "studio", None) is None:  # قالب مجال مخالف ← BlueprintInvalid فلا إقلاع
        app.state.studio = StudioService(
            app.state.agents, StudioSettings.from_defaults(), org=app.state.org,
            gaps=getattr(app.state, "gaps", None), queue=enqueue_proposal,
            gate=text_gate(_Markets(app)),  # نص مقترح عدّله إنسان؛ ونص النموذج يفحصه العامل
        )  # fmt: skip
    if getattr(app.state, "advisor", None) is None and getattr(app.state, "gaps", None):
        if app.state.org is not None:
            ports = AdvisorPorts(app.state.evidence, app.state.gaps, app.state.org,
                                 app.state.agents, app.state.capabilities)  # fmt: skip
            app.state.advisor = AdvisorService(ports, AdvisorSettings.from_defaults())
    if getattr(app.state, "evidence_lookup", None) is None:  # منفذ المدقق الرقمي (Q-233)
        app.state.evidence_lookup = LedgerLookup(lambda: _db(app).connect())
    if getattr(app.state, "cards", None) is None:
        app.state.cards = CardService(app.state.evidence_lookup, _Markets(app),
                                      getattr(app.state, "advisor", None))  # fmt: skip
    on_market_change("drafting", invalidate)  # تغيير السوق يبطل المسودات في معاملته (Q-285)
    if getattr(app.state, "drafting", None) is None and getattr(app.state, "evidence", None):
        app.state.drafting = _drafting(app)
    if getattr(app.state, "exports", None) is None and getattr(app.state, "drafting", None):
        if getattr(app.state, "evidence", None) and getattr(app.state, "gaps", None):
            app.state.exports = ExportService(ExportPorts(
                app.state.drafting, app.state.evidence, app.state.gaps, app.state.evidence_lookup,
                _Markets(app)))  # fmt: skip
    if getattr(app.state, "reports", None) is None and getattr(app.state, "exports", None):
        if getattr(app.state, "advisor", None):
            app.state.reports = ReportService(
                app.state.exports, app.state.evidence, app.state.evidence_lookup,
                Sources(app.state.measurement, app.state.zb_triage, app.state.gaps,
                        app.state.advisor), app.state.cards,
            )  # fmt: skip
    if getattr(app.state, "cockpit", None) is None:
        found = {name: getattr(app.state, name, None)
                 for name in ("gaps", "agents", "evidence", "advisor", "maturity", "studio",
                              "drafting", "maturity_policy", "register", "frameworks")}  # fmt: skip
        knowledge = KnowledgeSettings.from_defaults()
        app.state.cockpit = CockpitService(CockpitPorts(
            ledger=app.state.measurement, triage=app.state.zb_triage, rnd_policy=RndPolicyService(),
            knowledge=KnowledgeService(found["evidence"], knowledge),
            holders=HolderService(knowledge), siem=SiemApprovals(),
            retention=RetentionApprovals(), tenant_exit=TenantExitApprovals(), **found,
        ))  # fmt: skip
    retention.configure(streams)  # لا يُحذف حدث لم يصل مشتركيه (T-213-cont)
    writer = _decision_writer(app)
    try:
        yield
    finally:
        if writer is not None:
            writer.stop()  # يفرّغ ما بقي قبل الإيقاف


def _org_service(app: FastAPI) -> OrgService | None:
    """خدمة الهيكل (C2، T-101) على مخزن الملفات المستوردة؛ بلا ``MANSATI_FILES_DIR`` لا خدمة
    فـ ``/org`` يعيد 503، ولا يمنع ذلك الإقلاع."""
    try:
        store = FileStore.from_env()
    except ConnectorError:
        return None
    files = FileImport(ImportLimits.from_defaults(), store, app.state.capabilities)
    return OrgService(files, OrgSettings.from_defaults())


class _Markets:
    """``TenantMarkets`` بإعدادات القاعدة وقت الاستدعاء، كـ ``evidence_lookup``."""

    def __init__(self, app: FastAPI) -> None:
        self._app = app

    def market(self, tenant_id: UUID) -> str | None:
        return TenantMarkets(_db(self._app)).market(tenant_id)


def _drafting(app: FastAPI) -> DraftingService:
    """خدمة الصياغة (C6، T-111) بلا بوابة نماذج: الاستدعاء في العامل وحده."""
    ports = Ports(app.state.evidence, app.state.evidence_lookup, _Markets(app),
                  org=app.state.org, gaps=app.state.gaps)  # fmt: skip
    return DraftingService(ports, DraftSettings.from_defaults())


def _db(app: FastAPI) -> DbSettings:
    settings: DbSettings | None = getattr(app.state, "db_settings", None)
    return settings or DbSettings.from_env("app")


def _decision_writer(app: FastAPI) -> decision_log.Writer | None:
    """كاتب سجل القرارات (C21؛ T-018h) بعد دمج عقده: خيط باتصاله الخاص، و ``authorize()`` بلا
    اتصال. ``app.state.decision_writer_db`` للاختبار."""
    log = decision_log.current()
    if not decision_log.wired() or not isinstance(log, decision_log.DecisionLog):
        return None
    db = (
        getattr(app.state, "decision_writer_db", None)
        or getattr(app.state, "db_settings", None)
        or DbSettings.from_env("app")
    )
    writer = decision_log.Writer(log, db.connect, decision_log.WriterSettings.from_defaults())
    writer.start()
    return writer


def _work_directory() -> Directory:
    """منفذ work إلى أسماء حسابات الجهة، وحد البحث بينها (T-430)."""
    settings = load_defaults()
    limit, window = (settings[f"work.member_lookup.{n}"].value for n in ("limit", "window"))
    return Directory(display_names, active_by_email,
                     RateLimiter(int(limit), timedelta(seconds=int(window)), now))  # fmt: skip


def create_app() -> FastAPI:
    app = FastAPI(
        lifespan=lifespan,
        title="MANSATI",
        docs_url=None,
        redoc_url=None,
        swagger_ui_oauth2_redirect_url=None,
        telemetry=TELEMETRY_OFF,
    )
    http_errors.install(app)
    app.state.source_names = source_names  # منفذ work إلى أسماء المصادر (T-410)
    app.state.work_directory = _work_directory()
    app.include_router(auth_router)
    app.include_router(users_router)
    app.include_router(sso_router)
    app.include_router(license_router)
    app.include_router(capabilities_router)
    app.include_router(tenant_router)
    app.include_router(cockpit_router)
    app.include_router(maturity_router)  # قبل ``POST /agents/{id}/{step}``
    app.include_router(agents_router)
    app.include_router(audit_router)
    app.include_router(siem_router)
    app.include_router(retention_router)
    app.include_router(tenant_exit_router)
    app.include_router(org_router)
    app.include_router(sources_router)
    app.include_router(framework_router)
    app.include_router(library_router)
    app.include_router(conflict_router)  # قبل ``/evidence/{id}``
    app.include_router(evidence_router)
    app.include_router(gap_router)
    app.include_router(drafting_router)
    app.include_router(register_router)
    app.include_router(export_router)
    app.include_router(reports_router)
    app.include_router(studio_router)
    app.include_router(advisor_router)
    app.include_router(reconciliation_router)
    app.include_router(knowledge_router)
    app.include_router(holders_router)
    app.include_router(zb_router)
    app.include_router(measurement_router)
    app.include_router(people_router)  # ``/tasks/mine`` قبل ``/tasks/{task_id}``
    app.include_router(work_router)
    return app
