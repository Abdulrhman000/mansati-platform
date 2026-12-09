"""الاتصال بـ PostgreSQL (T-005) عبر psycopg 3.

الإعداد من متغيرات البيئة فقط (موثقة في .env.example وتمررها compose.yaml):

- ``MANSATI_DB_HOST`` و ``MANSATI_DB_PORT`` و ``MANSATI_DB_NAME``
- ``MANSATI_DB_CONNECT_TIMEOUT_SECONDS``
- دور التطبيق (api و worker): ``MANSATI_DB_APP_USER`` و ``MANSATI_DB_APP_PASSWORD``
- دور المالك (خدمة migrate وحدها): ``MANSATI_DB_OWNER_USER`` و ``MANSATI_DB_OWNER_PASSWORD``

لا قيم افتراضية مخفية: المتغير الناقص خطأ صريح.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Literal

import psycopg

Role = Literal["app", "owner"]
APPLICATION_NAME = "mansati"


class DbConfigError(ValueError):
    """إعداد اتصال ناقص أو غير صالح."""


def _require(env: Mapping[str, str], name: str) -> str:
    value = env.get(name, "")
    if not value:
        raise DbConfigError(f"متغير البيئة {name} مطلوب لاتصال قاعدة البيانات")
    return value


def _positive_int(env: Mapping[str, str], name: str) -> int:
    raw = _require(env, name)
    try:
        value = int(raw)
    except ValueError as exc:
        raise DbConfigError(f"{name} يجب أن يكون عدداً صحيحاً: {raw!r}") from exc
    if value <= 0:
        raise DbConfigError(f"{name} يجب أن يكون موجباً: {value}")
    return value


@dataclass(frozen=True)
class DbSettings:
    host: str
    port: int
    dbname: str
    user: str
    password: str = field(repr=False)
    connect_timeout: int

    @classmethod
    def from_env(cls, role: Role, env: Mapping[str, str] | None = None) -> DbSettings:
        env = os.environ if env is None else env
        prefix = "MANSATI_DB_APP_" if role == "app" else "MANSATI_DB_OWNER_"
        return cls(
            host=_require(env, "MANSATI_DB_HOST"),
            port=_positive_int(env, "MANSATI_DB_PORT"),
            dbname=_require(env, "MANSATI_DB_NAME"),
            user=_require(env, prefix + "USER"),
            password=_require(env, prefix + "PASSWORD"),
            connect_timeout=_positive_int(env, "MANSATI_DB_CONNECT_TIMEOUT_SECONDS"),
        )

    def connect(self, *, autocommit: bool = True) -> psycopg.Connection[tuple[object, ...]]:
        """اتصال جديد.

        ``autocommit`` افتراضياً كي تكون كل ``conn.transaction()`` معاملة حقيقية.
        """
        return psycopg.connect(
            host=self.host,
            port=self.port,
            dbname=self.dbname,
            user=self.user,
            password=self.password,
            connect_timeout=self.connect_timeout,
            application_name=APPLICATION_NAME,
            autocommit=autocommit,
        )
