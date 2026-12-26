"""T-410، الشريحة 3 على PostgreSQL حقيقي: ربط المصدر بالمشروع وفكه: من يقرر، ومن يرى ماذا."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

import psycopg
import pytest

from app.commercial.licensing.state import LicenseState
from app.identity import web
from app.integration.sources import record
from app.integration.sources.service import SourceService
from app.policy.api import Grant, Role, Subject
from tests.evidence_helpers import Gate
from tests.integration.test_auth_pg import _org
from tests.integration.test_work_api_pg import Api, code
from tests.proposed_contracts import (  # noqa: F401
    source_link_contracts,
    without_source_link_contracts,
)
from tests.work_helpers import add_member, add_project, archive, row

BOTH = (Role.CRITERION_OWNER, Role.SYSTEM_ADMIN)
SECRET_FOLDER = "مجلد لا يظهر"  # noqa: S105 - اسم مجلد


def clock():
    return datetime.now(UTC)


class Links(Api):
    """من يملك دورين معاً: دور مالك المعيار للمشروع، ومدير النظام للمصدر."""

    def by(self, who, method, path, roles=BOTH, state=LicenseState.ACTIVE, org=None):
        subject = Subject(who, (org or self.org).id, frozenset(map(Grant, roles)),
                          LicenseState.ACTIVE)  # fmt: skip
        self.app.state.licensing.state = state  # المسار يقرؤها من الخدمة لا من الجلسة
        self.app.dependency_overrides[web.current_subject] = lambda: subject
        return self.http.request(method, path)

    def link(self, who, project, source, **kw):
        return self.by(who, "PUT", f"/projects/{project}/sources/{source}", **kw)

    def unlink(self, who, project, source, **kw):
        return self.by(who, "DELETE", f"/projects/{project}/sources/{source}", **kw)

    def names(self, who, project, **kw):
        found = self.by(who, "GET", f"/projects/{project}/sources", **kw)
        assert found.status_code == 200, found.text
        return [i["name"] for i in found.json()["items"]]

    def source(self, name, org=None):
        tenant = (org or self.org).id
        folder = f"{SECRET_FOLDER}/{uuid.uuid4()}"
        with self.db.app_scope(tenant) as conn:
            return record.insert(conn, tenant, name, "documents", folder, "إقرار", uuid.uuid4(),
                                 clock())  # fmt: skip


@pytest.fixture(scope="module")
def shared(database):
    api = Links(database, _org(database, "links"))
    api.app.state.sources = SourceService({}, Gate())
    return api, api.user(), api.user()


@pytest.fixture
def api(shared, source_link_contracts):  # noqa: F811
    return shared[0]


@pytest.fixture
def owner(shared):
    return shared[1]


@pytest.fixture
def member(shared):
    return shared[2]


@pytest.fixture
def project(shared):
    api, owner, member = shared
    with api.db.app_scope(api.org.id) as conn:
        made = add_project(conn, api.org.id, owner, clock())
        add_member(conn, api.org.id, made, member, owner, clock())
    return made


def test_a_link_is_idempotent_audited_and_undone(api, owner, project):
    source = api.source("تقارير الربع الأول")
    for _ in range(2):
        found = api.link(owner, project, source)
        assert found.status_code == 200, found.text
    [item] = found.json()["items"]
    assert item.pop("added_at")
    assert item == {"source_id": str(source), "name": "تقارير الربع الأول",
                    "added_by": str(owner)}  # fmt: skip
    for _ in range(2):
        assert api.unlink(owner, project, source).status_code == 204
    assert api.names(owner, project) == []
    assert api.link(owner, project, source).status_code == 200  # الربط بعد الفك جائز
    events = api.events(project)
    assert [e[0].removeprefix("project.source_") for e in events] == ["linked", "unlinked",
                                                                      "linked"]  # fmt: skip
    assert all(e[1:] == ({"source_id": str(source)}, str(owner)) for e in events)


def test_members_see_linked_names_and_nothing_of_other_sources(api, owner, member, project):
    linked, hidden = api.source("مصدر مربوط"), api.source("مصدر آخر")
    assert api.link(owner, project, linked).status_code == 200
    seen = api.by(member, "GET", f"/projects/{project}/sources", roles=[Role.CRITERION_OWNER])
    assert [i["name"] for i in seen.json()["items"]] == ["مصدر مربوط"]
    text = json.dumps(seen.json(), ensure_ascii=False)
    assert not [t for t in ("مصدر آخر", str(hidden), SECRET_FOLDER, "documents") if t in text]
    # العضو بلا صلاحية المصدر لا يصل إلى ملفاته من بابها
    inside = api.by(member, "GET", f"/sources/{linked}/items", roles=[Role.CRITERION_OWNER])
    assert inside.status_code == 403


@pytest.mark.parametrize(
    ("roles", "state", "status"),
    [
        (BOTH, LicenseState.ACTIVE, 200),
        ([Role.CRITERION_OWNER], LicenseState.ACTIVE, 403),
        ([Role.SYSTEM_ADMIN], LicenseState.ACTIVE, 403),
        ([Role.REVIEWER, Role.SYSTEM_ADMIN], LicenseState.ACTIVE, 403),
        ([Role.EVIDENCE_CONTRIBUTOR, Role.SYSTEM_ADMIN], LicenseState.ACTIVE, 403),
        (BOTH, LicenseState.EXPIRED, 403),
    ],
)
def test_the_owner_needs_both_the_project_and_the_source(api, owner, project, roles, state,
                                                         status):  # fmt: skip
    source = api.source("مصدر")
    assert api.link(owner, project, source, roles=roles, state=state).status_code == status
    if status != 200:
        assert api.names(owner, project) == [] and not api.events(project)
        assert api.link(owner, project, source).status_code == 200
        gone = api.unlink(owner, project, source, roles=roles, state=state)
        assert gone.status_code == 403 and api.names(owner, project) == ["مصدر"]
    if state is LicenseState.EXPIRED:  # القراءة تبقى بعد انتهاء الرخصة
        assert api.names(owner, project, state=state) == ["مصدر"]


def test_a_member_who_is_not_the_owner_decides_nothing(api, owner, member, project):
    source = api.source("مصدر")
    assert api.link(member, project, source).status_code == 403
    assert api.link(owner, project, source).status_code == 200
    assert api.unlink(member, project, source).status_code == 403
    assert api.names(member, project) == ["مصدر"]


def test_a_stranger_and_another_tenant_get_the_same_404(api, owner, project, database):
    source, stranger = api.source("مصدر"), api.user()
    other = _org(database, "links-other")
    theirs = api.source("مصدر جهة أخرى", other)
    for who, org in ((stranger, None), (other.admin_id, other)):
        for method, tail in (("GET", ""), ("PUT", f"/{source}"), ("DELETE", f"/{source}")):
            answers = [api.by(who, method, f"/projects/{p}/sources{tail}", org=org)
                       for p in (project, uuid.uuid4())]  # fmt: skip
            assert [code(a) for a in answers] == [(404, "unknown_project")] * 2, method
            assert answers[0].json() == answers[1].json()
    for unknown in (theirs, uuid.uuid4()):
        assert code(api.link(owner, project, unknown)) == (404, "unknown_source")
    assert api.names(owner, project) == []


def test_an_archived_project_keeps_its_links_as_they_were(api, owner, project):
    source, late = api.source("مصدر"), api.source("متأخر")
    assert api.link(owner, project, source).status_code == 200
    with api.db.app_scope(api.org.id) as conn:
        archive(conn, project, owner, clock())
    assert code(api.link(owner, project, late)) == (409, "project_not_open")
    assert code(api.unlink(owner, project, source)) == (409, "project_not_open")
    assert api.names(owner, project) == ["مصدر"]


def test_the_database_enforces_the_link_without_the_application(api, owner, member, project,
                                                                database):  # fmt: skip
    source, tenant = api.source("مصدر"), api.org.id
    other = _org(database, "links-db")

    def attach(conn, by, project=project):
        row(conn, "project_sources", tenant_id=tenant, project_id=project, source_id=source,
            added_by=by, added_at=clock())  # fmt: skip

    def refused(conn, rule, work):
        with pytest.raises(psycopg.Error) as exc, conn.transaction():
            work()
        assert rule in (exc.value.diag.constraint_name, exc.value.sqlstate), exc.value

    with database.app_scope(tenant) as conn:
        refused(conn, "not_an_owner", lambda: attach(conn, member))
        refused(conn, "project_not_open", lambda: attach(conn, owner, uuid.uuid4()))
        before = conn.execute("SELECT revision FROM work.projects WHERE id = %s",
                              (project,)).fetchone()[0]  # fmt: skip
        attach(conn, owner)
        after = conn.execute("SELECT revision FROM work.projects WHERE id = %s",
                             (project,)).fetchone()[0]  # fmt: skip
        assert after == before + 1  # touch_project: قفل واحد مع كل كتابة في المشروع
        for statement in ("DELETE FROM work.project_sources",
                          "UPDATE work.project_sources SET added_at = now()"):  # fmt: skip
            refused(conn, "42501", lambda s=statement: conn.execute(s))
    drop = "SELECT work.drop_project_source(%s, %s)"
    with database.app_scope(other.id) as conn:  # جهة أخرى لا تفك ما لا تراه
        assert conn.execute(drop, (project, source)).fetchone() == (False,)
    with database.app_scope(tenant) as conn:
        archive(conn, project, owner, clock())
        refused(conn, "project_not_open", lambda: conn.execute(drop, (project, source)))
    with database.owner_conn() as conn, pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("SELECT set_config('app.tenant_id', %s, false)", (str(tenant),))
        conn.execute("UPDATE work.project_sources SET added_at = now() WHERE source_id = %s",
                     (source,))  # fmt: skip


def test_before_the_contract_only_linking_waits(shared, project,
                                                without_source_link_contracts):  # noqa: F811  # fmt: skip
    api, owner, member = shared
    source = api.source("مصدر")
    for call in (api.link, api.unlink):
        assert code(call(owner, project, source)) == (409, "contract_pending")
        assert call(member, project, source).status_code == 403  # الصلاحية قبل العقد
    assert api.names(owner, project) == []
    assert api.by(owner, "GET", f"/projects/{project}").status_code == 200
