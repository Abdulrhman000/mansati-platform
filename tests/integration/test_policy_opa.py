"""T-018a على OPA حقيقي (الصورة المعتمدة): تكافؤ قرار Rego مع قرار Python على المصفوفة كاملة،
والفشل المغلق (OPA متوقف، ومهلة، وإعادة تشغيل بلا سياسات، وإصدار آخر).

يتطلب ``MANSATI_TEST_OPA_URL`` (مثل ``http://127.0.0.1:58181``)، وإلا يُتخطى بسبب صريح. المصفوفة
تُقيَّم دفعة واحدة لكل تركيبة منح × حالة رخصة عبر وحدة اختبار ``mansati_parity`` تُرفع إلى OPA
الاختبار وحده (ليست في الحزمة).
"""

from __future__ import annotations

import itertools
import json
import os
import urllib.request
import uuid
from typing import Any

import pytest

from app.commercial.api import LicenseState
from app.policy import authorize as az
from app.policy.authorize import (
    ACTIONS,
    TENANT_SCOPE,
    Grant,
    Resource,
    Role,
    Scope,
    ScopeKind,
    Subject,
    authorize,
    configure_engine,
)
from app.policy.bundle import load_bundle
from app.policy.opa import DATA_PATH, OpaEngine, OpaSettings
from tests.conftest import DEFAULT_TEST_OPA_DECISION_TIMEOUT_MS
from tests.policy_reference import legacy_authorize

URL = os.environ.get("MANSATI_TEST_OPA_URL", "").rstrip("/")
pytestmark = pytest.mark.skipif(not URL, reason="MANSATI_TEST_OPA_URL غير مضبوط: لا OPA للاختبار")

TENANT, OTHER, USER = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
ADMIN = Subject(USER, TENANT, frozenset({Grant(Role.SYSTEM_ADMIN)}), LicenseState.ACTIVE)
USERS = Resource("user", TENANT)
PARITY = "package mansati_parity\n\nresults := [r | some c in input.cases; r := data.mansati.authz.result with input as c]\n"  # noqa: E501
CRITERION = Scope(ScopeKind.CRITERION, "1.2")
DEPT = "11111111-1111-1111-1111-111111111111"
DEPARTMENT = Scope(ScopeKind.DEPARTMENT, DEPT)  # Q-180 (T-102a)
PARENT, ELSEWHERE = "22222222-2222-2222-2222-222222222222", "33333333-3333-3333-3333-333333333333"
# المعيار والمسار: كل معيار بلا مسار، ثم كل مسار بلا معيار (المصفوفة تبقى بحجم معقول).
PLACES = [(c, None, None) for c in (None, "1.2", "9.9")] + [
    (None, p, None) for p in ((DEPT,), (PARENT, DEPT), (ELSEWHERE,))
] + [(None, None, r) for r in ("owner", "member", "task_owner")]  # T-420  # fmt: skip
GRANT_SETS = [frozenset()] + [
    frozenset({Grant(r, s)}) for r in Role for s in (TENANT_SCOPE, CRITERION, DEPARTMENT)
]
GRANT_SETS.append(frozenset({Grant(Role.REVIEWER, DEPARTMENT), Grant(Role.CRITERION_OWNER)}))
GRANT_SETS.append(frozenset({Grant(Role.REVIEWER, CRITERION), Grant(Role.CRITERION_OWNER)}))
GRANT_SETS.append(frozenset(Grant(r) for r in Role))
GRANT_SETS += [frozenset({Grant(r, DEPARTMENT, True)}) for r in Role]  # Q-298 (T-101-cont3)


def _http(method: str, path: str, body: Any = None) -> Any:
    data = (
        None if body is None else (body if isinstance(body, bytes) else json.dumps(body).encode())
    )
    request = urllib.request.Request(URL + path, data=data, method=method)  # noqa: S310 - اختبار محلي
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
        raw = response.read()
    return json.loads(raw) if raw else {}


def _engine(**overrides: Any) -> OpaEngine:
    """مهلة الاختبار لا مهلة الإنتاج (Q-193): هنا يُختبر القرار، والمهلة لها اختبارها الحتمي."""
    base = OpaSettings.from_env({"MANSATI_OPA_URL": URL})
    wide = {"decision_timeout_seconds": DEFAULT_TEST_OPA_DECISION_TIMEOUT_MS / 1000}
    return OpaEngine(OpaSettings(**{**base.__dict__, **wide, **overrides}))


@pytest.fixture
def use():
    saved = az._engine
    yield configure_engine
    configure_engine(saved)


@pytest.fixture(scope="module")
def loaded() -> OpaEngine:
    engine = _engine()
    engine.decide(az._input(ADMIN, "user.read", USERS, {}))
    _http("PUT", "/v1/policies/mansati_parity.rego", PARITY.encode())
    return engine


@pytest.mark.parametrize(
    ("grants", "state"), list(itertools.product(GRANT_SETS, [*LicenseState, None]))
)
def test_rego_equals_the_python_decision_over_the_full_matrix(loaded, grants, state):
    cases = []
    for subject in (Subject(USER, TENANT, grants, state), Subject.for_system(TENANT, state)):
        for action in [*sorted(ACTIONS), "user.delete_everything"]:
            for tenant, (criterion, path, role) in itertools.product((TENANT, OTHER), PLACES):
                for context in (None, {"submitted_by": USER}, {"submitted_by": uuid.uuid4()}):
                    resource = Resource("r", tenant, "1", criterion, path, role)
                    cases.append((subject, action, resource, context))
    inputs = [az._input(s, a, r, c or {}) for s, a, r, c in cases]
    results = _http("POST", "/v1/data/mansati_parity/results", {"input": {"cases": inputs}})
    assert len(results["result"]) == len(cases)
    for (subject, action, resource, context), result in zip(cases, results["result"], strict=True):
        assert result["revision"] == loaded.loaded_revision
        expected = legacy_authorize(subject, action, resource, context)
        assert az._decision(result, action)[0] == expected, (action, resource, context)


def test_authorize_through_real_opa(use, loaded):
    use(loaded)
    assert authorize(ADMIN, "user.read", USERS).allowed
    assert not authorize(ADMIN, "evidence.approve", USERS).allowed


def _code(decision: az.Decision) -> str:
    assert not decision.allowed and decision.license_state is None
    return next(c for c, reason in az.FAILURE_REASONS.items() if reason == decision.reason)


def test_unreachable_opa_denies(use):  # مهلة واسعة: Windows يعيد محاولة الاتصال المرفوض
    use(OpaEngine(OpaSettings("http://127.0.0.1:1", 0.25, 10.0, 65536)))
    assert _code(authorize(ADMIN, "user.read", USERS)) == "policy_unavailable"


def test_an_opa_that_does_not_answer_in_time_denies(use, silent_opa_url):
    # مهلة 1e-6 على OPA محلي سريع كانت تتوقف على التوقيت (T-018d)؛ الخادم الصامت حتمي.
    use(OpaEngine(OpaSettings(silent_opa_url, 0.2, 0.2, 65536)))
    assert _code(authorize(ADMIN, "user.read", USERS)) == "policy_timeout"


def test_opa_restarted_without_policies_is_reloaded(use, loaded):
    use(loaded)
    for rel in reversed(list(load_bundle().modules)):
        _http("DELETE", f"/v1/policies/{rel}")
    assert authorize(ADMIN, "user.read", USERS).allowed  # غير معرّف ← إعادة تحميل ← قرار


def test_tables_of_another_version_in_opa_are_denied_then_restored(use):
    engine = _engine()
    use(engine)
    assert authorize(ADMIN, "user.read", USERS).allowed
    _http("PUT", f"{DATA_PATH}/revision", b'"0.9.0"')
    assert _code(authorize(ADMIN, "user.read", USERS)) == "policy_version_mismatch"
    fresh = _engine()  # عملية جديدة ترفع حزمتها المتحقق منها
    use(fresh)
    assert authorize(ADMIN, "user.read", USERS).allowed
