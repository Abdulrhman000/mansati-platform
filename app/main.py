"""مصنع تطبيق FastAPI للواجهة البرمجية (``api``).

لا مسارات في T-001: كل مسار يُضاف مع سياقه وخلف ``authorize()`` (S10).

لا اتصال صادر (CLAUDE.md §3.6):
- صفحات التوثيق التفاعلية معطلة لأنها تحمّل ملفات من CDN خارجي.
- قياس FastAPI المدمج (OpenTelemetry) معطل صراحة، ومعه الإعداد الآلي للمصدّرات
  من متغيرات البيئة (``FASTAPI_OTEL_AUTO_CONFIGURE``)، فلا يُفعّله متغير بيئة.
"""

from fastapi import FastAPI
from fastapi.telemetry import TelemetryConfig

TELEMETRY_OFF: TelemetryConfig = {
    "tracing": False,
    "metrics": False,
    "logs": False,
    "operation_spans": False,
    "auto_configure": False,
}


def create_app() -> FastAPI:
    return FastAPI(
        title="MANSATI",
        docs_url=None,
        redoc_url=None,
        swagger_ui_oauth2_redirect_url=None,
        telemetry=TELEMETRY_OFF,
    )
