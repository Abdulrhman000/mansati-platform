"""TOTP (RFC 6238) ورموز الاسترداد: دوال حتمية بلا قاعدة بيانات.

- التحقق يعيد الخطوة الزمنية المطابقة، ويرفض أي خطوة لا تتجاوز آخر خطوة مقبولة
  (منع إعادة الاستخدام).
- رموز الاسترداد عشوائية من ``secrets``، تُعرض مرة واحدة، ولا يُخزن إلا sha256 لكل منها.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from datetime import datetime

import pyotp

from app.identity.settings import IdentitySettings

ISSUER = "MANSATI"
_RECOVERY_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # بلا 0 و O و 1 و I تجنباً للالتباس


def new_secret() -> str:
    """سر TOTP بطول 32 حرفاً base32 (160 بت، RFC 4226 §4)."""
    return pyotp.random_base32()


def _totp(secret: str, settings: IdentitySettings) -> pyotp.TOTP:
    return pyotp.TOTP(secret, digits=settings.totp_digits, interval=settings.totp_period)


def provisioning_uri(secret: str, account: str, settings: IdentitySettings) -> str:
    return _totp(secret, settings).provisioning_uri(name=account, issuer_name=ISSUER)


def current_code(secret: str, settings: IdentitySettings, at: datetime) -> str:
    return _totp(secret, settings).at(at)


def match_totp(
    secret: str, code: str, settings: IdentitySettings, at: datetime, last_step: int | None
) -> int | None:
    """الخطوة الزمنية المطابقة ضمن النافذة، أو ``None``. خطوة ≤ ``last_step`` مرفوضة."""
    totp = _totp(secret, settings)
    code = code.strip()
    if len(code) != settings.totp_digits or not code.isdigit():
        return None
    base = totp.timecode(at)
    for offset in range(-settings.totp_valid_window, settings.totp_valid_window + 1):
        step = base + offset
        if last_step is not None and step <= last_step:
            continue
        if hmac.compare_digest(totp.generate_otp(step), code):
            return step
    return None


def normalize_recovery_code(code: str) -> str:
    return "".join(code.split()).replace("-", "").upper()


def recovery_code_hash(code: str) -> str:
    return hashlib.sha256(normalize_recovery_code(code).encode("ascii", "ignore")).hexdigest()


def new_recovery_codes(settings: IdentitySettings) -> list[str]:
    return [
        "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(settings.recovery_code_length))
        for _ in range(settings.recovery_code_count)
    ]
