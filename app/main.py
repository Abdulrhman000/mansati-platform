"""مصنع تطبيق FastAPI للواجهة البرمجية (``api``).

كل مسار يُضاف مع سياقه وخلف ``authorize()`` (S10). T-006a: ``/users``؛ T-006b: ``/auth``؛
T-019a: ``/sso/providers``.

لا اتصال صادر (CLAUDE.md §3.6):
- صفحات التوثيق التفاعلية معطلة لأنها تحمّل ملفات من CDN خارجي.
- قياس FastAPI المدمج (OpenTelemetry) معطل صراحة، ومعه الإعداد الآلي للمصدّرات
  من متغيرات البيئة (``FASTAPI_OTEL_AUTO_CONFIGURE``)، فلا يُفعّله متغير بيئة.
"""

from fastapi import FastAPI
from fastapi.telemetry import TelemetryConfig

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


def create_app() -> FastAPI:
    app = FastAPI(
        title="MANSATI",
        docs_url=None,
        redoc_url=None,
        swagger_ui_oauth2_redirect_url=None,
        telemetry=TELEMETRY_OFF,
    )
    app.include_router(auth_router)
    app.include_router(users_router)
    app.include_router(sso_router)
    return app
