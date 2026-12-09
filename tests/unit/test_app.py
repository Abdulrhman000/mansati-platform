"""T-001: مصنع التطبيق بلا مسارات وبلا صفحات توثيق تحمّل من CDN."""

from app.main import create_app


def test_app_has_no_routes_beyond_openapi_schema():
    app = create_app()
    paths = {route.path for route in app.routes}
    assert paths == {"/openapi.json"}


def test_interactive_docs_are_disabled():
    app = create_app()
    assert app.docs_url is None
    assert app.redoc_url is None


def test_builtin_telemetry_is_off_even_if_env_requests_it(monkeypatch):
    """لا Telemetry: متغير البيئة لا يعيد تفعيل التصدير الآلي."""
    monkeypatch.setenv("FASTAPI_OTEL_AUTO_CONFIGURE", "true")
    app = create_app()
    config = app._telemetry  # إعداد FastAPI الداخلي؛ لا واجهة عامة لقراءته
    assert config["auto_configure"] is False
    for signal in ("tracing", "metrics", "logs", "operation_spans"):
        assert config[signal] is False
    assert app._native_telemetry.enabled() is False
