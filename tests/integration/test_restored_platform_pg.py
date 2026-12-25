"""T-213-cont: المنصة كاملة على قاعدة مستعادة (A10، ADR-005؛ Q-350 البند 8).

عمليتا ``api`` و ``worker`` الحقيقيتان تعملان على موقع أصل، ثم نسخة احتياطية، ثم استعادة إلى قاعدة
ومجلد جديدين، ثم العمليتان على المستعاد: دخول، وقراءة دليل، وتحقق من السلسلة، ومهمة ينفذها العامل.
الأصل لا يُمس بعد النسخة.

**لا يثبت:** الصور ولا Compose ولا الواجهة، ولا زمن الاستعادة لحجم إنتاجي."""

from __future__ import annotations

import dataclasses
import uuid
from datetime import UTC, datetime

import pytest

from app.audit.backup import service
from app.audit.export import verify_export
from app.audit.jobs import REGISTRY, JobSettings, enqueue
from app.audit.jobs import verify as verify_job
from app.identity import mfa
from app.identity.settings import identity_settings
from app.integration.api import FileStore
from app.policy.api import Role
from app.shared import keyring, migrate
from app.shared.crypto import key_provider
from tests import file_samples as s
from tests import framework_samples as f
from tests.backup_helpers import empty_database
from tests.integration.conftest import PgDatabase
from tests.model_stub import ModelStub
from tests.site_helpers import EXPORT_KEY, PASSWORD, Person, build, wait_for


@pytest.fixture
def databases(database):
    """قاعدتان مؤقتتان بدور الدخول نفسه: الأصل، والهدف الفارغ."""
    with empty_database(database.owner) as first, empty_database(database.owner) as second:
        yield [PgDatabase(app=dataclasses.replace(database.app, dbname=db.dbname), owner=db)
               for db in (first, second)]  # fmt: skip


def _login(site, email: str) -> Person:
    """دخول جديد بكلمة المرور و TOTP على الموقع المستعاد: سر TOTP يُقرأ مشفراً من قاعدته."""
    with site.database.owner_conn() as conn:
        user_id, blob = conn.execute(
            "SELECT id, mfa_secret_enc FROM identity.users WHERE email = %s", (email,)
        ).fetchone()
        conn.execute("UPDATE identity.users SET mfa_last_step = NULL WHERE id = %s", (user_id,))
        secret = keyring.decrypt_field(conn, site.tenant_id, keyring.TOTP_COLUMN, user_id, blob)
    person = Person(site.api_port)
    login = {"tenant": site.slug, "email": email, "password": PASSWORD}
    person.csrf = person.ok("POST", "/auth/login", login)["csrf_token"]
    code = mfa.current_code(secret, identity_settings(), datetime.now(UTC))
    person.csrf = person.ok("POST", "/auth/mfa/verify", {"code": code})["csrf_token"]
    return person


def _job(site):
    """مهمة يأخذها العامل ويتمها."""
    with site.database.app_scope(site.tenant_id) as conn:
        payload = verify_job.VerifyPayload(from_seq=1, to_seq=2, requested_by=uuid.uuid4())
        job = enqueue(conn, REGISTRY, JobSettings.from_defaults(), site.tenant_id,
                      verify_job.JOB_TYPE, payload, now=datetime.now(UTC))  # fmt: skip

    def finished():
        site.alive()
        with site.database.app_scope(site.tenant_id) as conn:
            row = conn.execute("SELECT status, last_error FROM audit.jobs WHERE id = %s",
                               (job.job_id,)).fetchone()  # fmt: skip
        assert row[0] != "dead", row
        return row[0] == "succeeded"

    wait_for("انتهاء المهمة", finished)


def test_the_whole_platform_runs_on_a_restored_database(databases, tmp_path):
    origin, target = databases
    with origin.owner_conn() as conn:
        migrate.apply(conn, migrate.discover())
    folders = [tmp_path / "origin", tmp_path / "restored"]
    for folder in folders:
        folder.mkdir()
    with ModelStub() as model:
        first = build(origin, folders[0], model)
        try:
            admin = first.boot()
            publisher = first.invite(admin, Role.SYSTEM_ADMIN)
            contributor = first.invite(admin, Role.EVIDENCE_CONTRIBUTOR)
            fid = admin.upload("/frameworks/import", f.xlsx(), "fw.xlsx")["framework_id"]
            publisher.ok("POST", f"/frameworks/{fid}/publish", {"version_no": 1})
            nodes = admin.ok("GET", f"/frameworks/{fid}/versions/1")["nodes"]
            node = next(n["id"] for n in nodes if n["code"] == "1.1.1")
            image = s.png(7)
            item = contributor.evidence(image, "دليل.png", subcriterion_id=node, title_ar="وثيقة")
            seen = contributor.ok("GET", f"/evidence/{item['id']}")
            _job(first)
        finally:
            first.close()
        backups = tmp_path / "backups"
        backups.mkdir()
        now, provider = datetime.now(UTC), key_provider()
        report = service.create(origin.owner, backups, folders[0] / "files", provider, now)
        restored = service.restore(target.owner, report.path, folders[1] / "files", provider, now)
        assert restored.sessions_ended >= 3 and restored.warnings == []

        second = build(target, folders[1], model)
        second.tenant_id, second.slug = first.tenant_id, first.slug
        try:
            second.start("api")
            wait_for("إقلاع api على المستعاد", second._listening)
            second.start("worker")
            # جلسة الأصل انتهت بالاستعادة، والدخول من جديد يعمل
            old = Person(second.api_port)
            old.cookies = dict(admin.cookies)
            assert old.send("GET", "/auth/session")[0] == 401
            back = _login(second, f"admin@{first.slug}.test")
            assert len(back.ok("GET", f"/frameworks/{fid}/versions/1")["nodes"]) == len(nodes)
            # الدليل: سجله عبر HTTP بلا تغيير، وملفه الأصلي من المجلد المستعاد بايتاً ببايت
            with target.owner_conn() as conn:
                email = conn.execute(
                    "SELECT email FROM identity.users WHERE email LIKE %s",
                    (f"{Role.EVIDENCE_CONTRIBUTOR.value}-%",)).fetchone()[0]  # fmt: skip
            reader = _login(second, email)
            assert reader.ok("GET", f"/evidence/{item['id']}") == seen
            with target.app_scope(first.tenant_id) as conn:
                sha = conn.execute("SELECT sha256 FROM evidence.items WHERE id = %s",
                                   (item["id"],)).fetchone()[0]  # fmt: skip
                assert FileStore(folders[1] / "files").get(conn, first.tenant_id, sha) == image
            # السلسلة: تُتحقق وتمتد وتُصدَّر موقعة
            found = back.ok("POST", "/audit/verify", {})
            assert found["status"] == "done" and found["intact"], found
            got, _, data = back.send("GET", "/audit/export")
            assert got == 200 and verify_export(data, [EXPORT_KEY.public_key()]).count > 10
            _job(second)
            second.alive()
            assert second.attempts() == ""
        finally:
            second.close()
