"""مصنع تطبيق FastAPI للواجهة البرمجية (``api``).

كل مسار يُضاف مع سياقه وخلف ``authorize()`` (S10). T-006a: ``/users``؛ T-006b: ``/auth``؛
T-019a: ``/sso/providers``؛ T-007: ``/admin/license``.

الرخصة (C11، T-007): الإقلاع يتحقق منها (``lifespan``)، ورخصة غير صالحة ← لا إقلاع.

لا اتصال صادر (CLAUDE.md §3.6):
- صفحات التوثيق التفاعلية معطلة لأنها تحمّل ملفات من CDN خارجي.
- قياس FastAPI المدمج (OpenTelemetry) معطل صراحة، ومعه الإعداد الآلي للمصدّرات
  من متغيرات البيئة (``FASTAPI_OTEL_AUTO_CONFIGURE``)، فلا يُفعّله متغير بيئة.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.telemetry import TelemetryConfig

from app.commercial.licensing.routes import router as license_router
from app.commercial.licensing.service import LicenseService
from app.identity.auth_routes import router as auth_router
from app.identity.routes import router as users_router
from app.identity.sso_routes import router as sso_router

TELEMETRY_OFF: TelemetryConfig = {
    "tracing": False,
    "metrics": False,
    "logs": False,
    "operation_spans": False,
    "auto_configure": False,
}


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """لا إقلاع بلا رخصة صالحة (C11). الخدمة تُحقن في ``app.state.licensing`` للاختبار."""
    if getattr(app.state, "licensing", None) is None:
        app.state.licensing = LicenseService.from_env()
    app.state.licensing.ensure_bootable()
    yield


def create_app() -> FastAPI:
    app = FastAPI(
        lifespan=lifespan,
        title="MANSATI",
        docs_url=None,
        redoc_url=None,
        swagger_ui_oauth2_redirect_url=None,
        telemetry=TELEMETRY_OFF,
    )
    app.include_router(auth_router)
    app.include_router(users_router)
    app.include_router(sso_router)
    app.include_router(license_router)
    return app
