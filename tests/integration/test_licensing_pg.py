"""T-007c على PostgreSQL حقيقي: التثبيت والتجديد الحي، وانتقالات الحالة بساعة محقونة وتدقيقها،
ومنع إرجاع الساعة، والربط بالتثبيت والمستأجر (C11، DS-12.R001، DS-12.R002)."""

from __future__ import annotations

import uuid
from datetime import timedelta

import psycopg
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.audit.api import Actor, check_chain
from app.commercial.api import (
    LicenseDenied,
    LicenseInvalid,
    LicenseService,
    LicenseState,
    Operation,
)
from app.commercial.licensing.signing import TrustedKeys, sign
from app.commercial.licensing.state import LicensingSettings
from tests.integration.test_auth_pg import _org
from tests.licensing_helpers import T0, dev_trust, payload, write_production_key

KEY = Ed25519PrivateKey.generate()
SETTINGS = LicensingSettings(
    grace_period_days=14,
    clock_rollback_tolerance=timedelta(seconds=300),
    cache_ttl=timedelta(seconds=5),
)
DAY = timedelta(days=1)
ADMIN_ACTOR = Actor(type="user", id="tester")


class Clock:
    def __init__(self) -> None:
        self.now = T0 + DAY

    def __call__(self):
        return self.now

    def advance(self, delta: timedelta) -> None:
        self.now += delta


@pytest.fixture(scope="module")
def orgs(database):
    return _org(database, "lic-a"), _org(database, "lic-b")


@pytest.fixture
def installation(database) -> uuid.UUID:
    """تثبيت جديد لكل اختبار (بدور المالك): last_seen_at لا يتراجع، فلا يُعاد استعماله."""
    with database.owner_conn() as conn, conn.transaction():
        conn.execute("DELETE FROM commercial.licenses")
        conn.execute("DELETE FROM commercial.installation")
        return conn.execute(
            "INSERT INTO commercial.installation DEFAULT VALUES RETURNING installation_id"
        ).fetchone()[0]


@pytest.fixture
def clock():
    return Clock()


def _service(database, clock, trust=None) -> LicenseService:
    return LicenseService(database.app, trust or dev_trust(KEY), SETTINGS, clock)


def _token(org, installation, **kw):
    return sign(KEY, payload(org.id, installation, **kw))


def _events(database, org, action=None):
    with database.app_scope(org.id) as conn:
        rows = conn.execute(
            "SELECT action, outcome, details FROM audit.events "
            "WHERE resource->>'type' = 'license' ORDER BY seq"
        ).fetchall()
    return [r for r in rows if action is None or r[0] == action]


def test_privileges_keep_installation_forward_only(database, installation):
    with database.app_conn() as conn:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("UPDATE commercial.installation SET installation_id = gen_random_uuid()")
        conn.execute("UPDATE commercial.installation SET last_seen_at = %s", (T0,))
        with pytest.raises(psycopg.errors.RaiseException):
            conn.execute("UPDATE commercial.installation SET last_seen_at = %s", (T0 - DAY,))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("DELETE FROM commercial.licenses")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("UPDATE commercial.licenses SET token = 'x'")


def test_no_license_means_no_boot_and_nothing_allowed(database, orgs, installation, clock):
    service = _service(database, clock)
    with pytest.raises(LicenseInvalid) as exc:
        service.ensure_bootable()
    assert exc.value.code == "missing"
    assert not service.check(Operation.READ, orgs[0].id).allowed
    assert service.check(Operation.LICENSE_RENEW, orgs[0].id).allowed


def test_install_activates_audits_and_binds_the_tenant(database, orgs, installation, clock):
    a, b = orgs
    service = _service(database, clock)
    status = service.install(_token(a, installation), ADMIN_ACTOR, a.id)
    assert status.state is LicenseState.ACTIVE
    assert service.ensure_bootable().state is LicenseState.ACTIVE
    assert service.installation_id() == installation
    service.require(Operation.TASK_START, a.id)
    with pytest.raises(LicenseDenied):
        service.require(Operation.READ, b.id)
    action, outcome, details = _events(database, a)[-1]
    assert (action, outcome, details["event"]) == ("license.validated", "success", "installed")
    assert details["license_id"] == str(status.claims.license_id)
    with database.app_scope(a.id) as conn:
        assert check_chain(conn, a.id).intact


def test_transitions_follow_the_clock_and_are_audited_once(database, orgs, installation, clock):
    a, _ = orgs
    first, second = _service(database, clock), _service(database, clock)
    first.install(_token(a, installation, valid_until=T0 + 30 * DAY), ADMIN_ACTOR, a.id)
    before = len(_events(database, a))

    clock.advance(30 * DAY)  # T0 + 31 يوماً: بعد الانتهاء، داخل السماح
    for service in (first, second):
        assert service.status().state is LicenseState.GRACE
        assert service.check(Operation.AGENT_ACTIVATE, a.id).allowed
    clock.advance(14 * DAY)  # بعد السماح
    for service in (first, second):
        assert service.status().state is LicenseState.EXPIRED
        assert service.check(Operation.EXPORT, a.id).allowed
        assert service.check(Operation.AUDIT, a.id).allowed
        decision = service.check(Operation.TASK_START, a.id)
        assert not decision.allowed and decision.state is LicenseState.EXPIRED

    new = _events(database, a)[before:]
    assert [(e[0], e[2]["state"]) for e in new] == [
        ("license.expired", "grace"),
        ("license.expired", "expired"),
    ]
    assert new[1][2]["previous_state"] == "grace"


def test_status_is_cached_for_the_configured_seconds(database, orgs, installation, clock):
    a, _ = orgs
    service = _service(database, clock)
    service.install(_token(a, installation), ADMIN_ACTOR, a.id)
    cached = service.status()
    with database.owner_conn() as conn:
        conn.execute("DELETE FROM commercial.licenses")
    clock.advance(timedelta(seconds=4))
    assert service.status() is cached
    clock.advance(timedelta(seconds=1))
    assert service.status().state is LicenseState.INVALID


def test_clock_rollback_stops_new_work_until_corrected(database, orgs, installation, clock):
    a, _ = orgs
    service = _service(database, clock)
    service.install(_token(a, installation), ADMIN_ACTOR, a.id)
    clock.advance(10 * DAY)
    service.status()
    clock.advance(-2 * DAY)
    rolled = service.status()
    assert rolled.state is LicenseState.CLOCK_ROLLBACK
    assert not service.check(Operation.TASK_START, a.id).allowed
    assert service.check(Operation.READ, a.id).allowed
    with database.app_conn() as conn:
        seen = conn.execute("SELECT last_seen_at FROM commercial.installation").fetchone()[0]
    assert seen == T0 + 11 * DAY  # لم يتراجع
    event = _events(database, a, "license.clock_rollback")[-1][2]
    assert event["last_seen_at"] == seen.isoformat() and event["previous_state"] == "active"
    clock.advance(2 * DAY)
    assert service.status().state is LicenseState.ACTIVE
    assert _events(database, a)[-1][0] == "license.validated"


def test_live_renewal_reaches_other_processes_without_restart(database, orgs, installation, clock):
    a, _ = orgs
    api, worker = _service(database, clock), _service(database, clock)
    api.install(_token(a, installation, valid_until=T0 + 30 * DAY), ADMIN_ACTOR, a.id)
    clock.advance(60 * DAY)
    assert worker.status().state is LicenseState.EXPIRED
    renewal = _token(a, installation, valid_until=T0 + 400 * DAY, issued_at=T0 + 60 * DAY)
    assert api.install(renewal, ADMIN_ACTOR, a.id).state is LicenseState.ACTIVE
    assert api.status().state is LicenseState.ACTIVE
    clock.advance(SETTINGS.cache_ttl)
    assert worker.check(Operation.TASK_START, a.id).allowed


@pytest.mark.parametrize(
    "case",
    ["tampered", "wrong_key", "wrong_installation", "wrong_tenant", "older", "not_yet_valid"],
)
def test_rejected_install_keeps_the_current_license(database, orgs, installation, clock, case):
    a, b = orgs
    service = _service(database, clock)
    current = service.install(_token(a, installation, issued_at=T0 + DAY), ADMIN_ACTOR, a.id)
    bad = {
        "tampered": lambda: _token(a, installation)[:-4] + "AAAA",
        "wrong_key": lambda: sign(Ed25519PrivateKey.generate(), payload(a.id, installation)),
        "wrong_installation": lambda: _token(a, uuid.uuid4()),
        "wrong_tenant": lambda: _token(b, installation),
        "older": lambda: _token(a, installation),
        "not_yet_valid": lambda: _token(a, installation, valid_from=T0 + 10 * DAY),
    }[case]()
    with pytest.raises(LicenseInvalid) as exc:
        service.install(bad, ADMIN_ACTOR, a.id)
    expected = {
        "tampered": "bad_signature",
        "wrong_key": "unknown_key",
        "older": "older_license",
    }.get(case, case)
    assert exc.value.code == expected
    assert service.status().claims.license_id == current.claims.license_id
    action, outcome, details = _events(database, a)[-1]
    assert (action, outcome, details["reason"]) == ("license.validated", "failure", expected)


def test_production_refuses_a_development_license(database, orgs, installation, clock, tmp_path):
    a, _ = orgs
    path = write_production_key(Ed25519PrivateKey.generate(), tmp_path / "prod.pem")
    service = _service(database, clock, TrustedKeys.load("production", path))
    with pytest.raises(LicenseInvalid) as exc:
        service.install(_token(a, installation), ADMIN_ACTOR, a.id)
    assert exc.value.code == "unknown_key"


def test_from_env_builds_the_service(database, monkeypatch):
    env = {
        "MANSATI_ENVIRONMENT": "test",
        "MANSATI_DB_HOST": database.app.host,
        "MANSATI_DB_PORT": str(database.app.port),
        "MANSATI_DB_NAME": database.app.dbname,
        "MANSATI_DB_APP_USER": database.app.user,
        "MANSATI_DB_APP_PASSWORD": database.app.password,
        "MANSATI_DB_CONNECT_TIMEOUT_SECONDS": "5",
    }
    assert isinstance(LicenseService.from_env(env), LicenseService)
