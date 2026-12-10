"""إعدادات الجلسات والقفل و MFA من config/defaults.toml (P-01)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta
from functools import cache

from app.shared.config import Setting, load_defaults


@dataclass(frozen=True)
class IdentitySettings:
    idle_timeout: timedelta
    absolute_lifetime: timedelta
    mfa_challenge_ttl: timedelta
    lockout_threshold: int
    lockout_base_delay: timedelta
    lockout_max_delay: timedelta
    totp_digits: int
    totp_period: int
    totp_valid_window: int
    recovery_code_count: int
    recovery_code_length: int
    invitation_ttl: timedelta
    mfa_reset_ttl: timedelta
    sso_state_ttl: timedelta
    sso_clock_skew: int
    sso_metadata_ttl: timedelta
    sso_http_timeout: int
    sso_discover_rate_limit: int = 20
    sso_discover_rate_window: timedelta = timedelta(seconds=60)

    @classmethod
    def from_settings(cls, settings: dict[str, Setting]) -> IdentitySettings:
        def get(key: str) -> int:
            return int(settings[f"identity.{key}"].value)

        return cls(
            idle_timeout=timedelta(minutes=get("session.idle_timeout")),
            absolute_lifetime=timedelta(minutes=get("session.absolute_lifetime")),
            mfa_challenge_ttl=timedelta(minutes=get("session.mfa_challenge_ttl")),
            lockout_threshold=get("lockout.threshold"),
            lockout_base_delay=timedelta(seconds=get("lockout.base_delay")),
            lockout_max_delay=timedelta(seconds=get("lockout.max_delay")),
            totp_digits=get("totp.digits"),
            totp_period=get("totp.period"),
            totp_valid_window=get("totp.valid_window"),
            recovery_code_count=get("mfa.recovery_code_count"),
            recovery_code_length=get("mfa.recovery_code_length"),
            invitation_ttl=timedelta(hours=get("invitation.ttl")),
            mfa_reset_ttl=timedelta(hours=get("mfa_reset.ttl")),
            sso_state_ttl=timedelta(minutes=get("sso.state_ttl")),
            sso_clock_skew=get("sso.clock_skew"),
            sso_metadata_ttl=timedelta(seconds=get("sso.metadata_cache_ttl")),
            sso_http_timeout=get("sso.http_timeout"),
            sso_discover_rate_limit=get("sso.discover_rate_limit"),
            sso_discover_rate_window=timedelta(seconds=get("sso.discover_rate_window")),
        )

    def lock_delay(self, failed_attempts: int) -> timedelta | None:
        """القفل التصاعدي: لا قفل قبل العتبة، ثم ``base × 2^(n − threshold)`` بسقف ``max``."""
        if failed_attempts < self.lockout_threshold:
            return None
        exponent = min(failed_attempts - self.lockout_threshold, 32)
        delay: timedelta = self.lockout_base_delay * (2**exponent)
        return min(delay, self.lockout_max_delay)


@cache
def identity_settings() -> IdentitySettings:
    return IdentitySettings.from_settings(load_defaults())
