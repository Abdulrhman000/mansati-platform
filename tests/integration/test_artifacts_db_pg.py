"""T-426: ما تفرضه القاعدة نفسها على المخرج ونسخه وكتله، والاحتفاظ به، بلا طبقة تطبيق."""

import uuid
from datetime import timedelta

import psycopg
import pytest

from app.shared.tenancy import tenant_scope
from tests.integration.test_auth_pg import _org
from tests.integration.test_work_runs_db_pg import clock, refused, runnable
from tests.retention_helpers import Bench
from tests.work_helpers import (
    add_artifact,
    add_block,
    add_run,
    add_version,
    archive,
    end_run,
    end_step,
    move,
    row,
)

TABLES = ("artifacts", "artifact_blocks", "artifact_versions")
DENIED = psycopg.errors.InsufficientPrivilege


@pytest.fixture(scope="module")
def org(database):
    return _org(database, "artifacts-db")


@pytest.fixture
def place(database, org):
    return runnable(database, org)


@pytest.fixture
def scope(database, org):
    with database.app_scope(org.id) as conn:
        yield conn


@pytest.fixture
def run(scope, org, place):
    return add_run(scope, org.id, *place, org.admin_id, clock())


@pytest.fixture
def artifact(scope, org, run):
    return add_artifact(scope, org.id, run, clock())


def listed(conn, artifact, version):
    """ما كتبته القاعدة لكل كتلة في النسخة."""
    [found] = conn.execute("SELECT blocks FROM work.artifact_versions WHERE artifact_id = %s"
                           " AND version = %s", (artifact, version)).fetchone()  # fmt: skip
    return found


# --- التجربة لا تُعتمد ---


def test_the_application_role_names_neither_the_kind_nor_the_status(scope, org, run, artifact):
    """مخرج رسمي من تشغيل تجربة، أو نسخة معتمدة: لا منحة لأي منهما."""
    with pytest.raises(DENIED), scope.transaction():
        row(scope, "artifacts", tenant_id=org.id, id=uuid.uuid4(), run_id=run, created_at=clock(),
            run_kind="official")  # fmt: skip
    block = add_block(scope, org.id, artifact, "ثانية")
    with pytest.raises(DENIED), scope.transaction():
        add_version(scope, org.id, run, artifact, 2, [block], clock(), status="approved")
    with pytest.raises(DENIED), scope.transaction():
        scope.execute("UPDATE work.artifact_versions SET status = 'approved'")


def test_a_trial_artifact_never_becomes_approved_even_for_the_owner(database, org, place):
    """بطلب مباشر لمالك القاعدة: لا نوع آخر، ولا إدراج معتمد، ولا تعديل إلى معتمد."""
    with database.app_scope(org.id) as conn:
        run = add_run(conn, org.id, *place, org.admin_id, clock())
        artifact = add_artifact(conn, org.id, run, clock())
        block = listed(conn, artifact, 1)[0]
    with database.owner_conn() as conn, tenant_scope(conn, org.id):
        values = {"tenant_id": org.id, "id": uuid.uuid4(), "run_id": run, "created_at": clock()}
        refused(conn, "artifact_run_kind",
                lambda: row(conn, "artifacts", **values, run_kind="official"))  # fmt: skip
        for changes, rule in (({"status": "approved"}, "artifact_trial_never_approved"),
                              ({"run_kind": "official"}, "artifact_run_kind")):  # fmt: skip
            refused(conn, rule, lambda changes=changes: add_version(
                conn, org.id, run, artifact, 2, [block], clock(), **changes))  # fmt: skip
        refused(conn, "artifact_run_kind",
                lambda: add_block(conn, org.id, artifact, "س", run_kind="official"))  # fmt: skip
        for change in ("status = 'approved'", "run_kind = 'official'"):
            query = f"UPDATE work.artifact_versions SET {change}"  # noqa: S608
            refused(conn, "artifact_frozen", lambda query=query: conn.execute(query))


def test_the_kind_comes_from_the_run_and_is_in_every_key(scope, artifact):
    for table in TABLES:
        column = "id" if table == "artifacts" else "artifact_id"
        query = f"SELECT DISTINCT run_kind FROM work.{table} WHERE {column} = %s"  # noqa: S608
        assert scope.execute(query, (artifact,)).fetchall() == [("trial",)]


def test_an_official_run_cannot_continue_a_trial_artifact(database, org, place):
    """ما تعتمد عليه T-422: بعد أن تقرأ الدالة نوع التشغيل، يرد المفتاح نوعين في مخرج واحد."""
    with (
        database.owner_conn() as conn,
        conn.transaction(force_rollback=True),
        tenant_scope(conn, org.id),
    ):
        run = add_run(conn, org.id, *place, org.admin_id, clock())
        artifact = add_artifact(conn, org.id, run, clock())
        block = listed(conn, artifact, 1)[0]
        conn.execute("CREATE OR REPLACE FUNCTION work.run_kind(p_tenant uuid, p_run uuid)"
                     " RETURNS text LANGUAGE sql AS $$ SELECT 'official'::text $$")  # fmt: skip
        with pytest.raises(psycopg.errors.ForeignKeyViolation), conn.transaction():
            add_version(conn, org.id, run, artifact, 2, [block], clock())


# --- النسخ لا تتغير ---


@pytest.mark.parametrize("table", TABLES)
def test_nothing_written_is_edited_or_deleted(database, org, place, table):
    with database.app_scope(org.id) as conn:
        run = add_run(conn, org.id, *place, org.admin_id, clock())
        add_artifact(conn, org.id, run, clock())
    for query in (f"UPDATE work.{table} SET id = gen_random_uuid()",  # noqa: S608
                  f"DELETE FROM work.{table}"):  # noqa: S608  # fmt: skip
        with database.owner_conn() as conn, tenant_scope(conn, org.id):
            refused(conn, "artifact_frozen", lambda query=query: conn.execute(query))
        with database.app_scope(org.id) as conn, pytest.raises(DENIED), conn.transaction():
            conn.execute(query)


def test_the_database_says_what_happened_to_each_block(scope, org, run, artifact):
    """ما يكتبه الكاتب في change والنوع لا أثر له."""
    [first] = listed(scope, artifact, 1)
    assert (first["change"], first["type"]) == ("new", "paragraph")
    lie = {n: first[n] for n in ("id", "sha256")} | {"change": "changed", "type": "gap"}
    second = add_block(scope, org.id, artifact, "ثانية")
    add_version(scope, org.id, run, artifact, 2, [second, lie], clock())
    assert [(b["id"], b["change"]) for b in listed(scope, artifact, 2)] == [
        (second["id"], "new"), (first["id"], "unchanged")]  # fmt: skip
    changed = add_block(scope, org.id, artifact, "معدلة", block=uuid.UUID(first["id"]))
    add_version(scope, org.id, run, artifact, 3, [changed], clock())
    assert [(b["id"], b["sha256"], b["change"]) for b in listed(scope, artifact, 3)] == [
        (first["id"], changed["sha256"], "changed"),
        (second["id"], second["sha256"], "dropped"),
    ]
    add_version(scope, org.id, run, artifact, 4, [changed], clock())
    assert [b["change"] for b in listed(scope, artifact, 4)] == ["unchanged"]  # الساقطة مرة
    assert listed(scope, artifact, 1) == [first]


def test_versions_follow_and_a_restored_one_has_the_old_content(scope, org, run, artifact):
    [first] = listed(scope, artifact, 1)
    [(sha,)] = scope.execute("SELECT sha256 FROM work.artifact_versions WHERE artifact_id = %s",
                             (artifact,)).fetchall()  # fmt: skip

    def write(number, **changes):
        return lambda: add_version(scope, org.id, run, artifact, number, [first], clock(),
                                   **changes)  # fmt: skip

    for number in (1, 3):
        refused(scope, "artifact_version_order", write(number))
    refused(scope, "artifact_version_order", write(2, restored_from=1, sha256="0" * 64))
    refused(scope, "artifact_version_order", write(2, restored_from=2, sha256=sha))
    write(2, restored_from=1, sha256=sha)()


@pytest.mark.parametrize("wrong", ["empty", "twice", "unwritten", "foreign"])
def test_a_version_lists_written_blocks_each_once(scope, org, run, artifact, wrong):
    [first] = listed(scope, artifact, 1)
    other = add_artifact(scope, org.id, run, clock())
    blocks = {"empty": [], "twice": [first, first], "unwritten": [first | {"sha256": "0" * 64}],
              "foreign": listed(scope, other, 1)}[wrong]  # fmt: skip
    refused(scope, "artifact_blocks_listed",
            lambda: add_version(scope, org.id, run, artifact, 2, blocks, clock()))  # fmt: skip


def test_only_the_current_step_of_the_same_task_writes(database, scope, org, run, artifact):
    [first] = listed(scope, artifact, 1)
    steps = [r[0] for r in scope.execute(
        "SELECT id FROM work.steps WHERE run_id = %s ORDER BY position", (run,))]  # fmt: skip
    foreign = add_run(scope, org.id, *runnable(database, org), org.admin_id, clock())

    def write(by, **changes):
        return lambda: add_version(scope, org.id, by, artifact, 2, [first], clock(), **changes)

    refused(scope, "artifact_step", write(run, step_id=steps[1]))
    refused(scope, "artifact_step", write(foreign))
    end_step(scope, org.id, run, 1, clock())
    refused(scope, "artifact_step", write(run, step_id=steps[0]))
    end_step(scope, org.id, run, 2, clock())
    end_run(scope, run, clock())
    refused(scope, "artifact_step", write(foreign, step_id=steps[1]))


# --- الكتل ---


def test_an_unknown_block_type_is_refused(scope, org, artifact):
    refused(scope, "artifact_block_type",
            lambda: add_block(scope, org.id, artifact, "رسم", type="chart"))  # fmt: skip
    [first] = listed(scope, artifact, 1)
    refused(scope, "artifact_block_type", lambda: add_block(
        scope, org.id, artifact, "نقص", block=uuid.UUID(first["id"]), type="gap"))  # fmt: skip


SOURCE = f'[{{"type": "file_segment", "id": "{uuid.uuid4()}", "sha256": "{"a" * 64}"}}]'


@pytest.mark.parametrize(("changes", "accepted"), [
    ({"type": "finding"}, False), ({"type": "finding", "basis": "source"}, False),
    ({"basis": "assumption"}, False),
    ({"type": "finding", "basis": "source", "refs": SOURCE}, True),
    ({"type": "finding", "basis": "assumption"}, True),
    ({"type": "finding", "basis": "missing_evidence"}, True)])  # fmt: skip
def test_a_finding_has_sources_or_a_mark(scope, org, artifact, changes, accepted):
    def write():
        add_block(scope, org.id, artifact, "حكم", **changes)

    if accepted:
        write()
    else:
        refused(scope, "artifact_finding_basis", write)


# --- العزل والاحتفاظ ---


def test_artifacts_are_isolated_between_tenants(database, org, place):
    with database.app_scope(org.id) as conn:
        run = add_run(conn, org.id, *place, org.admin_id, clock())
        artifact = add_artifact(conn, org.id, run, clock())
    other = _org(database, "artifacts-away")
    with database.app_scope(other.id) as conn:
        for table in TABLES:
            assert conn.execute(f"SELECT count(*) FROM work.{table}").fetchone() == (0,)  # noqa: S608
        # صف باسم الجهة الأخرى ترده سياسة العزل، ومرجع إلى مخرجها يرده المفتاح
        with pytest.raises(DENIED), conn.transaction():
            row(conn, "artifacts", tenant_id=org.id, id=uuid.uuid4(), run_id=run,
                created_at=clock())  # fmt: skip
        with pytest.raises(psycopg.errors.NotNullViolation), conn.transaction():
            add_block(conn, other.id, artifact)


def test_retention_takes_artifacts_with_their_project(database, tmp_path):
    bench = Bench(database, tmp_path, "artifacts-ret")
    org, now = bench.org, clock()
    gone, kept = runnable(database, org), runnable(database, org)
    with database.app_scope(org.id) as conn:
        run = add_run(conn, org.id, *gone, org.admin_id, now)
        artifact = add_artifact(conn, org.id, run, now)
        [first] = listed(conn, artifact, 1)
        [(sha,)] = conn.execute("SELECT sha256 FROM work.artifact_versions").fetchall()
        add_version(conn, org.id, run, artifact, 2, [first], now, restored_from=1, sha256=sha)
        last = add_artifact(conn, org.id, add_run(conn, org.id, *kept, org.admin_id, now), now)
        move(conn, gone[1], "cancelled", org.admin_id, now)
        archive(conn, gone[0], org.admin_id, now - timedelta(days=400))
    bench.period(projects_archived=60)
    bench.approved()
    bench.work()
    assert bench.status()["run"]["status"] == "done"
    with database.app_scope(org.id) as conn:
        assert conn.execute("SELECT id FROM work.artifacts").fetchall() == [(last,)]
        for table in TABLES[1:]:
            found = conn.execute(f"SELECT artifact_id FROM work.{table}").fetchall()  # noqa: S608
            assert found == [(last,)]
