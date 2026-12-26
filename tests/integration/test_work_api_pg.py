"""T-420: ``/projects`` و ``/tasks`` على PostgreSQL حقيقي: العضوية والصلاحية والتدقيق والأداء."""

import json
import time
import uuid
from datetime import UTC, datetime

import pytest
from fastapi.testclient import TestClient

from app.audit.api import check_chain
from app.commercial.licensing.state import LicenseState
from app.identity import web
from app.main import create_app
from app.policy.api import Grant, Role, Subject
from app.shared.contracts import validate
from tests.integration.test_audit_api_pg import States
from tests.integration.test_auth_pg import _member, _org
from tests.proposed_contracts import without_work_contracts, work_contracts  # noqa: F401
from tests.work_helpers import add_member, add_project, add_task


class Api:
    def __init__(self, database, org):
        self.db, self.org = database, org
        self.app = create_app()
        self.app.state.db_settings, self.app.state.licensing = database.app, States()
        self.http = TestClient(self.app, base_url="https://testserver")

    def user(self, role=Role.CRITERION_OWNER):
        return _member(self.db, self.org, Grant(role))[0]

    def call(self, who, method, path, role=Role.CRITERION_OWNER, org=None, **kw):
        subject = Subject(who, (org or self.org).id, frozenset({Grant(role)}), LicenseState.ACTIVE)
        self.app.dependency_overrides[web.current_subject] = lambda: subject
        return self.http.request(method, path, **kw)

    def ok(self, who, method, path, **kw):
        found = self.call(who, method, path, **kw)
        assert found.status_code in (200, 201), found.text
        return found.json()

    def project(self, who, **body):
        return self.ok(who, "POST", "/projects", json={"name": "مشروع"} | body)

    def task(self, who, project, **body):
        return self.ok(who, "POST", f"/projects/{project['id']}/tasks",
                       json={"title": "مهمة", "request": "نص الطلب"} | body)  # fmt: skip

    def move(self, who, task, to, **kw):
        return self.call(who, "POST", f"/tasks/{task['id']}/status", json={"to": to}, **kw)

    def join(self, owner, project, user, role="member"):
        return self.call(owner, "PUT", f"/projects/{project['id']}/members/{user}",
                         json={"role": role})  # fmt: skip

    def events(self, *items):
        with self.db.app_scope(self.org.id) as conn:
            assert check_chain(conn, self.org.id).intact
            return conn.execute(
                "SELECT action, details, actor ->> 'id' FROM audit.events"
                " WHERE resource ->> 'id' = ANY(%s)"
                " ORDER BY seq", ([str(i) for i in items],)).fetchall()  # fmt: skip


def code(response):
    return response.status_code, response.json()["detail"]["code"]


@pytest.fixture(scope="module")
def shared(database):
    api = Api(database, _org(database, "work-api"))
    return api, api.user(), api.user()


@pytest.fixture
def api(shared, work_contracts):  # noqa: F811
    return shared[0]


@pytest.fixture
def owner(shared):
    return shared[1]


@pytest.fixture
def stranger(shared):
    return shared[2]


def test_project_and_task_match_their_contracts(api, owner):
    project = api.project(owner, goal="هدف")
    first = api.task(owner, project, goal="هدف المهمة")
    second = api.task(owner, project, depends_on=[first["id"]],
                      executor={"kind": "agent", "agent_id": str(uuid.uuid4())})  # fmt: skip
    listed = api.ok(owner, "GET", f"/projects/{project['id']}/tasks")["items"]
    assert [t["id"] for t in listed] == [second["id"], first["id"]]
    assert not {"request", "goal", "depends_on"} & set(listed[0])
    for item in (first, second, *listed):
        validate("task", item)
    for item in (project, *api.ok(owner, "GET", "/projects")["items"]):
        validate("project", item)
    assert second["depends_on"] == [first["id"]] and second["executor"]["kind"] == "agent"
    assert (first["status"], first["owner_id"]) == ("created", str(owner))


def test_texts_are_encrypted_at_rest_and_absent_from_audit(api, owner):
    mark = f"علامة {uuid.uuid4()}"
    project = api.project(owner, name=mark, goal=mark)
    task = api.task(owner, project, title=mark, request=mark, goal=mark)
    api.ok(owner, "PATCH", f"/tasks/{task['id']}", json={"request": mark + " ثان"})
    with api.db.app_scope(api.org.id) as conn:
        rows = conn.execute("SELECT p::text, t::text FROM work.projects p JOIN work.tasks t"
                            " ON t.project_id = p.id WHERE t.id = %s",
                            (task["id"],)).fetchone()  # fmt: skip
    for text in (*rows, json.dumps(api.events(project["id"], task["id"]), ensure_ascii=False)):
        assert mark not in text and mark.encode().hex() not in text


def test_a_member_of_one_project_sees_nothing_of_another(api, owner, stranger):
    """بطاقة T-420: عزل مشروعين في جهة واحدة. الرد لغير العضو هو نفسه لمعرّف لا وجود له."""
    mine, theirs = api.project(owner), api.project(stranger)
    task = api.task(owner, mine)
    nowhere = uuid.uuid4()
    change, body = {"name": "x"}, {"title": "x", "request": "x"}
    for path, method, payload in (
        ("/projects/{}", "GET", None), ("/projects/{}", "PATCH", change),
        ("/projects/{}/tasks", "GET", None), ("/projects/{}/tasks", "POST", body),
        (f"/projects/{{}}/members/{stranger}", "PUT", {"role": "owner"}),
        (f"/projects/{{}}/members/{owner}", "DELETE", None),
        ("/tasks/{}", "GET", None), ("/tasks/{}", "PATCH", {"title": "x"}),
        ("/tasks/{}/status", "POST", {"to": "cancelled"}),
    ):  # fmt: skip
        real = (task if path.startswith("/tasks") else mine)["id"]
        for role in (Role.CRITERION_OWNER, Role.SYSTEM_ADMIN):
            hidden, missing = (api.call(stranger, method, path.format(i), role=role, json=payload)
                               for i in (real, nowhere))  # fmt: skip
            assert hidden.status_code == missing.status_code == 404, (path, method)
            assert hidden.json() == missing.json()
    seen = api.ok(stranger, "GET", "/projects")
    ids = {p["id"] for p in seen["items"]}
    assert theirs["id"] in ids and mine["id"] not in ids
    assert set(seen) == {"items", "next_cursor"}  # بلا عدد إجمالي
    # مؤشر من مشروع لا يراه، أو مهمة من مشروع آخر، كمؤشر لا وجود له
    for path in ("/projects", f"/projects/{theirs['id']}/tasks"):
        answers = [api.call(stranger, "GET", path, params={"cursor": str(c)})
                   for c in (mine["id"], task["id"], nowhere)]  # fmt: skip
        assert [code(a) for a in answers] == [(422, "invalid_cursor")] * 3


def test_another_tenant_gets_the_same_404(api, owner, database):
    other = _org(database, "work-api-other")
    project = api.project(owner)
    task = api.task(owner, project)
    for path in (f"/projects/{project['id']}", f"/tasks/{task['id']}"):
        assert api.call(other.admin_id, "GET", path, org=other).status_code == 404


def test_who_may_create_and_who_may_only_read(api, owner):
    for role in (Role.SYSTEM_ADMIN, Role.EVIDENCE_CONTRIBUTOR, Role.REVIEWER):
        assert api.call(owner, "POST", "/projects", role=role,
                        json={"name": "x"}).status_code == 403  # fmt: skip
    project, reviewer, helper = api.project(owner), api.user(), api.user()
    for user in (reviewer, helper):
        assert api.join(owner, project, user).status_code == 200
    task = api.task(owner, project)
    path = f"/projects/{project['id']}"
    assert api.call(reviewer, "GET", path, role=Role.REVIEWER).status_code == 200
    body = {"title": "x", "request": "x"}
    assert api.call(reviewer, "POST", path + "/tasks", role=Role.REVIEWER,
                    json=body).status_code == 403  # fmt: skip
    helper_role = {"role": Role.EVIDENCE_CONTRIBUTOR}
    own = api.ok(helper, "POST", path + "/tasks", json=body, **helper_role)
    assert api.move(helper, task, "assigned", **helper_role).status_code == 403
    assert api.move(helper, own, "assigned", **helper_role).status_code == 200
    assert api.call(helper, "PATCH", path, json={"name": "y"}).status_code == 403
    assert api.move(owner, own, "completed").status_code == 200  # مالك المشروع


def test_every_forbidden_transition_is_refused_through_the_api(api, owner):
    reach = {"created": [], "assigned": ["assigned"], "completed": ["assigned", "completed"],
             "cancelled": ["cancelled"]}  # fmt: skip
    allowed = {("created", "assigned"), ("created", "cancelled"),
               ("assigned", "completed"), ("assigned", "cancelled")}  # fmt: skip
    project = api.project(owner)
    for start, steps in reach.items():
        for to in ("assigned", "completed", "cancelled"):
            task = api.task(owner, project)
            for step in steps:
                assert api.move(owner, task, step).status_code == 200
            found = api.move(owner, task, to)
            if (start, to) in allowed:
                assert found.json()["status"] == to
                continue
            assert code(found) == (409, "task_transition"), (start, to)
            assert api.ok(owner, "GET", f"/tasks/{task['id']}")["status"] == start
    assert api.move(owner, task, "created").status_code == 422
    assert api.move(owner, task, "approved").status_code == 422


def test_dependencies_through_the_api(api, owner):
    project, other = api.project(owner), api.project(owner)
    first, far = api.task(owner, project), api.task(owner, other)
    second = api.task(owner, project, depends_on=[first["id"]])
    path = f"/tasks/{first['id']}"
    for wanted, expected in ((second["id"], "dependency_cycle"), (first["id"], None),
                             (far["id"], "unknown_dependency"),
                             (str(uuid.uuid4()), "unknown_dependency")):  # fmt: skip
        found = api.call(owner, "PATCH", path, json={"depends_on": [wanted]})
        assert code(found) == (409, expected or "dependency_cycle")
    assert api.move(owner, second, "assigned").status_code == 200
    assert code(api.move(owner, second, "completed")) == (409, "dependency_open")
    cleared = api.ok(owner, "PATCH", f"/tasks/{second['id']}", json={"depends_on": []})
    assert cleared["depends_on"] == []
    assert api.move(owner, second, "completed").status_code == 200


def test_edits_stop_at_assignment_and_ownership_moves_inside_the_project(api, owner, stranger):
    project = api.project(owner)
    task = api.task(owner, project, executor={"kind": "agent"})
    path = f"/tasks/{task['id']}"
    assert code(api.move(owner, task, "assigned")) == (409, "executor_missing")
    refused = api.call(owner, "PATCH", path, json={"owner_id": str(stranger)})
    assert code(refused) == (409, "not_a_member")
    assert refused.json() == api.call(owner, "PATCH", path,
                                      json={"owner_id": str(uuid.uuid4())}).json()  # fmt: skip
    executor = {"kind": "human", "user_id": str(owner), "agent_id": None}
    assert api.ok(owner, "PATCH", path, json={"executor": executor})["executor"] == executor
    assert api.move(owner, task, "assigned").status_code == 200
    assert code(api.call(owner, "PATCH", path, json={"title": "x"})) == (409, "task_frozen")
    assert api.join(owner, project, stranger).status_code == 200
    moved = api.ok(owner, "PATCH", path, json={"owner_id": str(stranger)})
    assert moved["owner_id"] == str(stranger)
    assert api.move(stranger, task, "completed").status_code == 200  # صار مالكها
    for bad in ({}, {"title": None}, {"status": "completed"},
                {"executor": {"kind": "human", "agent_id": str(owner)}}):  # fmt: skip
        assert api.call(owner, "PATCH", path, json=bad).status_code == 422


def test_members_join_change_and_leave(api, owner, stranger):
    project = api.project(owner)
    path = f"/projects/{project['id']}/members"
    assert code(api.join(owner, project, uuid.uuid4())) == (409, "user_not_available")
    assert code(api.call(owner, "DELETE", f"{path}/{owner}")) == (409, "last_owner")
    for role in ("member", "member", "owner"):  # الثانية بلا أثر
        assert api.join(owner, project, stranger, role).status_code == 200
    assert api.call(stranger, "DELETE", f"{path}/{owner}").status_code == 204
    assert api.call(owner, "GET", f"/projects/{project['id']}").status_code == 404
    assert api.join(stranger, project, owner).json()["members"][1]["user_id"] == str(owner)
    changes = [(d["role_from"], d["role_to"]) for a, d, _ in api.events(project["id"])
               if a == "project.member_changed"]  # fmt: skip
    assert changes == [(None, "member"), ("member", "owner"), ("owner", None), (None, "member")]


def test_archive_reopen_and_the_audit_of_every_transition(api, owner):
    project = api.project(owner)
    task = api.task(owner, project)
    path = f"/projects/{project['id']}"
    archive = {"status": "archived"}
    assert code(api.call(owner, "PATCH", path, json=archive)) == (409, "project_has_open_tasks")
    for to in ("assigned", "completed"):
        assert api.move(owner, task, to).status_code == 200
    assert api.ok(owner, "PATCH", path, json=archive)["archived_by"] == str(owner)
    body = {"title": "x", "request": "x"}
    refused = [api.call(owner, "PATCH", path, json={"name": "x"}),
               api.call(owner, "POST", path + "/tasks", json=body)]  # fmt: skip
    assert [code(r) for r in refused] == [(409, "project_not_open")] * 2
    opened = api.ok(owner, "PATCH", path, json={"status": "active", "name": "اسم"})
    assert (opened["status"], opened["archived_at"], opened["name"]) == ("active", None, "اسم")
    found = api.events(project["id"], task["id"])
    assert {by for _, _, by in found} == {str(owner)}
    assert [(a, d.get("status_from"), d.get("status_to")) for a, d, _ in found] == [
        ("project.created", None, None), ("task.created", None, None),
        ("task.status_changed", "created", "assigned"),
        ("task.status_changed", "assigned", "completed"),
        ("project.status_changed", "active", "archived"),
        ("project.updated", None, None), ("project.status_changed", "archived", "active"),
    ]  # fmt: skip


def test_a_task_survives_a_server_restart(api, owner):
    """المعيار 3: خادم يُغلق وآخر يبدأ، ولا شيء مشترك بينهما إلا القاعدة."""
    task = api.task(owner, api.project(owner), request="يبقى بعد الإعادة")
    assert api.move(owner, task, "assigned").status_code == 200
    before = api.ok(owner, "GET", f"/tasks/{task['id']}")
    api.http.close()
    again = Api(api.db, api.org)
    assert again.app is not api.app
    assert again.ok(owner, "GET", f"/tasks/{task['id']}") == before
    api.http = TestClient(api.app, base_url="https://testserver")


def test_two_hundred_tasks_list_in_under_a_second(api, owner):
    """200 مهمة في صفحة واحدة، بفك عناوينها، وأفضل ثلاث قراءات تحت الثانية."""
    now = datetime.now(UTC)
    with api.db.app_scope(api.org.id) as conn:
        project = add_project(conn, api.org.id, owner, now)
        made = [str(add_task(conn, api.org.id, project, owner, now)) for _ in range(201)]
    path, spent = f"/projects/{project}/tasks", []
    for _ in range(3):
        start = time.perf_counter()
        page = api.ok(owner, "GET", path, params={"limit": 200})
        spent.append(time.perf_counter() - start)
    assert len(page["items"]) == 200 and page["next_cursor"] == page["items"][-1]["id"]
    last = api.ok(owner, "GET", path, params={"cursor": page["next_cursor"]})
    assert last["next_cursor"] is None
    assert [t["id"] for t in page["items"] + last["items"]] == made[::-1]
    assert min(spent) < 1.0, spent
    assert code(api.call(owner, "GET", path, params={"limit": 201})) == (422, "page_too_large")


def test_a_removed_member_loses_the_project_at_once(api, owner, stranger):
    now = datetime.now(UTC)
    with api.db.app_scope(api.org.id) as conn:
        project = add_project(conn, api.org.id, owner, now)
        add_member(conn, api.org.id, project, stranger, owner, now)
    assert api.call(stranger, "GET", f"/projects/{project}").status_code == 200
    gone = api.call(owner, "DELETE", f"/projects/{project}/members/{stranger}")
    assert gone.status_code == 204
    assert api.call(stranger, "GET", f"/projects/{project}").status_code == 404


def test_nothing_runs_before_the_contracts_are_merged(shared, without_work_contracts):  # noqa: F811
    api, user, _ = shared
    for method, path, body in (("GET", "/projects", None), ("POST", "/projects", {"name": "x"}),
                               ("GET", f"/tasks/{uuid.uuid4()}", None)):  # fmt: skip
        assert code(api.call(user, method, path, json=body)) == (409, "contract_pending")
