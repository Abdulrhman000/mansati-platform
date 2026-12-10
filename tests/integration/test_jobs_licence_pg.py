"""T-014-cont على PostgreSQL حقيقي: فئات أنواع المهام والرخصة (C11، C13، Q-71، Q-59).

عند ``expired`` و ``clock_rollback`` تُدرج وتُنفذ ``read`` و ``export`` و ``retention`` وحدها؛
``other`` تُتخطى مواعيدها ولا تُلحق، والمحجوزة منها تعود إلى الطابور بلا احتساب محاولة.
``invalid`` لا شيء.
"""

from __future__ import annotations

from datetime import timedelta

import pytest

from app.audit.jobs import JOB_CLASSES, JobRunner, Registry, enqueue
from app.commercial.api import LicenseState
from tests.integration.test_jobs_pg import (  # noqa: F401 - تجهيزات الوحدة
    SETTINGS,
    T0,
    TENANT_A,
    Clock,
    Echo,
    create_schedule,
    effects,
    effects_table,
    empty_queue,
    fire_due,
    jobs,
    record,
)
from tests.licensing_helpers import StaticLicence

ALLOWED_WHEN_EXPIRED = {"read", "export", "retention"}


def classes_registry() -> Registry:
    registry = Registry()
    for job_class in JOB_CLASSES:
        registry.register(f"test.{job_class}", Echo, record, job_class=job_class)
    return registry


def _enqueue_each(database, registry):
    with database.app_conn() as conn:
        for index, job_class in enumerate(JOB_CLASSES):
            enqueue(conn, registry, SETTINGS, TENANT_A, f"test.{job_class}", {"value": index},
                    now=T0)  # fmt: skip


def _drain(database, registry, licence, clock):
    runner = JobRunner(registry, SETTINGS, worker_id="lic", licensing=licence, clock=clock)
    outcomes = []
    with database.app_conn() as conn:
        while (result := runner.run_once(conn)) is not None:
            outcomes.append(result.outcome)
    return outcomes


def test_default_job_class_is_other_and_unknown_class_is_refused():
    registry = Registry()
    assert registry.register("test.plain", Echo, record).job_class == "other"
    with pytest.raises(ValueError, match="فئة"):
        registry.register("test.bad", Echo, record, job_class="admin")


@pytest.mark.parametrize("state", [LicenseState.EXPIRED, LicenseState.CLOCK_ROLLBACK])
def test_expired_runs_read_export_retention_and_defers_other(database, state):
    registry, clock = classes_registry(), Clock()
    _enqueue_each(database, registry)
    outcomes = _drain(database, registry, StaticLicence(state), clock)
    assert sorted(outcomes) == ["deferred", "succeeded", "succeeded", "succeeded"]
    ran = {JOB_CLASSES[row[2]] for row in effects(database)}
    assert ran == ALLOWED_WHEN_EXPIRED
    rows = jobs(database, "job_type", "status", "attempts", "run_at", "last_error")
    other = next(r for r in rows if r[0] == "test.other")
    assert other[1:] == ("queued", 0, T0 + timedelta(seconds=SETTINGS.license_deferral_seconds),
                         f"license_{state.value}")  # fmt: skip
    other_id = next(r[1] for r in jobs(database, "job_type", "id") if r[0] == "test.other")
    with database.owner_conn() as conn:  # التأجيل ليس فشلاً: لا dead ولا حدث
        assert conn.execute("SELECT count(*) FROM audit.events WHERE resource->>'id' = %s",
                            (str(other_id),)).fetchone()[0] == 0  # fmt: skip
    clock.advance(seconds=SETTINGS.license_deferral_seconds)  # جُدِّدت الرخصة
    assert _drain(database, registry, StaticLicence(), clock) == ["succeeded"]
    assert len(effects(database)) == 4  # كل مهمة مرة واحدة
    assert set(jobs(database, "status", "attempts")) == {("succeeded", 1)}  # التأجيل لم يُحتسب


def test_invalid_licence_defers_every_class(database):
    registry, clock = classes_registry(), Clock()
    _enqueue_each(database, registry)
    assert (
        _drain(database, registry, StaticLicence(LicenseState.INVALID), clock) == ["deferred"] * 4
    )
    assert effects(database) == []


@pytest.mark.parametrize("state", [LicenseState.ACTIVE, LicenseState.GRACE])
def test_open_licence_runs_every_class(database, state):
    registry = classes_registry()
    _enqueue_each(database, registry)
    assert _drain(database, registry, StaticLicence(state), Clock()) == ["succeeded"] * 4


def test_fire_due_skips_other_schedules_while_expired_without_catchup(database):
    registry = classes_registry()
    with database.app_conn() as conn:
        for job_class in JOB_CLASSES:
            create_schedule(conn, registry, TENANT_A, name=job_class, job_type=f"test.{job_class}",
                            payload={"value": 1}, now=T0, interval_seconds=60,
                            catchup="all")  # fmt: skip
    expired = StaticLicence(LicenseState.EXPIRED)
    with database.app_conn() as conn:
        created = fire_due(conn, registry, SETTINGS, now=T0 + timedelta(minutes=3),
                           licensing=expired)  # fmt: skip
    assert created == 3 * 3  # ثلاث فئات × ثلاثة مواعيد فائتة
    assert {r[0] for r in jobs(database, "job_type")} == {f"test.{c}" for c in ALLOWED_WHEN_EXPIRED}
    with database.owner_conn() as conn:
        next_other = conn.execute(
            "SELECT next_run_at FROM audit.job_schedules WHERE name = 'other'"
        ).fetchone()[0]
    assert next_other == T0 + timedelta(minutes=4)  # تقدّم الموعد بلا إدراج
    with database.app_conn() as conn:  # بعد التجديد: الموعد التالي وحده، لا لحاق بما فات
        assert fire_due(conn, registry, SETTINGS, now=T0 + timedelta(minutes=4),
                        licensing=StaticLicence()) == 4  # fmt: skip
    other = [r for r in jobs(database, "job_type", "run_at") if r[0] == "test.other"]
    assert other == [("test.other", T0 + timedelta(minutes=4))]
