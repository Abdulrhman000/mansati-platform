"""T-420: المشروع والمهمة في القاعدة نفسها: الحالات والتبعيات والعزل، بلا طبقة تطبيق."""

import threading
import uuid
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from psycopg import sql

from app.integration.sources import record as sources
from app.policy.api import Grant, Role
from app.shared.tenancy import tenant_scope
from tests.integration.test_auth_pg import _member, _org
from tests.retention_helpers import Bench
from tests.work_helpers import (
    add_member,
    add_project,
    add_task,
    archive,
    link,
    move,
    row,
    seed_project,
)

STATES = ("created", "assigned", "completed", "cancelled")
ALLOWED = {("created", "assigned"), ("created", "cancelled"),
           ("assigned", "completed"), ("assigned", "cancelled")}  # fmt: skip
REACH = {"created": (), "assigned": ("assigned",), "completed": ("assigned", "completed"),
         "cancelled": ("cancelled",)}  # fmt: skip


def clock():
    return datetime.now(UTC)


@pytest.fixture(scope="module")
def org(database):
    return _org(database, "work")


@pytest.fixture(scope="module")
def other(database):
    return _org(database, "work-other")


@pytest.fixture(scope="module")
def second_user(database, org):
    return _member(database, org, Grant(Role.CRITERION_OWNER))[0]


@pytest.fixture
def scope(database, org):
    with database.app_scope(org.id) as conn:
        yield conn


@pytest.fixture
def project(database, org):
    with database.app_scope(org.id) as conn:
        return add_project(conn, org.id, org.admin_id, clock())


def task(conn, org, project, **changes):
    return add_task(conn, org.id, project, org.admin_id, clock(), **changes)


def on(query, name, conn, *params):
    return conn.execute(sql.SQL(query).format(sql.Identifier("work", name)), params)


def refused(conn, rule, work):
    """القاعدة ترفض بهذه القاعدة بعينها، وتبقى المعاملة صالحة."""
    with pytest.raises(psycopg.Error) as exc, conn.transaction():
        work()
    assert rule in (exc.value.diag.constraint_name, exc.value.sqlstate), exc.value


@pytest.mark.parametrize("start", STATES)
@pytest.mark.parametrize("to", STATES)
def test_state_machine_is_enforced_by_the_database(scope, org, project, start, to):
    """المعيار 1: كل انتقال مسموح يمر، وكل ممنوع يُرفض، بلا كود تطبيق."""
    item = task(scope, org, project)
    for step in REACH[start]:
        move(scope, item, step, org.admin_id, clock())
    if (start, to) in ALLOWED:
        move(scope, item, to, org.admin_id, clock())
    elif to == "created" and start == "created":
        return  # ليس انتقالاً: تعديل مسودة، ويُختبر وحده
    elif to == start == "assigned":
        refused(scope, "task_frozen", lambda: move(scope, item, to, org.admin_id, clock()))
    else:
        rule = "task_frozen" if to == start else "task_transition"
        refused(scope, rule, lambda: move(scope, item, to, org.admin_id, clock()))
    found = scope.execute("SELECT status FROM work.tasks WHERE id = %s", (item,)).fetchone()[0]
    assert found == (to if (start, to) in ALLOWED else start)


@pytest.mark.parametrize("status", STATES[1:])
def test_a_task_is_born_created_only(scope, org, project, status):
    refused(scope, "task_transition", lambda: task(scope, org, project, status=status))


def test_a_transition_carries_its_human(scope, org, project, second_user):
    item = task(scope, org, project)
    bare = "UPDATE work.tasks SET status = 'assigned' WHERE id = %s"
    refused(scope, "not_a_member", lambda: scope.execute(bare, (item,)))
    # عضو الجهة ليس عضواً في المشروع
    refused(scope, "not_a_member", lambda: move(scope, item, "assigned", second_user, clock()))
    refused(scope, "not_a_member",
            lambda: move(scope, item, "assigned", uuid.uuid4(), clock()))  # fmt: skip


def test_an_executor_is_named_before_assignment_and_frozen_after(scope, org, project):
    item = task(scope, org, project, executor_kind="agent", executor_user_id=None)
    refused(scope, "23514", lambda: move(scope, item, "assigned", org.admin_id, clock()))
    refused(scope, "23514", lambda: task(scope, org, project, executor_kind="agent"))
    set_agent = "UPDATE work.tasks SET executor_agent_id = %s WHERE id = %s"
    scope.execute(set_agent, (uuid.uuid4(), item))
    move(scope, item, "assigned", org.admin_id, clock())
    refused(scope, "task_frozen", lambda: scope.execute(set_agent, (uuid.uuid4(), item)))
    refused(scope, "task_frozen", lambda: scope.execute(
        "UPDATE work.tasks SET request_enc = title_enc WHERE id = %s", (item,)))  # fmt: skip


def test_circular_dependency_is_refused(scope, org, project):
    """المعيار 2: الذاتية والثنائية والأطول."""
    a, b, c = (task(scope, org, project) for _ in range(3))
    add = lambda x, y: link(scope, org.id, project, x, y, org.admin_id, clock())  # noqa: E731
    refused(scope, "23514", lambda: add(a, a))
    add(b, a)
    refused(scope, "dependency_cycle", lambda: add(a, b))
    add(c, b)
    refused(scope, "dependency_cycle", lambda: add(a, c))
    add(c, a)  # معيّن لا دائرة
    assert scope.execute("SELECT count(*) FROM work.task_dependencies WHERE project_id = %s",
                         (project,)).fetchone()[0] == 3  # fmt: skip


@pytest.mark.parametrize("isolation", [None, psycopg.IsolationLevel.REPEATABLE_READ])
def test_two_simultaneous_inserts_do_not_close_a_circle(database, org, project, isolation):
    """المعيار 2 تحت التزامن: كل معاملة ترى نصف الدائرة وحده، وتمر واحدة فقط."""
    with database.app_scope(org.id) as conn:
        a, b = (task(conn, org, project) for _ in range(2))
    outcome, waiting = [], threading.Event()

    def late():
        with database.app_conn() as conn:
            conn.isolation_level = isolation
            try:
                with tenant_scope(conn, org.id):
                    conn.execute("SELECT count(*) FROM work.task_dependencies").fetchone()
                    waiting.set()
                    link(conn, org.id, project, a, b, org.admin_id, clock())
                outcome.append("done")
            except psycopg.Error as exc:
                outcome.append(exc.diag.constraint_name or exc.sqlstate)

    thread = threading.Thread(target=late)
    with database.app_scope(org.id) as conn:
        link(conn, org.id, project, b, a, org.admin_id, clock())
        thread.start()
        assert waiting.wait(20)
        thread.join(0.5)
        assert thread.is_alive()  # ينتظر قفل المشروع
    thread.join(20)
    assert outcome == ["dependency_cycle" if isolation is None else "40001"]


def test_dependencies_stay_inside_one_project_and_tenant(database, org, other, project):
    with database.app_scope(other.id) as conn:
        far_project = add_project(conn, other.id, other.admin_id, clock())
        far = task(conn, other, far_project)
    with database.app_scope(org.id) as conn:
        near = task(conn, org, project)
        sibling_project = add_project(conn, org.id, org.admin_id, clock())
        sibling = task(conn, org, sibling_project)
        for target in (far, sibling, uuid.uuid4()):
            refused(conn, "23503", lambda t=target: link(
                conn, org.id, project, near, t, org.admin_id, clock()))  # fmt: skip


def test_completion_waits_for_what_it_depends_on(scope, org, project):
    first, last = task(scope, org, project), task(scope, org, project)
    link(scope, org.id, project, last, first, org.admin_id, clock())
    move(scope, last, "assigned", org.admin_id, clock())
    refused(scope, "dependency_open",
            lambda: move(scope, last, "completed", org.admin_id, clock()))  # fmt: skip
    for step in ("assigned", "completed"):
        move(scope, first, step, org.admin_id, clock())
    move(scope, last, "completed", org.admin_id, clock())
    drop = "SELECT work.drop_dependency(%s, %s)"
    refused(scope, "task_frozen", lambda: scope.execute(drop, (last, first)))
    refused(scope, "task_frozen",
            lambda: link(scope, org.id, project, first, last, org.admin_id, clock()))  # fmt: skip


def test_an_archived_project_takes_no_writes(scope, org, project, second_user):
    item = task(scope, org, project)
    refused(scope, "project_has_open_tasks",
            lambda: archive(scope, project, org.admin_id, clock()))  # fmt: skip
    move(scope, item, "cancelled", org.admin_id, clock())
    archive(scope, project, org.admin_id, clock())
    refused(scope, "project_not_open", lambda: task(scope, org, project))
    refused(scope, "project_not_open", lambda: add_member(
        scope, org.id, project, second_user, org.admin_id, clock()))  # fmt: skip
    refused(scope, "project_not_open", lambda: scope.execute(
        "UPDATE work.projects SET name_enc = 'x' WHERE id = %s", (project,)))  # fmt: skip


def test_a_project_keeps_an_owner_and_the_people_of_its_open_tasks(scope, org, project,
                                                                   second_user):  # fmt: skip
    leave = ("UPDATE work.project_members SET removed_by = %s, removed_at = %s"
             " WHERE project_id = %s AND user_id = %s")  # fmt: skip
    gone = lambda user: scope.execute(leave, (org.admin_id, clock(), project, user))  # noqa: E731
    refused(scope, "last_owner", lambda: gone(org.admin_id))
    add_member(scope, org.id, project, second_user, org.admin_id, clock())
    item = task(scope, org, project, executor_user_id=second_user)
    refused(scope, "member_has_open_tasks", lambda: gone(second_user))
    move(scope, item, "cancelled", org.admin_id, clock())
    gone(second_user)
    refused(scope, "not_a_member",
            lambda: task(scope, org, project, owner_id=second_user))  # fmt: skip


def test_tables_are_closed_to_other_tenants_and_to_deletion(database, org, other):
    seeded = seed_project(database, org.id, org.admin_id, clock(), archived=False)
    names = ("projects", "project_members", "tasks", "task_dependencies", "project_sources")
    with database.app_scope(other.id) as conn:
        assert [on("SELECT count(*) FROM {} WHERE tenant_id = %s", n, conn, org.id).fetchone()[0]
                for n in names] == [0] * 5  # fmt: skip
        assert not conn.execute("SELECT work.drop_dependency(%s, %s)",
                                seeded.tasks[::-1]).fetchone()[0]  # fmt: skip
        refused(conn, "42501", lambda: add_project(conn, org.id, org.admin_id, clock()))
    with database.app_scope(org.id) as conn:
        for name in names:
            assert on("SELECT count(*) FROM {}", name, conn).fetchone()[0] > 0
            refused(conn, "42501", lambda n=name: on("DELETE FROM {}", n, conn))
        assert conn.execute("SELECT work.drop_dependency(%s, %s)",
                            seeded.tasks[::-1]).fetchone()[0]  # fmt: skip
    with database.owner_conn() as conn:
        forced = conn.execute("SELECT bool_and(relrowsecurity AND relforcerowsecurity) FROM"
                              " pg_class WHERE relnamespace = 'work'::regnamespace"
                              " AND relkind = 'r'").fetchone()[0]  # fmt: skip
    assert forced


def test_a_project_takes_a_source_of_its_own_tenant_only(database, org, other):
    """مفتاح 0077 (T-410): المصدر موجود وللجهة نفسها، ودور التطبيق يضيف الربط ولا يحذفه."""

    def source(tenant):
        with database.app_scope(tenant) as conn:
            return sources.insert(conn, tenant, "مصدر", "documents", str(uuid.uuid4()), "إقرار",
                                  uuid.uuid4(), clock())  # fmt: skip

    mine, theirs = source(org.id), source(other.id)
    with database.app_scope(org.id) as conn:
        project = add_project(conn, org.id, org.admin_id, clock())

        def attach(item):
            row(conn, "project_sources", tenant_id=org.id, project_id=project, source_id=item,
                added_by=org.admin_id, added_at=clock())  # fmt: skip

        for item in (theirs, uuid.uuid4()):
            refused(conn, "23503", lambda i=item: attach(i))
        attach(mine)
        assert conn.execute("SELECT source_id FROM work.project_sources WHERE project_id = %s",
                            (project,)).fetchall() == [(mine,)]  # fmt: skip


def test_retention_takes_an_archived_project_whole_and_spares_an_open_one(database, org):
    """المعيار 4: المؤرشف وحده مستحق، بمهامه، والمفتوح لا يُحذف أياً كان عمره."""
    old = clock() - timedelta(days=400)
    gone = seed_project(database, org.id, org.admin_id, old)
    kept = seed_project(database, org.id, org.admin_id, old, archived=False)
    with database.app_scope(org.id) as conn:
        due = {r[0]: set(r[1]) for r in conn.execute(
            "SELECT * FROM audit.retention_due('projects_archived', %s)",
            (clock() - timedelta(days=60),)).fetchall()}  # fmt: skip
    assert due[gone.id] == {gone.id, *gone.tasks} and kept.id not in due


def test_a_project_reopened_after_approval_is_not_deleted(database, tmp_path):
    bench = Bench(database, tmp_path, "work-ret")
    item, other = (bench.seed("projects_archived") for _ in range(2))
    bench.period(projects_archived=60)
    bench.approved()
    with database.app_scope(bench.org.id) as conn:
        conn.execute("UPDATE work.projects SET status = 'active', archived_by = NULL,"
                     " archived_at = NULL WHERE id = %s", (item,))  # fmt: skip
    bench.work()
    # المعاينة المعتمدة لم تعد ما اعتُمد: يقف الحذف كله وينتظر معاينة جديدة، كبقية الفئات
    assert bench.ids("projects_archived") == {item, other}
    assert bench.status()["run"]["stop_code"] == "items_changed"
    assert bench.delete()["deleted_count"] == 1
    assert bench.ids("projects_archived") == {item}
