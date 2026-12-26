# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""خروج الجهة على PostgreSQL حقيقي (C12، T-213-cont): التصدير، وفحصه دون المنصة، والحذف بشهادة،
وأن الجهة الباقية لم يتغير لها صف ولا ملف. قاعدة وملفات لهذا الاختبار وحده."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import psycopg
import pytest
from psycopg import sql
from psycopg.types.json import Json

from app.audit.backup import state
from app.audit.chain import format_timestamp
from app.audit.log import check_chain
from app.audit.tenant_exit import __main__ as cli
from app.audit.tenant_exit import catalogue, deletion, export, store, verify_export
from app.shared import keyring
from app.shared.config import load_defaults
from app.shared.crypto import CryptoError
from app.shared.tenancy import tenant_scope
from tests.proposed_contracts import (  # noqa: F401
    tenant_exit_contracts,
    without_tenant_exit_contracts,
)
from tests.tenant_exit_helpers import (
    NOW,
    SIGNER,
    WINDOW,
    decided,
    later,
    provider,
    public_pem,
    ticking,
    world,
)


@pytest.fixture
def w(database, tmp_path, tenant_exit_contracts, monkeypatch):
    decided(monkeypatch)
    with world(database, tmp_path) as made:
        yield made


def exported(w, target: Path, **kw):
    exit_id = w.approved(store.EXPORT)
    args = {"files": w.files, "signer": SIGNER, "now": NOW} | kw
    found = export.create(w.app, w.leaving, exit_id, target, args["files"], provider(),
                          args["signer"], args["now"])  # fmt: skip
    return exit_id, found


def deleted(w, exit_id, at=None, confirm=None):
    return deletion.run(w.owner, w.leaving, exit_id, confirm or w.slug, w.files, provider(), SIGNER,
                        ticking(at or later(WINDOW)))  # fmt: skip


def refused(code, call, *args, **kw):
    with pytest.raises(store.ExitRefused) as caught:
        call(*args, **kw)
    assert caught.value.code == code, caught.value.message


def read(folder: Path, name: str) -> list[dict]:
    return [json.loads(x) for x in (folder / "tables" / f"{name}.jsonl").read_bytes().splitlines()]


# --- التصدير ---


def test_an_export_carries_everything_the_tenant_owns_and_nothing_else(w, tmp_path):
    before = w.state(w.leaving), w.state(w.staying)
    target = tmp_path / "out"
    exit_id, found = exported(w, target)
    manifest = json.loads((target / "manifest.json").read_bytes())
    with w.owner.connect() as conn:
        tables = catalogue.owned(conn)
        rows = deletion.counts(conn, tables, w.leaving)
    names = {t["table"]: t["rows"] for t in manifest["tables"]}
    # كل جدول للجهة إما مصدَّر بعدد صفوفه، أو متروك بسبب مكتوب، أو سجل التدقيق بصيغته
    assert set(names) | set(catalogue.LEFT_OUT) | {catalogue.EVENTS} == {t.full for t in tables}
    assert {n: c for n, c in names.items() if c} == {
        n: c for n, c in rows.items() if n in names}  # fmt: skip
    assert len([c for c in names.values() if c]) >= 15
    assert found["complete"] and found["evidence"] == 4  # دليلان وملف الإطار وملف مصدر
    # الدليل الأصلي بايتاً ببايت، ومعه اسمه
    index = [json.loads(x) for x in (target / "evidence.jsonl").read_bytes().splitlines()]
    assert json.loads(read(target, "framework.extractions")[0]["text"]) == {
        "text": "نص وثيقة ينتظر"
    }
    assert "خاص بالجهة.png" in {n for row in index for n in row["names"]}
    private = next(r["sha256"] for r in index if "خاص بالجهة.png" in r["names"])
    assert w.leaving.bytes in (target / "evidence" / private).read_bytes()
    # الحقل المشفر مقروء، ومعرّف الجهة الأخرى لا يرد في أي ملف
    events = read(target, "audit.domain_events")
    event = next(e for e in events if e["event_type"] == "sample.happened")
    assert json.loads(event["payload"]) == {"note": "حدث\nبسطرين"} and "payload_enc" not in event
    other = str(w.staying).encode()
    assert not [p for p in target.rglob("*") if p.is_file() and other in p.read_bytes()]
    # الأصل لم يتغير إلا الطلب وأحداثه
    after = w.state(w.leaving), w.state(w.staying)
    assert after[1] == before[1]
    assert {k for k in after[0] if after[0][k] != before[0].get(k)} == {
        "audit.events", "audit.tenant_exits"}  # fmt: skip
    done = w.exit(exit_id)
    assert (done.status, done.result["manifest_sha256"]) == ("done", found["manifest_sha256"])
    assert [a for a, _ in w.events()][-3:] == [
        "tenant.exit_requested", "tenant.exit_approved", "tenant.exported"]  # fmt: skip


def test_a_file_source_leaves_with_its_declaration_and_readable_paths(w, tmp_path):
    """T-410: المصدر وجرده في التصدير بأسمائهما، وبلا بصمات المسارات ولا مؤشر الجرد."""
    target = tmp_path / "out"
    exported(w, target)
    [item] = read(target, "integration.source_items")
    source = next(x for x in read(target, "integration.sources") if x["id"] == item["source_id"])
    assert (source["name"], source["root"]) == ("وثائق تجريبية", "documents")
    assert (
        source["declaration_ar"] and source["declared_by"] and source["folder"].startswith("مجلد/")
    )
    assert item["path"].startswith("تقارير/")
    assert not {"folder_mac", "scan_cursor", "scan_cursor_enc"} & set(source)
    assert not {"path_mac", "path_enc"} & set(item)
    [state] = read(target, "integration.file_processing")
    assert (state["id"], state["state"], state["decision_reason"]) == (
        item["id"], "excluded", "ملف شخصي")  # fmt: skip
    assert not {"attempt_id", "attempt_until"} & set(state)


def test_no_secret_leaves_with_the_export(w, tmp_path):
    with w.owner.connect() as conn:
        secrets = [bytes(v) if isinstance(v, bytes | memoryview) else v.encode() for row in
                   conn.execute(
                       "SELECT u.password_hash, i.token_hash, k.wrapped_key FROM identity.users u"
                       " JOIN identity.invitations i ON i.user_id = u.id"
                       " JOIN identity.tenant_data_keys k ON k.tenant_id = u.tenant_id"
                       " WHERE u.tenant_id = %s", (w.leaving,)) for v in row if v]  # fmt: skip
    assert len(secrets) >= 5
    target = tmp_path / "out"
    exported(w, target)
    whole = b"".join(p.read_bytes() for p in target.rglob("*") if p.is_file())
    assert not [x for x in secrets if x in whole]
    users = read(target, "identity.users")
    assert users and not {"password_hash", "mfa_secret", "mfa_secret_enc"} & set(users[0])


def check_alone(folder: Path, *args: str) -> subprocess.CompletedProcess:
    """الأداة المشحونة مع التصدير، بمفسر معزول ومن مجلد فارغ: لا منصة ولا مكتبات ولا بيئة."""
    env = {k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "PATH")}
    return subprocess.run(  # noqa: S603 - مفسر الاختبار نفسه
        [sys.executable, "-I", "-S", str(folder / "verify_export.py"), str(folder), *args],
        capture_output=True, cwd=folder.parent, env=env, timeout=120, check=False,
    )  # fmt: skip


def test_the_export_is_checked_without_the_platform(w, tmp_path):
    target, key = tmp_path / "out", public_pem(tmp_path / "public.pem")
    exported(w, target)
    done = check_alone(target, "--key", str(key))
    assert done.returncode == 0, done.stdout.decode("utf-8") + done.stderr.decode("utf-8")
    assert check_alone(target).returncode == 3  # بلا مفتاح: ملاحظة لا نجاح صامت
    stranger = tmp_path / "stranger.pem"
    from cryptography.hazmat.primitives import serialization as ser
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

    stranger.write_bytes(Ed25519PrivateKey.generate().public_key().public_bytes(
        ser.Encoding.PEM, ser.PublicFormat.SubjectPublicKeyInfo))  # fmt: skip
    assert check_alone(target, "--key", str(stranger)).returncode == 1


def _reseal(folder: Path, change) -> None:
    """يغيّر البيان ويعيد توقيعه: يثبت أن الفحص لا يكتفي بالتوقيع."""
    manifest = json.loads((folder / "manifest.json").read_bytes())
    change(manifest)
    for name in ("manifest.json", "manifest.jws"):
        (folder / name).unlink()
    export._seal(folder, manifest, SIGNER)


def _rewrite(folder: Path, name: str, change) -> None:
    """يغيّر ملفاً ويصحح بصمته في بيان موقع من جديد."""
    data = change((folder / name).read_bytes())
    (folder / name).write_bytes(data)

    def fix(manifest):
        entry = next(f for f in manifest["files"] if f["path"] == name)
        entry |= {"sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
        if "lines" in entry:
            entry["lines"] = data.count(b"\n")

    _reseal(folder, fix)


def _evidence_name(folder: Path) -> str:
    return next(p for p in (folder / "evidence").iterdir()).relative_to(folder).as_posix()


BREAKS = {
    "صف محذوف": lambda d: (d / "tables/evidence.items.jsonl").write_bytes(b""),
    "ملف ناقص": lambda d: (d / _evidence_name(d)).unlink(),
    "ملف زائد": lambda d: (d / "extra.txt").write_text("x"),
    "بيان معدل": lambda d: (d / "manifest.json").write_bytes(
        (d / "manifest.json").read_bytes() + b" "),
    "توقيع معدل": lambda d: (d / "manifest.jws").write_text(
        (d / "manifest.jws").read_text()[:-4] + "AAAA"),
    "صف زائد موقع": lambda d: _rewrite(d, "tables/evidence.items.jsonl", lambda b: b + b"{}\n"),
    "دليل مبدل موقع": lambda d: _rewrite(d, _evidence_name(d), lambda b: b + b"x"),
    "حدث معدل موقع": lambda d: _rewrite(
        d, "audit/events.jsonl", lambda b: b.replace(b'"success"', b'"failure"', 1)),
    "ذيل السلسلة محذوف": lambda d: _rewrite(
        d, "audit/events.jsonl", lambda b: b"\n".join(b.split(b"\n")[:-3] + b.split(b"\n")[-2:])),
    "سطر غير صالح": lambda d: _rewrite(
        d, "tables/identity.users.jsonl", lambda b: b"x" + b[1:]),
    "بيان بلا جداول": lambda d: _reseal(d, lambda m: m.pop("tables")),
    "لجهة أخرى": lambda d: _reseal(d, lambda m: m["tenant"].update(id=str(uuid.uuid4()))),
    "الفهرس ناقص": lambda d: _rewrite(d, "evidence.jsonl", lambda b: b.split(b"\n", 1)[1]),
}  # fmt: skip


def test_every_change_to_an_export_is_found(w, tmp_path):
    source, key = tmp_path / "out", export.raw_key(SIGNER)
    exported(w, source)
    assert verify_export.check(source, key)["notes"] == []
    for number, (name, damage) in enumerate(BREAKS.items()):
        folder = tmp_path / f"copy{number}"
        shutil.copytree(source, folder)
        damage(folder)
        with pytest.raises(verify_export.Broken):
            verify_export.check(folder, key)
            pytest.fail(f"لم يُكشف: {name}")


def test_what_could_not_be_read_is_named_not_hidden(w, tmp_path):
    path = next(p for p in (w.files / str(w.leaving)).rglob("*") if p.is_file())
    path.unlink()
    target = tmp_path / "out"
    _, found = exported(w, target)
    assert not found["complete"] and len(found["notes"]) == 1
    assert json.loads((target / "manifest.json").read_bytes())["evidence"]["missing"] == [path.name]
    request = w.approved(store.DELETION)
    refused("export_incomplete", deleted, w, request)


def test_a_failed_export_leaves_nothing(w, tmp_path, monkeypatch):
    target = tmp_path / "out"
    exit_id = w.approved(store.EXPORT)
    call = (w.app, w.leaving, exit_id, target, w.files, provider(), SIGNER, NOW)
    with monkeypatch.context() as m:
        m.setattr(store, "finish_export", lambda *a: 1 / 0)
        with pytest.raises(ZeroDivisionError):
            export.create(*call)
    with monkeypatch.context() as m:
        m.setattr(catalogue, "WITHHELD", {})
        refused("unclassified", export.create, *call)
    with monkeypatch.context() as m:
        m.setattr(export, "raw_key", lambda s: b"\1" * 32)
        refused("not_verified", export.create, *call)
    refused("files_missing", export.create, *call[:4], None, *call[5:])
    assert not target.exists() and not target.with_name("out.partial").exists()
    assert w.exit(exit_id).status == "approved"
    export.create(*call)
    refused("not_approved", export.create, *call)  # لا يُنفذ الطلب مرتين
    again = w.approved(store.EXPORT)
    refused("target_exists", export.create, w.app, w.leaving, again, *call[3:])


# --- الحذف ---


def test_deletion_removes_the_tenant_and_leaves_the_other_byte_for_byte(w, tmp_path):
    exported(w, tmp_path / "out")
    request = w.approved(store.DELETION)
    other, shared, mine = w.state(w.staying), w.shared(), w.state(w.leaving)
    token, found = deleted(w, request)
    assert w.state(w.staying) == other and w.shared() == shared
    left = {k: v[0] for k, v in w.state(w.leaving).items() if v[0]}
    assert set(left) == {"audit.events", "audit.tenant_exits", "identity.tenants",
                         "policy.decision_log"}  # fmt: skip
    # ما بقي لم يُمس: السلسلة تزيد ولا تنقص، وباقي الجداول كما كانت
    for name in ("identity.tenants", "policy.decision_log"):
        assert w.state(w.leaving)[name] == mine[name]
    with w.owner.connect() as conn:
        assert check_chain(conn, w.leaving).intact and check_chain(conn, w.staying).intact
    removed = {k: v[0] for k, v in mine.items()
               if k not in catalogue.KEPT and v[0] and "/" not in k}  # fmt: skip
    assert found["removed"]["tables"] == removed
    assert found["removed"]["files"] == len([k for k in mine if "/" in k]) == 4
    assert not (w.files / str(w.leaving)).exists()
    # الجهة الباقية تعمل: دليلها يُفتح بمفتاحها
    from app.integration.api import FileStore

    with w.app.connect() as conn, tenant_scope(conn, w.staying):
        sha = conn.execute("SELECT sha256 FROM integration.imported_files LIMIT 1").fetchone()[0]
        assert FileStore(w.files).get(conn, w.staying, sha)
    # الشهادة تثبت بالأداة المستقلة، وتسمي ما بقي
    assert verify_export.payload(token, verify_export.CERTIFICATE_TYPE,
                                 export.raw_key(SIGNER)) == found  # fmt: skip
    remains = {r["what"]: r["rows"] for r in found["remains"]}
    assert set(remains) == {*catalogue.KEPT, "backups"} and remains["backups"] is None
    assert remains["audit.events"] >= 5 and found["not_checked"]
    assert found["basis"]["kind"] == "export"
    assert [a for a, _ in w.events()][-2:] == ["tenant.data_erased", "tenant.deletion_certified"]
    assert w.exit(request).certificate == token
    refused("not_approved", deleted, w, request)


def test_the_old_file_does_not_open_after_the_key_is_gone(w, tmp_path):
    path = next(p for p in (w.files / str(w.leaving)).rglob("*") if p.is_file())
    kept = path.read_bytes()
    deleted(w, w.approved(store.DELETION, "وثيقة 12"))
    path.parent.mkdir(parents=True)
    path.write_bytes(kept)
    from app.integration.api import FileStore

    with w.app.connect() as conn, tenant_scope(conn, w.leaving), pytest.raises(CryptoError):
        FileStore(w.files).get(conn, w.leaving, path.name)


def unchanged(w, code, call, *args, **kw):
    """يُرفض بلا أثر: لا صف ولا ملف لأي من الجهتين."""
    before = w.state(w.leaving), w.state(w.staying)
    refused(code, call, *args, **kw)
    assert (w.state(w.leaving), w.state(w.staying)) == before


def test_deletion_is_refused_without_an_export_or_a_waiver(w):
    unchanged(w, "no_export", deleted, w, w.approved(store.DELETION))


def test_deletion_waits_for_the_window_and_the_exact_name(w):
    request = w.approved(store.DELETION, "وثيقة 12")
    unchanged(w, "window", deleted, w, request, later(WINDOW - 0.01))
    unchanged(w, "not_confirmed", deleted, w, request, confirm=w.slug + "x")
    unchanged(w, "unknown_exit", deleted, w, uuid.uuid4())
    refused("files_missing", deletion.run, w.owner, w.leaving, request, w.slug,
            w.files / "nowhere", provider(), SIGNER, ticking(later(WINDOW)))  # fmt: skip
    deleted(w, request)


def test_a_folder_that_is_not_the_store_stops_deletion(w, tmp_path):
    """مجلد خاطئ كان سيحذف الصفوف، ويترك الملفات، وتقول الشهادة إنها زالت."""
    request = w.approved(store.DELETION, "وثيقة 12")
    wrong = tmp_path / "wrong"
    wrong.mkdir()
    unchanged(w, "files_missing", deletion.run, w.owner, w.leaving, request, w.slug, wrong,
              provider(), SIGNER, ticking(later(WINDOW)))  # fmt: skip
    next(p for p in (w.files / str(w.leaving)).rglob("*") if p.is_file()).unlink()
    assert deleted(w, request)[1]["removed"]["files_absent"] == 1


def test_data_that_changed_after_the_export_needs_a_new_one(w, tmp_path):
    exported(w, tmp_path / "out")
    request = w.approved(store.DELETION)
    w.benches[0].seed("model_invocations")
    unchanged(w, "export_stale", deleted, w, request)
    exported(w, tmp_path / "out2")  # تصدير أحدث يكفي، والطلب نفسه والنافذة نفسها
    assert deleted(w, request)[1]["basis"]["kind"] == "export"


def test_a_legal_hold_stops_deletion(w):
    request = w.approved(store.DELETION, "وثيقة 12")
    with w.owner.connect() as conn:
        conn.execute("INSERT INTO audit.retention_holds (tenant_id, id, reason_ar, placed_by,"
                     " placed_at) VALUES (%s, %s, 'قضية', %s, %s)",
                     (w.leaving, uuid.uuid4(), uuid.uuid4(), NOW))  # fmt: skip
    unchanged(w, "held", deleted, w, request)


def test_a_hold_of_another_tenant_does_not_stop_it(w):
    request = w.approved(store.DELETION, "وثيقة 12")
    with w.owner.connect() as conn:
        conn.execute("INSERT INTO audit.retention_holds (tenant_id, id, reason_ar, placed_by,"
                     " placed_at) VALUES (%s, %s, 'قضية', %s, %s)",
                     (w.staying, uuid.uuid4(), uuid.uuid4(), NOW))  # fmt: skip
    other = w.state(w.staying)
    deleted(w, request)
    assert w.state(w.staying) == other


def test_deletion_refuses_while_the_platform_is_connected(w):
    request = w.approved(store.DELETION, "وثيقة 12")
    with w.app.connect():
        refused("platform_running", deleted, w, request)
    deleted(w, request)


def test_the_application_role_cannot_delete_or_forge_a_certificate(w):
    request = w.approved(store.DELETION, "وثيقة 12")
    refused("role", deletion.run, w.app, w.leaving, request, w.slug, w.files, provider(), SIGNER,
            ticking(later(WINDOW)))  # fmt: skip
    for query in (
        "UPDATE audit.tenant_exits SET certificate = 'x' WHERE id = %s",
        "DELETE FROM audit.tenant_exits WHERE id = %s",
        "DELETE FROM audit.events WHERE id = %s",
    ):
        with (w.app.connect() as conn, pytest.raises(psycopg.errors.InsufficientPrivilege),
              tenant_scope(conn, w.leaving)):  # fmt: skip
            conn.execute(query, (request,))
    with (w.app.connect() as conn, pytest.raises(psycopg.errors.CheckViolation),
          tenant_scope(conn, w.leaving)):  # fmt: skip
        conn.execute("UPDATE audit.tenant_exits SET status = 'erased', result = '{}'"
                     " WHERE id = %s", (request,))  # fmt: skip
    with w.app.connect() as conn, tenant_scope(conn, w.staying):
        refused("unknown_exit", store.find, conn, w.staying, request)


def test_an_interrupted_deletion_resumes_and_counts_late_rows(w, monkeypatch):
    request = w.approved(store.DELETION, "وثيقة 12")
    with monkeypatch.context() as m:
        m.setattr(shutil, "rmtree", lambda path: None)
        refused("files_left", deleted, w, request)
    found = w.exit(request)
    assert found.status == "erased" and found.certificate is None
    with w.owner.connect() as conn:  # عمل كان جارياً كتب صفاً بعد المرحلة الأولى
        conn.execute("INSERT INTO audit.event_cursors (tenant_id, subscriber, position, updated_at)"
                     " VALUES (%s, 'late.writer', 1, %s)", (w.leaving, NOW))  # fmt: skip
    with w.app.connect(), pytest.raises(store.ExitRefused, match="أوقف"):
        deleted(w, request)
    shown = deletion.plan(w.owner, w.leaving, request, w.files, provider(), later(WINDOW))
    assert shown.tables == {"audit.event_cursors": 1} and shown.refusals == []
    other = w.state(w.staying)
    _, certificate = deleted(w, request)
    assert certificate["removed"]["rows"] == found.result["rows"] + 1
    assert w.state(w.staying) == other and not (w.files / str(w.leaving)).exists()


def test_the_certificate_dates_the_check_after_the_check(w, monkeypatch):
    """وقت الفحص يُقرأ بعد إعادة العد، لا من بداية الأمر، وفي الإكمال بعد انقطاع أيضاً."""
    request, start = w.approved(store.DELETION, "وثيقة 12"), later(WINDOW)
    with monkeypatch.context() as m:
        m.setattr(shutil, "rmtree", lambda path: None)
        refused("files_left", deleted, w, request, start)
    refused("clock", deleted, w, request, start - timedelta(days=1))
    assert w.exit(request).status == "erased"
    order = []
    real, clock = deletion.counts, ticking(start + timedelta(hours=5))
    monkeypatch.setattr(deletion, "counts", lambda *a: order.append("count") or real(*a))

    def read_clock():
        order.append("clock")
        return clock()

    _, found = deletion.run(w.owner, w.leaving, request, w.slug, w.files, provider(), SIGNER,
                            read_clock)  # fmt: skip
    assert order[0] == "clock" and order[-1] == "clock" and "count" in order[1:-1]
    erased, checked = found["removed"]["erased_at"], found["checked"]["at"]
    assert erased == format_timestamp(start)
    assert checked == format_timestamp(start + timedelta(hours=5, minutes=1)) > erased
    assert w.exit(request).finished_at == start + timedelta(hours=5, minutes=1)


def test_one_run_dates_the_check_after_the_erasure(w):
    _, found = deleted(w, w.approved(store.DELETION, "وثيقة 12"))
    assert found["checked"]["at"] == format_timestamp(later(WINDOW) + timedelta(minutes=1))
    assert found["removed"]["erased_at"] == format_timestamp(later(WINDOW))


# --- الاكتمال: كل جدول، ولو أُضيف بعد هذا الاختبار ---


def _value(kind: str, name: str):
    """قيمة صالحة لنوع العمود. النص 64 خانة ست عشرية فيصلح بصمة ومعرّفاً."""
    text = uuid.uuid4().hex * 2
    if kind.endswith("[]"):
        return [_value(kind[:-2], name)]
    for start, value in (
        ("uuid", uuid.uuid4()), ("text", text), ("character", text[:3]), ("boolean", True),
        ("bigint", 7), ("integer", 7), ("smallint", 7), ("numeric", 7), ("double", 7.5),
        ("jsonb", Json({"k": text})), ("date", NOW.date()), ("timestamp", NOW), ("bytea", b"x"),
    ):  # fmt: skip
        if kind.startswith(start):
            return value
    raise AssertionError(f"نوع عمود جديد بلا قيمة تجريبية: {kind} ({name})")


def _row_in_every_table(w, tenant_id) -> dict[str, dict[str, str]]:
    """صف في كل جدول للجهة بلا قائمة مكتوبة. القيود تُزال من هذه القاعدة المؤقتة وحدها."""
    marks: dict[str, dict[str, str]] = {}
    with w.owner.connect() as conn, tenant_scope(conn, tenant_id):
        for table, name in conn.execute(
            "SELECT conrelid::regclass::text, conname FROM pg_constraint c JOIN pg_namespace n"
            " ON n.oid = c.connamespace WHERE contype IN ('c', 'f') AND conrelid <> 0"
            " AND nspname !~ '^pg_' AND nspname <> 'information_schema' ORDER BY contype DESC"
        ).fetchall():
            conn.execute(sql.SQL("ALTER TABLE {} DROP CONSTRAINT IF EXISTS {}").format(
                sql.Identifier(*table.split(".")), sql.Identifier(name)))  # fmt: skip
        conn.execute("SET LOCAL session_replication_role = replica")
        for table in catalogue.owned(conn):
            if table.full in catalogue.KEPT or table.full == catalogue.KEYS:
                continue
            kinds = dict(d.replace(" not null", "").split(" ", 1) for d in table.definition)
            row = {c: _value(kinds[c], c) for c in table.columns}
            row["tenant_id"] = tenant_id
            for column in (c for c in table.columns if c.endswith("_enc")):
                full = f"{table.full}.{column}"
                mark = f"علامة {uuid.uuid4()}"
                marks.setdefault(table.full, {})[column.removesuffix("_enc")] = mark
                label = state.LABELS.get(full, full.removesuffix("_enc"))
                row[column] = keyring.encrypt_field(conn, tenant_id, label, row["id"], mark)
            conn.execute(
                sql.SQL("INSERT INTO {} ({}) OVERRIDING SYSTEM VALUE VALUES ({})").format(
                    table.identifier, sql.SQL(", ").join(map(sql.Identifier, row)),
                    sql.SQL(", ").join(sql.Placeholder() * len(row))),
                list(row.values()))  # fmt: skip
        conn.execute("SET LOCAL session_replication_role = origin")
    return marks


def test_a_table_nobody_listed_is_exported_deleted_and_certified(w, tmp_path):
    """جدول يضيفه غيرنا (كما أضاف T-214-cont ``framework.extractions``) لا يحتاج تعديلاً هنا."""
    with w.owner.connect() as conn:
        conn.execute("CREATE TABLE framework.added_later (tenant_id uuid NOT NULL,"
                     " id uuid PRIMARY KEY, body_enc bytea, note text);"
                     "GRANT SELECT ON framework.added_later TO mansati_app")  # fmt: skip
    marks = _row_in_every_table(w, w.leaving)
    _row_in_every_table(w, w.staying)
    assert {"framework.added_later", "framework.extractions", "drafting.claims",
            "work.projects", "work.tasks",
            "work.agent_snapshots", "work.steps", "work.run_waits",
            "work.artifact_versions", "work.artifact_blocks"} <= set(marks)  # fmt: skip
    with w.owner.connect() as conn:
        tables = catalogue.owned(conn)
    # التشغيل بلا نص مشفر، فلا علامة له؛ وفحوص التصدير والحذف أدناه تشمله من الفهرس.
    assert "work.runs" in {t.full for t in catalogue.exported(tables)}
    assert "work.runs" in {t.full for t in catalogue.erased(tables)}
    target = tmp_path / "out"
    exported(w, target)
    for table in catalogue.exported(tables):
        rows = read(target, table.full)
        assert rows, f"جدول خرج فارغاً: {table.full}"
        for column, mark in marks.get(table.full, {}).items():
            if f"{table.full}.{column}_enc" not in catalogue.WITHHELD:
                assert mark in {r[column] for r in rows}, (table.full, column)
    other, mine = w.state(w.staying), w.state(w.leaving)
    _, found = deleted(w, w.approved(store.DELETION, "وثيقة 12"))
    gone = {t.full for t in catalogue.erased(tables)}
    assert gone == {t.full for t in tables} - set(catalogue.KEPT)
    assert found["removed"]["tables"] == {n: mine[n][0] for n in gone}
    assert min(found["removed"]["tables"].values()) >= 1
    assert found["checked"]["tables_empty"] == len(gone)
    after = w.state(w.leaving)
    assert not {n for n in gone if after[n][0]}
    assert w.state(w.staying) == other


def test_a_certificate_is_not_issued_over_rows_left_behind(w, monkeypatch):
    request = w.approved(store.DELETION, "وثيقة 12")
    real = deletion.counts
    calls = []

    def counts(conn, tables, tenant_id):
        calls.append(1)
        return {"evidence.items": 1} if len(calls) == 3 else real(conn, tables, tenant_id)

    monkeypatch.setattr(deletion, "counts", counts)
    refused("rows_left", deleted, w, request)
    assert w.exit(request).status == "erased" and w.exit(request).certificate is None


def test_a_wrong_count_rolls_the_whole_deletion_back(w, monkeypatch):
    request = w.approved(store.DELETION, "وثيقة 12")
    monkeypatch.setattr(deletion, "counts", lambda *a: {"evidence.items": 99})
    before = w.state(w.leaving)
    refused("count_mismatch", deleted, w, request)
    assert w.state(w.leaving) == before


def test_a_link_in_the_file_store_is_not_followed(w, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep").write_text("x")
    shutil.rmtree(w.files / str(w.leaving))
    try:
        (w.files / str(w.leaving)).symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("لا صلاحية لإنشاء رابط على هذا النظام")
    request = w.approved(store.DELETION, "وثيقة 12")
    unchanged_rows = w.state(w.staying)
    refused("files_path", deleted, w, request)
    assert (outside / "keep").exists() and w.exit(request).status == "approved"
    assert w.state(w.staying) == unchanged_rows


# --- القاعدة وما يصنف ---


def test_only_one_foreign_key_crosses_without_the_tenant(w):
    """المشغلات موقوفة وقت الحذف، فلا يجوز أن يشير صف جهة إلى صف جهة أخرى أصلاً."""
    with w.owner.connect() as conn:
        found = conn.execute(
            "SELECT conrelid::regclass::text, confrelid::regclass::text FROM pg_constraint"
            " WHERE contype = 'f' AND pg_get_constraintdef(oid) NOT LIKE '%%tenant_id%%'"
            " ORDER BY 1").fetchall()  # fmt: skip
        crossed = conn.execute(
            "SELECT count(*) FROM audit.event_inbox i JOIN audit.domain_events e ON e.id ="
            " i.event_id WHERE e.tenant_id <> i.tenant_id").fetchone()[0]  # fmt: skip
    assert found == [("audit.event_inbox", "audit.domain_events"),
                     ("framework.library_pages", "framework.library_documents")]  # fmt: skip
    assert crossed == 0


def test_every_named_table_and_column_exists(w):
    with w.owner.connect() as conn:
        tables = {t.full: t for t in catalogue.owned(conn)}
    assert set(catalogue.LEFT_OUT) | set(catalogue.KEPT) <= set(tables)
    for name in catalogue.WITHHELD:
        table, column = name.rsplit(".", 1)
        assert column in tables[table].columns


# --- قبل القرار وقبل العقد ---


def test_the_shipped_settings_refuse_both_until_the_owner_decides(w, tmp_path, monkeypatch):
    export_id, delete_id = w.approved(store.EXPORT), w.approved(store.DELETION, "وثيقة 12")
    decided(monkeypatch, export_protection=2)
    refused("decision_pending", w.approved, store.EXPORT)
    monkeypatch.undo()
    shipped = load_defaults()
    for name in ("export_protection", "export_window_days"):
        assert shipped[f"tenant_exit.{name}"].status != "قرار"
    # monkeypatch.undo أزال العقد المقترح أيضاً: الرفض بالعقد أو بالقرار، وفي الحالين لا أثر
    before = w.state(w.leaving)
    for call in (lambda: deleted(w, delete_id),
                 lambda: export.create(w.app, w.leaving, export_id, tmp_path / "out", w.files,
                                       provider(), SIGNER, NOW)):  # fmt: skip
        with pytest.raises(store.ExitRefused) as caught:
            call()
        assert caught.value.code in ("decision_pending", "contract_pending")
    assert w.state(w.leaving) == before and not (tmp_path / "out").exists()


def test_nothing_starts_before_the_contract_has_its_events(
    database, tmp_path, without_tenant_exit_contracts, monkeypatch
):
    decided(monkeypatch)
    with world(database, tmp_path) as w:
        for kind in (store.EXPORT, store.DELETION):
            refused("contract_pending", w.approved, kind)


# --- سطر الأوامر ---


@pytest.fixture
def command(w, tmp_path, monkeypatch, capsys):
    from cryptography.hazmat.primitives import serialization as ser

    key = tmp_path / "sign.pem"
    key.write_bytes(SIGNER.private_key.private_bytes(
        ser.Encoding.PEM, ser.PrivateFormat.PKCS8, ser.NoEncryption()))  # fmt: skip
    for prefix, db in (("APP", w.app), ("OWNER", w.owner)):
        monkeypatch.setenv(f"MANSATI_DB_{prefix}_USER", db.user)
        monkeypatch.setenv(f"MANSATI_DB_{prefix}_PASSWORD", db.password)
    for name, value in (("HOST", w.app.host), ("PORT", w.app.port), ("NAME", w.app.dbname),
                        ("CONNECT_TIMEOUT_SECONDS", 5)):  # fmt: skip
        monkeypatch.setenv(f"MANSATI_DB_{name}", str(value))
    monkeypatch.setenv("MANSATI_FILES_DIR", str(w.files))
    monkeypatch.setenv("MANSATI_AUDIT_EXPORT_KEY_FILE", str(key))

    def run(name, exit_id, *args):
        code = cli.main([name, "--tenant", str(w.leaving), "--request", str(exit_id), *args])
        return code, capsys.readouterr().out

    return run


def test_the_operator_runs_both_steps_from_the_command_line(w, command, tmp_path, monkeypatch):
    target, paper = tmp_path / "out", tmp_path / "certificate.jws"
    code, text = command("export", w.approved(store.EXPORT), "--to", str(target))
    assert code == 0 and "غير مشفر" in text
    key = public_pem(tmp_path / "public.pem")
    assert cli.main(["check", str(target), "--key", str(key)]) == 0
    request = w.approved(store.DELETION, at=later(-WINDOW - 1))
    code, text = command("plan", request)
    assert code == 0 and "evidence.items" in text
    code, text = command("certificate", request)
    assert code == 1
    code, text = command("delete", request, "--confirm", "x", "--certificate", str(paper))
    assert code == 1 and not paper.exists()
    code, text = command("delete", request, "--confirm", w.slug, "--certificate", str(paper))
    assert code == 0 and "باقٍ" in text, text
    assert cli.main(["check", "--certificate", str(paper), "--key", str(key)]) == 0
    code, text = command("certificate", request)
    assert code == 0 and paper.read_text().strip() in text
    code, _ = command("delete", request, "--confirm", w.slug, "--certificate", str(paper))
    assert code == 1  # الملف موجود


def test_the_command_line_names_what_stops_it(w, command, tmp_path, monkeypatch):
    request = w.approved(store.DELETION)
    code, text = command("plan", request)
    assert code == 1 and text.count("يمنع الحذف") == 2  # النافذة، ولا تصدير
    monkeypatch.delenv("MANSATI_AUDIT_EXPORT_KEY_FILE")
    code, text = command("delete", request, "--confirm", w.slug, "--certificate",
                         str(tmp_path / "c"))  # fmt: skip
    assert code == 1 and "لم يتم" in text
    monkeypatch.delenv("MANSATI_FILES_DIR")
    assert command("plan", request)[0] == 1
    monkeypatch.setenv("MANSATI_FILES_DIR", str(w.files))
    for error in (CryptoError("x"), psycopg.OperationalError("سر"), OSError("سر")):

        def fail(*a, _error=error, **kw):
            raise _error

        monkeypatch.setattr(deletion, "plan", fail)
        code, text = command("plan", request)
        assert code == 1 and "سر" not in text
