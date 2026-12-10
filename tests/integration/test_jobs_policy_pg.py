"""T-018d على PostgreSQL: الطابور ونقطة القرار بلا اعتماد على ترتيب الاختبارات.

- **حارس الترتيب:** تُستورد وحدات اختبار T-018 هنا أولاً، ويترك اختبارٌ محركاً معطوباً عمداً بلا
  إعادة، ثم تجري حالة ``expired`` من ``test_jobs_licence_pg`` كما هي. ``tests/conftest.py`` يثبّت
  محرك الجلسة قبل كل اختبار، فلا يرث اختبار محركاً تركه غيره.
- **فشل مغلق في الطابور:** تعذّر القرار (OPA متوقف) لا يصير "لا مهمة": المهمة ``deferred`` بخطأ
  ``policy_denied`` بلا محاولة محتسبة ولا أثر، وموعد الجدول لا يُستهلك.
"""

from __future__ import annotations

import importlib
from datetime import timedelta
from typing import Any

import pytest

from app.audit.jobs import JOB_CLASSES, fire_due
from app.commercial.api import LicenseState
from app.policy import authorize as az
from app.policy.opa import PolicyFailure
from tests.integration.test_jobs_licence_pg import _drain, _enqueue_each, classes_registry
from tests.integration.test_jobs_pg import (  # noqa: F401 - تجهيزات الوحدة
    SETTINGS,
    T0,
    TENANT_A,
    Clock,
    create_schedule,
    effects,
    effects_table,
    empty_queue,
    jobs,
)
from tests.licensing_helpers import StaticLicence
from tests.policy_reference import ReferenceEngine

T018_TEST_MODULES = (
    "tests.policy_reference",
    "tests.unit.test_policy_opa",
    "tests.unit.test_policy_bundle",
    "tests.integration.test_policy_opa",
    "tests.integration.test_policy_pg",
)


class OpaDown:
    def decide(self, document: Any) -> Any:
        raise PolicyFailure("policy_unavailable")


def test_1_importing_t018_modules_and_leaking_an_engine():
    for name in T018_TEST_MODULES:
        importlib.import_module(name)
    az.configure_engine(OpaDown())  # تسرّب متعمد: لا إعادة هنا


def test_2_jobs_licence_is_unaffected_by_what_ran_before(database):
    assert not isinstance(az._engine, OpaDown)  # محرك الجلسة أُعيد تثبيته
    registry, clock = classes_registry(), Clock()
    _enqueue_each(database, registry)
    outcomes = _drain(database, registry, StaticLicence(LicenseState.EXPIRED), clock)
    assert sorted(outcomes) == ["deferred", "succeeded", "succeeded", "succeeded"]


def test_policy_engine_failure_defers_every_job_and_never_skips_it(database):
    registry, clock = classes_registry(), Clock()
    _enqueue_each(database, registry)
    az.configure_engine(OpaDown())
    assert _drain(database, registry, StaticLicence(), clock) == ["deferred"] * len(JOB_CLASSES)
    assert effects(database) == []
    rows = jobs(database, "status", "attempts", "last_error", "run_at")
    deferred_to = T0 + timedelta(seconds=SETTINGS.license_deferral_seconds)
    assert set(rows) == {("queued", 0, "policy_denied", deferred_to)}
    az.configure_engine(ReferenceEngine())  # OPA عاد
    clock.advance(seconds=SETTINGS.license_deferral_seconds)
    assert _drain(database, registry, StaticLicence(), clock) == ["succeeded"] * len(JOB_CLASSES)


def test_schedule_slot_is_kept_while_policy_cannot_decide(database):
    registry = classes_registry()
    with database.app_conn() as conn:
        create_schedule(conn, registry, TENANT_A, name="read", job_type="test.read",
                        payload={"value": 1}, now=T0, interval_seconds=60)  # fmt: skip
    due = T0 + timedelta(minutes=1)
    az.configure_engine(OpaDown())
    with database.app_conn() as conn:
        assert fire_due(conn, registry, SETTINGS, now=due, licensing=StaticLicence()) == 0
    with database.owner_conn() as conn:
        kept = conn.execute("SELECT next_run_at FROM audit.job_schedules").fetchone()[0]
    assert kept == due  # لم يُستهلك الموعد
    az.configure_engine(ReferenceEngine())
    with database.app_conn() as conn:
        assert fire_due(conn, registry, SETTINGS, now=due, licensing=StaticLicence()) == 1


@pytest.mark.parametrize("state", [LicenseState.EXPIRED])
def test_a_licence_denial_still_records_its_state(database, state):
    registry, clock = classes_registry(), Clock()
    _enqueue_each(database, registry)
    _drain(database, registry, StaticLicence(state), clock)
    errors = {r[1] for r in jobs(database, "job_type", "last_error") if r[0] == "test.other"}
    assert errors == {f"license_{state.value}"}
