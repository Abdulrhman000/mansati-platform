"""T-411 على PostgreSQL حقيقي: حالة واحدة لكل ملف، والمعادلة، ونتيجة المستخرج، والاستبعاد.

الملفات مصطنعة. والمستخرج مخترع: لا قراءة متن هنا، بل ما يبلّغه عنها.
"""

from __future__ import annotations

import hashlib
import itertools
import os
import secrets
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from psycopg import sql

from app.audit.api import enqueue_job
from app.commercial.licensing.state import LicenseState
from app.integration.sources import folder as f
from app.integration.sources import processing, record, scan
from app.integration.sources.reading import ScanLimits
from app.integration.sources.reasons import STATES
from app.policy.api import Role
from app.shared import migrate
from app.shared.db import DbSettings
from tests import file_samples as s
from tests.proposed_contracts import (  # noqa: F401
    coverage_contracts,
    source_contracts,
    without_coverage_contracts,
)
from tests.source_helpers import Bench
from tests.unit.test_source_folder import folder_link

pytestmark = pytest.mark.usefixtures("source_contracts", "coverage_contracts")
NOW = datetime(2026, 12, 26, tzinfo=UTC)
LIMITS = processing.AttemptLimits(max_attempts=3, attempt_seconds=60)
CSV = frozenset({"text/csv"})
V1, V2 = (processing.Extractor("sample_reader", n, CSV) for n in (1, 2))
Page = processing.Page


class Files(Bench):
    """جهة ومجلد، ومعهما قراءة التغطية ومستخرج مخترع."""

    def coverage(self, source):
        found = self.call("GET", f"/{source}/coverage")
        assert found.status_code == 200, found.text
        view = found.json()["coverage"]
        assert view["matches"] is True and [x["state"] for x in view["states"]] == list(STATES)
        assert view["total"] == view["inventory"] == sum(
            r["count"] for x in view["states"] for r in x["reasons"])  # fmt: skip
        return view

    def told(self, source):
        """الحالات والأسباب التي فيها ملفات."""
        return {(x["state"], r["reason"]): r["count"]
                for x in self.coverage(source)["states"] for r in x["reasons"]}  # fmt: skip

    def listed(self, source, state, **params):
        found = self.call("GET", f"/{source}/coverage/{state}", params=params)
        assert found.status_code == 200, found.text
        return found.json()

    def states(self, source):
        return {i["path"]: (state, i["reason"]) for state in STATES
                for i in self.listed(source, state, limit=500)["items"]}  # fmt: skip

    def item(self, source, path):
        items = (i for state in STATES for i in self.listed(source, state, limit=500)["items"])
        return next(i for i in items if i["path"] == path)

    def claim(self, source, extractor=V1, now=NOW, limits=LIMITS):
        with self.db.app_scope(self.org.id) as conn:
            return processing.claim(conn, uuid.UUID(source), extractor, now, limits)

    def report(self, attempt, *pages, now=NOW):
        with self.db.app_scope(self.org.id) as conn:
            return processing.report(conn, attempt, pages, now)

    def read(self, source, *pages, extractor=V1):
        attempt = self.claim(source, extractor)
        assert attempt is not None
        return attempt, self.report(attempt, *(pages or (Page(10),)))

    def fail(self, attempt, reason="content_unreadable"):
        with self.db.app_scope(self.org.id) as conn:
            return processing.fail(conn, attempt, reason, NOW)

    def reopen(self, source, extractor):
        with self.db.app_scope(self.org.id) as conn:
            return processing.reopen(conn, uuid.UUID(source), extractor, NOW)

    def decide(self, source, item, what, who=None, reason="ملف شخصي"):
        return self.call("POST", f"/{source}/items/{item}/{what}", who, json={"reason": reason})


@pytest.fixture(autouse=True)
def clean(database):
    yield
    scan.configure(None)
    with database.owner_conn() as conn:
        conn.execute("DELETE FROM audit.jobs")


@pytest.fixture
def bench(database, tmp_path):
    return Files(database, tmp_path)


def sheet(value):
    return s.csv_file([["بند", "قيمة"], ["x", str(value)]])


# --- التحويل ---

OUTCOMES = {("waiting", "not_extracted_yet"), ("read", "all_pages_read"),
            ("partial", "some_pages_unread"), ("failed", "no_text_found")}  # fmt: skip


def test_the_mapping_from_the_scan_is_total(bench):
    """كل حالة جرد، مع كل قرار وتكرار ونتيجة، لها حالة واحدة من ست. وما لا نعرفه لا حالة له."""
    query = "SELECT * FROM integration.coverage_state(%s, %s, %s, %s, %s, %s, %s)"
    yes_no = (True, False)
    [(rule,)] = bench.rows("SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid ="
                           " 'integration.source_items'::regclass"
                           " AND conname = 'source_items_state_check'")  # fmt: skip
    known = {"imported", "rejected", "unreadable", "refused", "opened"}
    assert set(rule.split("'")[1::2]) == known
    with bench.db.app_scope(bench.org.id) as conn:
        for item, missing, excluded, twin, outcome in itertools.product(
                sorted(known), yes_no, yes_no, yes_no, sorted(OUTCOMES)):  # fmt: skip
            state, reason = conn.execute(
                query, (item, "why", missing, excluded, twin, *outcome)).fetchone()  # fmt: skip
            if excluded:
                expected = ("excluded", "excluded_by_person")
            elif missing:
                expected = ("excluded", "missing_from_source")
            elif item == "opened":  # حاوية: صفه خارج العدّ
                expected = ("excluded", "why")
            elif item != "imported":
                expected = ("failed", "why")
            else:
                expected = ("duplicate", "same_content") if twin else outcome
            assert (state, reason) == expected and state in STATES
        assert conn.execute(query, ("new", "why", False, False, False, "read", "x")).fetchone()[
            0] is None  # fmt: skip


def test_every_scan_result_lands_in_one_state(bench):
    """ملف من كل نتيجة جرد. ولا «قُرئ»: لم يقل ذلك مستخرج."""
    bench.write("جدول.csv", sheet(1))
    bench.write("ممسوح.pdf", s.pdf())
    bench.write("نسخة/جدول.csv", sheet(1))
    bench.write("فارغ.csv", b"")
    bench.write("حزمة.zip", s.package({"a.txt": "x"}))
    gone = bench.write("زال.csv", sheet(2))
    folder_link(bench.root / "رابط", bench.root.parent)
    source = bench.source()
    assert bench.coverage(source)["inventory"] == 0
    bench.scan(source)
    gone.unlink()
    assert bench.scan(source)["missing"] == 1
    assert bench.states(source) == {
        "جدول.csv": ("waiting", "not_extracted_yet"), "ممسوح.pdf": ("waiting", "not_extracted_yet"),
        "نسخة/جدول.csv": ("duplicate", "same_content"), "فارغ.csv": ("failed", "empty"),
        "حزمة.zip/a.txt": ("failed", "unsupported_type"), "رابط": ("failed", "link"),
        "زال.csv": ("excluded", "missing_from_source")}  # fmt: skip
    view = bench.coverage(source)
    assert view["inventory"] == 7
    assert all(r["reason_ar"] and r["action_ar"] for x in view["states"] for r in x["reasons"])
    assert bench.item(source, "نسخة/جدول.csv")["duplicate_of"] == {
        "id": bench.item(source, "جدول.csv")["id"], "path": "جدول.csv"}  # fmt: skip


# --- القيد ---


def test_the_database_keeps_no_file_without_a_state(bench):
    bench.write("a.csv", sheet(1))
    source = bench.source()
    bench.scan(source)
    [(item,)] = bench.rows("SELECT id FROM integration.source_items")
    with (
        bench.db.owner_conn() as conn,
        pytest.raises(psycopg.errors.ForeignKeyViolation),
        conn.transaction(),
    ):
        conn.execute("DELETE FROM integration.file_processing WHERE id = %s", (item,))
    with (
        bench.db.owner_conn() as conn,
        pytest.raises(psycopg.errors.ForeignKeyViolation),
        conn.transaction(),
    ):
        conn.execute("ALTER TABLE integration.source_items DISABLE TRIGGER track_new_source_item")
        conn.execute("INSERT INTO integration.source_items (tenant_id, id, source_id, path_enc,"
                     " path_mac, state, reason, last_seen_scan, updated_at) VALUES"
                     " (%s, %s, %s, %s, %s, 'refused', 'link', 1, now())",
                     (bench.org.id, uuid.uuid4(), source, b"x" * 40, "0" * 64))  # fmt: skip
    assert bench.coverage(source)["inventory"] == 1


@pytest.mark.parametrize("change", [
    "UPDATE integration.file_processing SET state = 'read'",
    "UPDATE integration.file_processing SET duplicate_of = NULL",
    "DELETE FROM integration.file_processing",
    "INSERT INTO integration.file_processing (tenant_id, id, source_id, updated_at)"
    " SELECT tenant_id, gen_random_uuid(), source_id, now() FROM integration.file_processing",
])  # fmt: skip
def test_the_application_does_not_write_the_shown_state(bench, change):
    with (
        bench.db.app_scope(bench.org.id) as conn,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        conn.execute(change)


@pytest.mark.parametrize("claim", [
    "outcome = 'read'",  # بلا مستخرج
    "outcome = 'read', extractor = 'x', extractor_version = 1, attempts = 1",
    # صفحات «قُرئت» بلا حرف واحد: ملف ممسوح
    "outcome = 'read', extractor = 'x', extractor_version = 1, attempts = 1, pages_read = 3,"
    " pages_total = 3, characters = 0",
    "outcome = 'read', extractor = 'x', extractor_version = 1, attempts = 1, pages_read = 2,"
    " pages_total = 3, characters = 9",
    "outcome = 'partial', extractor = 'x', extractor_version = 1, attempts = 1, pages_read = 3,"
    " pages_total = 3, characters = 9",
])  # fmt: skip
def test_the_database_refuses_a_reading_that_did_not_happen(bench, claim):
    bench.write("a.csv", sheet(1))
    bench.scan(bench.source())
    with bench.db.app_scope(bench.org.id) as conn, pytest.raises(psycopg.errors.CheckViolation):
        conn.execute(f"UPDATE integration.file_processing SET {claim}")  # noqa: S608


def test_files_scanned_before_the_migration_get_their_states(database):
    """الترقية من قاعدة فيها جرد: كل صف له حالة، والمكرر يُعرف، ولا شيء «قُرئ»."""
    name, o = f"mansati_t_{secrets.token_hex(6)}", database.owner
    settings = DbSettings(o.host, o.port, name, o.user, o.password, o.connect_timeout)
    found = migrate.discover()
    place = next(n for n, m in enumerate(found) if m.name.endswith("_file_processing.sql"))
    tenant, source, user = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    rows = [("imported", "stored", "a", None, None), ("imported", "stored", "a", None, None),
            ("rejected", "empty", None, None, None), ("imported", "stored", "b", NOW, None),
            ("imported", "stored", "a", None, NOW)]  # fmt: skip
    with o.connect() as conn:
        conn.autocommit = True
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        try:
            with settings.connect() as fresh:
                migrate.apply(fresh, found[:place])
                fresh.execute("INSERT INTO identity.tenants (id, slug, name)"
                              " VALUES (%s, 'upgrade', 'x')",
                              (tenant,))  # fmt: skip
                fresh.execute(
                    "INSERT INTO integration.sources (tenant_id, id, name_enc, root, folder_enc,"
                    " folder_mac, declaration_ar, declared_by, declared_at) VALUES (%s, %s, %s,"
                    " 'r', %s, %s, 'x', %s, now())",
                    (tenant, source, b"x" * 40, b"x" * 40, "0" * 64, user))  # fmt: skip
                for n, (state, reason, text, missing, superseded) in enumerate(rows):
                    file = None if text is None else uuid.uuid4()
                    sha = None if text is None else hashlib.sha256(text.encode()).hexdigest()
                    if file is not None:
                        fresh.execute(
                            "INSERT INTO integration.imported_files (tenant_id, id, connector,"
                            " sha256, media_type, size_bytes, name_enc, metadata_enc, depth,"
                            " imported_at) VALUES (%s, %s, 'file_import', %s, 'text/csv', 1, %s,"
                            " %s, 0, now())",
                            (tenant, file, sha, b"x" * 40, b"x" * 40))  # fmt: skip
                    fresh.execute(
                        "INSERT INTO integration.source_items (tenant_id, id, source_id, path_enc,"
                        " path_mac, state, reason, sha256, file_id, last_seen_scan, missing_at,"
                        " superseded_at, updated_at) VALUES (%s, gen_random_uuid(), %s, %s, %s, %s,"
                        " %s, %s, %s, 1, %s, %s, now())",
                        (tenant, source, b"x" * 40, f"{n:064}", state, reason, sha, file, missing,
                         superseded))  # fmt: skip
                migrate.apply(fresh, found)
                got = fresh.execute(
                    "SELECT p.state, p.reason, p.is_current FROM integration.file_processing p"
                    " JOIN integration.source_items i ON i.id = p.id ORDER BY i.seq"
                ).fetchall()
        finally:
            conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
    waiting = ("waiting", "not_extracted_yet")
    assert got == [(*waiting, True), ("duplicate", "same_content", True),
                   ("failed", "empty", True), ("excluded", "missing_from_source", True),
                   (*waiting, False)]  # fmt: skip


# --- المعادلة ---


def test_the_sum_holds_while_scans_and_readings_race(bench):
    """عاملان على الجرد نفسه بمهمة مكررة، وجرد ثان يُطلب، ومستخرج يقرأ، وقارئ يعد طول الوقت."""
    bench.limits = ScanLimits(4, 10**9)
    for n in range(40):
        bench.write(f"{n % 3}/{n:03}.csv", sheet(n % 25))  # منها محتوى مكرر
    source = bench.source()
    assert bench.start(source).status_code == 202
    with bench.db.app_scope(bench.org.id) as conn:
        enqueue_job(conn, bench.org.id, scan.JOB_TYPE,
                    scan.ScanPayload(source_id=uuid.UUID(source), scan_no=1),
                    now=datetime.now(UTC))  # fmt: skip
    assert bench.start(source).json()["detail"]["code"] == "scan_running"
    bench.use()
    seen, errors, stop = set(), [], threading.Event()

    def guarded(step):
        def run():
            try:
                step()
            except Exception as exc:  # يُرفع في الخيط الأصلي
                errors.append(exc)

        return threading.Thread(target=run)  # fmt: skip

    def work():
        worker = bench.worker()
        idle = 0
        while idle < 5:
            idle = 0 if worker.step() is not None else idle + 1
            time.sleep(0.02)
        worker.close()

    def count():
        query = (
            "SELECT (SELECT count(*) FROM integration.source_items WHERE superseded_at IS NULL),"
            " (SELECT count(*) FROM integration.file_processing WHERE is_current),"
            " (SELECT count(*) FROM (SELECT i.sha256 FROM integration.file_processing p"
            " JOIN integration.source_items i ON i.id = p.id WHERE p.state IN ('waiting', 'read')"
            " GROUP BY 1 HAVING count(*) > 1) x)"
        )
        while not stop.is_set():
            [(items, states, twice)] = bench.rows(query)
            assert (items, twice) == (states, 0)
            seen.add(items)

    def read():
        while not stop.is_set():
            attempt = bench.claim(source)
            if attempt is None:
                time.sleep(0.01)
            else:
                bench.report(attempt, Page(5))

    workers, others = [guarded(work), guarded(work)], [guarded(count), guarded(read)]
    for thread in workers + others:
        thread.start()
    for thread in workers:
        thread.join(120)
    while not errors and bench.claim(source) is not None:
        time.sleep(0.05)
    stop.set()
    for thread in others:
        thread.join(30)
    assert errors == [] and len(seen) > 2
    view = bench.view(source)
    assert (view["scan"]["status"], view["scan"]["found"]) == ("done", 40)
    told = bench.told(source)
    assert told["duplicate", "same_content"] == 15 and sum(told.values()) == 40


# --- المستخرج ---


def test_what_an_extractor_reports_becomes_the_state(bench):
    for n in range(4):
        bench.write(f"{n}.csv", sheet(n))
    source = bench.source()
    bench.scan(source)
    assert bench.read(source, Page(120), Page(0, blank=True), Page(7))[1] == "read"
    assert bench.read(source, Page(120), Page(0))[1] == "partial"
    # ملف ممسوح: صفحاته فُتحت كلها ولا نص فيها
    assert bench.read(source, Page(0), Page(0), Page(0))[1] == "failed"
    assert bench.fail(bench.claim(source)) == "failed"
    assert bench.claim(source) is None
    assert bench.states(source) == {
        "0.csv": ("read", "all_pages_read"), "1.csv": ("partial", "some_pages_unread"),
        "2.csv": ("failed", "no_text_found"), "3.csv": ("failed", "content_unreadable"),
    }  # fmt: skip
    shown = [(i["pages_read"], i["pages_total"], i["extractor"], i["extractor_version"])
             for i in (bench.item(source, f"{n}.csv") for n in range(4))]  # fmt: skip
    assert shown == [(3, 3, "sample_reader", 1), (1, 2, "sample_reader", 1),
                     (0, 3, "sample_reader", 1), (None, None, "sample_reader", 1)]  # fmt: skip


def test_a_file_whose_pages_are_all_blank_is_not_read(bench):
    bench.write("a.csv", sheet(1))
    source = bench.source()
    bench.scan(source)
    assert bench.read(source, Page(0, blank=True))[1] == "failed"


def test_an_extractor_takes_only_the_types_it_reads(bench):
    bench.write("a.pdf", s.pdf())
    source = bench.source()
    bench.scan(source)
    assert bench.claim(source) is None
    assert bench.told(source) == {("waiting", "not_extracted_yet"): 1}


def test_a_newer_extractor_reopens_only_what_failed(bench):
    """معيار القبول 3."""
    for n in range(5):
        bench.write(f"{n}.csv", sheet(n))
    bench.write("5.csv", b"")
    source = bench.source()
    bench.scan(source)
    bench.read(source)
    bench.read(source, Page(1), Page(0))
    bench.read(source, Page(0))
    for _ in range(2):
        bench.fail(bench.claim(source))
    out = bench.item(source, "4.csv")["id"]
    assert bench.decide(source, out, "exclude").status_code == 200
    before = bench.states(source)
    other = processing.Extractor("another_reader", 9, CSV)
    assert (bench.reopen(source, V1), bench.reopen(source, other)) == (0, 0)
    assert bench.reopen(source, V2) == 2
    assert bench.states(source) == before | {
        "2.csv": ("waiting", "new_extractor_version"),
        "3.csv": ("waiting", "new_extractor_version")}  # fmt: skip
    assert bench.reopen(source, V2) == 0
    assert bench.claim(source, V1) is None  # الأقدم لا يأخذ ما أُعيد للأحدث
    assert bench.read(source, extractor=V2)[1] == "read"


def test_a_dead_attempt_waits_again_then_fails_at_the_limit(bench):
    bench.write("a.csv", sheet(1))
    source = bench.source()
    bench.scan(source)
    first = bench.claim(source)
    assert bench.claim(source, now=NOW + timedelta(seconds=59)) is None  # ما زالت تعمل
    assert bench.told(source) == {("waiting", "not_extracted_yet"): 1}
    later = NOW + timedelta(seconds=60)
    second = bench.claim(source, now=later)
    assert second is not None and second.item_id == first.item_id
    assert bench.report(first, Page(5)) is None  # نتيجة ميت عاد متأخراً
    with bench.db.app_scope(bench.org.id) as conn:
        processing.abandon(conn, second, later, LIMITS)
    assert bench.told(source) == {("waiting", "attempt_died"): 1}
    third = bench.claim(source, now=later)
    with bench.db.app_scope(bench.org.id) as conn:
        processing.abandon(conn, third, later, LIMITS)
        processing.abandon(conn, third, later, LIMITS)  # مرة ثانية لا تغير شيئاً
    assert bench.told(source) == {("failed", "attempts_exhausted"): 1}
    assert bench.claim(source, now=later) is None
    assert bench.reopen(source, V2) == 1
    assert bench.read(source, extractor=V2)[1] == "read"


def test_a_reading_survives_a_scan_and_a_file_that_goes_and_returns(bench, monkeypatch):
    place = bench.write("a.csv", sheet(1))
    source = bench.source()
    bench.scan(source)
    bench.read(source)
    bench.scan(source)
    assert bench.told(source) == {("read", "all_pages_read"): 1}
    place.unlink()
    bench.scan(source)
    assert bench.told(source) == {("excluded", "missing_from_source"): 1}
    [gone] = bench.listed(source, "excluded")["items"]
    assert gone["pages_read"] is None and gone["extractor"] is None
    bench.write("a.csv", sheet(1))
    with monkeypatch.context() as patch:

        def shut(self, path, limit):
            raise f.Unread(f.CANNOT_OPEN)

        patch.setattr(f.Folder, "read", shut)
        bench.scan(source)
        assert bench.told(source) == {("failed", "cannot_open"): 1}
    bench.scan(source)
    assert bench.told(source) == {("read", "all_pages_read"): 1}
    bench.write("a.csv", sheet(2))  # محتوى جديد: نسخة لم تُقرأ
    bench.scan(source)
    assert bench.told(source) == {("waiting", "not_extracted_yet"): 1}


# --- التكرار ---


def test_one_of_the_same_content_counts_and_another_takes_its_place(bench):
    for name in ("a", "b", "c"):
        bench.write(f"{name}.csv", sheet(1))
    source = bench.source()
    bench.scan(source)
    a, b, c = (bench.item(source, f"{n}.csv") for n in "abc")
    assert a["reason"] == "not_extracted_yet"
    assert {b["duplicate_of"]["id"], c["duplicate_of"]["id"]} == {a["id"]}
    assert bench.decide(source, a["id"], "exclude").json()["state"] == "excluded"
    assert bench.item(source, "b.csv")["reason"] == "not_extracted_yet"
    assert bench.item(source, "c.csv")["duplicate_of"]["path"] == "b.csv"
    assert bench.read(source)[1] == "read"
    # الأول عاد، والمقروء يبقى هو المحسوب
    assert bench.decide(source, a["id"], "include").json()["state"] == "duplicate"
    assert bench.told(source) == {
        ("read", "all_pages_read"): 1, ("duplicate", "same_content"): 2}  # fmt: skip
    (bench.root / "b.csv").unlink()
    bench.scan(source)
    assert bench.states(source) == {
        "a.csv": ("waiting", "not_extracted_yet"), "b.csv": ("excluded", "missing_from_source"),
        "c.csv": ("duplicate", "same_content")}  # fmt: skip


def test_the_same_content_in_another_source_or_tenant_is_not_a_duplicate(bench, database, tmp_path):
    other = Files(database, tmp_path, "cov-b")
    for place in (bench, other):
        place.write("1/a.csv", sheet(1))
        place.write("2/a.csv", sheet(1))
        for part in ("1", "2"):
            source = place.source(folder=part)
            place.scan(source)
            assert place.told(source) == {("waiting", "not_extracted_yet"): 1}
    answers = [other.call("GET", f"/{bench.source()}/coverage"),
               other.call("GET", f"/{source}/coverage", bench.org.admin())]  # fmt: skip
    assert [a.status_code for a in answers] == [404, 404]


# --- الاستبعاد ---


def test_a_file_is_excluded_and_included_by_a_person_with_a_reason(bench):
    bench.write("راتب.csv", sheet(1))
    source = bench.source()
    bench.scan(source)
    item = bench.item(source, "راتب.csv")["id"]
    running = bench.claim(source)
    out = bench.decide(source, item, "exclude", reason="كشف رواتب")
    assert (out.status_code, out.json()["state"]) == (200, "excluded")
    assert bench.report(running, Page(5)) is None  # قراءة بدأت قبل الاستبعاد لا تُقبل
    [shown] = bench.listed(source, "excluded")["items"]
    decision = shown["decision"]
    assert (decision["decision"], decision["by"], decision["reason"], bool(decision["at"])) == (
        "excluded", str(bench.org.admin_id), "كشف رواتب", True)  # fmt: skip
    assert bench.claim(source) is None
    again = bench.decide(source, item, "exclude")
    assert (again.status_code, again.json()["detail"]["code"]) == (409, "already_excluded")
    back = bench.decide(source, item, "include", reason="راجعناه")
    assert back.json()["state"] == "waiting"
    assert bench.item(source, "راتب.csv")["decision"]["reason"] == "راجعناه"
    again = bench.decide(source, item, "include")
    assert (again.status_code, again.json()["detail"]["code"]) == (409, "not_excluded")
    assert bench.events("source.file_excluded") == [
        {"item_id": item, "state_before": "waiting", "state_after": "excluded"}]  # fmt: skip
    assert bench.events("source.file_included") == [
        {"item_id": item, "state_before": "excluded", "state_after": "waiting"}]  # fmt: skip
    [(blob,)] = bench.rows("SELECT decision_reason_enc FROM integration.file_processing")
    assert "راجعناه".encode() not in blob


def test_an_excluded_file_that_was_read_never_counts_as_read(bench):
    bench.write("a.csv", sheet(1))
    source = bench.source()
    bench.scan(source)
    bench.read(source)
    item = bench.item(source, "a.csv")["id"]
    bench.decide(source, item, "exclude")
    assert bench.told(source) == {("excluded", "excluded_by_person"): 1}
    bench.write("a.csv", sheet(2))  # نسخة جديدة من ملف مستبعد
    bench.scan(source)
    new = bench.item(source, "a.csv")
    assert (new["version"], new["reason"]) == (2, "excluded_by_person")
    assert (new["decision"]["reason"], new["id"] == item) == ("ملف شخصي", False)
    assert bench.claim(source) is None
    assert bench.decide(source, item, "include").status_code == 404  # النسخة المستبدلة
    assert bench.decide(source, new["id"], "include").json()["state"] == "waiting"


def test_who_may_read_the_coverage_and_who_may_exclude(bench):
    bench.write("a.csv", sheet(1))
    source = bench.source()
    bench.scan(source)
    item = bench.item(source, "a.csv")["id"]
    for role in set(Role) - {Role.SYSTEM_ADMIN}:
        who = bench.subject(role)
        answers = [bench.call("GET", f"/{source}/coverage", who),
                   bench.call("GET", f"/{source}/coverage/waiting", who),
                   *(bench.decide(source, item, w, who) for w in ("exclude", "include")),
        ]  # fmt: skip
        assert [a.status_code for a in answers] == [403] * 4, role
    assert bench.decide(source, item, "exclude", reason="  ").status_code == 422
    assert bench.decide(source, uuid.uuid4(), "exclude").status_code == 404
    assert bench.call("GET", f"/{source}/coverage/unknown").status_code == 422
    bench.app.state.licensing.state = LicenseState.EXPIRED
    assert bench.decide(source, item, "exclude").status_code == 403
    assert bench.told(source) == {("waiting", "not_extracted_yet"): 1}


def test_before_the_contract_is_applied_only_the_decision_waits(bench, request):
    request.getfixturevalue("without_coverage_contracts")
    bench.write("a.csv", sheet(1))
    source = bench.source()
    bench.scan(source)
    refused = bench.decide(source, bench.item(source, "a.csv")["id"], "exclude")
    assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "contract_pending")
    assert bench.told(source) == {("waiting", "not_extracted_yet"): 1}


def test_a_decision_waits_for_the_batch_then_says_it_is_busy(bench):
    bench.write("a.csv", sheet(1))
    source = bench.source()
    bench.scan(source)
    item = bench.item(source, "a.csv")["id"]
    bench.app.state.sources.lock_wait_ms = 100
    with bench.db.app_scope(bench.org.id) as conn:
        record.load(conn, bench.org.id, uuid.UUID(source), "FOR UPDATE")
        busy = [bench.decide(source, item, "exclude"), bench.start(source)]
        assert bench.told(source) == {("waiting", "not_extracted_yet"): 1}  # القراءة لا تنتظر
    assert [(b.status_code, b.json()["detail"]["code"]) for b in busy] == [
        (409, "source_busy")] * 2  # fmt: skip
    assert bench.decide(source, item, "exclude").status_code == 200


# --- الصفحات والزمن ---


def test_the_files_of_a_state_are_listed_in_pages(bench):
    for n in range(7):
        bench.write(f"{n}.csv", b"" if n % 2 else b"\xff\x00bad")
    bench.write("8.csv", sheet(1))
    source = bench.source()
    bench.scan(source)
    seen, after = [], 0
    while after is not None:
        page = bench.listed(source, "failed", limit=2, after=after)
        seen += [i["path"] for i in page["items"]]
        after = page["next"]
    assert sorted(seen) == [f"{n}.csv" for n in range(7)]
    empty = bench.listed(source, "failed", reason="empty")["items"]
    assert {i["path"] for i in empty} == {"1.csv", "3.csv", "5.csv"}


COUNT = int(os.environ.get("MANSATI_TEST_COVERAGE_FILES", "300"))
"""7,000 لقياس هدف البطاقة؛ والعدد الأصغر في المجموعة المعتادة."""


def test_the_coverage_page_is_quick(bench, record_property):
    source = bench.source()
    with bench.db.app_scope(bench.org.id) as conn:
        paths = record.Paths(conn, bench.org.id, uuid.UUID(source))
        for n in range(COUNT):
            data = b"" if n % 7 == 0 else sheet(n % (COUNT - COUNT // 10))
            state = ("rejected", "empty") if not data else ("refused", "link")
            paths.add((f"قسم {n % 40}", f"ملف {n:05}.csv"), 1, *state, len(data), NOW,
                      hashlib.sha256(data).hexdigest(), None, 1, NOW)  # fmt: skip
    took = {}
    for name, path in (("counts", "/coverage"), ("page", "/coverage/failed?limit=500")):
        best = []
        for _ in range(3):
            began = time.monotonic()
            assert bench.call("GET", f"/{source}{path}").status_code == 200
            best.append(time.monotonic() - began)
        took[name] = max(best)
        record_property(name, took[name])
    if os.environ.get("MANSATI_TEST_COVERAGE_FILES"):
        print(f"files={COUNT} {took}")  # noqa: T201
    assert bench.coverage(source)["inventory"] == COUNT and max(took.values()) < 2
