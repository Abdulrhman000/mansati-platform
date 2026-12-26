"""T-410، معيار القبول 5: ما زال من المصدر يُحذف هو وما استُخرج منه، أو يبقى بسبب معلوم.

الفئة ``source_files`` على دورة T-213-cont نفسها: مدة معتمدة ومعاينة واعتماد من شخص آخر.
"""

from __future__ import annotations

import uuid

import pytest

from app.audit.retention import files as sweeper
from app.audit.retention.classes import CLASSES as DEFINED
from app.integration.api import FileStore
from app.integration.sources import record
from tests import file_samples as s
from tests.proposed_contracts import retention_contracts  # noqa: F401
from tests.retention_helpers import CLASSES, NOW, OLD, Bench

pytestmark = pytest.mark.usefixtures("retention_contracts")
DAYS = 60
MESSAGE = s.eml(attachments=[("a.png", s.png(), "image/png")])


@pytest.fixture
def bench(database, tmp_path):
    with database.owner_conn() as conn:
        conn.execute("DELETE FROM audit.jobs; DELETE FROM audit.retention_files")
    yield Bench(database, tmp_path)
    with database.owner_conn() as conn:
        conn.execute("DELETE FROM audit.jobs")


def files_of(bench):
    with bench.db.app_scope(bench.org.id) as conn:
        rows = conn.execute("SELECT id, parent_id FROM integration.imported_files").fetchall()
    return dict(rows)


def owner(bench, query, *params):
    with bench.db.owner_conn() as conn:
        conn.execute(query, params)


def kept(run):
    return run["counts"]["source_files"]["kept"]


def on_disk(bench):
    return len([p for p in (bench.tmp / "files" / str(bench.org.id)).rglob("*") if p.is_file()])


def test_no_migration_drops_a_retention_class_of_another(bench):
    """0076 و 0077 تستبدلان الدوال نفسها: كل فئة منهما ومما قبلهما في القاعدة والكود، ومعروفة لدالتي
    الاستحقاق والحذف."""
    with bench.db.owner_conn() as conn:
        [names] = conn.execute("SELECT audit.retention_classes()").fetchone()
        query = "SELECT prosrc FROM pg_proc WHERE proname IN ('retention_due', 'retention_delete')"
        bodies = [r[0] for r in conn.execute(query)]
    assert names == list(CLASSES) and set(names) == set(DEFINED)
    assert {"projects_archived", "source_files"} <= set(names)
    assert len(bodies) == 2 and all(f"WHEN '{n}' THEN" in b for n in names for b in bodies)


def test_a_file_gone_from_its_source_goes_with_everything_taken_from_it(bench):
    item = bench.seed("source_files", data=MESSAGE, file_name="m.eml")
    assert len(files_of(bench)) == 2 and on_disk(bench) == 2
    bench.period(source_files=DAYS)
    run = bench.delete()
    assert run["status"] == "done" and not bench.has("source_files", item)
    assert files_of(bench) == {}
    assert sweeper.sweep(bench.db.app, FileStore(bench.tmp / "files"), NOW) == (2, 0)
    assert on_disk(bench) == 0 and bench.intact()


def test_a_file_whose_attachment_is_cited_stays_whole_with_the_reason(bench):
    item = bench.seed("source_files", data=MESSAGE, file_name="m.eml")
    [attachment] = [i for i, parent in files_of(bench).items() if parent]
    bench.decision({"ref": str(attachment)})
    bench.period(source_files=DAYS)
    assert kept(bench.preview()) == {"cited": 1}
    assert bench.has("source_files", item) and len(files_of(bench)) == 2


def test_a_file_still_in_its_source_is_never_offered(bench):
    item = bench.seed("source_files")
    owner(bench, "UPDATE integration.source_items SET missing_at = NULL WHERE id = %s", item)
    replaced = bench.seed("source_files")
    owner(bench, "UPDATE integration.source_items SET missing_at = NULL, superseded_at = %s"
                 " WHERE id = %s", OLD, replaced)  # fmt: skip
    bench.period(source_files=DAYS)
    run = bench.delete()
    assert bench.has("source_files", item) and not bench.has("source_files", replaced)
    assert kept(run) == {}


def test_a_scan_in_progress_keeps_the_files_of_its_source(bench):
    source = bench.source()
    item = bench.seed("source_files", source=source)
    bench.period(source_files=DAYS)
    bench.approved()
    with bench.db.app_scope(bench.org.id) as conn:  # جرد طُلب بعد الاعتماد وقبل الحذف
        record.start(conn, record.load(conn, bench.org.id, source), uuid.uuid4(), NOW)
    bench.work()
    state = bench.status()["run"]
    assert (state["status"], state["stop_code"]) == ("stopped", "items_changed")
    assert bench.has("source_files", item)
    assert kept(bench.preview()) == {"in_progress": 1}


def test_deleting_other_records_leaves_a_file_its_source_still_holds(bench):
    """دليل مرفوض والمصدر على الملف المخزن نفسه: حذف الدليل لا يأخذ ملف المصدر."""
    evidence = bench.seed("evidence_unapproved")
    source = bench.source()
    with bench.db.app_scope(bench.org.id) as conn:
        file_id, sha = conn.execute(
            "SELECT file_id, sha256 FROM evidence.items WHERE id = %s", (evidence,)
        ).fetchone()
        paths = record.Paths(conn, bench.org.id, source)
        paths.add(("a.png",), 1, "imported", "stored", 1, OLD, sha, file_id, 1, OLD)
    bench.period(evidence_unapproved=DAYS)
    bench.delete()
    assert not bench.has("evidence_unapproved", evidence) and file_id in files_of(bench)


def test_a_hold_on_the_class_keeps_the_rows_and_the_bytes(bench):
    bench.seed("source_files")
    bench.period(source_files=DAYS)
    hold = bench.hold("source_files")
    assert kept(bench.preview()) == {"held": 1}
    done = bench.call(bench.subject(next(iter(bench.reviewer.grants)).role), "POST",
                      f"/holds/{hold}/release", json={"reason_ar": "انتهت"})  # fmt: skip
    assert done.status_code == 200, done.text
    bench.delete()
    before = on_disk(bench)
    bench.hold("source_files")
    assert sweeper.sweep(bench.db.app, FileStore(bench.tmp / "files"), NOW) == (0, 0)
    assert on_disk(bench) == before
