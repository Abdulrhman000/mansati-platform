"""اختبارات تكامل على PostgreSQL حقيقي (T-005).

تُفعَّل بمتغيرات البيئة (موثقة في .env.example، قسم الاختبارات):
``MANSATI_TEST_DB_HOST`` و ``MANSATI_TEST_DB_PORT`` و ``MANSATI_TEST_DB_ADMIN_USER``
و ``MANSATI_TEST_DB_ADMIN_PASSWORD`` و ``MANSATI_TEST_DB_ADMIN_DB``.

- إن لم يُضبط ``MANSATI_TEST_DB_HOST``: تُتخطى كل اختبارات التكامل بسبب صريح.
- إن ضُبط وتعذر الاتصال: تفشل (لا تخطٍّ صامت في بيئة يُفترض أن فيها قاعدة).

لكل جلسة اختبار قاعدة مؤقتة ودور دخول مؤقت يُحذفان في النهاية؛ لا تمس قاعدة التطوير.
"""

from __future__ import annotations

import os
import secrets
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import UUID

import psycopg
import pytest
from psycopg import sql

from app.shared import crypto, migrate
from app.shared.db import DbSettings
from app.shared.tenancy import tenant_scope

TEST_TIMEOUT_SECONDS = int(os.environ.get("MANSATI_TEST_DB_CONNECT_TIMEOUT_SECONDS", "5"))


@dataclass(frozen=True)
class PgDatabase:
    app: DbSettings
    owner: DbSettings

    def app_conn(self) -> psycopg.Connection[tuple[Any, ...]]:
        return self.app.connect()

    def owner_conn(self) -> psycopg.Connection[tuple[Any, ...]]:
        return self.owner.connect()

    @contextmanager
    def app_scope(self, tenant_id: UUID) -> Iterator[psycopg.Connection[tuple[Any, ...]]]:
        """اتصال بدور التطبيق في معاملة مستأجر واحد (RLS، migrations/0002)."""
        with self.app_conn() as conn, tenant_scope(conn, tenant_id):
            yield conn


def _admin_settings() -> DbSettings:
    host = os.environ.get("MANSATI_TEST_DB_HOST", "")
    if not host:
        pytest.skip(
            "اختبارات PostgreSQL متخطاة: MANSATI_TEST_DB_HOST غير مضبوط (انظر .env.example)",
        )
    env = {
        "MANSATI_DB_HOST": host,
        "MANSATI_DB_PORT": os.environ.get("MANSATI_TEST_DB_PORT", ""),
        "MANSATI_DB_NAME": os.environ.get("MANSATI_TEST_DB_ADMIN_DB", ""),
        "MANSATI_DB_OWNER_USER": os.environ.get("MANSATI_TEST_DB_ADMIN_USER", ""),
        "MANSATI_DB_OWNER_PASSWORD": os.environ.get("MANSATI_TEST_DB_ADMIN_PASSWORD", ""),
        "MANSATI_DB_CONNECT_TIMEOUT_SECONDS": str(TEST_TIMEOUT_SECONDS),
    }
    return DbSettings.from_env("owner", env)


JOBS_MODULE_PREFIX = "test_jobs_"


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo[None]) -> Iterator[None]:
    """Q-207: عند فشل أي اختبار في وحدات ``test_jobs_*`` (التنفيذ أو التجهيز) يُلحق
    بالتقرير ``audit.jobs`` و ``pg_locks`` مع ``pg_stat_activity`` وخيوط Python
    الحية (``jobs_diagnostics``)."""
    outcome = yield
    report = outcome.get_result()
    database = getattr(item, "funcargs", {}).get("database")
    if not report.failed or database is None or report.when == "teardown":
        return
    if not Path(str(item.fspath)).name.startswith(JOBS_MODULE_PREFIX):
        return
    from tests.jobs_diagnostics import capture

    for title, text in capture(database.owner_conn):
        report.sections.append((title, text))


@pytest.fixture(scope="session", autouse=True)
def local_key_file(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """مزود المفاتيح المحلي (T-021) بملف مؤقت لجلسة الاختبار، ثم تُعاد البيئة كما كانت."""
    path = tmp_path_factory.mktemp("keys") / "master.keys"
    crypto.add_local_key(path)
    saved = {
        name: os.environ.get(name) for name in ("MANSATI_ENVIRONMENT", "MANSATI_LOCAL_MASTER_FILE")
    }
    os.environ.update(MANSATI_ENVIRONMENT="test", MANSATI_LOCAL_MASTER_FILE=str(path))
    crypto.key_provider.cache_clear()
    yield path
    for name, value in saved.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value
    crypto.key_provider.cache_clear()


@pytest.fixture(scope="session", autouse=True)
def tier_catalog_signature(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Path]:
    """كتالوج الباقات المشحون موقعاً بمفتاح اختبار (T-014)، كي يقلع ``create_app`` في الاختبار."""
    from app.policy.capability.catalog import (
        DEV_PUBLIC_KEY_ENV,
        SIGNATURE_FILE_ENV,
        TIERS_DIR,
        read_files,
    )  # fmt: skip
    from app.policy.capability.devtool import sign_catalog
    from tests.capability_helpers import CATALOG_KEY, dev_env

    path = tmp_path_factory.mktemp("tiers") / "catalog.sig"
    path.write_text(sign_catalog(CATALOG_KEY, read_files(TIERS_DIR), "development"), "utf-8")
    names = (DEV_PUBLIC_KEY_ENV, SIGNATURE_FILE_ENV)
    saved = {name: os.environ.get(name) for name in names}
    os.environ.update(
        {DEV_PUBLIC_KEY_ENV: dev_env()[DEV_PUBLIC_KEY_ENV], SIGNATURE_FILE_ENV: str(path)}
    )
    yield path
    for name, value in saved.items():
        if value is None:
            os.environ.pop(name, None)
        else:
            os.environ[name] = value


@pytest.fixture(scope="session")
def database() -> Iterator[PgDatabase]:
    admin = _admin_settings()
    suffix = secrets.token_hex(6)
    dbname, app_user = f"mansati_t_{suffix}", f"mansati_t_app_{suffix}"
    app_password = secrets.token_urlsafe(24)
    try:
        admin_conn = admin.connect()
    except psycopg.OperationalError as exc:
        pytest.fail(f"MANSATI_TEST_DB_HOST مضبوط لكن الاتصال بـ PostgreSQL فشل: {exc}")
    with admin_conn:
        admin_conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(dbname)))
    owner = DbSettings(
        admin.host, admin.port, dbname, admin.user, admin.password, admin.connect_timeout
    )
    app = DbSettings(admin.host, admin.port, dbname, app_user, app_password, admin.connect_timeout)
    try:
        with owner.connect() as conn:
            migrate.apply(conn, migrate.discover())
            migrate.ensure_login_role(conn, app_user, app_password, owner.user)
        yield PgDatabase(app=app, owner=owner)
    finally:
        with admin.connect() as conn:
            conn.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(dbname))
            )
            conn.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(app_user)))


@pytest.fixture(scope="module", autouse=True)
def no_leftover_jobs(request: pytest.FixtureRequest) -> None:
    """كل ملف يبدأ بطابور فارغ. القاعدة واحدة للجلسة، وجداول الجهات التي أنشأتها ملفات سابقة
    تستحق معاً حين تطول الجلسة عن ساعة، فينفذ عامل هذا الملف مهام غيره."""
    if not request.path.name.endswith("_pg.py") or not os.environ.get("MANSATI_TEST_DB_HOST"):
        return
    with request.getfixturevalue("database").owner_conn() as conn:
        conn.execute("DELETE FROM audit.jobs; DELETE FROM audit.job_schedules")
