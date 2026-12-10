"""T-016 على PostgreSQL حقيقي: سجل الملفات المستوردة تحت RLS، مشفر، والبايتات مشفرة في المخزن،
والمرفقات ملفات فرعية، والرخصة، والتدقيق خلف العقد (C19، DS-07.R011)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import psycopg
import pytest

from app.commercial.api import LicenseState
from app.integration.api import (
    FileImport,
    FileRejected,
    FileStore,
    ImportedFileNotFound,
    ImportLimits,
)
from app.integration.file_import import IMPORTED_ACTION, REJECTED_ACTION, audit_wired
from app.policy.api import CapabilityDecision, PermissionDenied, Subject
from app.shared.crypto import CryptoError
from tests import file_samples as s
from tests.unit.test_integration_files import SAMPLES

T0 = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


class Gate:
    def capability_check(self, tenant_id, name):
        return CapabilityDecision(True, "allowed")


def ensure_tenant(database, tenant_id) -> None:
    with database.owner_conn() as conn:
        conn.execute(
            "INSERT INTO identity.tenants (id, slug, name) VALUES (%s, %s, 'ملفات')"
            " ON CONFLICT (id) DO NOTHING",
            (tenant_id, f"files-{tenant_id.hex[:12]}"),
        )


@pytest.fixture
def tenants(database):
    a, b = uuid.uuid4(), uuid.uuid4()
    ensure_tenant(database, a)
    ensure_tenant(database, b)
    return a, b


@pytest.fixture
def files(tmp_path) -> FileImport:
    return FileImport(ImportLimits.from_defaults(), FileStore(tmp_path / "files"), Gate(),
                      clock=lambda: T0)  # fmt: skip


def system(tenant_id, state=LicenseState.ACTIVE) -> Subject:
    return Subject.for_system(tenant_id, state)


def run(database, files, tenant_id, data, name):
    with database.app_conn() as conn:
        return files.import_file(conn, system(tenant_id), data, name)


@pytest.mark.parametrize(("name", "data", "media"), SAMPLES)
def test_every_format_round_trips(database, files, tenants, name, data, media):
    a, _ = tenants
    result = run(database, files, a, data, name)
    with database.app_conn() as conn:
        loaded = files.get(conn, system(a), result.file.id)
        raw = files.read(conn, system(a), result.file.id)
    assert loaded == result.file
    assert (loaded.media_type, loaded.original_name, raw) == (media, name, data)


def test_name_metadata_and_bytes_are_encrypted_at_rest(database, files, tenants):
    a, _ = tenants
    data = s.docx()
    record = run(database, files, a, data, "تقرير-سري.docx").file
    with database.owner_conn() as conn:
        name_enc, meta_enc = conn.execute(
            "SELECT name_enc, metadata_enc FROM integration.imported_files WHERE id = %s",
            (record.id,),
        ).fetchone()
    assert "تقرير-سري".encode() not in bytes(name_enc)
    assert "تقرير الأداء".encode() not in bytes(meta_enc)
    blob = files.store.path(a, record.sha256).read_bytes()
    assert data not in blob and b"word/document.xml" not in blob
    assert not list((files.store.root / ".tmp").iterdir())


def test_same_bytes_give_same_hash_and_metadata_and_one_blob(database, files, tenants):
    a, _ = tenants
    first = run(database, files, a, s.xlsx(), "u.xlsx").file
    second = run(database, files, a, s.xlsx(), "u.xlsx").file
    assert first.id != second.id
    assert (first.sha256, first.metadata) == (second.sha256, second.metadata)
    assert len(list(files.store.root.rglob(first.sha256))) == 1


def test_rls_isolates_tenants(database, files, tenants):
    a, b = tenants
    record = run(database, files, a, s.png(), "c.png").file
    with database.app_conn() as conn:
        with pytest.raises(ImportedFileNotFound):
            files.get(conn, system(b), record.id)
    with database.app_scope(b) as conn:
        assert conn.execute("SELECT count(*) FROM integration.imported_files").fetchone()[0] == 0
    with database.app_scope(a) as conn:
        assert conn.execute("SELECT count(*) FROM integration.imported_files").fetchone()[0] >= 1


def test_blob_copied_to_another_tenant_does_not_decrypt(database, files, tenants):
    a, b = tenants
    record = run(database, files, a, s.png(), "c.png").file
    target = files.store.path(b, record.sha256)
    target.parent.mkdir(parents=True)
    target.write_bytes(files.store.path(a, record.sha256).read_bytes())
    with database.app_scope(b) as conn, pytest.raises(CryptoError):
        files.store.get(conn, b, record.sha256)


def test_rls_refuses_insert_for_another_tenant(database, tenants):
    a, b = tenants
    with database.app_scope(a) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(
            "INSERT INTO integration.imported_files (tenant_id, id, connector, sha256, media_type,"
            " size_bytes, name_enc, metadata_enc, depth, imported_at) VALUES"
            " (%s, %s, 'file_import', %s, 'image/png', 1, %s, %s, 0, now())",
            (b, uuid.uuid4(), "a" * 64, b"x" * 29, b"x" * 29),
        )


def test_records_are_append_only(database, files, tenants):
    a, _ = tenants
    record = run(database, files, a, s.png(), "c.png").file
    with database.app_scope(a) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("DELETE FROM integration.imported_files WHERE id = %s", (record.id,))


def test_import_into_another_tenants_transaction_is_refused(database, files, tenants):
    a, b = tenants
    with database.app_scope(a) as conn, pytest.raises(Exception, match="مستأجر"):
        files.import_file(conn, system(b), s.png(), "c.png")


def test_nested_email_attachments_are_linked_children(database, files, tenants):
    a, _ = tenants
    result = run(database, files, a, s.nested_eml(1), "m.eml")
    inner = result.attachments[0]
    png = inner.attachments[0]
    with database.app_scope(a) as conn:
        rows = conn.execute(
            "SELECT id, parent_id, depth, media_type FROM integration.imported_files"
            " WHERE id = ANY(%s) ORDER BY depth",
            ([result.file.id, inner.file.id, png.file.id],),
        ).fetchall()
    assert rows == [(result.file.id, None, 0, "message/rfc822"),
                    (inner.file.id, result.file.id, 1, "message/rfc822"),
                    (png.file.id, inner.file.id, 2, "image/png")]  # fmt: skip


@pytest.mark.parametrize("state", [LicenseState.EXPIRED, LicenseState.CLOCK_ROLLBACK])
def test_licence_state_denies_import_but_not_read(database, files, tenants, state):
    a, _ = tenants
    record = run(database, files, a, s.png(), "c.png").file
    with database.app_conn() as conn:
        with pytest.raises(PermissionDenied):
            files.import_file(conn, system(a, state), s.png(), "c.png")
        assert files.get(conn, system(a, state), record.id) == record


def count(database, tenant_id, action) -> int:
    with database.owner_conn() as conn:
        return conn.execute(
            "SELECT count(*) FROM audit.events WHERE tenant_id = %s AND action = %s",
            (tenant_id, action),
        ).fetchone()[0]


def test_audit_events_only_once_the_contract_has_the_actions(database, files, tenants):
    a, _ = tenants
    run(database, files, a, s.eml([("x.exe", b"MZ\x00\x01", "a/b")]), "m.eml")
    with database.app_conn() as conn, pytest.raises(FileRejected):
        files.import_file(conn, system(a), s.png(), "spoofed.pdf")
    assert count(database, a, IMPORTED_ACTION) == (1 if audit_wired(IMPORTED_ACTION) else 0)
    assert count(database, a, REJECTED_ACTION) == (2 if audit_wired(REJECTED_ACTION) else 0)


def test_pdf_metadata_persists_encrypted_and_reloads(database, files, tenants):
    a, _ = tenants
    record = run(database, files, a, s.pdf(info=s.PDF_INFO), "r.pdf").file
    with database.app_conn() as conn:
        loaded = files.get(conn, system(a), record.id)
    assert (loaded.metadata["pages"], loaded.metadata["title"]) == (2, "تقرير الأداء")
    with database.owner_conn() as conn:
        (meta_enc,) = conn.execute(
            "SELECT metadata_enc FROM integration.imported_files WHERE id = %s", (record.id,)
        ).fetchone()
    assert "تقرير الأداء".encode() not in bytes(meta_enc)


def test_msg_attachments_and_embedded_messages_are_linked_children(database, files, tenants):
    a, _ = tenants
    inner = s.msg_streams(attachments=[("chart.png", s.png())], subject="inner", header=24)
    data = s.msg(attachments=[("r.pdf", s.pdf(info=s.PDF_INFO))], embedded=[inner])
    result = run(database, files, a, data, "m.msg")
    pdf_child, msg_child = result.attachments
    (png,) = msg_child.attachments
    ids = [result.file.id, pdf_child.file.id, msg_child.file.id, png.file.id]
    with database.app_scope(a) as conn:
        rows = conn.execute(
            "SELECT id, parent_id, depth, media_type FROM integration.imported_files"
            " WHERE id = ANY(%s) ORDER BY depth, media_type",
            (ids,),
        ).fetchall()
    assert rows == [
        (result.file.id, None, 0, "application/vnd.ms-outlook"),
        (pdf_child.file.id, result.file.id, 1, "application/pdf"),
        (msg_child.file.id, result.file.id, 1, "application/vnd.ms-outlook"),
        (png.file.id, msg_child.file.id, 2, "image/png"),
    ]
    with database.app_conn() as conn:
        child_bytes = files.read(conn, system(a), msg_child.file.id)
        assert files.get(conn, system(a), msg_child.file.id).metadata["subject"] == "inner"
    again = run(database, files, a, data, "m.msg").attachments[1].file
    assert again.sha256 == msg_child.file.sha256  # الرسالة المضمّنة تُكتب بالبايتات نفسها
    assert child_bytes.startswith(b"\xd0\xcf\x11\xe0")
