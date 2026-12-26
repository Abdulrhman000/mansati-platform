"""T-413 على PostgreSQL حقيقي: أرشيف في الجرد، وعدّه، وتكراره، وتغيّره، واستئنافه، وحد الحفظ.

الملفات مصطنعة كلها.
"""

from __future__ import annotations

import random
import uuid

import psycopg
import pytest

from app.audit.api import check_chain
from app.integration.sources import record, scan
from app.integration.sources.reading import ScanLimits
from tests import file_samples as s
from tests.archive_samples import Part, files, raw_zip, zeros
from tests.integration.test_file_coverage_pg import Files, sheet
from tests.integration.test_source_scan_pg import die, kill_after, resume, unique
from tests.proposed_contracts import coverage_contracts, source_contracts  # noqa: F401
from tests.source_helpers import by_path

pytestmark = pytest.mark.usefixtures("source_contracts", "coverage_contracts")
STORED, OPENED = ("imported", "stored"), ("opened", "archive_opened")


@pytest.fixture(autouse=True)
def clean(database):
    yield
    scan.configure(None)
    with database.owner_conn() as conn:
        conn.execute("DELETE FROM audit.jobs")


@pytest.fixture
def bench(database, tmp_path):
    return Files(database, tmp_path)


def items(bench, source):
    return {i["path"]: i for i in bench.view(source)["items"]}


def many(count, start=0):
    return raw_zip([Part(f"قسم {n % 3}/{n:03}.csv", sheet(n)) for n in range(start, start + count)])


def test_an_archive_is_a_container_and_each_file_in_it_is_counted(bench):
    """معيار القبول 1، ومعه القاعدة: الأرشيف المفتوح لا يُعد، وكل ملف فيه يُعد."""
    inner = files(**{"c.csv": sheet(3), "قديم.rar": b"Rar!\x1a\x07\x01\x00"})
    bench.write("أ/حزمة.zip", raw_zip([Part("ملفات/أول.csv", sheet(1)), Part("ثان.pdf", s.pdf()),
                                       Part("داخلي.zip", inner)]))  # fmt: skip
    bench.write("تالف.zip", many(2)[:-40])
    bench.write("وحده.csv", sheet(9))
    source = bench.source()
    view = bench.scan(source)
    place = "أ/حزمة.zip"
    assert by_path(view) == {
        place: OPENED, f"{place}/ملفات/أول.csv": STORED, f"{place}/ثان.pdf": STORED,
        f"{place}/داخلي.zip": OPENED, f"{place}/داخلي.zip/c.csv": STORED,
        f"{place}/داخلي.zip/قديم.rar": ("rejected", "archive_not_opened"),
        "تالف.zip": ("rejected", "malformed"), "وحده.csv": STORED}  # fmt: skip
    found = items(bench, source)
    assert found[f"{place}/ثان.pdf"]["parent_id"] == found[place]["id"]
    assert found[f"{place}/داخلي.zip/c.csv"]["parent_id"] == found[f"{place}/داخلي.zip"]["id"]
    assert found["وحده.csv"]["parent_id"] is None and found[place]["file_id"] is None
    assert (view["scan"]["found"], view["archives"]) == (6, 2)
    cover = bench.coverage(source)
    assert (cover["inventory"], cover["archives"]) == (6, 2)
    assert bench.told(source) == {
        ("waiting", "not_extracted_yet"): 4, ("failed", "archive_not_opened"): 1,
        ("failed", "malformed"): 1}  # fmt: skip
    # المحفوظ محتوى الملف نفسه باسمه بلا مساره، ولا نسخة من الأرشيف
    names = bench.names()
    assert set(names) == {"أول.csv", "ثان.pdf", "c.csv", "وحده.csv"}
    [event] = bench.events("source.scan_completed")
    assert (event["found"], event["archives"]) == (6, 2)
    # لا يُستبعد الأرشيف المفتوح، ويُستبعد ملف منه
    refused = bench.decide(source, found[place]["id"], "exclude")
    assert (refused.status_code, refused.json()["detail"]["code"]) == (409, "archive_opened")
    child = found[f"{place}/ثان.pdf"]["id"]
    assert bench.decide(source, child, "exclude").json()["state"] == "excluded"
    assert bench.states(source)[f"{place}/ثان.pdf"] == ("excluded", "excluded_by_person")


def test_a_second_scan_changes_nothing(bench):
    bench.write("a.zip", raw_zip([Part("x.csv", sheet(1)), Part("n.zip", many(3)),
                                  Part("bad.txt", b"x"), Part("x.csv", sheet(2))]))  # fmt: skip
    source = bench.source()
    bench.scan(source)
    before = bench.snapshot()
    view = bench.scan(source)
    assert bench.snapshot() == before and view["scan"]["found"] == 6


def test_a_changed_archive_versions_only_what_changed(bench):
    place = bench.write("a.zip", raw_zip([
        Part("same.csv", sheet(1)), Part("changed.csv", sheet(2)), Part("gone.csv", sheet(3)),
        Part("in.zip", files(**{"deep.csv": sheet(4), "lost.csv": sheet(5)}))]))  # fmt: skip
    source = bench.source()
    bench.scan(source)
    first = items(bench, source)
    place.write_bytes(raw_zip([
        Part("new.csv", sheet(6)), Part("in.zip", files(**{"deep.csv": sheet(4)})),
        Part("changed.csv", sheet(20)), Part("same.csv", sheet(1))]))  # fmt: skip
    view = bench.scan(source)
    after = items(bench, source)
    assert {p for p, i in after.items() if i["missing_at"]} == {
        "a.zip/gone.csv", "a.zip/in.zip/lost.csv"}  # fmt: skip
    for path in ("a.zip", "a.zip/same.csv", "a.zip/in.zip", "a.zip/in.zip/deep.csv"):
        assert (after[path]["id"], after[path]["version"]) == (first[path]["id"], 1)
    assert after["a.zip/changed.csv"]["version"] == 2
    assert after["a.zip/changed.csv"]["parent_id"] == after["a.zip"]["id"]
    assert (view["scan"]["found"], view["missing"]) == (5 - 1, 2)
    assert len(bench.rows("SELECT 1 FROM integration.imported_files")) == 7  # لا شيء حُذف
    assert bench.told(source)[("excluded", "missing_from_source")] == 2
    # الأرشيف زال كله: ملفاته مفقودة وهو لا يُعد معها، ثم عاد
    kept = place.read_bytes()
    place.unlink()
    view = bench.scan(source)
    assert (view["scan"]["found"], view["missing"], view["archives"]) == (0, 6, 0)
    assert bench.coverage(source)["inventory"] == 6
    place.write_bytes(kept)
    assert bench.scan(source)["missing"] == 2


def test_an_archive_that_is_damaged_later_is_one_file_and_then_returns(bench):
    place = bench.write("a.zip", many(3))
    source = bench.source()
    bench.scan(source)
    whole = place.read_bytes()
    place.write_bytes(whole[:-30])
    view = bench.scan(source)
    assert by_path(view)["a.zip"] == ("rejected", "malformed")
    assert (view["scan"]["found"], view["missing"], view["archives"]) == (1, 3, 0)
    # شخص استبعده وهو تالف: لا يُفتح بعد إصلاحه حتى يعيده
    item = items(bench, source)["a.zip"]["id"]
    assert bench.decide(source, item, "exclude").status_code == 200
    place.write_bytes(whole)
    view = bench.scan(source)
    assert (view["scan"]["found"], view["archives"]) == (1, 0)
    assert bench.states(source)["a.zip"] == ("excluded", "excluded_by_person")
    assert bench.decide(source, item, "include").status_code == 200
    view = bench.scan(source)
    assert (view["scan"]["found"], view["missing"], view["archives"]) == (3, 0, 1)
    assert bench.coverage(source)["inventory"] == 3


def test_an_archive_that_stops_opening_does_not_lose_its_files(bench, monkeypatch):
    from app.integration.sources import folder as f

    bench.write("a.zip", raw_zip([Part("x.csv", sheet(1)), Part("n.zip", many(2))]))
    source = bench.source()
    bench.scan(source)
    real = f.Folder.read

    def locked(self, path, limit):
        if path[-1] == "a.zip":
            raise f.Unread(f.CANNOT_OPEN)
        return real(self, path, limit)

    with monkeypatch.context() as patch:
        patch.setattr(f.Folder, "read", locked)
        view = bench.scan(source)
    states = by_path(view)
    assert states.pop("a.zip") == ("unreadable", "cannot_open")
    assert set(states.values()) == {("unreadable", "archive_unreadable")}
    assert (view["scan"]["found"], view["missing"], view["scan"]["status"]) == (5, 0, "done")
    assert bench.coverage(source)["inventory"] == 5
    view = bench.scan(source)
    assert (view["scan"]["found"], view["archives"]) == (3, 2)
    assert len(bench.rows("SELECT 1 FROM integration.imported_files")) == 3


def test_the_same_content_inside_and_outside_counts_once(bench):
    bench.write("a.zip", raw_zip([Part("1.csv", sheet(1)), Part("2.csv", sheet(1)),
                                  Part("n.zip", files(**{"3.csv": sheet(1)}))]))  # fmt: skip
    bench.write("b.csv", sheet(1))
    source = bench.source()
    bench.scan(source)
    assert bench.told(source) == {("waiting", "not_extracted_yet"): 1,
                                  ("duplicate", "same_content"): 3}  # fmt: skip
    assert bench.item(source, "b.csv")["duplicate_of"]["path"] == "a.zip/1.csv"
    # زال الأرشيف: يصير الذي خارجه هو المحسوب
    (bench.root / "a.zip").unlink()
    bench.scan(source)
    assert bench.states(source)["b.csv"] == ("waiting", "not_extracted_yet")


def test_guessed_names_are_marked_and_repeated_ones_are_two_files(bench):
    old = "تقرير الأداء.csv".encode("cp720")
    bench.write("a.zip", raw_zip([Part(old, sheet(1)), Part(old, sheet(2)), Part("b.csv", sheet(3)),
                                  Part("../b.csv", sheet(4))]))  # fmt: skip
    source = bench.source()
    bench.scan(source)
    found = items(bench, source)
    assert {p: (i["name_guessed"], i["state"]) for p, i in found.items()} == {
        "a.zip": (False, "opened"), "a.zip/تقرير الأداء.csv": (True, "imported"),
        "a.zip/تقرير الأداء.csv (اسم مكرر 2)": (True, "imported"),
        "a.zip/b.csv": (False, "imported"), "a.zip/../b.csv": (False, "refused")}  # fmt: skip
    assert bench.item(source, "a.zip/تقرير الأداء.csv")["name_guessed"] is True
    assert len(bench.rows("SELECT 1 FROM integration.imported_files")) == 3
    assert not list(bench.root.parent.rglob("b.csv"))  # لا شيء كُتب على القرص باسمه


# --- الانقطاع ---


@pytest.mark.parametrize("where", ["import", "row", "cursor"])
def test_killed_inside_a_large_archive_it_resumes_without_a_duplicate_or_a_gap(
    bench, monkeypatch, where
):
    bench.limits = ScanLimits(4, 10**9)
    bench.write("a.zip", raw_zip([Part("0.csv", sheet(100)), Part("n.zip", many(11)),
                                  Part("z.csv", sheet(101))]))  # fmt: skip
    bench.write("b.csv", sheet(102))
    source = bench.source()
    bench.start(source)
    with monkeypatch.context() as patch:
        if where == "import":
            kill_after(patch, type(bench.store), "import_file", 7)
        elif where == "row":
            kill_after(patch, record.Paths, "add", 10)
        else:
            kill_after(patch, record, "advance", 2)
        die(bench)
    view = bench.view(source)
    assert view["scan"]["status"] == "running" and 0 < view["scan"]["found"] < 14
    cover = bench.coverage(source)
    assert cover["inventory"] == view["scan"]["found"] == unique(bench)[3]
    resume(bench)
    view = bench.view(source)
    assert (view["scan"]["status"], view["scan"]["found"], view["archives"]) == ("done", 14, 2)
    assert unique(bench) == (16, 16, 14, 14)
    assert len(bench.events("connector.file_imported")) == 14
    assert bench.coverage(source)["inventory"] == 14
    with bench.db.app_scope(bench.org.id) as conn:
        assert check_chain(conn, bench.org.id).intact


def test_an_archive_that_changes_between_two_batches_is_not_mixed(bench):
    bench.limits = ScanLimits(4, 10**9)
    place = bench.write("a.zip", many(9))
    bench.write("b.csv", sheet(200))
    source = bench.source()
    bench.start(source)
    bench.use()
    worker = bench.worker()
    assert worker.step() is not None
    place.write_bytes(many(9, start=50))
    while worker.step() is not None:
        pass
    worker.close()
    view = bench.view(source)
    assert by_path(view)["a.zip"] == ("unreadable", "changed_while_reading")
    assert (view["scan"]["status"], view["scan"]["found"]) == ("done", 5)  # 3 وهو و b.csv
    view = bench.scan(source)
    assert (view["scan"]["found"], view["missing"], view["archives"]) == (10, 3, 1)


def test_an_inner_archive_excluded_between_two_batches_leaves_no_gap(bench):
    """قائمة الأعضاء تقصر حين يُستبعد أرشيف داخلي أثناء الجرد، والمؤشر لا يعتمد على ترتيبها."""
    inner = many(3)
    place = bench.write("a.zip", raw_zip([Part("n.zip", inner[:-30]), Part("x.csv", sheet(50))]))
    source = bench.source()
    bench.scan(source)
    place.write_bytes(raw_zip([Part("0.csv", sheet(60)), Part("1.csv", sheet(61)),
                               Part("n.zip", inner), Part("x.csv", sheet(50)),
                               Part("y.csv", sheet(51)), Part("z.csv", sheet(52))]))  # fmt: skip
    bench.limits = ScanLimits(2, 10**9)
    bench.start(source)
    bench.use()
    worker = bench.worker()
    worker.step()
    inside = items(bench, source)["a.zip/n.zip"]["id"]
    assert bench.decide(source, inside, "exclude").status_code == 200
    while worker.step() is not None:
        pass
    worker.close()
    view = bench.view(source)
    assert (view["scan"]["status"], view["scan"]["found"], view["missing"]) == ("done", 6, 0)
    assert by_path(view)["a.zip/y.csv"] == by_path(view)["a.zip/z.csv"] == STORED
    assert bench.states(source)["a.zip/n.zip"] == ("excluded", "excluded_by_person")


def test_the_sum_holds_at_every_step_of_a_large_archive(bench):
    bench.limits = ScanLimits(3, 10**9)
    bench.write(
        "a.zip", raw_zip([Part("n.zip", many(10)), Part("bad.csv"), Part("x.csv", sheet(3))])
    )
    source = bench.source()
    bench.start(source)
    bench.use()
    worker = bench.worker()
    seen = []
    while worker.step() is not None:
        seen.append(bench.coverage(source)["inventory"])  # ``coverage`` تقابل العددين
        assert bench.view(source)["scan"]["found"] == seen[-1]
    worker.close()
    assert seen == sorted(seen) and seen[-1] == 12 and len(set(seen)) > 3


# --- الحدود ---


def test_a_hostile_archive_is_one_refused_file_and_the_rest_is_taken(bench):
    bomb = Part("a.csv", size=1, crc=0, packed=zeros(120 << 20))
    bench.write("bombs.zip", raw_zip([bomb, *(Part(f"{n}.csv", size=1, crc=0, packed=bomb.packed)
                                              for n in range(30))]))  # fmt: skip
    bench.write("overlap.zip", raw_zip([Part("a", b"x"), Part("b", b"x", same_as=0)]))
    bench.write("z.csv", sheet(1))
    source = bench.source()
    assert by_path(bench.scan(source)) == {
        "bombs.zip": ("rejected", "archive_limits"), "overlap.zip": ("rejected", "archive_unsafe"),
        "z.csv": STORED}  # fmt: skip


def test_the_stored_bytes_of_a_source_have_a_limit(bench):
    """ما لا يتسع يُرفض بسببه كاملاً، وما يليه إن اتسع يُحفظ، والمكرر لا يأخذ مساحة."""
    rng = random.Random(1)  # noqa: S311
    big = s.csv_file([[str(rng.random()), "x"] for _ in range(200)])
    one, two = sheet(1), sheet(2)
    bench.write("a.zip", raw_zip([Part("1.csv", one), Part("2.csv", big), Part("3.csv", one),
                                  Part("4.csv", two)]))  # fmt: skip
    bench.write("bad.pdf", b"%PDF-1.7 " + bytes(9000))
    source = bench.source()
    bench.limits = ScanLimits(2, 10**9, len(one) + len(two))
    view = bench.scan(source)
    full = ("rejected", "source_storage_full")
    assert by_path(view) == {"a.zip": OPENED, "a.zip/1.csv": STORED, "a.zip/2.csv": full,
                             "a.zip/3.csv": STORED, "a.zip/4.csv": STORED,
                             "bad.pdf": ("rejected", "malformed")}  # fmt: skip
    assert bench.states(source)["a.zip/2.csv"][0] == "failed"
    before = bench.snapshot()
    bench.scan(source)
    assert bench.snapshot() == before
    bench.limits = ScanLimits(2, 10**9)
    assert by_path(bench.scan(source))["a.zip/2.csv"] == STORED


# --- القاعدة ---


def test_deleting_the_archive_row_leaves_what_was_in_it(bench):
    """الاحتفاظ يحذف صف الأرشيف وحده: صفوف ملفاته ونسخها القديمة تبقى بلا أب."""
    place = bench.write("a.zip", files(**{"x.csv": sheet(1)}))
    source = bench.source()
    bench.scan(source)
    place.write_bytes(files(**{"x.csv": sheet(2)}))
    bench.scan(source)
    with bench.db.owner_conn() as conn:
        conn.execute("DELETE FROM integration.source_items WHERE state = 'opened'")
    assert bench.rows("SELECT version, parent_id FROM integration.source_items ORDER BY 1") == [
        (1, None), (2, None)]  # fmt: skip
    with bench.db.app_scope(bench.org.id) as conn, pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("UPDATE integration.source_items SET parent_id = %s WHERE version = 1",
                     (uuid.uuid4(),))  # fmt: skip


def test_another_tenant_does_not_see_the_files_of_an_archive(bench, database, tmp_path):
    bench.write("a.zip", many(2))
    source = bench.source()
    bench.scan(source)
    other = Files(database, tmp_path, "other")
    assert other.call("GET", f"/{source}/items").status_code == 404
    assert other.rows("SELECT 1 FROM integration.source_items") == []
