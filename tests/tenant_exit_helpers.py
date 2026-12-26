"""قاعدة مستقلة بجهتين مصطنعتين لاختبار خروج الجهة (T-213-cont). لا تمس إلا ما تنشئه هنا."""

from __future__ import annotations

import dataclasses
import hashlib
import itertools
import uuid
from collections.abc import Callable
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from psycopg import sql

from app.audit.backup import state
from app.audit.export import ExportSigner
from app.audit.log import Actor
from app.audit.tenant_exit import catalogue, store
from app.framework import extraction_record
from app.policy.api import Grant, Role
from app.shared import config, migrate
from app.shared.crypto import key_provider
from app.shared.db import DbSettings
from app.shared.tenancy import tenant_scope
from tests import file_samples as s
from tests.backup_helpers import empty_database
from tests.integration.conftest import PgDatabase
from tests.integration.test_auth_pg import _member
from tests.retention_helpers import Bench

SIGNER = ExportSigner(Ed25519PrivateKey.generate())
NOW = datetime.now(UTC)
WINDOW = 7
"""نافذة تجريبية: لا رقم في الوثائق."""


def decided(monkeypatch: Any, **values: int) -> None:
    """كأن المالك سجل قراره في الإعداد. الإعداد المشحون يبقى بلا قرار."""
    chosen = {"export_protection": 1, "export_window_days": WINDOW} | values
    original = config.load_defaults

    def load(path: Path = config.DEFAULTS_PATH) -> dict[str, config.Setting]:
        found = original(path)
        return found | {
            f"tenant_exit.{k}": dataclasses.replace(
                found[f"tenant_exit.{k}"], value=v, status="قرار")
            for k, v in chosen.items()
        }  # fmt: skip

    monkeypatch.setattr(config, "load_defaults", load)


class World:
    """جهتان ببيانات من الأنواع نفسها في مخزن ملفات واحد، والاختبار يُخرج إحداهما."""

    def __init__(self, owner: DbSettings, app: DbSettings, tmp: Path) -> None:
        self.owner, self.app = owner, app
        self.files = tmp / "files"
        with owner.connect() as conn:
            migrate.apply(conn, migrate.discover())
        self.benches = [Bench(PgDatabase(app=app, owner=owner), tmp, n) for n in ("out", "in")]
        for bench in self.benches:
            _fill(bench)
        self.leaving, self.staying = (b.org.id for b in self.benches)
        self.slug = self.benches[0].org.slug

    # --- الطلب والاعتماد ---

    def approved(self, kind: str, waiver: str | None = None, at: datetime = NOW) -> uuid.UUID:
        """طلب من شخص واعتماد من غيره، بدور التطبيق."""
        with self.app.connect() as conn, tenant_scope(conn, self.leaving):
            asker, other = uuid.uuid4(), uuid.uuid4()
            store.request(conn, self.leaving, asker, _user(asker), kind, "انتهاء تجريبي", waiver,
                          at)  # fmt: skip
            found = store.awaiting(conn, self.leaving)[-1]
            store.approve(conn, self.leaving, other, _user(other), found.id, at)
        return found.id

    def exit(self, exit_id: uuid.UUID) -> store.Exit:
        with self.owner.connect() as conn:
            return store.find(conn, self.leaving, exit_id)

    # --- ما في القاعدة والقرص ---

    def state(self, tenant_id: uuid.UUID) -> dict[str, list[Any]]:
        """بصمة كل صف للجهة في كل جدول بـ COPY، وبصمة كل ملف لها كما هو على القرص."""
        found: dict[str, list[Any]] = {}
        with self.owner.connect() as conn, conn.transaction():
            catalogue.fixed_formats(conn)
            for table in catalogue.owned(conn):
                query = sql.SQL("COPY (SELECT * FROM {} WHERE {} = {}) TO STDOUT")
                digest = state.RowDigest()
                with conn.cursor().copy(query.format(
                        table.identifier, catalogue.owner_column(table),
                        sql.Literal(tenant_id))) as copy:  # fmt: skip
                    for data in copy:
                        digest.feed(bytes(data))
                found[table.full] = digest.result
        for path in sorted((self.files / str(tenant_id)).rglob("*")):
            if path.is_file():
                name = path.relative_to(self.files).as_posix()
                found[name] = [1, hashlib.sha256(path.read_bytes()).hexdigest()]
        return found

    def shared(self) -> dict[str, str]:
        """جداول ليست لجهة: الهجرات والتثبيت ومكتبة الأدلة."""
        with self.owner.connect() as conn, conn.transaction():
            catalogue.fixed_formats(conn)
            mine = {t.full for t in catalogue.owned(conn)}
            return {t.full: state.digest(conn, t)[1] for t in state.tables(conn)
                    if t.full not in mine}  # fmt: skip

    def events(self) -> list[tuple[str, dict[str, Any]]]:
        with self.owner.connect() as conn:
            return conn.execute(
                "SELECT action, details FROM audit.events WHERE tenant_id = %s AND action LIKE"
                " 'tenant.%%' ORDER BY seq", (self.leaving,)).fetchall()  # fmt: skip


def _fill(bench: Bench) -> None:
    """مستخدم بكلمة مرور و TOTP، وإطار ودليلان ومسودة، ونسخ شخصيات، وحدث مشفر، ومهمة، وقرار،
    ومصدر مجلد بملف مجرود."""
    _member(bench.db, bench.org, Grant(Role.REVIEWER))
    for name in ("model_invocations", "finished_jobs", "persona_versions", "evidence_unapproved",
                 "drafts_unapproved", "projects_archived", "source_files"):  # fmt: skip
        bench.seed(name)
    item = uuid.uuid4()
    payload = bench.enc("audit.domain_events.payload", item, {"note": "حدث\nبسطرين"})
    bench.seed("domain_events", id=item, payload_enc=payload)
    bench.upload(data=s.png(4) + bench.org.id.bytes, name="خاص بالجهة.png")
    bench.decision({"score": 0.10}, {"n": 1})
    _waiting(bench)
    with bench.db.owner_conn() as conn:
        conn.execute(
            "INSERT INTO policy.decision_log (tenant_id, decided_at, subject_type, subject_id,"
            " action, resource_type, resource_id, allowed, reason_code, bundle_revision,"
            " input_hash) VALUES (%s, %s, 'user', %s, 'a.read', 'a', 'b', true, 'allowed',"
            " '1.0.0', %s)", (bench.org.id, NOW, str(uuid.uuid4()), "0" * 64))  # fmt: skip


def _waiting(bench: Bench) -> None:
    """استخراج إطار ينتظر النموذج، ونص وثيقته مشفر في صفه (T-214-cont)."""
    with bench.db.app_scope(bench.org.id) as conn:
        file_id = conn.execute("SELECT id FROM integration.imported_files LIMIT 1").fetchone()[0]
        item, framework = uuid.uuid4(), bench.world()["framework_id"]
        assert extraction_record.insert(conn, bench.org.id, item, framework, file_id, NOW)
        assert extraction_record.wait(conn, bench.org.id, item, NOW, NOW, "نص وثيقة ينتظر")


def _user(user_id: uuid.UUID) -> Actor:
    return Actor(type="user", id=str(user_id))


@contextmanager
def world(database: PgDatabase, tmp: Path) -> Any:
    with empty_database(database.owner) as owner:
        app = dataclasses.replace(database.app, dbname=owner.dbname)
        yield World(owner, app, tmp)


def public_pem(path: Path) -> Path:
    path.write_bytes(SIGNER.private_key.public_key().public_bytes(
        serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo))  # fmt: skip
    return path


def provider() -> Any:
    return key_provider()


def later(days: float) -> datetime:
    return NOW + timedelta(days=days)


def ticking(start: datetime) -> Callable[[], datetime]:
    """ساعة تتقدم دقيقة مع كل قراءة."""
    minutes = itertools.count()
    return lambda: start + timedelta(minutes=next(minutes))


__all__ = ["NOW", "SIGNER", "WINDOW", "World", "decided", "later", "provider", "public_pem",
           "ticking", "world"]  # fmt: skip
