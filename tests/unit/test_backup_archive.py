"""T-213: صيغة ملف النسخة بلا قاعدة: كل عبث أو قص أو مفتاح آخر يُرفض."""

from __future__ import annotations

import io
import struct
from datetime import UTC, datetime
from uuid import UUID, uuid4

import pytest

from app.audit.backup import archive as ar
from app.audit.backup.state import RowDigest
from app.shared.crypto import LocalFileProvider, add_local_key

NOW = datetime(2027, 1, 5, tzinfo=UTC)


@pytest.fixture
def provider(tmp_path):
    path = tmp_path / "master.keys"
    add_local_key(path)
    return LocalFileProvider(path, "test")


def build(provider, payloads=(b"one", b"two"), backup_id=None) -> bytes:
    out = io.BytesIO()
    writer = ar.Writer(out, provider, backup_id or uuid4(), NOW)
    for payload in payloads:
        writer.record(ar.ROWS, payload)
    writer.manifest({"end": True})
    return out.getvalue()


def read(data, provider):
    return list(ar.records(io.BytesIO(data), provider))


def refused(data, provider) -> str:
    with pytest.raises(ar.BackupError) as error:
        read(data, provider)
    return error.value.code


def split(data) -> tuple[bytes, list[bytes]]:
    """الترويسة، ثم كل سجل بطوله."""
    at = len(ar.MAGIC)
    at += 4 + struct.unpack(">I", data[at : at + 4])[0]
    head, parts = data[:at], []
    while at < len(data):
        size = 4 + struct.unpack(">I", data[at : at + 4])[0]
        parts.append(data[at : at + size])
        at += size
    return head, parts


def test_round_trip_and_nothing_readable_without_the_key(provider):
    data = build(provider, ["نص سري".encode(), b""])
    assert read(data, provider) == [
        (ar.ROWS, "نص سري".encode()), (ar.ROWS, b""), (ar.MANIFEST, b'{"end": true}')]  # fmt: skip
    assert "نص سري".encode() not in data
    header, _ = ar.read_header(io.BytesIO(data))
    assert header.created_at == NOW


def test_every_changed_byte_is_refused(provider):
    data = build(provider)
    for at in range(len(data)):
        changed = bytearray(data)
        changed[at] ^= 1
        assert refused(bytes(changed), provider) in {"damaged", "format", "key_unavailable"}


def test_every_truncation_is_refused(provider):
    data = build(provider)
    for size in range(len(data)):
        assert refused(data[:size], provider) in {"damaged", "format"}


def test_records_cannot_be_dropped_swapped_repeated_added_or_moved(provider):
    same = uuid4()
    head, (one, two, last) = split(build(provider, backup_id=same))
    _, (foreign, *_) = split(build(provider, backup_id=same))
    for parts in ([two, last], [two, one, last], [one, one, two, last], [one, two, last, last],
                  [foreign, two, last], [one, two], [last]):  # fmt: skip
        assert refused(head + b"".join(parts), provider) == "damaged"


def test_a_backup_without_its_master_key_does_not_open(provider, tmp_path):
    other = tmp_path / "other.keys"
    add_local_key(other)
    data = build(provider)
    assert refused(data, LocalFileProvider(other, "test")) == "key_unavailable"
    add_local_key(tmp_path / "master.keys")  # تدوير: القديمة تبقى مقروءة ما بقيت نسختها
    assert len(read(data, LocalFileProvider(tmp_path / "master.keys", "test"))) == 3


def test_limits_are_checked_before_memory_is_used(provider):
    head, _ = split(build(provider))
    assert refused(head + struct.pack(">I", 1 << 31), provider) == "damaged"
    assert refused(ar.MAGIC + struct.pack(">I", 1 << 31), provider) == "damaged"
    out = io.BytesIO()
    writer = ar.Writer(out, provider, uuid4(), NOW)
    writer.record(ar.ROWS, b"0" * (ar.CHUNK_BYTES + 1))
    assert refused(out.getvalue(), provider) == "damaged"


def test_an_unknown_version_is_named(provider, monkeypatch):
    monkeypatch.setattr(ar, "FORMAT_VERSION", 2)
    data = build(provider)
    monkeypatch.setattr(ar, "FORMAT_VERSION", 1)
    assert refused(data, provider) == "format"


def test_a_large_manifest_is_split_and_joined(provider, monkeypatch):
    out = io.BytesIO()
    writer = ar.Writer(out, provider, UUID(int=1), NOW)
    monkeypatch.setattr(ar, "CHUNK_BYTES", 100)
    writer.manifest({"text": "x" * 350})
    found = read(out.getvalue(), provider)
    assert [kind for kind, _ in found] == [ar.MANIFEST_PART] * 3 + [ar.MANIFEST]
    assert b"".join(p for _, p in found) == b'{"text": "' + b"x" * 350 + b'"}'


def test_row_digest_ignores_order_and_chunks_but_not_content():
    def of(*parts):
        found = RowDigest()
        for part in parts:
            found.feed(part)
        return found.result

    assert of(b"a\nb\n") == of(b"b", b"\na", b"\n") and of(b"a\nb\n")[0] == 2
    assert of(b"a\nb\n") != of(b"a\nc\n") and of(b"a\na\n") != of(b"a\n")
