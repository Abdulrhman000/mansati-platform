"""تجزئة كلمات المرور بـ Argon2id (C1، ADR-003). المعاملات من config/defaults.toml.

كلمة المرور تُطبَّع بـ NFKC قبل القياس والتجزئة (NIST SP 800-63B)، فتتطابق الصيغ المتكافئة.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from functools import cache

from argon2 import PasswordHasher, Type
from argon2.exceptions import InvalidHashError, VerificationError

from app.shared.config import Setting, load_defaults


class PasswordPolicyError(ValueError):
    """كلمة مرور خارج حدود الطول المضبوطة."""


@dataclass(frozen=True)
class PasswordParams:
    memory_cost: int
    time_cost: int
    parallelism: int
    salt_len: int
    hash_len: int
    min_length: int
    max_length: int

    @classmethod
    def from_settings(cls, settings: dict[str, Setting]) -> PasswordParams:
        def get(key: str) -> int:
            return int(settings[f"identity.{key}"].value)

        return cls(
            memory_cost=get("argon2.memory_cost"),
            time_cost=get("argon2.time_cost"),
            parallelism=get("argon2.parallelism"),
            salt_len=get("argon2.salt_len"),
            hash_len=get("argon2.hash_len"),
            min_length=get("password.min_length"),
            max_length=get("password.max_length"),
        )


@cache
def default_params() -> PasswordParams:
    return PasswordParams.from_settings(load_defaults())


def _hasher(params: PasswordParams) -> PasswordHasher:
    return PasswordHasher(
        time_cost=params.time_cost,
        memory_cost=params.memory_cost,
        parallelism=params.parallelism,
        hash_len=params.hash_len,
        salt_len=params.salt_len,
        type=Type.ID,
    )


def _normalize(password: str) -> str:
    return unicodedata.normalize("NFKC", password)


def hash_password(password: str, params: PasswordParams | None = None) -> str:
    params = params or default_params()
    normalized = _normalize(password)
    if not params.min_length <= len(normalized) <= params.max_length:
        raise PasswordPolicyError(
            f"طول كلمة المرور يجب أن يكون بين {params.min_length} و {params.max_length} حرفاً"
        )
    return _hasher(params).hash(normalized)


def verify_password(password_hash: str, password: str) -> bool:
    """مطابقة بزمن لا يكشف موضع الاختلاف (من المكتبة). أي تجزئة تالفة = عدم مطابقة."""
    try:
        return _hasher(default_params()).verify(password_hash, _normalize(password))
    except (VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str, params: PasswordParams | None = None) -> bool:
    """صحيح إن كانت التجزئة بمعاملات أضعف من المضبوطة الآن (تُعاد عند الدخول، T-006b)."""
    return _hasher(params or default_params()).check_needs_rehash(password_hash)
