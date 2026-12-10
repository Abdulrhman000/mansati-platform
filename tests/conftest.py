"""إعداد مشترك لكل الاختبارات: محرك قرار ``authorize()`` (T-018a).

- المحرك يُثبَّت قبل كل اختبار (``policy_engine``)، فالقرار لا يتوقف على ترتيب الاختبارات.
- افتراضياً ``ReferenceEngine`` (مرآة Rego في Python): الـ CI الحالي بلا خدمة OPA.
- ``MANSATI_TEST_POLICY_ENGINE=opa`` مع ``MANSATI_TEST_OPA_URL``: الحزمة كلها على OPA حقيقي.
  إن ضُبط وتعذر OPA تفشل الاختبارات (لا تخطٍّ صامت)، كما في PostgreSQL.
- سجل القرارات (T-018f) يُحقن مخزناً جديداً لكل اختبار دون شرط العقد (``decision_log`` يعيده)،
  فلا يتوقف اختبار على ما سجّله غيره، ولا على دمج عقد ``policy-decision``.
- **مهلة قرار الاختبار (Q-193):** في وضع ``opa`` وحده مهلة القرار
  ``MANSATI_TEST_OPA_DECISION_TIMEOUT_MS`` (افتراضياً 5000): إعادة توجيه منافذ Docker Desktop على
  Windows تؤخر نحو ثلث الطلبات ≈1 ث، فترفض مهلة الإنتاج (250 مللي ث) القرار ``policy_timeout`` رفضاً
  مغلقاً صحيحاً لا منطقياً. الإعداد الإنتاجي في ``config/defaults.toml`` لا يتغير؛ قياسه في T-308.
- اختبارات التكافؤ (``tests/unit/test_policy_opa_parity.py``) تطلب OPA بـ ``MANSATI_TEST_OPA_URL``
  وحده، وتُتخطى بسبب صريح إن لم يُضبط.
"""

from __future__ import annotations

import dataclasses
import os
import socket
from collections.abc import Iterator

import pytest

from app.policy import decision_log as policy_log
from app.policy.authorize import configure_engine
from app.policy.opa import OpaEngine, OpaSettings, PolicyEngine
from tests.policy_reference import ReferenceEngine

TEST_OPA_TIMEOUT_ENV = "MANSATI_TEST_OPA_DECISION_TIMEOUT_MS"
DEFAULT_TEST_OPA_DECISION_TIMEOUT_MS = 5000.0


def opa_test_settings(url: str, env: dict[str, str] | None = None) -> OpaSettings:
    """إعدادات OPA الإنتاجية، ومهلة القرار للاختبار في وضع ``opa`` وحده (Q-193)."""
    env = dict(os.environ) if env is None else env
    settings = OpaSettings.from_env({"MANSATI_OPA_URL": url})
    if env.get("MANSATI_TEST_POLICY_ENGINE") != "opa":
        return settings
    raw = env.get(TEST_OPA_TIMEOUT_ENV, "")
    try:
        millis = float(raw) if raw else DEFAULT_TEST_OPA_DECISION_TIMEOUT_MS
    except ValueError:
        millis = -1.0
    if not 0 < millis <= 60_000:
        pytest.fail(f"{TEST_OPA_TIMEOUT_ENV} يجب أن يكون بين 1 و 60000 مللي ثانية")
    return dataclasses.replace(settings, decision_timeout_seconds=millis / 1000)


def opa_engine_from_test_env() -> OpaEngine | None:
    url = os.environ.get("MANSATI_TEST_OPA_URL", "")
    if not url:
        return None
    return OpaEngine(opa_test_settings(url))


@pytest.fixture(scope="session", autouse=True)
def session_policy_engine() -> Iterator[PolicyEngine]:
    engine: PolicyEngine | None = None
    if os.environ.get("MANSATI_TEST_POLICY_ENGINE") == "opa":
        engine = opa_engine_from_test_env()
        if engine is None:
            pytest.fail("MANSATI_TEST_POLICY_ENGINE=opa يتطلب MANSATI_TEST_OPA_URL")
    chosen = engine or ReferenceEngine()
    configure_engine(chosen)  # لتجهيزات الجلسة والوحدة أيضاً، قبل أي اختبار
    yield chosen
    configure_engine(None)


@pytest.fixture(autouse=True)
def policy_engine(session_policy_engine: PolicyEngine) -> Iterator[None]:
    """محرك الجلسة يُثبَّت قبل كل اختبار ويُعاد بعده (T-018d): لا اختبار يرث محركاً تركه غيره،
    فلا يتوقف القرار على ترتيب التشغيل."""
    configure_engine(session_policy_engine)
    yield
    configure_engine(session_policy_engine)


@pytest.fixture
def silent_opa_url() -> Iterator[str]:
    """عنوان يقبل الاتصال ولا يرد أبداً: مهلة حتمية لا تتوقف على سرعة OPA أو الجهاز (T-018d)."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen(8)
        yield f"http://127.0.0.1:{listener.getsockname()[1]}"


@pytest.fixture(autouse=True)
def decision_log() -> Iterator[policy_log.DecisionLog]:
    """مخزن سجل القرارات لهذا الاختبار وحده (سعة واسعة: لا امتلاء إلا في اختباره)."""
    log = policy_log.DecisionLog(capacity=1_000_000)
    policy_log.configure(log)
    yield log
    policy_log.configure(log)
