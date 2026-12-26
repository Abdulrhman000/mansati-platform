"""T-421: ما تفرضه القاعدة نفسها على اللقطة والتشغيل وخطواته، والاحتفاظ بها، بلا طبقة تطبيق."""

import threading
import uuid
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from app.shared.tenancy import tenant_scope
from tests.integration.test_auth_pg import _org
from tests.retention_helpers import Bench
from tests.work_helpers import (
    add_artifact,
    add_project,
    add_run,
    add_task,
    archive,
    end_run,
    end_step,
    move,
    row,
)

TABLES = ("agent_snapshots", "runs", "steps", "run_waits")
FINISHED = TABLES[:3]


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


@pytest.mark.parametrize("table", FINISHED)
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
    extra = ("INSERT INTO work.steps (tenant_id, id, run_id, position, name, kind, needs)"
             " VALUES (%s, %s, %s, 3, 'late', 'model', 'L2')")  # fmt: skip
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


def change(conn, run, text, *values):
    conn.execute(f"UPDATE work.runs SET {text} WHERE id = %s", (*values, run))  # noqa: S608


def ask(conn, org, run, position=1, **changes):
    """سؤال من خطوة التشغيل ``position`` كما يكتبه العامل."""
    [step] = conn.execute("SELECT id FROM work.steps WHERE run_id = %s AND position = %s",
                          (run, position)).fetchone()  # fmt: skip
    item = uuid.uuid4()
    row(conn, "run_waits", **{
        "tenant_id": org.id, "id": item, "run_id": run, "step_id": step, "key": "source",
        "question_enc": b"x", "asked_at": clock(),
        "remind_at": clock() + timedelta(hours=1)} | changes)  # fmt: skip
    return item


def reply(conn, wait, by):
    conn.execute("UPDATE work.run_waits SET answer_enc = 'x', answered_by = %s,"
                 " answered_at = now() WHERE id = %s", (by, wait))  # fmt: skip


PAUSE = "stop_request = 'pause', stop_requested_by = gen_random_uuid(), stop_requested_at = now()"
CANCEL = PAUSE.replace("'pause'", "'cancel'")
CLEAR = "stop_request = NULL, stop_requested_by = NULL, stop_requested_at = NULL"
PAUSED = f"status = 'waiting', reason = 'paused', {PAUSE}"
STOPPED = f"status = 'stopped', reason = 'cancelled', finished_at = now(), {CANCEL}"
RESUMED = f"status = 'running', reason = NULL, turn = turn + 1, {CLEAR}"


def test_a_run_pauses_resumes_and_is_cancelled(scope, org, place):
    """الانتقالات الجائزة، وما تم من الخطوات لا يتغير في أي منها."""
    run = add_run(scope, org.id, *place, org.admin_id, clock())
    end_step(scope, org.id, run, 1, clock())
    change(scope, run, PAUSED)
    refused(scope, "run_frozen", lambda: end_step(scope, org.id, run, 2, clock()))
    change(scope, run, RESUMED)
    change(scope, run, PAUSE)
    change(scope, run, CANCEL)
    change(scope, run, STOPPED)
    refused(scope, "run_frozen", lambda: change(scope, run, RESUMED))
    refused(scope, "run_frozen", lambda: end_step(scope, org.id, run, 2, clock()))
    steps = scope.execute("SELECT status FROM work.steps WHERE run_id = %s ORDER BY position",
                          (run,)).fetchall()  # fmt: skip
    assert steps == [("succeeded",), ("pending",)]


@pytest.mark.parametrize(("before", "wrong"), [
    (None, "status = 'waiting', reason = 'person'"),  # لا انتظار بلا سؤال
    (None, "turn = turn + 1"),
    (CANCEL, PAUSE), (CANCEL, CLEAR), (PAUSE, CLEAR),
    (PAUSED, "status = 'failed', reason = 'x', finished_at = now()"),
    (PAUSED, RESUMED.replace("turn + 1", "turn")),
    (PAUSED, RESUMED.replace("turn + 1", "turn + 2"))])  # fmt: skip
def test_the_database_refuses_an_illegal_move(scope, org, place, before, wrong):
    run = add_run(scope, org.id, *place, org.admin_id, clock())
    if before:
        change(scope, run, before)
    refused(scope, "run_transition", lambda: change(scope, run, wrong))


@pytest.mark.parametrize("wrong", [
    "status = 'waiting', reason = 'paused'", "status = 'waiting', reason = 'other'",
    "status = 'waiting', reason = NULL", "status = 'stopped', finished_at = now()",
    "status = 'stopped', reason = 'cancelled', finished_at = now()",
    STOPPED.replace("'cancelled'", "'other'"), PAUSED.replace("'pause'", "'cancel'"),
    f"status = 'succeeded', finished_at = now(), {CANCEL}"])  # fmt: skip
def test_a_stop_names_its_reason_and_who_asked(scope, org, place, wrong):
    run = add_run(scope, org.id, *place, org.admin_id, clock())
    end_step(scope, org.id, run, 1, clock())
    end_step(scope, org.id, run, 2, clock())
    refused(scope, "runs_stop_state", lambda: change(scope, run, wrong))


def test_a_question_has_one_answer_from_a_member(scope, org, place):
    run = add_run(scope, org.id, *place, org.admin_id, clock())
    refused(scope, "wait_transition", lambda: ask(scope, org, run, position=2))
    refused(scope, "not_a_member", lambda: ask(scope, org, run, for_user=uuid.uuid4()))
    wait = ask(scope, org, run)
    refused(scope, "wait_frozen", lambda: reply(scope, wait, org.admin_id))  # التشغيل يعمل بعد
    change(scope, run, "status = 'waiting', reason = 'person'")
    refused(scope, "run_transition", lambda: change(scope, run, RESUMED))
    refused(scope, "wait_transition", lambda: ask(scope, org, run, key="other"))
    refused(scope, "not_a_member", lambda: reply(scope, wait, uuid.uuid4()))
    reply(scope, wait, org.admin_id)
    refused(scope, "wait_frozen", lambda: reply(scope, wait, org.admin_id))
    change(scope, run, RESUMED)
    with pytest.raises(psycopg.errors.UniqueViolation), scope.transaction():
        ask(scope, org, run)  # السؤال نفسه لا يُسأل مرتين


def test_a_question_is_deleted_with_its_run_only(database, org, place):
    with database.app_scope(org.id) as conn:
        wait = ask(conn, org, add_run(conn, org.id, *place, org.admin_id, clock()))
        denied = psycopg.errors.InsufficientPrivilege
        for query in ("DELETE FROM work.run_waits WHERE id = %s",
                      "UPDATE work.run_waits SET question_enc = 'y' WHERE id = %s"):  # fmt: skip
            with pytest.raises(denied), conn.transaction():
                conn.execute(query, (wait,))
    with database.owner_conn() as conn:
        remove = "DELETE FROM work.run_waits WHERE id = %s"
        refused(conn, "wait_frozen", lambda: conn.execute(remove, (wait,)))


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
        ask(conn, org, add_run(conn, org.id, *gone, org.admin_id, clock()))  # سؤال بلا جواب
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
        assert conn.execute("SELECT count(*) FROM work.run_waits").fetchone() == (0,)


# --- المستوى (T-435) ---


def leave(conn, run, position, **changes):
    values = {"status": "skipped", "reason": "above_level", "finished_at": clock()} | changes
    names = ", ".join(f"{n} = %s" for n in values)
    conn.execute(f"UPDATE work.steps SET {names} WHERE run_id = %s AND position = %s",  # noqa: S608
                 (*values.values(), run, position))  # fmt: skip


def test_a_step_above_the_level_is_left_and_one_within_it_is_done(scope, org, place):
    run = add_run(scope, org.id, *place, org.admin_id, clock(), needs=("L1", "L2"),
                  autonomy_effective="L1")  # fmt: skip
    refused(scope, "step_level", lambda: leave(scope, run, 1))
    refused(scope, "step_transition", lambda: leave(scope, run, 2))
    end_step(scope, org.id, run, 1, clock())
    refused(scope, "step_level", lambda: end_step(scope, org.id, run, 2, clock()))
    for wrong in ({"reason": "other"}, {"attempt": 1}):
        refused(scope, "steps_skipped", lambda w=wrong: leave(scope, run, 2, **w))
    refused(scope, "steps_reason", lambda: leave(scope, run, 2, reason=None))
    leave(scope, run, 2)
    refused(scope, "run_frozen", lambda: leave(scope, run, 2))
    end_run(scope, run, clock())


def test_a_run_whose_steps_were_all_left_does_not_succeed(scope, org, place):
    run = add_run(scope, org.id, *place, org.admin_id, clock(), autonomy_effective="L0")
    leave(scope, run, 1)
    leave(scope, run, 2)
    refused(scope, "run_transition", lambda: end_run(scope, run, clock()))


def test_a_step_declares_its_level_and_a_run_keeps_its_own(database, scope, org, place):
    refused(scope, "step_level", lambda: add_run(scope, org.id, *place, org.admin_id, clock(),
                                                 needs=(None, "L2")))  # fmt: skip
    run = add_run(scope, org.id, *place, org.admin_id, clock(), autonomy_effective="L1")
    for query in ("UPDATE work.runs SET autonomy_effective = 'L2' WHERE id = %s",
                  "UPDATE work.steps SET needs = 'L0' WHERE run_id = %s"):  # fmt: skip
        with pytest.raises(psycopg.errors.InsufficientPrivilege), scope.transaction():
            scope.execute(query, (run,))


def test_not_even_the_owner_changes_a_level(database, org, place):
    with database.app_scope(org.id) as conn:
        run = add_run(conn, org.id, *place, org.admin_id, clock(), autonomy_effective="L1")
    with database.owner_conn() as conn:
        for query in ("UPDATE work.runs SET autonomy_effective = 'L2' WHERE id = %s",
                      "UPDATE work.steps SET needs = 'L0' WHERE run_id = %s"):  # fmt: skip
            refused(conn, "run_frozen", lambda q=query: conn.execute(q, (run,)))


@pytest.mark.parametrize("changes", [
    {"autonomy_effective": "L1", "needs": ("L1", "L2")}, {"needs": ("L1", "L2")}])  # fmt: skip
def test_an_artifact_is_written_at_l2_by_a_step_that_needs_it(scope, org, place, changes):
    run = add_run(scope, org.id, *place, org.admin_id, clock(), **changes)
    refused(scope, "artifact_level", lambda: add_artifact(scope, org.id, run, clock()))
