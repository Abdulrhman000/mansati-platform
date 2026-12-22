"""T-001: مصنع التطبيق بمساراته المراجعة فقط، وبلا صفحات توثيق تحمّل من CDN."""

from app.main import create_app


def test_app_routes_are_only_the_reviewed_ones():
    """كل مسار جديد يُضاف هنا عمداً مع مهمته واختبار صلاحياته (T-006a: /users؛ T-006b: /auth)."""
    app = create_app()
    paths = set(app.openapi()["paths"])
    assert paths == {
        "/auth/login",
        "/auth/mfa/reenroll/begin",
        "/auth/mfa/reenroll",
        "/auth/mfa/verify",
        "/auth/logout",
        "/auth/session",
        "/auth/invitation/begin",
        "/auth/invitation/accept",
        "/users",
        "/users/{user_id}",
        "/users/{user_id}/roles",
        "/users/{user_id}/roles/revoke",
        "/users/{user_id}/roles/structure",
        "/users/{user_id}/mfa/reset",
        "/users/{user_id}/invitation",
        "/users/{user_id}/password",
        "/sso/providers",
        "/auth/sso/discover",
        "/auth/sso/{provider_id}/start",
        "/auth/sso/{provider_id}/callback",
        "/auth/saml/acs",
        "/sso/providers/{provider_id}",
        "/admin/license",
        "/admin/capabilities",
        "/admin/capabilities/{name}",
        "/admin/tenant/settings",
        "/agents",
        "/agents/{agent_id}",
        "/agents/{agent_id}/{step}",
        "/agents/{agent_id}/supervisor",
        "/audit",
        "/audit/verify",
        "/audit/export",
        "/org/import",
        "/org/graph",
        "/org/units/{unit_id}/chain",
        "/org/positions/{position_id}/chain",
        "/org/units/{unit_id}",
        "/org/sops",
        "/org/sops/{sop_id}",
        "/org/mandates",
        "/org/sops/{sop_id}/raci",
        "/org/reconciliation",
        "/org/lexicon",
        "/org/lexicon/{entry_id}",
        "/org/lexicon/{version_id}/decision",
        "/org/lessons",
        "/org/lessons/similar",
        "/org/lessons/{entry_id}",
        "/org/lessons/{version_id}/decision",
        "/org/personas",
        "/org/personas/{entry_id}",
        "/org/personas/{version_id}/decision",
        "/frameworks",
        "/frameworks/import",
        "/frameworks/{framework_id}",
        "/frameworks/{framework_id}/versions",
        "/frameworks/{framework_id}/versions/{version_no}",
        "/frameworks/{framework_id}/versions/{version_no}/criteria/{code}",
        "/frameworks/{framework_id}/diff",
        "/frameworks/{framework_id}/criteria",
        "/frameworks/{framework_id}/rubric",
        "/frameworks/{framework_id}/publish",
        "/frameworks/{framework_id}/clause-statuses",
        "/frameworks/{framework_id}/clause-statuses/{code}",
        "/frameworks/{framework_id}/gaps",
        "/frameworks/{framework_id}/practice-links",
        "/frameworks/{framework_id}/practice-rejections",
        "/frameworks/{framework_id}/kpi-assessments",
        "/drafts",
        "/drafts/{draft_id}",
        "/drafts/{draft_id}/trace",
        "/drafts/{draft_id}/text",
        "/drafts/{draft_id}/review",
        "/studio/reference",
        "/studio/builds",
        "/studio/builds/{build_id}",
        "/studio/builds/{build_id}/dry-run",
        "/studio/builds/{build_id}/proposal",
        "/studio/builds/{build_id}/proposal/decision",
        "/studio/builds/{build_id}/submit",
        "/studio/builds/{build_id}/supervisor-decision",
        "/studio/builds/{build_id}/management-decision",
        "/studio/builds/{build_id}/deploy",
        "/advisor/proposals",
        "/advisor/proposals/{proposal_id}",
        "/advisor/proposals/{proposal_id}/decision",
        "/advisor/lens",
        "/advisor/skills",
        "/advisor/skills/{skill_id}/run",
        "/frameworks/{framework_id}/import/document",
        "/framework-packs",
        "/framework-packs/{pack_id}/instantiate",
        "/criteria/{node_id}",
        "/criteria/{node_id}/review",
        "/evidence",
        "/evidence/readiness",
        "/evidence/summary",
        "/evidence/locks",
        "/evidence/locks/release",
        "/evidence/conflicts",
        "/evidence/conflicts/{conflict_id}",
        "/evidence/conflicts/{conflict_id}/decision",
        "/evidence/{item_id}",
        "/evidence/{item_id}/submit",
        "/evidence/{item_id}/approve",
        "/evidence/{item_id}/reject",
        "/evidence/{item_id}/link",
        "/evidence/{item_id}/review",
        "/evidence/{item_id}/replace",
        "/kpi-series",
        "/kpi-series/{series_id}",
        "/kpi-series/{series_id}/values",
        "/kpi-series/{series_id}/import",
        "/kpi-series/{series_id}/methodology",
    }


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
