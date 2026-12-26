"""T-430، الشريحة 3: أسماء الأعضاء، والبحث عن شخص لإضافته، و ``/tasks/mine`` على PostgreSQL."""

import dataclasses
import json
import time
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from app.commercial.licensing.state import LicenseState
from app.identity.ratelimit import RateLimiter
from app.policy.api import Grant, Role
from app.shared.contracts import validate
from tests.integration.test_audit_api_pg import States
from tests.integration.test_auth_pg import _member, _org
from tests.integration.test_work_api_pg import Api, code
from tests.proposed_contracts import (  # noqa: F401
    lookup_contracts,
    without_lookup_contracts,
    work_contracts,
)
from tests.work_helpers import add_member, add_project, add_task, move

NOW = datetime.now(UTC)
WORKERS = [Role.CRITERION_OWNER, Role.EVIDENCE_CONTRIBUTOR, Role.REVIEWER]


class People(Api):
    def person(self, name="سارة أحمد", role=Role.CRITERION_OWNER):
        item, email = _member(self.db, self.org, Grant(role))
        self.sql("UPDATE identity.users SET display_name = %s WHERE id = %s", name, item)
        return item, email

    def sql(self, statement, *values):
        with self.db.app_scope(self.org.id) as conn:
            conn.execute(statement, values)

    def limit(self, count):
        """حد جديد، فلا يرث اختبار ما بحثه غيره."""
        limiter = RateLimiter(count, timedelta(minutes=10), lambda: NOW)
        ports = self.app.state.work_directory
        self.app.state.work_directory = dataclasses.replace(ports, limiter=limiter)

    def find(self, who, project, email, **kw):
        return self.call(who, "POST", f"/projects/{project['id']}/member-lookup",
                         json={"email": email}, **kw)  # fmt: skip

    def mine(self, who, **kw):
        return self.ok(who, "GET", "/tasks/mine", **kw)


@pytest.fixture(scope="module")
def shared(database):
    api = People(database, _org(database, "work-people"))
    return api, api.user(), api.user()


@pytest.fixture
def api(shared, work_contracts, lookup_contracts):  # noqa: F811
    shared[0].limit(100)
    shared[0].app.state.licensing = States()
    return shared[0]


@pytest.fixture
def owner(shared):
    return shared[1]


@pytest.fixture
def stranger(shared):
    return shared[2]


# --- الأسماء ---


def test_members_read_each_others_names_and_nothing_else(api, owner):
    project, (sara, email) = api.project(owner), api.person()
    path = f"/projects/{project['id']}/members"
    assert api.join(owner, project, sara).status_code == 200
    for who, role in [(owner, Role.CRITERION_OWNER), *((sara, r) for r in WORKERS)]:
        items = api.ok(who, "GET", path, role=role)["items"]
        assert [(i["user_id"], i["role"]) for i in items] == [
            (str(owner), "owner"), (str(sara), "member")]  # fmt: skip
        assert items[1]["name"] == "سارة أحمد"
        assert all(set(i) == {"user_id", "name", "role", "added_at"} for i in items)
        assert email not in json.dumps(items)
    assert api.call(owner, "DELETE", f"{path}/{sara}").status_code == 204
    assert [i["user_id"] for i in api.ok(owner, "GET", path)["items"]] == [str(owner)]


def test_outsiders_get_the_same_404_for_names_and_lookup(api, owner, stranger, database):
    project = api.project(owner)
    far = _org(database, "work-people-far")
    other, _ = _member(database, far, Grant(Role.CRITERION_OWNER))
    asked = {"email": "a@b.test"}
    for path, method, payload in (
        ("/projects/{}/members", "GET", None),
        ("/projects/{}/member-lookup", "POST", asked),
    ):
        for who, org in ((stranger, api.org), (other, far)):
            for role in (Role.CRITERION_OWNER, Role.SYSTEM_ADMIN):
                hidden, missing = (
                    api.call(who, method, path.format(i), role=role, org=org, json=payload)
                    for i in (project["id"], uuid.uuid4())
                )
                assert hidden.status_code == missing.status_code == 404, (path, role)
                assert hidden.json() == missing.json()
    assert "project.member_looked_up" not in {a for a, *_ in api.events(project["id"])}


def test_system_admin_reads_no_names_even_as_a_member(api, owner):
    project, admin = api.project(owner), api.user(Role.SYSTEM_ADMIN)
    assert api.join(owner, project, admin).status_code == 200
    path = f"/projects/{project['id']}/members"
    assert api.call(admin, "GET", path, role=Role.SYSTEM_ADMIN).status_code == 403


# --- البحث ---


def test_an_owner_finds_one_person_by_the_whole_address(api, owner):
    project, (sara, email) = api.project(owner), api.person()
    found = api.find(owner, project, f"  {email.upper()} ")
    assert (found.status_code, found.json()) == (200, {"user_id": str(sara), "name": "سارة أحمد"})
    assert found.headers["cache-control"] == "no-store"
    assert api.join(owner, project, sara).status_code == 200
    # لا بحث بجزء من البريد ولا بنمط
    for part in (email.split("@")[0], email[:-1], "%@%", "_" + email[1:]):
        assert api.find(owner, project, part).status_code in (404, 422), part
    assert code(api.find(owner, project, email[:-1])) == (404, "unknown_person")


def test_unknown_disabled_and_other_tenant_accounts_look_the_same(api, owner, database):
    project = api.project(owner)
    gone, gone_email = api.person("معطل")
    api.sql("UPDATE identity.users SET status = 'disabled' WHERE id = %s", gone)
    _, far_email = _member(database, _org(database, "work-people-3"), Grant(Role.REVIEWER))
    replies = [api.find(owner, project, e) for e in (gone_email, far_email, "none@nowhere.test")]
    assert {r.status_code for r in replies} == {404}
    assert len({r.text for r in replies}) == 1


def test_only_an_owner_with_the_permission_looks_up(api, owner):
    project, (sara, email) = api.project(owner), api.person()
    assert api.join(owner, project, sara).status_code == 200
    for role in WORKERS:  # عضو بأي دور منصة ليس مالكاً
        assert api.find(sara, project, email, role=role).status_code == 403, role
    for role in (Role.EVIDENCE_CONTRIBUTOR, Role.REVIEWER, Role.SYSTEM_ADMIN):
        assert api.find(owner, project, email, role=role).status_code == 403, role


def test_every_lookup_is_audited_without_the_address(api, owner):
    project, (sara, email) = api.project(owner), api.person()
    api.find(owner, project, email)
    api.find(owner, project, "none@nowhere.test")
    found = [(d, by) for a, d, by in api.events(project["id"]) if a == "project.member_looked_up"]
    assert found == [({"found": True, "member_id": str(sara)}, str(owner)),
                     ({"found": False}, str(owner))]  # fmt: skip


def test_lookups_stop_at_the_limit_of_each_user(api, owner, stranger):
    mine, theirs = api.project(owner), api.project(stranger)
    api.limit(2)
    for _ in range(2):
        assert api.find(owner, mine, "none@nowhere.test").status_code == 404
    refused = api.find(owner, mine, "none@nowhere.test")
    assert code(refused) == (429, "too_many_lookups")
    assert int(refused.headers["retry-after"]) == 600
    assert api.find(stranger, theirs, "none@nowhere.test").status_code == 404
    assert len([a for a, *_ in api.events(mine["id"]) if a == "project.member_looked_up"]) == 2


def test_lookup_alone_waits_for_its_event(shared, work_contracts, without_lookup_contracts):  # noqa: F811
    api, user, _ = shared
    project, (_, email) = api.project(user), api.person()
    assert code(api.find(user, project, email)) == (409, "contract_pending")
    assert len(api.ok(user, "GET", f"/projects/{project['id']}/members")["items"]) == 1
    api.mine(user)


# --- مهامي ---


def test_my_open_tasks_come_from_every_project_of_mine(api, stranger):
    me, _ = api.person()
    tenant = api.org.id
    with api.db.app_scope(tenant) as conn:
        first, second, closed_to_me = (add_project(conn, tenant, stranger, NOW) for _ in range(3))
        for project in (first, second):
            add_member(conn, tenant, project, me, stranger, NOW)
        mine = {"executor_user_id": me}
        given = add_task(conn, tenant, first, stranger, NOW, **mine)
        proposed = add_task(conn, tenant, second, stranger, NOW, **mine)
        created = add_task(conn, tenant, second, stranger, NOW, created_by=me)
        owned = add_task(conn, tenant, first, me, NOW, created_by=stranger,
                         executor_user_id=stranger)  # fmt: skip
        add_task(conn, tenant, first, stranger, NOW)  # لغيري كلها
        add_task(conn, tenant, closed_to_me, stranger, NOW)
        passed = add_task(conn, tenant, first, stranger, NOW, created_by=me)  # كُلّف بها غيري
        finished, dropped = (add_task(conn, tenant, first, stranger, NOW, **mine) for _ in "ab")
        for task in (given, passed, finished):
            move(conn, task, "assigned", stranger, NOW)
        move(conn, finished, "completed", stranger, NOW)
        move(conn, dropped, "cancelled", stranger, NOW)
    page = api.mine(me)
    wanted = [owned, created, proposed, given]
    assert [i["task"]["id"] for i in page["items"]] == [str(t) for t in wanted]
    assert page["next_cursor"] is None
    for item in page["items"]:
        validate("task", item["task"])
        assert item["project"] == {"id": item["task"]["project_id"], "my_role": "member",
                                   "name": "مشروع تجريبي"}  # fmt: skip
    # بصفحتين، ومؤشر مهمة أُغلقت بينهما يبقى صالحاً
    head = api.mine(me, params={"limit": 2})
    assert head["next_cursor"] == str(created)
    with api.db.app_scope(tenant) as conn:
        move(conn, created, "cancelled", stranger, NOW)
    rest = api.mine(me, params={"cursor": head["next_cursor"]})
    assert [i["task"]["id"] for i in rest["items"]] == [str(proposed), str(given)]
    hidden = api.call(me, "GET", "/tasks/mine", params={"cursor": str(uuid.uuid4())})
    assert code(hidden) == (422, "invalid_cursor")
    assert code(api.call(me, "GET", "/tasks/mine", params={"limit": 201}))[0] == 422


def test_a_project_i_left_takes_its_tasks_with_it(api, owner):
    me, _ = api.person()
    project = api.project(owner)
    api.join(owner, project, me)
    task = api.task(me, project, owner_id=str(owner), executor={"kind": "agent"})
    assert [i["task"]["id"] for i in api.mine(me)["items"]] == [task["id"]]
    assert api.call(owner, "DELETE", f"/projects/{project['id']}/members/{me}").status_code == 204
    assert api.mine(me)["items"] == []
    assert api.call(me, "GET", "/tasks/mine", params={"cursor": task["id"]}).status_code == 422


@pytest.mark.parametrize("role", list(Role))
def test_who_reads_my_tasks(api, owner, role):
    allowed = role in WORKERS
    got = api.call(owner, "GET", "/tasks/mine", role=role)
    assert got.status_code == (200 if allowed else 403), got.text


def test_an_expired_licence_keeps_the_reads_and_stops_the_lookup(api, owner):
    project = api.project(owner)
    path = f"/projects/{project['id']}"
    api.app.state.licensing = States(LicenseState.EXPIRED)
    for read in ("/tasks/mine", f"{path}/members"):
        assert api.call(owner, "GET", read).status_code == 200, read
    assert code(api.find(owner, project, "a@b.test")) == (403, "license_expired")


def test_my_tasks_stay_fast_among_thousands_of_closed_ones(api, owner):
    """300 مهمة مفتوحة للقارئ بين آلاف المغلقة: أفضل ثلاث قراءات لصفحة من 200 تحت الثانية."""
    me, _ = api.person()
    tenant = api.org.id
    with api.db.app_scope(tenant) as conn:
        project = add_project(conn, tenant, me, NOW)
        for _ in range(300):
            add_task(conn, tenant, project, me, NOW)
        conn.execute("INSERT INTO work.tasks (tenant_id, id, project_id, title_enc, request_enc,"
                     " owner_id, executor_kind, created_by, created_at, updated_at)"
                     " SELECT %s, gen_random_uuid(), %s, '\\x00', '\\x01', %s, 'human', %s, now(),"
                     " now() FROM generate_series(1, 5000)", (tenant, project, me, me))  # fmt: skip
        conn.execute("UPDATE work.tasks SET status = 'cancelled', closed_by = %s, closed_at = now()"
                     " WHERE project_id = %s AND request_enc = '\\x01'", (me, project))  # fmt: skip
    with api.db.owner_conn() as conn:
        conn.execute("ANALYZE work.tasks")
    spent = []
    for _ in range(3):
        start = time.perf_counter()
        assert len(api.mine(me, params={"limit": 200})["items"]) == 200
        spent.append(time.perf_counter() - start)
    assert min(spent) < 1.0, spent
