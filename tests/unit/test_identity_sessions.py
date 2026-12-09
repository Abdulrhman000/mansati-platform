"""T-006b: TOTP، ورموز الاسترداد، والقفل التصاعدي، وصلاحية الجلسة (حتمية، بلا قاعدة)."""

import uuid
from datetime import UTC, datetime, timedelta

import pyotp
import pytest

from app.identity import mfa, sessions
from app.identity.settings import identity_settings
from app.shared.config import load_defaults

SETTINGS = identity_settings()
T0 = datetime(2026, 12, 9, 10, 0, 0, tzinfo=UTC)


def test_settings_come_from_config_with_sources():
    defaults = load_defaults()
    assert SETTINGS.idle_timeout == timedelta(minutes=30)
    assert SETTINGS.absolute_lifetime == timedelta(hours=8)
    assert SETTINGS.lockout_threshold == 5
    assert (SETTINGS.totp_digits, SETTINGS.totp_period) == (6, 30)
    for key in ("totp.period", "totp.digits", "totp.valid_window"):
        assert "RFC" in defaults[f"identity.{key}"].source


def test_lock_delay_doubles_from_the_threshold_up_to_the_cap():
    delays = [SETTINGS.lock_delay(n) for n in range(1, 14)]
    assert delays[:4] == [None] * 4
    assert delays[4:8] == [timedelta(seconds=s) for s in (60, 120, 240, 480)]
    assert delays[-1] == SETTINGS.lockout_max_delay
    assert SETTINGS.lock_delay(10_000) == SETTINGS.lockout_max_delay


def test_totp_matches_rfc_6238_codes_within_the_window():
    secret = mfa.new_secret()
    assert len(secret) == 32
    code = pyotp.TOTP(secret).at(T0)
    step = pyotp.TOTP(secret).timecode(T0)
    assert mfa.current_code(secret, SETTINGS, T0) == code
    assert mfa.match_totp(secret, code, SETTINGS, T0, None) == step
    assert mfa.match_totp(secret, code, SETTINGS, T0 + timedelta(seconds=30), None) == step
    assert mfa.match_totp(secret, code, SETTINGS, T0 + timedelta(seconds=90), None) is None


def test_totp_rejects_replay_and_malformed_codes():
    secret = mfa.new_secret()
    code = mfa.current_code(secret, SETTINGS, T0)
    step = mfa.match_totp(secret, code, SETTINGS, T0, None)
    assert mfa.match_totp(secret, code, SETTINGS, T0, step) is None
    for bad in ("", "12345", "1234567", "abcdef"):
        assert mfa.match_totp(secret, bad, SETTINGS, T0, None) is None


def test_recovery_codes_are_random_and_hashed_after_normalization():
    codes = mfa.new_recovery_codes(SETTINGS)
    assert len(codes) == 10 and len(set(codes)) == 10
    assert all(len(c) == 12 and c.isalnum() and c.isupper() for c in codes)
    code = codes[0]
    spaced = f" {code[:4].lower()}-{code[4:8]} {code[8:]} "
    assert mfa.recovery_code_hash(spaced) == mfa.recovery_code_hash(code)
    assert len(mfa.recovery_code_hash(code)) == 64
    assert "otpauth://totp/MANSATI:" in mfa.provisioning_uri(mfa.new_secret(), "a@b.c", SETTINGS)


def _session(state, created=T0, last_seen=T0):
    return sessions.SessionRow(
        uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), state, "0" * 64,
        created, last_seen, created + SETTINGS.absolute_lifetime,
    )  # fmt: skip


@pytest.mark.parametrize(
    ("state", "last_seen_after", "at", "valid"),
    [
        ("mfa_pending", 0, timedelta(minutes=4), True),
        ("mfa_pending", 0, timedelta(minutes=5), False),
        ("enroll_pending", 0, timedelta(minutes=6), False),
        ("active", 0, timedelta(minutes=29), True),
        ("active", 0, timedelta(minutes=30), False),
        ("active", 470, timedelta(minutes=479), True),
        ("active", 479, timedelta(minutes=480), False),
    ],
)
def test_session_validity(state, last_seen_after, at, valid):
    session = _session(state, last_seen=T0 + timedelta(minutes=last_seen_after))
    assert sessions.is_valid(session, SETTINGS, T0 + at) is valid


def test_csrf_comparison():
    digest = sessions.token_hash("csrf-value")
    assert sessions.csrf_matches(digest, "csrf-value")
    assert not sessions.csrf_matches(digest, "other")
    assert not sessions.csrf_matches(digest, None)
