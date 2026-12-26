"""T-018a: محول OPA بلا شبكة (فاتح محقون)، والفشل المغلق، والتكافؤ مع قرار Python عبر المحول.

المصفوفة السلبية الكاملة: كل رمز تعذّر (OPA غير متاح، ومهلة، وخطأ، وغير معرّف، وإصدار، وحزمة،
وعدم إعداد) يصير رفضاً بسبب داخلي مميز و 403 "غير مصرح"؛ ونتيجة بشكل غير متوقع لا تصير قبولاً أبداً.
"""

from __future__ import annotations

import io
import itertools
import json
import os
import urllib.error
import uuid
from typing import Any

import pytest

from app.commercial.api import LicenseState
from app.policy import authorize as az
from app.policy.authorize import (
    ACTIONS,
    FAILURE_REASONS,
    TENANT_SCOPE,
    Decision,
    Grant,
    Resource,
    Role,
    Scope,
    ScopeKind,
    Subject,
    authorize,
    configure_engine,
    denial_detail,
)
from app.policy.bundle import Bundle, BundleInvalid, load_bundle
from app.policy.opa import (
    DATA_PATH,
    DECISION_PATH,
    FAILURE_CODES,
    OpaEngine,
    OpaSettings,
    PolicyFailure,
    default_opener,
)
from tests.policy_reference import ReferenceEngine, legacy_authorize

TENANT, OTHER = uuid.uuid4(), uuid.uuid4()
USER = uuid.uuid4()
SETTINGS = OpaSettings("http://opa.test:8181", 0.25, 2.0, 65536)
ADMIN = Subject(USER, TENANT, frozenset({Grant(Role.SYSTEM_ADMIN)}), LicenseState.ACTIVE)
USERS = Resource("user", TENANT)


class _Response(io.BytesIO):
    def __enter__(self) -> _Response:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()


class FakeOpa:
    """OPA وهمي: يحفظ ما يُرفع ويرد بقرار مبرمج. ``fail`` يحقن استثناءً لطلب بعينه."""

    def __init__(self, result: Any = None) -> None:
        self.policies: dict[str, str] = {}
        self.data: Any = None
        self.result = result
        self.calls: list[tuple[str, str]] = []
        self.fail: dict[tuple[str, str], BaseException] = {}
        self.raw: dict[tuple[str, str], bytes] = {}

    def open(self, request: Any, data: Any = None, timeout: float | None = None) -> _Response:
        method, path = request.get_method(), request.full_url.removeprefix(SETTINGS.url)
        self.calls.append((method, path))
        if (method, path) in self.fail:
            raise self.fail[(method, path)]
        if (method, path) in self.raw:
            return _Response(self.raw[(method, path)])
        body: Any = {}
        if path.startswith("/v1/policies/"):
            name = path.removeprefix("/v1/policies/")
            if method == "PUT":
                self.policies[name] = request.data.decode("utf-8")
            else:
                body = {"result": {"id": name, "raw": self.policies.get(name)}}
        elif path == DATA_PATH:
            if method == "PUT":
                self.data = json.loads(request.data)
                return _Response(b"")
            body = {"result": self.data}
        elif path == DECISION_PATH:
            result = self.result(json.loads(request.data)["input"]) if callable(self.result) \
                else self.result  # fmt: skip
            body = {} if result is None else {"result": result}
        return _Response(json.dumps(body).encode("utf-8"))


def _granted(document: Any) -> dict[str, Any]:
    return {"allowed": True, "code": "granted", "granted": "system_admin:tenant",
            "revision": load_bundle().revision}  # fmt: skip


def _engine(fake: FakeOpa, **kwargs: Any) -> OpaEngine:
    return OpaEngine(SETTINGS, opener=fake, **kwargs)


@pytest.fixture
def use():
    """يحقن محركاً لاختبار واحد ثم يعيد محرك الجلسة."""
    saved = az._engine
    yield configure_engine
    configure_engine(saved)


# --- التحميل والقرار ---


def test_first_decision_pushes_and_verifies_the_bundle_in_dependency_order(use):
    fake = FakeOpa(_granted)
    engine = _engine(fake)
    use(engine)
    assert authorize(ADMIN, "user.read", USERS) == Decision(True, "system_admin:tenant")
    bundle = load_bundle()
    puts = [p for m, p in fake.calls if m == "PUT"]
    assert puts == [f"/v1/policies/{rel}" for rel in bundle.modules] + [DATA_PATH]
    assert fake.policies == dict(bundle.modules) and fake.data == bundle.data
    assert engine.loaded_revision == bundle.revision
    authorize(ADMIN, "user.read", USERS)
    assert sum(m == "PUT" for m, _ in fake.calls) == len(puts)  # لا رفع ثانٍ


def test_input_document_carries_grants_in_order_and_uuid_submitter_only(use):
    seen: list[Any] = []
    fake = FakeOpa(lambda doc: seen.append(doc) or _granted(doc))
    use(_engine(fake))
    grant = Grant(Role.REVIEWER, Scope(ScopeKind.CRITERION, "1.2"))
    subject = Subject(USER, TENANT, frozenset({grant}), None)
    authorize(subject, "evidence.approve", Resource("evidence", TENANT, "e", "1.2"),
              {"submitted_by": USER})  # fmt: skip
    authorize(subject, "evidence.approve", USERS, {"submitted_by": str(USER)})
    first, second = seen
    assert first == {
        "action": "evidence.approve",
        "subject": {"user_id": str(USER), "tenant_id": str(TENANT), "system": False,
                    "license_state": None,
                    "grants": [{"role": "reviewer", "scope": {"kind": "criterion", "id": "1.2"},
                                "manages_structure": False}]},
        "resource": {"type": "evidence", "tenant_id": str(TENANT), "id": "e",
                     "criterion_id": "1.2", "unit_path": None, "project_role": None},
        "context": {"submitted_by": str(USER)},
    }  # fmt: skip
    assert second["context"] == {"submitted_by": None}  # نص لا UUID: لا يطابق فاعلاً (كما كان)
    authorize(subject, "org.read", Resource("org_unit", TENANT, "u", unit_path=("a", "b")))
    assert seen[2]["resource"]["unit_path"] == ["a", "b"]  # نطاق الإدارة (T-102a): قائمة JSON
    authorize(subject, "task.read", Resource("task", TENANT, "t", project_role="member"))
    assert seen[3]["resource"]["project_role"] == "member"  # T-420


# --- المصفوفة السلبية: كل تعذّر رفض ---


def _deny_code(decision: Decision) -> str:
    assert decision.allowed is False and decision.license_state is None
    assert denial_detail(decision) == "غير مصرح"
    return next(code for code, reason in FAILURE_REASONS.items() if reason == decision.reason)


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (urllib.error.URLError(ConnectionRefusedError()), "policy_unavailable"),
        (ConnectionResetError(), "policy_unavailable"),
        (TimeoutError(), "policy_timeout"),
        (urllib.error.URLError(TimeoutError()), "policy_timeout"),
        (urllib.error.HTTPError(SETTINGS.url, 500, "err", {}, None), "policy_error"),  # type: ignore[arg-type]
    ],
)
def test_opa_down_timeout_or_error_denies(use, error, code):
    fake = FakeOpa(_granted)
    fake.fail[("POST", DECISION_PATH)] = error
    use(_engine(fake))
    assert _deny_code(authorize(ADMIN, "user.read", USERS)) == code


def test_opa_down_while_loading_denies_and_retries_on_the_next_call(use):
    fake = FakeOpa(_granted)
    first = f"/v1/policies/{next(iter(load_bundle().modules))}"
    fake.fail[("PUT", first)] = urllib.error.URLError(ConnectionRefusedError())
    use(_engine(fake))
    assert _deny_code(authorize(ADMIN, "user.read", USERS)) == "policy_unavailable"
    del fake.fail[("PUT", first)]
    assert authorize(ADMIN, "user.read", USERS).allowed


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        (b"not json", "policy_error"),
        (b"[1, 2]", "policy_error"),
        (b'{"result": "allow"}', "policy_error"),
        (b"x" * 70000, "policy_error"),
        (b"{}", "policy_undefined"),
        (b"", "policy_undefined"),
    ],
)
def test_malformed_oversized_or_undefined_responses_deny(use, raw, code):
    fake = FakeOpa(_granted)
    fake.raw[("POST", DECISION_PATH)] = raw
    use(_engine(fake))
    assert _deny_code(authorize(ADMIN, "user.read", USERS)) == code


def test_undefined_after_an_opa_restart_reloads_once_then_decides(use):
    fake = FakeOpa(None)
    engine = _engine(fake)
    use(engine)
    authorize(ADMIN, "user.read", USERS)
    pushes = sum(m == "PUT" for m, _ in fake.calls)
    assert pushes == 2 * (len(load_bundle().modules) + 1)  # التحميل الأول ثم إعادة واحدة
    fake.result = _granted
    fake.policies.clear()  # OPA أُعيد تشغيله
    assert authorize(ADMIN, "user.read", USERS).allowed


@pytest.mark.parametrize(
    "result",
    [
        {"allowed": True, "code": "granted", "granted": "x", "revision": "0.9.0"},
        {"allowed": True, "code": "granted", "granted": "x"},
    ],
)
def test_a_decision_from_another_bundle_version_is_denied(use, result):
    use(_engine(FakeOpa(result)))
    assert _deny_code(authorize(ADMIN, "user.read", USERS)) == "policy_version_mismatch"


@pytest.mark.parametrize(
    "shape",
    [
        {"allowed": True, "code": "no_grant"},
        {"allowed": True, "code": "granted"},
        {"allowed": True, "code": "granted", "granted": 7},
        {"allowed": "true", "code": "granted", "granted": "x"},
        {"allowed": 1, "code": "granted", "granted": "x"},
        {"allowed": False, "code": "something_new"},
        {"allowed": False},
        {"allowed": False, "code": "license"},
        {"code": "cross_tenant"},
    ],
)
def test_unexpected_result_shapes_never_allow(use, shape):
    revision = load_bundle().revision
    use(_engine(FakeOpa({**shape, "revision": revision})))
    assert _deny_code(authorize(ADMIN, "user.read", USERS)) == "policy_error"


def test_tampered_or_wrong_version_bundle_denies_without_contacting_opa(use):
    for code in ("bundle_tampered", "bundle_version_mismatch", "bundle_malformed"):
        fake = FakeOpa(_granted)

        def broken(code: str = code) -> Bundle:
            raise BundleInvalid(code)

        use(_engine(fake, bundle_loader=broken))
        assert _deny_code(authorize(ADMIN, "user.read", USERS)) == "policy_bundle_invalid"
        assert fake.calls == []


@pytest.mark.parametrize("target", ["policy", "data"])
def test_opa_holding_something_other_than_what_was_pushed_is_refused(use, target):
    fake = FakeOpa(_granted)
    bundle = load_bundle()
    if target == "policy":
        rel = next(iter(bundle.modules))
        fake.raw[("GET", f"/v1/policies/{rel}")] = json.dumps(
            {"result": {"raw": "package mansati.authz\nresult := {}"}}
        ).encode()
    else:
        fake.raw[("GET", DATA_PATH)] = json.dumps({"result": {"revision": "1.0.0"}}).encode()
    use(_engine(fake))
    assert _deny_code(authorize(ADMIN, "user.read", USERS)) == "policy_bundle_invalid"


def test_an_engine_bug_fails_closed(use):
    class Broken:
        def decide(self, document: Any) -> Any:
            raise KeyError("boom")

    use(Broken())
    assert _deny_code(authorize(ADMIN, "user.read", USERS)) == "policy_error"


@pytest.mark.parametrize("env", [{}, {"MANSATI_OPA_URL": ""}, {"MANSATI_OPA_URL": "opa:8181"}])
def test_missing_or_bad_opa_url_denies_everything(use, monkeypatch, env):
    monkeypatch.delenv("MANSATI_OPA_URL", raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    use(None)
    assert _deny_code(authorize(ADMIN, "user.read", USERS)) == "policy_unconfigured"


def test_settings_come_from_config_and_the_url_from_the_environment():
    s = OpaSettings.from_env({"MANSATI_OPA_URL": "http://opa:8181/"})
    assert s.url == "http://opa:8181"
    assert 0 < s.decision_timeout_seconds <= s.load_timeout_seconds and s.max_response_bytes > 0


def test_every_failure_code_has_a_distinct_reason():
    assert set(FAILURE_REASONS) == FAILURE_CODES
    assert len(set(FAILURE_REASONS.values())) == len(FAILURE_CODES)
    assert all(code in reason for code, reason in FAILURE_REASONS.items())
    with pytest.raises(ValueError):
        PolicyFailure("not_a_code")


def test_default_opener_ignores_proxies_and_refuses_redirects(monkeypatch):
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.invalid:3128")
    handlers = default_opener().handlers  # type: ignore[attr-defined]
    names = {type(h).__name__ for h in handlers}
    assert "_NoRedirect" in names and "HTTPRedirectHandler" not in names
    assert "ProxyHandler" not in names  # ProxyHandler({}) بلا وكلاء، فلا يُسجَّل
    redirect = next(h for h in handlers if type(h).__name__ == "_NoRedirect")
    assert redirect.redirect_request() is None


# --- التكافؤ: المحول + مرآة Rego = قرار Python السابق، على المصفوفة كاملة ---

CRITERION = Scope(ScopeKind.CRITERION, "1.2")
DEPT = "11111111-1111-1111-1111-111111111111"
DEPARTMENT = Scope(ScopeKind.DEPARTMENT, DEPT)  # Q-180 (T-102a)
PARENT, ELSEWHERE = "22222222-2222-2222-2222-222222222222", "33333333-3333-3333-3333-333333333333"
# المعيار والمسار: كل معيار بلا مسار، ثم كل مسار بلا معيار (المصفوفة تبقى بحجم معقول).
PLACES = [(c, None) for c in (None, "1.2", "9.9")] + [
    (None, p) for p in ((DEPT,), (PARENT, DEPT), (ELSEWHERE,))
]
GRANT_SETS = [frozenset()] + [
    frozenset({Grant(r, s)}) for r in Role for s in (TENANT_SCOPE, CRITERION, DEPARTMENT)
]
GRANT_SETS.append(frozenset({Grant(Role.REVIEWER, DEPARTMENT), Grant(Role.CRITERION_OWNER)}))
GRANT_SETS.append(frozenset({Grant(Role.REVIEWER, CRITERION), Grant(Role.CRITERION_OWNER)}))
GRANT_SETS.append(frozenset(Grant(r) for r in Role))
GRANT_SETS += [frozenset({Grant(r, DEPARTMENT, True)}) for r in Role]  # Q-298 (T-101-cont3)
STATES = [*LicenseState, None]


@pytest.mark.parametrize(("grants", "state"), list(itertools.product(GRANT_SETS, STATES)))
def test_parity_with_the_python_decision_over_the_full_matrix(grants, state):
    users = [Subject(USER, TENANT, grants, state), Subject.for_system(TENANT, state)]
    actions = sorted(ACTIONS) + ["user.delete_everything"]
    resources = [Resource("r", t, "1", c, p) for t in (TENANT, OTHER) for c, p in PLACES]
    contexts = [None, {"submitted_by": USER}, {"submitted_by": uuid.uuid4()}]
    for subject, action, resource, context in itertools.product(
        users, actions, resources, contexts
    ):
        expected = legacy_authorize(subject, action, resource, context)
        assert authorize(subject, action, resource, context) == expected, (action, resource)


@pytest.mark.skipif(os.environ.get("MANSATI_TEST_POLICY_ENGINE") == "opa", reason="الجلسة على OPA")
def test_reference_engine_is_the_default_test_engine():
    assert isinstance(az._current_engine(), ReferenceEngine)
