"""T-421: ما تفرضه القاعدة نفسها على اللقطة والتشغيل وخطواته، والاحتفاظ بها، بلا طبقة تطبيق."""

import threading
import uuid
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from app.shared.tenancy import tenant_scope
from tests.integration.test_auth_pg import _org
from tests.retention_helpers import Bench
from tests.work_helpers import add_project, add_run, add_task, archive, end_run, end_step, move

TABLES = ("agent_snapshots", "runs", "steps")


def clock():
    return datetime.now(UTC)


@pytest.fixture(scope="module")
def org(database):
    return _org(database, "runs-db")


def runnable(database, org, project=None):
    """مهمة كُلّف بها وكيل، في مشروع مفتوح."""
    with database.app_scope(org.id) as conn:
        project = project or add_project(conn, org.id, org.admin_id, clock())
        task = add_task(conn, org.id, project, org.admin_id, clock(), executor_kind="agent",
                        executor_user_id=None, executor_agent_id=uuid.uuid4())  # fmt: skip
        move(conn, task, "assigned", org.admin_id, clock())
    return project, task


@pytest.fixture
def place(database, org):
    return runnable(database, org)


@pytest.fixture
def scope(database, org):
    with database.app_scope(org.id) as conn:
        yield conn


def refused(conn, rule, call):
    with pytest.raises(psycopg.errors.CheckViolation) as found, conn.transaction():
        call()
    assert found.value.diag.constraint_name == rule


def finished(conn, org, place, **changes):
    run = add_run(conn, org.id, *place, org.admin_id, clock(), **changes)
    end_step(conn, org.id, run, 1, clock())
    end_step(conn, org.id, run, 2, clock())
    end_run(conn, run, clock())
    return run


# --- لا تعديل ولا حذف ---


@pytest.mark.parametrize("table", TABLES)
def test_editing_a_snapshot_or_a_finished_run_in_the_database_is_refused(
    database, org, place, table
):
    """الحالة المطلوبة: التعديل من القاعدة مرفوض لدور التطبيق بالمنحة، ولمالكها بالمشغّل."""
    with database.app_scope(org.id) as conn:
        run = finished(conn, org, place)
    change = {"agent_snapshots": "UPDATE work.agent_snapshots SET created_at = now() WHERE id ="
              " (SELECT snapshot_id FROM work.runs WHERE id = %s)",
              "runs": "UPDATE work.runs SET status = 'failed', reason = 'x' WHERE id = %s",
              "steps": "UPDATE work.steps SET attempt = 2 WHERE run_id = %s"}[table]  # fmt: skip
    remove = {"agent_snapshots": "DELETE FROM work.agent_snapshots WHERE id ="
              " (SELECT snapshot_id FROM work.runs WHERE id = %s)",
              "runs": "DELETE FROM work.runs WHERE id = %s",
              "steps": "DELETE FROM work.steps WHERE run_id = %s"}[table]  # fmt: skip
    rule = "snapshot_frozen" if table == "agent_snapshots" else "run_frozen"
    with database.owner_conn() as conn:
        for query in (change, remove):
            refused(conn, rule, lambda query=query: conn.execute(query, (run,)))
    denied = psycopg.errors.InsufficientPrivilege
    with database.app_scope(org.id) as conn:
        with pytest.raises(denied), conn.transaction():
            conn.execute(remove, (run,))
        if table == "agent_snapshots":
            with pytest.raises(denied), conn.transaction():
                conn.execute(change, (run,))
        else:
            refused(conn, rule, lambda: conn.execute(change, (run,)))


def test_the_pinned_versions_of_a_running_run_do_not_change(database, org, place):
    with database.app_scope(org.id) as conn:
        run = add_run(conn, org.id, *place, org.admin_id, clock())
    changes = ("agent_revision = 9", "autonomy_effective = 'L1'", "pipeline_version = '2.0.0'",
               "started_at = now()", "request_id = gen_random_uuid()")  # fmt: skip
    with database.owner_conn() as conn:
        for change in changes:
            query = f"UPDATE work.runs SET {change} WHERE id = %s"  # noqa: S608
            refused(conn, "run_frozen", lambda query=query: conn.execute(query, (run,)))
    denied = psycopg.errors.InsufficientPrivilege
    with database.app_scope(org.id) as conn, pytest.raises(denied):
        conn.execute("UPDATE work.runs SET agent_revision = 9 WHERE id = %s", (run,))


# --- الحالات ---


def test_a_task_has_one_active_run_in_the_database(database, org, place):
    """بلا طبقة التطبيق: طلبان في اتصالين معاً، والفهرس يقبل واحداً."""
    barrier, results = threading.Barrier(2), []

    def insert():
        try:
            with database.app_conn() as conn, tenant_scope(conn, org.id):
                barrier.wait()
                add_run(conn, org.id, *place, org.admin_id, clock())
            results.append("ok")
        except psycopg.errors.UniqueViolation as exc:
            results.append(exc.diag.constraint_name)

    threads = [threading.Thread(target=insert) for _ in range(2)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert sorted(results) == ["ok", "runs_one_active"]


def test_steps_end_in_order_and_a_run_ends_after_them(scope, org, place):
    run = add_run(scope, org.id, *place, org.admin_id, clock())
    refused(scope, "step_transition", lambda: end_step(scope, org.id, run, 2, clock()))
    refused(scope, "run_transition", lambda: end_run(scope, run, clock()))
    end_step(scope, org.id, run, 1, clock())
    refused(scope, "run_frozen", lambda: end_step(scope, org.id, run, 1, clock()))
    extra = ("INSERT INTO work.steps (tenant_id, id, run_id, position, name, kind)"
             " VALUES (%s, %s, %s, 3, 'late', 'model')")  # fmt: skip
    refused(scope, "step_transition",
            lambda: scope.execute(extra, (org.id, uuid.uuid4(), run)))  # fmt: skip
    end_step(scope, org.id, run, 2, clock())
    end_run(scope, run, clock())


def test_a_failed_run_leaves_the_rest_unexecuted(scope, org, place):
    run = add_run(scope, org.id, *place, org.admin_id, clock())
    end_run(scope, run, clock(), "failed", "role_lost")
    refused(scope, "run_frozen", lambda: end_step(scope, org.id, run, 1, clock()))
    states = scope.execute("SELECT DISTINCT status FROM work.steps WHERE run_id = %s", (run,))
    assert states.fetchall() == [("pending",)]


@pytest.mark.parametrize("state", ["waiting", "stopped"])
def test_the_states_kept_for_t_437_are_not_entered_yet(scope, org, place, state):
    run = add_run(scope, org.id, *place, org.admin_id, clock())
    at = clock() if state == "stopped" else None
    refused(scope, "run_transition", lambda: scope.execute(
        "UPDATE work.runs SET status = %s, finished_at = %s WHERE id = %s",
        (state, at, run)))  # fmt: skip


@pytest.mark.parametrize("wrong", [
    {"autonomy_requested": "L3"}, {"autonomy_effective": "L3", "autonomy_requested": "L3"},
    {"autonomy_requested": "L0", "autonomy_effective": "L1"}, {"agent_kind": "draft"},
    {"agent_member": "lead"}, {"status": "waiting"}])  # fmt: skip
def test_a_wrong_run_is_not_written(scope, org, place, wrong):
    """منها فوق L2: لا يدخل القاعدة ولو تجاوز أحد طبقة التطبيق."""
    with pytest.raises(psycopg.errors.CheckViolation):
        add_run(scope, org.id, *place, org.admin_id, clock(), **wrong)


def test_a_run_needs_an_assigned_agent_and_a_member(scope, org, place):
    project, _ = place
    human = add_task(scope, org.id, project, org.admin_id, clock())
    refused(scope, "task_not_runnable",
            lambda: add_run(scope, org.id, project, human, org.admin_id, clock()))  # fmt: skip
    refused(scope, "not_a_member",
            lambda: add_run(scope, org.id, *place, uuid.uuid4(), clock()))  # fmt: skip


@pytest.mark.parametrize("value", [
    '{}', '["نص حر"]', '[{"type": "draft"}]', '[{"type": "draft", "id": "x", "sha256": "y"}]',
    '[{"type": "task", "id": "00000000-0000-0000-0000-000000000000", "sha256": "%s",'
    ' "text": "نص"}]' % ("0" * 64)])  # fmt: skip
def test_step_references_carry_no_free_text(scope, org, place, value):
    run = add_run(scope, org.id, *place, org.admin_id, clock())
    with pytest.raises(psycopg.errors.CheckViolation):
        scope.execute("UPDATE work.steps SET status = 'failed', reason = 'x', finished_at = now(),"
                      " inputs = %s WHERE run_id = %s AND position = 1", (value, run))  # fmt: skip


@pytest.mark.parametrize("reason", ["نص الخطأ", "Traceback: x", "a" * 65])
def test_a_reason_is_a_code(scope, org, place, reason):
    run = add_run(scope, org.id, *place, org.admin_id, clock())
    with pytest.raises(psycopg.errors.CheckViolation):
        end_run(scope, run, clock(), "failed", reason)


def test_runs_are_isolated_between_tenants(database, org, place):
    with database.app_scope(org.id) as conn:
        finished(conn, org, place)
    with database.app_scope(_org(database, "runs-other").id) as conn:
        for table in TABLES:
            assert conn.execute(f"SELECT count(*) FROM work.{table}").fetchone() == (0,)  # noqa: S608


# --- الاحتفاظ ---


def test_retention_takes_runs_with_their_project_and_keeps_a_shared_snapshot(database, tmp_path):
    bench = Bench(database, tmp_path, "runs-ret")
    org, old = bench.org, clock() - timedelta(days=400)
    gone, kept = runnable(database, org), runnable(database, org)
    with database.app_scope(org.id) as conn:
        first = finished(conn, org, gone)
        shared = conn.execute("SELECT snapshot_id FROM work.runs WHERE id = %s",
                              (first,)).fetchone()[0]  # fmt: skip
        finished(conn, org, gone)  # لقطة لا يذكرها غيره
        last = finished(conn, org, kept, snapshot=shared)
        move(conn, gone[1], "cancelled", org.admin_id, clock())
        archive(conn, gone[0], org.admin_id, old)
    bench.period(projects_archived=60)
    bench.approved()
    bench.work()
    assert bench.status()["run"]["status"] == "done"
    with database.app_scope(org.id) as conn:
        assert conn.execute("SELECT id FROM work.projects").fetchall() == [(kept[0],)]
        assert conn.execute("SELECT id FROM work.runs").fetchall() == [(last,)]
        assert conn.execute("SELECT id FROM work.agent_snapshots").fetchall() == [(shared,)]
        assert conn.execute("SELECT count(*) FROM work.steps").fetchone() == (2,)
