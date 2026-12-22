"""T-101-cont3 على PostgreSQL حقيقي (C1، C2، C21؛ DS-02.R001): صلاحية تعديل الهيكل المنفصلة (Q-298
البند 3): تُضاف صراحة إلى منحة إدارة، لمدير النظام وحده، وتُدقَّق، ولا تتجاوز الإدارة وما تحتها."""

from __future__ import annotations

import uuid

import psycopg
import pytest

from app.identity import users
from app.policy.api import Grant, PermissionDenied, Role, Scope, ScopeKind, Subject
from tests.integration.test_organization_api_pg import _as, http, orgs  # noqa: F401
from tests.integration.test_organization_cont_api_pg import audits, dissolve
from tests.integration.test_organization_raci_api_pg import seeded


@pytest.fixture
def world(http, orgs, database):  # noqa: F811
    """عضو يحمل منحة قراءة على S1.D1 (الأصل S1، والأخت S1.D2)، ومنحه من القاعدة في كل طلب."""
    return World(http, orgs[0], database)


class World:
    def __init__(self, http, org, database):  # noqa: F811
        self.http, self.org, self.database = http, org, database
        self.units, _, self.sop = seeded(http, org)
        self.admin()
        body = {"email": f"m-{uuid.uuid4().hex[:8]}@example.test", "display_name": "عضو"}
        self.member = uuid.UUID(http.post("/users", json=body).json()["id"])
        assert self.roles().json() == {"changed": True}

    def admin(self):
        _as(self.http, self.org.admin())

    def as_member(self):
        with self.database.app_scope(self.org.id) as conn:
            grants = users.load_grants(conn, self.member)
        _as(self.http, Subject(self.member, self.org.id, grants))

    def body(self, unit="S1.D1", role="reviewer", **extra):
        return {"role": role, "scope_kind": "department", "scope_id": self.units[unit], **extra}

    def roles(self, path="", user=None, **kwargs):
        return self.http.post(f"/users/{user or self.member}/roles{path}", json=self.body(**kwargs))

    def structure(self, allowed=True, **kwargs):
        return self.roles("/structure", allowed=allowed, **kwargs)

    def write(self, unit, code="M9"):
        body = {"code": code, "unit_code": unit, "text_ar": "إعداد خطة الإدارة ومتابعتها"}
        return self.http.post("/org/mandates", json=body).status_code

    def shown(self):
        self.admin()
        return self.http.get(f"/users/{self.member}").json()["roles"]


def test_a_read_grant_cannot_edit_and_an_explicit_one_can_inside_only(world):
    world.as_member()
    assert world.write("S1.D1") == 403
    assert world.http.get(f"/org/units/{world.units['S1.D1']}").status_code == 200
    world.admin()
    assert world.structure().json() == {"changed": True}
    world.as_member()
    assert world.write("S1.D1") == 200 and world.write("S1.D1.C1", "M10") == 200
    for outside in ("S1", "S1.D2", "S1.D2.C1"):  # الأصل، والأخت، وما تحتها
        assert world.write(outside, "M11") == 403, outside
    assert world.write("S1.D2") == 403  # نقل اختصاصه إلى الأخت يحتاج الوحدتين


def test_the_permission_reads_nothing_more(world):
    world.structure()
    world.as_member()
    root = {"root": world.units["S1.D1"]}
    graph = world.http.get("/org/graph", params=root).json()
    assert graph["masked"] is True and {p["name_ar"] for p in graph["people"]} == {"***"}
    assert world.http.get("/org/graph").status_code == 403
    assert world.http.get("/users").status_code == 403


def test_the_admin_sees_sets_and_withdraws_it(world):
    plain = world.body(manages_structure=False)
    assert world.shown() == [plain]
    assert world.structure().json() == {"changed": True}
    assert world.structure().json() == {"changed": False}
    assert world.shown() == [{**plain, "manages_structure": True}]
    assert world.roles().json() == {"changed": False}  # منح الدور ثانية لا يمسها
    assert world.structure(allowed=False).json() == {"changed": True}
    assert world.structure(allowed=False).json() == {"changed": False}
    assert world.shown() == [plain]  # المنحة باقية بلا الصلاحية
    world.as_member()
    assert world.write("S1.D1") == 403


def test_a_role_grant_never_carries_it(world):
    """``manages_structure`` في منح الدور يُتجاهل، وسحب المنحة ثم إعادتها لا يعيد الصلاحية."""
    assert world.roles(unit="S1.D2", manages_structure=True).json() == {"changed": True}
    assert not any(r["manages_structure"] for r in world.shown())
    world.structure()
    assert world.roles("/revoke").json() == {"changed": True}
    assert world.roles().json() == {"changed": True}
    assert not any(r["manages_structure"] for r in world.shown())


def test_grant_and_withdrawal_are_audited(world):
    world.structure()
    world.structure()
    world.structure(allowed=False)
    world.structure()
    world.roles("/revoke")
    scope = {k: v for k, v in world.body().items() if k != "allowed"}
    permission = {**scope, "permission": "org.manage"}
    granted = audits(world.database, world.org, "user.role_assigned")[-3:]
    revoked = audits(world.database, world.org, "user.role_revoked")
    assert [d for *_, d in granted] == [scope, permission, permission]
    assert [d for *_, d in revoked] == [permission, {**scope, "manages_structure": True}]
    for outcome, actor, resource, _ in granted + revoked:
        assert outcome == "success" and resource["id"] == str(world.member)
        assert actor["id"] == str(world.org.admin_id)


def test_changing_it_ends_the_members_sessions(world, monkeypatch):
    seen = []
    monkeypatch.setattr(users, "revoke_sessions", lambda *args: seen.append(args[2:4]))
    world.structure()
    world.structure()
    world.structure(allowed=False)
    assert seen == [(world.member, "role_assigned"), (world.member, "role_revoked")]


@pytest.mark.parametrize("role", list(Role))
def test_a_holder_cannot_pass_it_on_or_widen_it(world, role):
    """حامل الصلاحية، بأي دور على الإدارة، لا يمنحها لغيره ولا يوسّعها ولا يسحبها ولا يمنح دوراً."""
    world.structure()
    scope = Scope(ScopeKind.DEPARTMENT, world.units["S1.D1"])
    _as(world.http, Subject(world.member, world.org.id, frozenset({Grant(role, scope, True)})))
    calls = [world.structure(), world.structure(allowed=False), world.structure(unit="S1"),
             world.structure(user=world.org.admin_id), world.roles(unit="S1"),
             world.roles("/revoke")]  # fmt: skip
    assert [c.status_code for c in calls] == [403] * len(calls)
    assert world.shown() == [world.body(manages_structure=True)]


@pytest.mark.parametrize("role", [r for r in Role if r is not Role.SYSTEM_ADMIN])
def test_a_tenant_wide_role_cannot_set_it(world, role):
    _as(world.http, Subject(world.member, world.org.id, frozenset({Grant(role)})))
    assert world.structure().status_code == 403
    assert not world.shown()[0]["manages_structure"]


def test_refusals_are_arabic(world):
    missing = world.structure(unit="S1.D2")
    assert missing.status_code == 404
    assert missing.json()["detail"] == "المستخدم لا يحمل هذه المنحة"
    assert world.structure(user=uuid.uuid4()).status_code == 404
    for scope in ({"scope_kind": "tenant"}, {"scope_kind": "criterion", "scope_id": "1.2"}):
        body = {"role": "reviewer", "allowed": True, **scope}
        wide = world.http.post(f"/users/{world.member}/roles/structure", json=body)
        assert wide.status_code == 422
        assert wide.json()["detail"] == "صلاحية تعديل الهيكل تُضاف إلى منحة على إدارة محددة فقط"
    no_choice = world.http.post(f"/users/{world.member}/roles/structure", json=world.body())
    assert no_choice.status_code == 422


def test_inactive_units_refuse_it_and_stop_an_existing_one(world):
    """Q-257: لا تُضاف على وحدة منحلة. Q-285 البند 2: القائمة على وحدة انحلت لا تعدل، وتُسحب."""
    world.roles(unit="S1.D2")
    world.structure()
    world.roles(unit="S1.D2.C1")
    assert world.structure(unit="S1.D2.C1").json() == {"changed": True}
    assert dissolve(world.http, "S1.D2", "S1.D2.C1").status_code == 200
    refused = world.structure(unit="S1.D2")
    assert refused.status_code == 422
    assert refused.json()["detail"] == "نطاق الإدارة لوحدة غير نشطة"
    world.as_member()
    assert world.write("S1.D2.C1") == 403 and world.write("S1.D1") == 200
    world.admin()
    assert world.structure(unit="S1.D2.C1", allowed=False).json() == {"changed": True}


def test_another_tenants_admin_cannot_set_it(world, orgs):  # noqa: F811
    _as(world.http, orgs[1].admin())
    assert world.structure().status_code == 404
    assert not world.shown()[0]["manages_structure"]


def test_the_database_refuses_it_outside_a_department(world):
    """قيد القاعدة، والافتراضي false للمنح القائمة، والتعديل على هذا العمود وحده."""
    with world.database.app_scope(world.org.id) as conn:
        assert conn.execute("SELECT bool_or(manages_structure) FROM identity.role_assignments"
                            ).fetchone() == (False,)  # fmt: skip
    with (
        world.database.app_scope(world.org.id) as conn,
        pytest.raises(psycopg.errors.CheckViolation),
    ):
        conn.execute("UPDATE identity.role_assignments SET manages_structure = true "
                     "WHERE scope_kind = 'tenant'")  # fmt: skip
    with (
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        world.database.app_scope(world.org.id) as conn,
    ):
        conn.execute("UPDATE identity.role_assignments SET scope_id = scope_id")


def test_the_service_refuses_a_holder_without_the_api(world):
    scope = Scope(ScopeKind.DEPARTMENT, world.units["S1.D1"])
    holder = Subject(world.member, world.org.id, frozenset({Grant(Role.REVIEWER, scope, True)}))
    with world.database.app_scope(world.org.id) as conn, pytest.raises(PermissionDenied):
        users.set_structure(conn, holder, world.member, Grant(Role.REVIEWER, scope), allowed=True)
