"""T-016: الموصل ``file_import`` بلا قاعدة: الصلاحية والرخصة والقدرة، والمرفقات حتى حد العمق،
والتدقيق خلف العقد (C19، DS-07.R011، DS-12.R005).

المزيفات تستبدل الحفظ والمخزن **وكاتب التدقيق دائماً**، فلا يتغير سلوك هذه الاختبارات حين يضم العقد
إجراءي التدقيق (درس T-015).
"""

from __future__ import annotations

import dataclasses
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime

import pytest

from app.commercial.api import LicenseState
from app.integration import file_import as module
from app.integration.api import (
    ConnectorRefused,
    FileImport,
    FileRejected,
    ImportLimits,
)
from app.integration.port import Connector
from app.integration.store import ImportedFileNotFound
from app.policy.api import CapabilityDecision, PermissionDenied, Subject
from app.shared.contracts import load_schema
from tests import file_samples as s

T0 = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)
TENANT = uuid.uuid4()


class FakeStore:
    def __init__(self) -> None:
        self.blobs: dict[tuple[uuid.UUID, str], bytes] = {}

    def put(self, conn, tenant_id, sha256, data) -> None:
        self.blobs[(tenant_id, sha256)] = data

    def get(self, conn, tenant_id, sha256) -> bytes:
        return self.blobs[(tenant_id, sha256)]


ALLOWED = CapabilityDecision(True, "allowed")


class Gate:
    def __init__(self, decision=ALLOWED) -> None:
        self.decision, self.calls = decision, []

    def capability_check(self, tenant_id, name):
        self.calls.append((tenant_id, name))
        return self.decision


@pytest.fixture
def fakes(monkeypatch):
    rows, audits = {}, []

    @contextmanager
    def scoped(conn, tenant_id):
        yield conn

    def load(conn, tenant_id, file_id):
        if file_id not in rows:
            raise ImportedFileNotFound("x")
        return rows[file_id]

    monkeypatch.setattr(module, "scoped", scoped)
    monkeypatch.setattr(module, "insert", lambda conn, record: rows.__setitem__(record.id, record))
    monkeypatch.setattr(module, "load", load)
    monkeypatch.setattr(module, "append", lambda conn, **kw: audits.append(kw))
    return rows, audits


def connector(**over) -> FileImport:
    limits = dataclasses.replace(ImportLimits.from_defaults(), **over)
    return FileImport(limits, FakeStore(), Gate(), clock=lambda: T0)  # type: ignore[arg-type]


def system(state=LicenseState.ACTIVE, tenant=TENANT) -> Subject:
    return Subject.for_system(tenant, state)


def test_file_import_is_an_inbound_tenant_connector_without_secret():
    conn: Connector = connector()
    assert (conn.kind, conn.direction, conn.scope, conn.secret_ref) == (
        "file_import", "inbound", "tenant", None)  # fmt: skip


def test_import_stores_record_and_encrypted_bytes(fakes):
    rows, _ = fakes
    files = connector()
    result = files.import_file(None, system(), s.png(), "chart.png")
    record = result.file
    assert rows[record.id] == record
    assert (record.media_type, record.depth, record.parent_id, record.imported_at) == (
        "image/png", 0, None, T0)  # fmt: skip
    assert files.store.blobs[(TENANT, record.sha256)] == s.png()
    assert files.capabilities.calls == [(TENANT, "connector.files")]
    assert files.get(None, system(), record.id) == record
    assert files.read(None, system(), record.id) == s.png()


@pytest.mark.parametrize(
    "state", [LicenseState.EXPIRED, LicenseState.CLOCK_ROLLBACK, LicenseState.INVALID, None]
)
def test_licence_states_without_write_deny_import(fakes, state):
    files = connector()
    with pytest.raises(PermissionDenied):
        files.import_file(None, system(state), s.png(), "chart.png")
    assert files.capabilities.calls == []


def test_grace_allows_import_and_expired_still_reads(fakes):
    files = connector()
    record = files.import_file(None, system(LicenseState.GRACE), s.png(), "c.png").file
    assert files.get(None, system(LicenseState.EXPIRED), record.id) == record
    with pytest.raises(PermissionDenied):
        files.get(None, system(LicenseState.INVALID), record.id)


def test_users_cannot_import_directly(fakes):
    from app.policy.api import Grant, Role

    admin = Subject(uuid.uuid4(), TENANT, frozenset({Grant(Role.SYSTEM_ADMIN)}),
                    LicenseState.ACTIVE)  # fmt: skip
    with pytest.raises(PermissionDenied):
        connector().import_file(None, admin, s.png(), "chart.png")


def test_capability_outside_tier_is_refused(fakes):
    files = connector()
    files.capabilities = Gate(CapabilityDecision(False, "outside_tier", "gov"))
    with pytest.raises(ConnectorRefused) as caught:
        files.import_file(None, system(), s.png(), "chart.png")
    assert (caught.value.code, caught.value.upgrade_tier) == ("outside_tier", "gov")


def test_email_attachments_become_child_files(fakes):
    rows, _ = fakes
    data = s.eml([("r.pdf", s.pdf(), "application/pdf"), ("x.exe", b"MZ\x00\x01", "a/b"),
                  ("fake.png", s.pdf(), "image/png")])  # fmt: skip
    result = connector().import_file(None, system(), data, "mail.eml")
    (child,) = result.attachments
    assert (child.file.media_type, child.file.parent_id, child.file.depth) == (
        "application/pdf", result.file.id, 1)  # fmt: skip
    assert [(r.name, r.code) for r in result.rejected] == [
        ("x.exe", "unsupported_type"), ("fake.png", "extension_mismatch")]  # fmt: skip
    assert len(rows) == 2


def test_nested_emails_extracted_up_to_the_depth_limit(fakes):
    rows, _ = fakes
    result = connector(max_nesting_depth=2).import_file(None, system(), s.nested_eml(3), "m.eml")
    chain, node = [], result
    while node.attachments:
        node = node.attachments[0]
        chain.append((node.file.depth, node.file.media_type))
    assert chain == [(1, "message/rfc822"), (2, "message/rfc822")]
    assert node.skipped_beyond_depth == 1
    assert len(rows) == 3


def test_full_depth_reaches_the_innermost_attachment(fakes):
    result = connector(max_nesting_depth=4).import_file(None, system(), s.nested_eml(3), "m.eml")
    node = result
    for _ in range(4):
        (node,) = node.attachments
    assert (node.file.media_type, node.file.depth) == ("image/png", 4)


def test_rejected_top_level_file_raises(fakes):
    rows, _ = fakes
    with pytest.raises(FileRejected) as caught:
        connector().import_file(None, system(), s.png(), "report.pdf")
    assert caught.value.code == "extension_mismatch"
    assert rows == {}


def test_audit_follows_the_contract(fakes, monkeypatch):
    _, audits = fakes
    data = s.eml([("x.exe", b"MZ\x00\x01", "a/b")])
    monkeypatch.setattr(module, "audit_wired", lambda action: False)
    connector().import_file(None, system(), data, "m.eml")
    assert audits == []
    monkeypatch.setattr(module, "audit_wired", lambda action: True)
    result = connector().import_file(None, system(), data, "m.eml")
    with pytest.raises(FileRejected):
        connector().import_file(None, system(), b"MZ\x00\x01", "a.pdf")
    imported, child_rejected, top_rejected = audits
    assert imported["action"] == "connector.file_imported"
    assert imported["resource_id"] == str(result.file.id)
    assert imported["details"]["sha256"] == result.file.sha256
    assert child_rejected["details"] == {
        "code": "unsupported_type", "depth": 1, "parent_id": str(result.file.id)}  # fmt: skip
    assert (top_rejected["outcome"], top_rejected["details"]["parent_id"]) == ("failure", None)
    assert all("x.exe" not in str(event) and "m.eml" not in str(event) for event in audits)


def test_audit_wired_reads_the_audit_contract():
    actions = load_schema("audit-event")["properties"]["action"]["enum"]
    for action in ("connector.file_imported", "connector.file_rejected"):
        assert module.audit_wired(action) is (action in actions)


# --- المخزن والإجراءات ---


def test_connector_actions_are_system_actions():
    from app.commercial.api import Operation
    from app.policy.authorize import ACTION_OPERATIONS, PERMISSIONS, SYSTEM_ACTIONS

    assert {"connector.import", "imported_file.read"} <= SYSTEM_ACTIONS
    assert ACTION_OPERATIONS["connector.import"] is Operation.WRITE
    assert ACTION_OPERATIONS["imported_file.read"] is Operation.READ
    assert not any("connector.import" in actions for actions in PERMISSIONS.values())


@pytest.fixture
def store(tmp_path, monkeypatch):
    from app.integration.store import FileStore

    store = FileStore(tmp_path / "files")
    monkeypatch.setattr(FileStore, "_key", lambda self, conn, tenant_id: b"k" * 32)
    return store


class NoDatabase:
    """القفل وحده يصل إلى القاعدة في ``put``."""

    def execute(self, query, params) -> None:
        assert "pg_advisory_xact_lock" in query


def test_store_writes_once_and_verifies_on_read(store):
    import hashlib

    data = s.pdf()
    sha = hashlib.sha256(data).hexdigest()
    store.put(NoDatabase(), TENANT, sha, data)
    path = store.path(TENANT, sha)
    assert path == store.root / str(TENANT) / sha[:2] / sha
    stamp = path.stat().st_mtime_ns
    store.put(NoDatabase(), TENANT, sha, data)
    assert path.stat().st_mtime_ns == stamp
    assert store.get(None, TENANT, sha) == data


def test_store_rejects_missing_unknown_format_and_wrong_hash(store):
    import hashlib

    from app.shared.crypto import CryptoError

    with pytest.raises(ImportedFileNotFound):
        store.get(None, TENANT, "0" * 64)
    data = s.pdf()
    sha = hashlib.sha256(data).hexdigest()
    store.put(NoDatabase(), TENANT, sha, data)
    path = store.path(TENANT, sha)
    good = path.read_bytes()
    path.write_bytes(b"\x02" + good[1:])
    with pytest.raises(CryptoError):
        store.get(None, TENANT, sha)
    other = "f" * 64  # المحتوى منسوخ تحت بصمة أخرى: البيانات المرتبطة تمنع فكه
    store.path(TENANT, other).parent.mkdir(parents=True, exist_ok=True)
    store.path(TENANT, other).write_bytes(good)
    with pytest.raises(CryptoError):
        store.get(None, TENANT, other)


def test_store_hash_check_after_decrypt(store, monkeypatch):
    from app.integration import store as store_module
    from app.shared.crypto import CryptoError

    store.put(NoDatabase(), TENANT, "e" * 64, b"not matching")
    with pytest.raises(CryptoError):
        store.get(None, TENANT, "e" * 64)
    assert store_module.FORMAT_V1 == b"\x01"


def test_store_from_env():
    from app.integration.api import ConnectorError, FileStore

    assert str(FileStore.from_env({"MANSATI_FILES_DIR": "/srv/files"}).root).endswith("files")
    with pytest.raises(ConnectorError):
        FileStore.from_env({})
