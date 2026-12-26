"""T-213 على PostgreSQL حقيقي: نسخة من قاعدة مؤقتة إلى قاعدة مؤقتة أخرى، ثم فحصها واستعمالها.

كل قاعدة هنا يُنشئها الاختبار ويحذفها، وكل بياناته مصطنعة. تجربة الزمن
في ``tests/restore_rehearsal``.
"""

from __future__ import annotations

import io
import threading
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4

import psycopg
import pytest

from app.audit.api import Actor, append, check_chain
from app.audit.backup import __main__ as cli
from app.audit.backup import archive as ar
from app.audit.backup import service, state
from app.audit.backup.archive import BackupError
from app.integration.api import FileStore
from app.shared import keyring, migrate
from app.shared.config import Setting
from app.shared.crypto import LocalFileProvider, add_local_key, key_provider
from app.shared.tenancy import tenant_scope
from tests.backup_helpers import T0, Source, empty_database, fill
from tests.proposed_contracts import backup_contracts, without_backup_contracts  # noqa: F401

pytestmark = pytest.mark.usefixtures("backup_contracts")
NOW = T0 + timedelta(hours=1)
PASSWORD = "restored-app-only"  # noqa: S105 - دور مؤقت في قاعدة اختبار


@pytest.fixture(scope="module")
def admin(database):
    return database.owner


@pytest.fixture(scope="module")
def source(admin, tmp_path_factory):
    with empty_database(admin) as db:
        yield fill(db, tmp_path_factory.mktemp("files"))


@pytest.fixture
def target(admin):
    with empty_database(admin) as db:
        yield db


def backup(source: Source, folder: Path, now=NOW) -> service.Report:
    return service.create(source.db, folder, source.files, key_provider(), now)


def restore(db, report, files, now=NOW):
    return service.restore(db, report.path, files, key_provider(), now)


def events(db, tenant_id):
    with db.connect() as conn, tenant_scope(conn, tenant_id):
        return conn.execute("SELECT action, details FROM audit.events WHERE tenant_id = %s"
                            " ORDER BY seq", (tenant_id,)).fetchall()  # fmt: skip


def untouched(db, files) -> bool:
    with db.connect() as conn:
        return state.object_count(conn) == 0 and not (files.exists() and any(files.iterdir()))


def refused(db, path, files) -> str:
    with pytest.raises(BackupError) as error:
        service.restore(db, path, files, key_provider(), NOW)
    assert untouched(db, files)
    return error.value.code


# --- الذهاب والعودة ---


def test_a_restored_platform_is_the_same_and_keeps_working(source, target, tmp_path):
    made = backup(source, tmp_path)
    files = tmp_path / "restored"
    done = restore(target, made, files)
    assert done.warnings == [] and done.audited and made.audited
    assert done.migration == migrate.discover()[-1].version and done.sessions_ended == 2
    assert done.manifest["files"]["count"] == 4 and done.rows == made.rows
    with target.connect() as conn:
        found = state.tables(conn)
        rows = {t.full: state.digest(conn, t)[0] for t in found}
        assert conn.execute("SELECT count(*) FROM identity.sessions WHERE revoked_at IS NULL"
                            ).fetchone() == (0,)  # fmt: skip
        installation = "SELECT installation_id FROM commercial.installation"
        restored_id = conn.execute(installation).fetchone()
        for tenant_id in source.tenants:
            assert check_chain(conn, tenant_id).intact
            query = "SELECT sha256 FROM integration.imported_files WHERE tenant_id = %s"
            for (sha,) in conn.execute(query, (tenant_id,)).fetchall():
                assert FileStore(files).get(conn, tenant_id, sha).startswith("ملف".encode())
    with source.db.connect() as conn:
        assert conn.execute(installation).fetchone() == restored_id  # Q-62
    extra = {name: rows[name] - made.manifest["tables"][name][0] for name in rows}
    assert {n: v for n, v in extra.items() if v} == {"audit.events": 2}  # حدث الاستعادة لكل جهة
    # الأحداث: الإنشاء في الأصل بعد أخذ النسخة، والاستعادة في المستعادة
    tenant = source.tenants[0]
    action, details = events(source.db, tenant)[-1]
    assert action == "backup.created"
    assert set(details) == {"backup_id", "sha256", "migration"}  # لا حجم ولا عدد يجمع الجهات
    for tenant in source.tenants:
        action, details = events(target, tenant)[-1]
        assert action == "backup.restored" and details["backup_id"] == str(made.backup_id)
        assert details["sessions_ended"] == 1  # جلساتها وحدها، والمجموع 2
        assert set(details) == {"backup_id", "backup_created_at", "migration", "sessions_ended"}


def test_the_application_role_works_on_the_restored_database(source, target, tmp_path):
    restore(target, backup(source, tmp_path), tmp_path / "restored")
    user = f"{target.dbname}_app"
    with target.connect() as conn:
        migrate.ensure_login_role(conn, user, PASSWORD, target.user)
    mine, other = source.tenants
    app = replace(target, user=user, password=PASSWORD)
    try:
        with app.connect() as conn:
            assert conn.execute("SELECT count(*) FROM audit.events").fetchone() == (0,)
            with tenant_scope(conn, mine):
                seen = conn.execute("SELECT DISTINCT tenant_id FROM audit.events").fetchall()
                assert seen == [(mine,)]
                assert conn.execute("SELECT count(*) FROM identity.users WHERE tenant_id = %s",
                                    (other,)).fetchone() == (0,)  # fmt: skip
                user_id, blob = conn.execute("SELECT id, mfa_secret_enc FROM identity.users"
                                             ).fetchone()  # fmt: skip
                assert keyring.decrypt_field(
                    conn, mine, keyring.TOTP_COLUMN, user_id, blob) == "SAMPLE"  # fmt: skip
                append(conn, tenant_id=mine, actor=Actor("user", "u"), action="user.updated",
                       resource_type="user", resource_id="1", details={}, now=NOW)  # fmt: skip
            with tenant_scope(conn, mine):
                assert check_chain(conn, mine).intact
            with pytest.raises(psycopg.errors.InsufficientPrivilege), tenant_scope(conn, mine):
                conn.execute("DELETE FROM audit.events")  # الإلحاق فقط ما زال مفروضاً
        with target.connect() as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute("DELETE FROM policy.decision_log")
            conn.execute("UPDATE audit.events SET outcome = 'denied'")
    finally:
        with target.connect() as conn:
            conn.execute(f'DROP OWNED BY "{user}"')
            conn.execute(f'DROP ROLE "{user}"')


def test_sequences_continue_after_the_restored_rows(source, target, tmp_path):
    insert = ("INSERT INTO policy.decision_log (tenant_id, decided_at, subject_type, subject_id,"
              " action, resource_type, allowed, reason_code, input_hash) VALUES (%s, now(), 'user',"
              " 'u', 'a.b', 'r', true, 'ok', repeat('a', 64)) RETURNING seq")  # fmt: skip
    with source.db.connect() as conn:
        last = [conn.execute(insert, (source.tenants[0],)).fetchone()[0] for _ in range(3)][-1]
    restore(target, backup(source, tmp_path), tmp_path / "restored")
    with target.connect() as conn:
        assert conn.execute(insert, (source.tenants[0],)).fetchone() == (last + 1,)


def test_a_backup_taken_while_the_platform_writes_is_consistent(source, target, tmp_path):
    stop, tenant = threading.Event(), source.tenants[0]

    def write():
        with source.db.connect() as conn:
            while not stop.is_set():
                with tenant_scope(conn, tenant):
                    append(conn, tenant_id=tenant, actor=Actor("user", "u"), action="user.updated",
                           resource_type="user", resource_id="1", details={}, now=NOW)  # fmt: skip

    thread = threading.Thread(target=write)
    thread.start()
    try:
        made = backup(source, tmp_path)
    finally:
        stop.set()
        thread.join()
    assert restore(target, made, tmp_path / "restored").warnings == []
    assert len(events(source.db, tenant)) > made.manifest["facts"]["chains"][str(tenant)][0]


# --- الرفض قبل الكتابة ---


def test_a_damaged_backup_writes_nothing(source, target, tmp_path):
    data = backup(source, tmp_path).path.read_bytes()
    bad, files = tmp_path / "bad.mbak", tmp_path / "restored"
    middle = bytearray(data)
    middle[len(data) // 2] ^= 1
    last = bytearray(data)
    last[-1] ^= 1
    for content in (bytes(middle), bytes(last), data[:-1], data[: len(data) // 2], data + b"x"):
        bad.write_bytes(content)
        assert refused(target, bad, files) == "damaged"
    bad.write_bytes(b"not a backup")
    assert refused(target, bad, files) == "format"


def test_the_wrong_master_key_is_refused(source, target, tmp_path):
    made = backup(source, tmp_path)
    add_local_key(tmp_path / "other.keys")
    other = LocalFileProvider(tmp_path / "other.keys", "test")
    with pytest.raises(BackupError) as error:
        service.restore(target, made.path, tmp_path / "restored", other, NOW)
    assert error.value.code == "key_unavailable" and untouched(target, tmp_path / "restored")


def test_a_database_or_folder_with_anything_in_it_is_refused(source, target, tmp_path):
    made, files = backup(source, tmp_path), tmp_path / "restored"
    before = events(source.db, source.tenants[0])
    with pytest.raises(BackupError) as error:
        restore(source.db, made, files)  # القاعدة الحية نفسها
    assert error.value.code == "database_not_empty"
    assert events(source.db, source.tenants[0]) == before and not files.exists()
    with pytest.raises(BackupError) as error:
        restore(target, made, source.files)  # مجلد الملفات الحي
    assert error.value.code == "files_not_empty"
    with target.connect() as conn:
        assert state.object_count(conn) == 0
        conn.execute("CREATE FUNCTION public.f() RETURNS int LANGUAGE sql AS 'SELECT 1'")
    with pytest.raises(BackupError) as error:
        restore(target, made, files)
    assert error.value.code == "database_not_empty"


def test_the_empty_schemas_of_a_new_installation_are_accepted(source, target, tmp_path):
    """قاعدة Compose جديدة: ``initdb`` ينشئ مخططات السياقات فارغة قبل أي هجرة."""
    script = Path(__file__).parents[2] / "docker/postgres/initdb/01-context-schemas.sql"
    with target.connect() as conn:
        conn.execute(script.read_text(encoding="utf-8"))
    restore(target, backup(source, tmp_path), tmp_path / "restored")


def test_a_backup_from_an_unknown_release_is_refused(source, target, tmp_path, monkeypatch):
    made, known = backup(source, tmp_path), migrate.discover()
    monkeypatch.setattr(migrate, "discover", lambda: known[:-1])
    assert refused(target, made.path, tmp_path / "restored") == "migrations"
    changed = [*known[:-1], replace(known[-1], sql="SELECT 1")]
    monkeypatch.setattr(migrate, "discover", lambda: changed)
    assert refused(target, made.path, tmp_path / "restored") == "migrations"


def test_an_older_backup_restores_on_newer_code_then_migrates(source, target, tmp_path,
                                                              monkeypatch):  # fmt: skip
    made, known = backup(source, tmp_path), migrate.discover()
    later = migrate.Migration(f"{len(known) + 1:04d}", "later.sql",
                              "CREATE TABLE audit.later (id int)")  # fmt: skip
    monkeypatch.setattr(migrate, "discover", lambda: [*known, later])
    restore(target, made, tmp_path / "restored")
    with target.connect() as conn:
        assert migrate.apply(conn, migrate.discover()) == ["later.sql"]


# --- الفحص بعد الكتابة ---


@pytest.mark.parametrize(("name", "value", "code"), [
    ("digest", lambda *a: [0, ""], "rows_differ"),
    ("inspect", lambda *a: {}, "facts_differ"),
    ("leaks", lambda *a: ["identity.users"], "isolation"),
])  # fmt: skip
def test_a_failed_check_leaves_nothing_behind(source, target, tmp_path, monkeypatch, name, value,
                                              code):  # fmt: skip
    made = backup(source, tmp_path)
    monkeypatch.setattr(state, name, value)
    assert refused(target, made.path, tmp_path / "restored") == code


def test_a_failure_after_the_files_moved_removes_them(source, target, tmp_path, monkeypatch):
    made, files = backup(source, tmp_path), tmp_path / "restored"
    real = Path.rename
    done = []

    def rename(self, to):
        if done:
            raise OSError("disk")
        done.append(to)
        return real(self, to)

    monkeypatch.setattr(Path, "rename", rename)
    with pytest.raises(OSError, match="disk"):
        restore(target, made, files)
    monkeypatch.undo()
    assert done and untouched(target, files)


def test_the_isolation_check_sees_a_policy_that_lets_rows_through(admin, tmp_path):
    with empty_database(admin) as db:
        made = fill(db, tmp_path / "files", documents=0)
        with db.connect() as conn, conn.transaction():
            state.fixed_formats(conn)
            assert state.leaks(conn, state.tables(conn)) == []
            conn.execute("ALTER POLICY tenant_isolation ON identity.users USING (true)")
            conn.execute("ALTER POLICY tenant_isolation ON audit.events USING (false)")
            assert state.leaks(conn, state.tables(conn)) == ["audit.events", "identity.users"]
        assert len(made.tenants) == 2


def test_changed_tables_are_refused_instead_of_guessed(admin, target, tmp_path):
    with empty_database(admin) as db:
        source = fill(db, tmp_path / "files")
        with db.connect() as conn:
            conn.execute("ALTER TABLE identity.users ADD COLUMN extra text")
        made = backup(source, tmp_path)
    assert refused(target, made.path, tmp_path / "restored") == "schema"


def test_a_fault_in_the_source_is_reported_and_does_not_block_recovery(admin, target, tmp_path):
    with empty_database(admin) as db:
        source = fill(db, tmp_path / "files")
        with db.connect() as conn, conn.transaction():
            conn.execute("SET LOCAL session_replication_role = replica")
            conn.execute("UPDATE audit.events SET outcome = 'denied' WHERE seq = 2"
                         " AND tenant_id = %s", (source.tenants[0],))  # fmt: skip
            conn.execute("UPDATE identity.users SET mfa_secret_enc = %s WHERE tenant_id = %s",
                         (b"\x01" * 40, source.tenants[0]))  # fmt: skip
            conn.execute("UPDATE identity.tenant_data_keys SET wrapped_key = decode('00', 'hex')"
                         " WHERE tenant_id = %s", (source.tenants[1],))  # fmt: skip
        paths = sorted(p for p in (source.files / str(source.tenants[0])).rglob("*") if p.is_file())
        paths[0].unlink()
        paths[1].write_bytes(b"\x01" + b"0" * 40)
        made = backup(source, tmp_path)
        assert len(made.warnings) == 5
        done = restore(target, made, tmp_path / "restored")
        assert done.warnings == made.warnings
        assert done.manifest["files"]["count"] == 3


def test_files_without_a_folder_are_refused(source, tmp_path):
    with pytest.raises(BackupError) as error:
        service.create(source.db, tmp_path, None, key_provider(), NOW)
    assert error.value.code == "files_missing" and list(tmp_path.glob("*.partial")) == []


def test_every_encrypted_column_is_checked_with_the_label_that_opens_it(source):
    """عمود مشفر جديد باسم بيانات مرتبطة مختلف يُضاف إلى ``state.LABELS``."""
    from app.audit.events import outbox
    from app.audit.siem import destination
    from app.drafting import critique_record, record
    from app.engines import record as engines
    from app.evidence import record as evidence
    from app.framework import extraction_record
    from app.identity import sso, sso_providers
    from app.integration import store
    from app.integration.sources import coverage
    from app.integration.sources import record as sources
    from app.organization import knowledge_record
    from app.work import store as work_store

    known = {
        keyring.TOTP_COLUMN, keyring.JOB_PAYLOAD_COLUMN, keyring.SCHEDULE_PAYLOAD_COLUMN,
        outbox.EVENT_PAYLOAD_COLUMN, destination.KEY_COLUMN, critique_record.NOTES,
        record.CONTENT, record.CONTEXT, record.CLAIM, engines.INPUTS_COLUMN,
        engines.OUTPUT_COLUMN, evidence.TITLE_COLUMN, evidence.DESCRIPTION_COLUMN,
        sso.VERIFIER_COLUMN, sso_providers.SECRET_COLUMN, store.NAME_COLUMN,
        store.METADATA_COLUMN, knowledge_record.CONTENT_COLUMN, knowledge_record.REASON_COLUMN,
        extraction_record.TEXT, *work_store.TEXT_COLUMNS, sources.NAME, sources.FOLDER,
        sources.CURSOR, sources.PATH, coverage.DECISION,
    }  # fmt: skip
    with source.db.connect() as conn:
        names = {f"{t.full}.{c}" for t in state.tables(conn) for c in t.columns
                 if c.endswith("_enc")}  # fmt: skip
        assert {state.LABELS.get(n, n.removesuffix("_enc")) for n in names} == known
        with conn.transaction():
            facts = state.inspect(conn, state.tables(conn), key_provider())
    assert facts["fields"]["identity.users.mfa_secret_enc"] == [2, 0]
    assert facts["fields"]["integration.imported_files.name_enc"] == [4, 0]
    for name in ("sources.name_enc", "sources.scan_cursor_enc", "source_items.path_enc"):
        assert facts["fields"][f"integration.{name}"] == [2, 0]


# --- سطر الأوامر والسرية ---


def _env(monkeypatch, db, files):
    values = {"HOST": db.host, "PORT": str(db.port), "NAME": db.dbname, "OWNER_USER": db.user,
              "OWNER_PASSWORD": db.password, "CONNECT_TIMEOUT_SECONDS": "5"}  # fmt: skip
    for name, value in values.items():
        monkeypatch.setenv(f"MANSATI_DB_{name}", value)
    monkeypatch.setenv("MANSATI_FILES_DIR", str(files))


def test_the_commands_and_nothing_private_in_file_or_output(source, target, tmp_path, monkeypatch,
                                                            capsys):  # fmt: skip
    folder, files = tmp_path / "backups", tmp_path / "restored"
    folder.mkdir()
    _env(monkeypatch, source.db, source.files)
    assert cli.main(["latest", str(folder)]) == 1
    assert cli.main(["create", str(folder)]) == 0
    (path,) = folder.iterdir()
    assert cli.main(["check", str(path)]) == 0
    assert cli.main(["latest", str(folder)]) == 0
    restoring = ["restore", str(path), "--database", target.dbname, "--files", str(files)]
    assert cli.main(restoring) == 0
    assert cli.main(restoring) == 1  # لم تعد فارغة
    out = capsys.readouterr().out
    assert "القاعدة ليست فارغة" in out and "جلسات أُنهيت: 2" in out
    data = path.read_bytes()
    private = [source.db.password, "تجريبي", "example.test", "SAMPLE",
               *(str(t) for t in source.tenants)]  # fmt: skip
    for text in private:
        assert text not in out and text.encode() not in data
    if path.stat().st_mode & 0o077:  # Windows لا يطبق أذونات POSIX
        import sys

        assert sys.platform == "win32"


def test_latest_reports_an_old_backup_and_an_unreadable_one(source, tmp_path, monkeypatch, capsys):
    _env(monkeypatch, source.db, source.files)
    backup(source, tmp_path, now=datetime.now(UTC) - timedelta(hours=25))
    (tmp_path / "x.mbak").write_bytes(b"x")
    assert cli.main(["latest", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "عمرها 25.0 ساعة" in out and "لا تُفتح: 1" in out


def test_command_errors_show_no_data(source, tmp_path, monkeypatch, capsys):
    _env(monkeypatch, replace(source.db, dbname="mansati_missing"), source.files)
    assert cli.main(["create", str(tmp_path)]) == 1
    assert cli.main(["check", str(tmp_path / "none.mbak")]) == 1
    monkeypatch.delenv("MANSATI_DB_NAME")
    assert cli.main(["create", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "OperationalError" in out and "FileNotFoundError" in out and "MANSATI_DB_NAME" in out
    assert source.db.password not in out and list(tmp_path.glob("*.partial")) == []


def test_a_review_exit_code_when_the_source_had_a_fault(source, tmp_path, monkeypatch, capsys):
    _env(monkeypatch, source.db, source.files)
    monkeypatch.setattr(state, "warnings", lambda facts: ["سلاسل تدقيق مكسورة: 1"])
    assert cli.main(["create", str(tmp_path)]) == cli.REVIEW
    assert "للمراجعة" in capsys.readouterr().out


def test_before_the_contract_merge_the_backup_works_and_says_it_is_not_logged(
        source, tmp_path, monkeypatch, capsys, without_backup_contracts):  # noqa: F811  # fmt: skip
    _env(monkeypatch, source.db, source.files)
    before = len(events(source.db, source.tenants[0]))
    assert cli.main(["create", str(tmp_path)]) == 0
    assert "لم يُكتب حدث تدقيق" in capsys.readouterr().out
    assert len(events(source.db, source.tenants[0])) == before


def test_a_manifest_that_does_not_match_its_rows_is_refused(tmp_path):
    out = io.BytesIO()
    writer = ar.Writer(out, key_provider(), service.uuid4(), NOW)
    writer.json(ar.TABLE, {"table": "a.b"})
    writer.record(ar.ROWS, b"1\n")
    writer.manifest({"files": {"count": 0}, "tables": {"a.b": [2, "x"]}})
    with pytest.raises(BackupError):
        (tmp_path / "a").write_bytes(out.getvalue())
        with (tmp_path / "a").open("rb") as handle:
            service.check(handle, tmp_path / "a", key_provider())


# --- انتهاء النسخ (T-213-cont) ---


def _days(status="قرار"):
    return Setting("backup.retention_days", 35, "days", status, "اختبار")


def _aged(source, folder, *ages):
    return [backup(source, folder, now=NOW - timedelta(days=age)).path for age in ages]


def prune(folder, *, apply=True, days=None, held=False):
    return service.prune(folder, key_provider(), days or _days(), NOW, apply=apply,
                         held=lambda: held)  # fmt: skip


def test_prune_deletes_only_backups_past_the_decided_period(source, tmp_path):
    old, edge, new = _aged(source, tmp_path, 36, 35, 1)
    (tmp_path / "x.mbak").write_bytes(b"x")
    (tmp_path / "note.txt").write_text("x")
    listed = prune(tmp_path, apply=False)
    assert (listed.expired, listed.deleted, listed.unreadable) == (1, 0, 1) and old.exists()
    assert prune(tmp_path).deleted == 1
    left = {p.name for p in tmp_path.iterdir() if p.is_file()}
    assert left == {edge.name, new.name, "x.mbak", "note.txt"}


@pytest.mark.parametrize("why", ["assumed", "held"])
def test_prune_deletes_nothing_without_a_decision_or_under_a_hold(source, tmp_path, why):
    paths = _aged(source, tmp_path, 40, 1)
    done = prune(tmp_path, days=_days("تقدير" if why == "assumed" else "قرار"), held=why == "held")
    assert (done.expired, done.deleted) == (1, 0) and done.refusal
    assert all(p.exists() for p in paths)


def test_prune_keeps_the_newest_even_when_it_is_old(source, tmp_path):
    older, newest = _aged(source, tmp_path, 60, 50)
    done = prune(tmp_path)
    assert (done.deleted, done.kept_newest) == (1, True)
    assert newest.exists() and not older.exists()


def test_prune_checks_the_newest_fully_before_deleting_the_older(source, tmp_path):
    older, newest = _aged(source, tmp_path, 60, 1)
    data = bytearray(newest.read_bytes())
    data[-20] ^= 1  # ترويسته وأول سجل سليمان
    newest.write_bytes(bytes(data))
    with pytest.raises(BackupError):
        prune(tmp_path)
    assert older.exists()


def test_the_prune_command_lists_and_refuses_with_the_shipped_setting(
        source, tmp_path, monkeypatch, capsys):  # fmt: skip
    _env(monkeypatch, source.db, source.files)
    now = datetime.now(UTC)
    paths = [backup(source, tmp_path, now=now - timedelta(days=d)).path for d in (60, 0)]
    assert cli.main(["prune", str(tmp_path)]) == 0
    assert cli.main(["prune", str(tmp_path), "--apply"]) == 1
    out = capsys.readouterr().out
    assert "ليست قراراً" in out and all(p.exists() for p in paths)


def test_any_active_hold_of_any_tenant_is_seen(source, tmp_path):
    assert service.any_hold(source.db) is False
    with source.db.connect() as conn, tenant_scope(conn, source.tenants[1]):
        conn.execute("INSERT INTO audit.retention_holds (tenant_id, id, reason_ar, placed_by,"
                     " placed_at) VALUES (%s, %s, 'س', %s, now())",
                     (source.tenants[1], uuid4(), uuid4()))  # fmt: skip
    assert service.any_hold(source.db) is True
