"""إعداد مشترك لكل الاختبارات: محرك قرار ``authorize()`` (T-018a).

- افتراضياً ``ReferenceEngine`` (مرآة Rego في Python): الـ CI الحالي بلا خدمة OPA.
- ``MANSATI_TEST_POLICY_ENGINE=opa`` مع ``MANSATI_TEST_OPA_URL``: الحزمة كلها على OPA حقيقي.
  إن ضُبط وتعذر OPA تفشل الاختبارات (لا تخطٍّ صامت)، كما في PostgreSQL.
- اختبارات التكافؤ (``tests/unit/test_policy_opa_parity.py``) تطلب OPA بـ ``MANSATI_TEST_OPA_URL``
  وحده، وتُتخطى بسبب صريح إن لم يُضبط.
"""

from __future__ import annotations

import os
from collections.abc import Iterator

import pytest

from app.policy.authorize import configure_engine
from app.policy.opa import OpaEngine, OpaSettings
from tests.policy_reference import ReferenceEngine


def opa_engine_from_test_env() -> OpaEngine | None:
    url = os.environ.get("MANSATI_TEST_OPA_URL", "")
    if not url:
        return None
    return OpaEngine(OpaSettings.from_env({"MANSATI_OPA_URL": url}))


@pytest.fixture(scope="session", autouse=True)
def policy_engine() -> Iterator[None]:
    engine = None
    if os.environ.get("MANSATI_TEST_POLICY_ENGINE") == "opa":
        engine = opa_engine_from_test_env()
        if engine is None:
            pytest.fail("MANSATI_TEST_POLICY_ENGINE=opa يتطلب MANSATI_TEST_OPA_URL")
    configure_engine(engine or ReferenceEngine())
    yield
    configure_engine(None)
