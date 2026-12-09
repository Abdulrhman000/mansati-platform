"""T-007b: الحالات الأربع وحدودها بساعة محقونة، والإنفاذ المتدرج (C11، DS-12.R001، DS-12.R002)."""

from __future__ import annotations

import base64
from datetime import timedelta
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.commercial.licensing.claims import parse_claims
from app.commercial.licensing.state import (
    ENFORCEMENT,
    READ_ONLY,
    LicenseState,
    LicensingSettings,
    Operation,
    evaluate,
)
from app.shared.config import load_defaults
from tests.licensing_helpers import T0, payload

KEY = Ed25519PrivateKey.generate()
TENANT, INSTALL = uuid4(), uuid4()
DAY = timedelta(days=1)


def _claims(**kw):
    return parse_claims(payload(TENANT, INSTALL, **kw))


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


SETTINGS = LicensingSettings(
    grace_period_days=14,
    clock_rollback_tolerance=timedelta(seconds=300),
    cache_ttl=timedelta(seconds=5),
)


# --- الحالات والانتقالات بساعة محقونة ---


def test_defaults_come_from_config():
    settings = LicensingSettings.from_defaults()
    assert settings.grace_period_days == load_defaults()["licensing.grace_period_days"].value
    assert settings.cache_ttl == timedelta(seconds=5)


@pytest.mark.parametrize(
    ("offset", "expected"),
    [
        (-timedelta(seconds=1), LicenseState.INVALID),  # قبل valid_from
        (timedelta(0), LicenseState.ACTIVE),
        (365 * DAY - timedelta(microseconds=1), LicenseState.ACTIVE),
        (365 * DAY, LicenseState.GRACE),  # حد الانتهاء
        (379 * DAY - timedelta(microseconds=1), LicenseState.GRACE),
        (379 * DAY, LicenseState.EXPIRED),  # حد نهاية السماح (14 يوماً)
        (5000 * DAY, LicenseState.EXPIRED),
    ],
)
def test_state_boundaries(offset, expected):
    status = evaluate(_claims(), T0 + offset, None, SETTINGS)
    assert status.state is expected
    if expected is LicenseState.INVALID:
        assert status.reason == "not_yet_valid"


def test_license_grace_overrides_the_default():
    claims = _claims(grace_period_days=0)
    assert evaluate(claims, T0 + 365 * DAY, None, SETTINGS).state is LicenseState.EXPIRED
    claims = _claims(grace_period_days=30)
    assert evaluate(claims, T0 + 390 * DAY, None, SETTINGS).state is LicenseState.GRACE


def test_clock_rollback_beyond_tolerance_and_recovery():
    claims, last_seen = _claims(), T0 + 100 * DAY
    within = last_seen - timedelta(seconds=300)
    assert evaluate(claims, within, last_seen, SETTINGS).state is LicenseState.ACTIVE
    beyond = within - timedelta(seconds=1)
    rolled = evaluate(claims, beyond, last_seen, SETTINGS)
    assert rolled.state is LicenseState.CLOCK_ROLLBACK and rolled.warning
    assert evaluate(claims, last_seen, last_seen, SETTINGS).state is LicenseState.ACTIVE


def test_rollback_wins_over_expiry():
    """إرجاع الساعة لا يعيد رخصة منتهية إلى السريان."""
    claims, last_seen = _claims(), T0 + 400 * DAY
    assert evaluate(claims, T0 + 10 * DAY, last_seen, SETTINGS).state is LicenseState.CLOCK_ROLLBACK


def test_warning_only_outside_active():
    claims = _claims()
    assert not evaluate(claims, T0, None, SETTINGS).warning
    assert evaluate(claims, T0 + 366 * DAY, None, SETTINGS).warning


# --- الإنفاذ المتدرج ---

WORK = frozenset(Operation) - READ_ONLY


@pytest.mark.parametrize("state", [LicenseState.ACTIVE, LicenseState.GRACE])
def test_full_capacity_states_permit_everything(state):
    assert ENFORCEMENT[state] == frozenset(Operation)


@pytest.mark.parametrize("state", [LicenseState.EXPIRED, LicenseState.CLOCK_ROLLBACK])
def test_degraded_states_keep_read_audit_export_and_renewal(state):
    allowed = ENFORCEMENT[state]
    assert {Operation.READ, Operation.AUDIT, Operation.EXPORT, Operation.LICENSE_RENEW} <= allowed
    assert not allowed & WORK
    assert Operation.WORKSPACE_CREATE in WORK and Operation.AGENT_ACTIVATE in WORK


def test_invalid_permits_only_renewal():
    assert ENFORCEMENT[LicenseState.INVALID] == {Operation.LICENSE_RENEW}


def test_every_state_has_an_enforcement_rule():
    assert set(ENFORCEMENT) == set(LicenseState)
