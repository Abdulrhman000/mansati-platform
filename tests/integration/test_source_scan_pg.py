"""T-410، الشريحة 2 على PostgreSQL حقيقي: الجرد والاستيراد دفعات، والاستئناف، والعدّ.

الملفات مصطنعة كلها، ومجلدها مؤقت.
"""

from __future__ import annotations

import os
import sys
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app import source_worker
from app.audit.api import check_chain, enqueue_job
from app.audit.jobs.verify import JOB_TYPE, VerifyPayload
from app.commercial.api import LicenseService
from app.integration.api import FileStore
from app.integration.sources import folder as f
from app.integration.sources import record, scan
from app.integration.sources.reading import ScanLimits
from app.policy.api import CapabilityService
from app.shared.db import DbSettings
from app.shared.heartbeat import WorkerConfig, is_healthy
from tests import file_samples as s
from tests.integration.test_organization_pg import Gate
from tests.proposed_contracts import source_contracts  # noqa: F401
from tests.source_helpers import JOBS, Bench, by_path
from tests.unit.test_source_folder import folder_link

pytestmark = pytest.mark.usefixtures("source_contracts")


class Killed(BaseException):
    """قتل العملية: لا يلتقطه العامل ولا يسجل فشلاً."""


@pytest.fixture(autouse=True)
def clean(database):
    yield
    scan.configure(None)
    with database.owner_conn() as conn:
        conn.execute("DELETE FROM audit.jobs")


@pytest.fixture
def bench(database, tmp_path):
    return Bench(database, tmp_path)


def sheet(value):
    return s.csv_file([["بند", "قيمة"], ["x", str(value)]])


def fill(bench, count, prefix="ملف"):
    for n in range(count):
        bench.write(f"قسم {n % 3}/{prefix} {n:04}.csv", sheet(n))


def kill_after(monkeypatch, target, name, calls):
    """يقتل العملية بعد ``calls`` نداء تام."""
    real, done = getattr(target, name), []

    def step(*args, **kw):
        if len(done) == calls:
            raise Killed
        done.append(1)
        return real(*args, **kw)

    monkeypatch.setattr(target, name, step)


def die(bench):
    """عامل يُقتل أثناء مهمة. يبقى إيجاره كما يبقى بعد قتل حقيقي."""
    bench.use()
    worker = bench.worker()
    with pytest.raises(Killed):
        while worker.step() is not None:
            pass
    worker.close()


def resume(bench):
    """عامل جديد بعد انتهاء إيجار المقتول."""
    bench.use()
    ahead = timedelta(seconds=JOBS.lease_seconds + 1)
    worker = bench.worker(clock=lambda: datetime.now(UTC) + ahead)
    try:
        while worker.step() is not None:
            pass
    finally:
        worker.close()


def unique(bench):
    [(items, paths, files, linked)] = bench.rows(
        "SELECT count(*), count(DISTINCT path_mac), (SELECT count(*) FROM"
        " integration.imported_files), count(file_id) FROM integration.source_items")  # fmt: skip
    return items, paths, files, linked


def test_every_file_ends_in_one_state_with_a_reason(bench, monkeypatch):
    bench.write("تقارير/تقرير.pdf", s.pdf())
    bench.write("تقارير/جدول.csv", s.csv_file())
    bench.write("رسالة.eml", s.eml(attachments=[("a.png", s.png(), "image/png")]))
    bench.write("حزمة.zip", s.package({"a.txt": "x"}))
    bench.write("قديم.doc", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\0" * 600)
    bench.write("نص.txt", b"hello")
    bench.write("فارغ.pdf", b"")
    bench.write("مقنّع.pdf", s.png())
    folder_link(bench.root / "رابط", bench.root.parent)
    source = bench.source()
    view = bench.scan(source)
    assert view["scan"] | {"started_at": 0, "finished_at": 0} == {
        "number": 1, "status": "done", "found": 9, "code": None, "message": None,
        "started_at": 0, "finished_at": 0}  # fmt: skip
    found = by_path(view)
    assert found["تقارير/تقرير.pdf"] == found["رسالة.eml"] == ("imported", "stored")
    assert found["حزمة.zip"] == ("opened", "archive_opened")
    assert found["حزمة.zip/a.txt"] == ("rejected", "unsupported_type")
    assert found["فارغ.pdf"] == ("rejected", "empty")
    assert found["مقنّع.pdf"] == ("rejected", "extension_mismatch")
    assert found["رابط"] == ("refused", "link")
    assert {found["نص.txt"][0], found["قديم.doc"][0]} == {"rejected"}
    assert len(found) == 10 and all(i["reason_ar"] for i in view["items"])
    # المحفوظ هو الأصل بايتاً ببايت، ومرفق الرسالة ملف تابع لها
    sha = bench.names()["تقرير.pdf"]
    store: FileStore = bench.store.store
    with bench.db.app_scope(bench.org.id) as conn:
        assert store.get(conn, bench.org.id, sha) == s.pdf()
    assert unique(bench) == (10, 10, 4, 3)
    [event] = bench.events("source.scan_completed")
    assert (event["found"], event["missing"], event["scan_no"]) == (9, 0, 1)
    assert event["counts"] == view["counts"]
    whole = str(bench.rows("SELECT details FROM audit.events WHERE action LIKE 'source.%%'"))
    assert "تقرير" not in whole and "وثائق" not in whole


def test_an_unchanged_folder_creates_no_row(bench):
    """معيار القبول 2: ولو تغيّر تاريخ ملف وبقي محتواه."""
    fill(bench, 7)
    bench.write("تالف.pdf", b"%PDF-1.7 broken")
    source = bench.source()
    first = bench.scan(source)
    before = bench.snapshot()
    rejected = len(bench.events("connector.file_rejected"))
    os.utime(bench.root / "تالف.pdf", (1, 1))
    os.utime(bench.root / "قسم 0" / "ملف 0000.csv", (1, 1))
    second = bench.scan(source)
    assert bench.snapshot() == before
    assert (second["scan"]["number"], second["counts"]) == (2, first["counts"])
    assert len(bench.events("connector.file_imported")) == 7
    assert len(bench.events("connector.file_rejected")) == rejected


def test_a_change_of_content_is_a_new_version_and_a_missing_file_is_marked(bench):
    kept = bench.write("a.csv", sheet("1"))
    gone = bench.write("b.csv", sheet("2"))
    source = bench.source()
    bench.scan(source)
    stamp = kept.stat()
    kept.write_bytes(sheet("9"))  # الحجم والتاريخ كما كانا
    os.utime(kept, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    gone.unlink()
    view = bench.scan(source)
    assert view["scan"]["found"] == 1 and view["missing"] == 1
    items = {i["path"]: i for i in view["items"]}
    assert items["a.csv"]["version"] == 2 and items["b.csv"]["missing_at"]
    rows = bench.rows("SELECT version, state, superseded_at IS NULL, file_id IS NOT NULL FROM"
                      " integration.source_items ORDER BY seq")  # fmt: skip
    assert rows == [(1, "imported", False, True), (1, "imported", True, True),
                    (2, "imported", True, True)]  # fmt: skip
    # عاد كما كان: الصف نفسه، ولا نسخة
    bench.write("b.csv", sheet("2"))
    back = bench.scan(source)
    assert (back["missing"], back["scan"]["found"], len(bench.rows(
        "SELECT 1 FROM integration.source_items"))) == (0, 2, 3)  # fmt: skip


def test_a_rejected_file_that_is_repaired_is_taken(bench):
    bench.write("a.csv", b"")
    source = bench.source()
    assert by_path(bench.scan(source))["a.csv"] == ("rejected", "empty")
    bench.write("a.csv", s.csv_file())
    assert by_path(bench.scan(source))["a.csv"] == ("imported", "stored")
    assert unique(bench) == (1, 1, 1, 1)


@pytest.mark.skipif(sys.platform != "win32", reason="القفل الإلزامي للملف سلوك Windows")
def test_a_locked_file_says_it_could_not_be_opened(bench):
    import ctypes

    place = bench.write("مقفل.csv", s.csv_file())
    kernel = ctypes.WinDLL("kernel32")
    kernel.CreateFileW.restype = ctypes.c_void_p
    handle = kernel.CreateFileW(str(place), 0x80000000, 0, None, 3, 0, None)  # بلا مشاركة
    source = bench.source()
    try:
        view = bench.scan(source)
    finally:
        kernel.CloseHandle(ctypes.c_void_p(handle))
    assert by_path(view)["مقفل.csv"] == ("unreadable", "cannot_open")
    assert view["items"][0]["reason_ar"].startswith("تعذر فتح")
    assert by_path(bench.scan(source))["مقفل.csv"] == ("imported", "stored")


def test_a_file_that_stops_opening_keeps_what_was_stored(bench, monkeypatch):
    bench.write("a.csv", s.csv_file())
    source = bench.source()
    before = bench.scan(source)["items"][0]
    real = f.Folder.read

    def shut(self, path, limit):
        raise f.Unread(f.CANNOT_OPEN)

    monkeypatch.setattr(f.Folder, "read", shut)
    [item] = bench.scan(source)["items"]
    assert (item["state"], item["file_id"]) == ("unreadable", before["file_id"])
    monkeypatch.setattr(f.Folder, "read", real)
    [item] = bench.scan(source)["items"]
    assert (item["state"], item["id"], item["version"]) == ("imported", before["id"], 1)
    assert unique(bench) == (1, 1, 1, 1)


def test_files_under_a_folder_that_closes_are_not_called_missing(bench, monkeypatch):
    bench.write("مغلق/a.csv", s.csv_file())
    bench.write("b.csv", s.csv_file())
    source = bench.source()
    bench.scan(source)
    real = f._Access.names

    def names(self, path):
        if path == ("مغلق",):
            raise PermissionError
        return real(self, path)

    monkeypatch.setattr(f._Access, "names", names)
    view = bench.scan(source)
    assert view["missing"] == 0 and view["scan"]["found"] == 3
    assert view["counts"] == {"imported": {"stored": 1}, "unreadable": {"folder_unreadable": 2}}


def test_a_long_arabic_name_is_kept_whole(bench):
    name = "ع" * 110 + ".csv"
    place = bench.root if sys.platform != "win32" else type(bench.root)(f"\\\\?\\{bench.root}")
    (place / name).write_bytes(s.csv_file())
    view = bench.scan(bench.source())
    assert by_path(view) == {name: ("imported", "stored")}
    assert set(bench.names()) == {name}


def test_a_parser_that_breaks_costs_one_file(bench, monkeypatch):
    from app.integration import file_import

    bench.write("a.csv", sheet("1"))
    bench.write("b.csv", sheet("سام"))
    real = file_import.inspect

    def inspect(data, name, limits):
        if name == "b.csv":
            raise RecursionError
        return real(data, name, limits)

    monkeypatch.setattr(file_import, "inspect", inspect)
    monkeypatch.setattr(scan, "inspect", inspect)
    view = bench.scan(bench.source())
    assert by_path(view) == {"a.csv": ("imported", "stored"),
                             "b.csv": ("rejected", "parser_failed")}  # fmt: skip


# --- الانقطاع ---


def test_killed_between_two_batches_it_resumes_without_a_duplicate(bench):
    bench.limits = ScanLimits(4, 10**9)
    fill(bench, 11)
    source = bench.source()
    bench.start(source)
    bench.use()
    worker = bench.worker()
    worker.step()
    worker.close()  # مات هنا
    view = bench.view(source)
    assert (view["scan"]["status"], view["scan"]["found"]) == ("running", 4)
    first = {i["id"] for i in view["items"]}
    bench.work()
    view = bench.view(source)
    assert (view["scan"]["status"], view["scan"]["found"]) == ("done", 11)
    assert first <= {i["id"] for i in view["items"]} and unique(bench) == (11, 11, 11, 11)


@pytest.mark.parametrize("where", ["import", "row", "cursor"])
def test_killed_inside_a_batch_it_repeats_that_batch_only(bench, monkeypatch, where):
    bench.limits = ScanLimits(4, 10**9)
    fill(bench, 11)
    source = bench.source()
    bench.start(source)
    with monkeypatch.context() as patch:
        if where == "import":
            kill_after(patch, type(bench.store), "import_file", 6)
        elif where == "row":
            kill_after(patch, record.Paths, "add", 6)
        else:
            kill_after(patch, record, "advance", 1)
        die(bench)
    view = bench.view(source)
    assert (view["scan"]["status"], view["scan"]["found"]) == ("running", 4)
    assert unique(bench) == (4, 4, 4, 4)  # الدفعة الثانية تراجعت كلها
    assert bench.worker().step() is None  # الإيجار ما زال للمقتول
    resume(bench)
    view = bench.view(source)
    assert (view["scan"]["status"], view["scan"]["found"]) == ("done", 11)
    assert unique(bench) == (11, 11, 11, 11)
    assert len(bench.events("connector.file_imported")) == 11
    assert len(bench.events("source.scan_completed")) == 1
    with bench.db.app_scope(bench.org.id) as conn:
        assert check_chain(conn, bench.org.id).intact


def test_a_scan_that_dies_is_closed_and_the_next_one_completes(bench, monkeypatch):
    fill(bench, 3)
    source = bench.source()
    bench.start(source)
    with bench.db.owner_conn() as conn:
        conn.execute("UPDATE audit.jobs SET status = 'running', attempts = max_attempts,"
                     " locked_by = 'x', claim_token = gen_random_uuid(),"
                     " lease_until = now() - interval '1 hour'")  # fmt: skip
    worker = bench.worker(queue="main")  # العامل القائم يدفن ميت كل طابور
    worker.step()
    worker.close()
    view = bench.view(source)
    assert (view["scan"]["status"], view["scan"]["code"]) == ("failed", "job_failed")
    assert view["scan"]["message"] and bench.events("source.scan_failed")[0]["code"] == "job_failed"
    assert bench.scan(source)["scan"]["found"] == 3


# --- ما يوقف الجرد ---


def test_a_folder_that_is_away_marks_nothing_missing(bench):
    fill(bench, 3)
    source = bench.source()
    bench.scan(source)
    before = bench.snapshot()
    bench.root.rename(bench.root.with_name("away"))
    view = bench.scan(source)
    assert (view["scan"]["status"], view["scan"]["code"]) == ("failed", "folder_unavailable")
    assert bench.snapshot() == before and view["missing"] == 0
    bench.root.with_name("away").rename(bench.root)
    assert bench.scan(source)["scan"]["status"] == "done"


@pytest.mark.parametrize("why", ["root_not_allowed", "connector_refused"])
def test_a_permission_withdrawn_before_the_run_stops_it(bench, why):
    fill(bench, 2)
    source = bench.source()
    if why == "root_not_allowed":
        bench.roots = {}
    else:
        bench.store.capabilities = Gate(allowed=False)
    view = bench.scan(source)
    assert (view["scan"]["status"], view["scan"]["code"]) == ("failed", why)
    assert unique(bench) == (0, 0, 0, 0)


def test_the_source_folder_link_itself_is_refused(bench, tmp_path):
    """معيار القبول 3، نصفه الثاني: المجلد الفرعي رابط إلى خارج الجذر."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.csv").write_bytes(s.csv_file())
    folder_link(bench.root / "in", outside)
    view = bench.scan(bench.source(folder="in"))
    assert (view["scan"]["code"], view["items"]) == ("folder_unavailable", [])


def test_a_process_without_the_folders_does_not_scan(bench):
    source = bench.source()
    bench.start(source)
    scan.configure(None)
    worker = bench.worker()
    worker.step()
    worker.close()
    assert bench.rows("SELECT status, attempts FROM audit.jobs") == [("queued", 1)]
    assert bench.view(source)["scan"]["status"] == "queued"


def test_the_items_are_listed_in_pages(bench):
    fill(bench, 7)
    source = bench.source()
    bench.scan(source)
    seen, after = [], 0
    while after is not None:
        page = bench.view(source, limit=3, after=after)
        seen += [i["path"] for i in page["items"]]
        after = page["next"]
    assert len(seen) == len(set(seen)) == 7


def test_the_scan_writes_nothing_to_the_source(bench):
    fill(bench, 5)

    def state():
        return sorted((str(p), p.stat().st_mtime_ns, p.stat().st_size)
                      for p in bench.root.rglob("*"))  # fmt: skip

    before = state()
    bench.scan(bench.source())
    assert state() == before


COUNT = int(os.environ.get("MANSATI_TEST_SOURCE_FILES", "200"))
"""1,000 لقياس معيار القبول 1؛ والعدد الأصغر في المجموعة المعتادة."""


def test_a_large_folder_is_counted_whole(bench, record_property):
    fill(bench, COUNT)
    source = bench.source()
    assert bench.start(source).status_code == 202
    began = time.monotonic()
    bench.work(COUNT)
    took = time.monotonic() - began
    record_property("seconds", took)
    if os.environ.get("MANSATI_TEST_SOURCE_FILES"):
        print(f"files={COUNT} seconds={took:.1f}")  # noqa: T201
    view = bench.view(source)
    assert (view["scan"]["status"], view["scan"]["found"]) == ("done", COUNT)
    assert view["counts"] == {"imported": {"stored": COUNT}} and took < 300


def test_the_source_worker_process_runs_the_scan_queue_only(bench, tmp_path, monkeypatch):
    """حلقة ``app/source_worker.py`` نفسها: تنفذ الجرد، وتترك مهمة العامل القائم في طابورها."""
    fill(bench, 3)
    files = bench.store
    monkeypatch.setattr(DbSettings, "from_env", classmethod(lambda cls, role: bench.db.app))
    monkeypatch.setattr(LicenseService, "from_env", classmethod(lambda cls: bench.licence))
    monkeypatch.setattr(CapabilityService, "from_env", classmethod(lambda cls, licence: bench.gate))
    monkeypatch.setenv("MANSATI_FILES_DIR", str(files.store.root))
    source = bench.source()
    assert bench.start(source).status_code == 202
    with bench.db.app_scope(bench.org.id) as conn:
        payload = VerifyPayload(from_seq=1, requested_by=uuid.uuid4())
        enqueue_job(conn, bench.org.id, JOB_TYPE, payload, now=datetime.now(UTC))
    stop, config = threading.Event(), WorkerConfig(tmp_path / "beat", 0.05, 30)
    thread = threading.Thread(target=source_worker.serve, args=(config, bench.roots, stop))
    thread.start()
    deadline = time.monotonic() + 60
    try:
        while time.monotonic() < deadline and bench.view(source)["scan"]["status"] != "done":
            time.sleep(0.1)
    finally:
        stop.set()
        thread.join(30)
    assert bench.view(source)["counts"] == {"imported": {"stored": 3}} and is_healthy(config)
    assert bench.rows("SELECT queue, status FROM audit.jobs ORDER BY queue") == [
        ("main", "queued"), ("sources", "succeeded")]  # fmt: skip
