"""T-006a على PostgreSQL حقيقي: المستخدمون والأدوار والتدقيق، والعزل بين المستأجرين (A6).

اختبار التسرب يحاول قراءة بيانات مستأجر آخر وكتابتها من كل مسار: SQL مباشر بدور التطبيق على كل
جدول، ودوال الخدمة، ونقاط API. كلها يجب أن تفشل.
"""

from __future__ import annotations

import itertools
import uuid
from dataclasses import dataclass

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.audit.log import check_chain
from app.commercial.api import LicenseState
from app.identity import routes, users
from app.main import create_app
from app.policy.authorize import Grant, Role, Scope, ScopeKind, Subject
from tests.licensing_helpers import StaticLicence

ACTIVE = LicenseState.ACTIVE

TENANT_TABLES = {
    "identity.tenants": "id",
    "identity.users": "tenant_id",
    "identity.role_assignments": "tenant_id",
    "identity.invitations": "tenant_id",
    "audit.events": "tenant_id",
}


@dataclass(frozen=True)
class Tenant:
    id: uuid.UUID
    admin_id: uuid.UUID
    member_id: uuid.UUID

    def admin(self) -> Subject:
        return Subject(self.admin_id, self.id, frozenset({Grant(Role.SYSTEM_ADMIN)}), ACTIVE)


def _make_tenant(database, label: str) -> Tenant:
    slug = f"{label}-{uuid.uuid4().hex[:8]}"
    with database.app_conn() as conn:
        created = users.create_tenant(
            conn,
            slug=slug,
            name=f"جهة {label}",
            admin_email=f"admin@{slug}.test",
            admin_name="مدير النظام",
            market="sa",
        )
    tenant_id, admin_id = created.tenant_id, created.admin_id
    subject = Subject(admin_id, tenant_id, frozenset({Grant(Role.SYSTEM_ADMIN)}), ACTIVE)
    with database.app_scope(tenant_id) as conn:
        member, _ = users.create_user(
            conn, subject, email=f"member@{slug}.test", display_name="عضو"
        )
        users.assign_role(
            conn, subject, member.id, Grant(Role.REVIEWER, Scope(ScopeKind.CRITERION, "1.1"))
        )
    return Tenant(tenant_id, admin_id, member.id)


@pytest.fixture(scope="module")
def tenants(database):
    return _make_tenant(database, "a"), _make_tenant(database, "b")


def _actions(database, tenant_id):
    with database.app_scope(tenant_id) as conn:
        return [r[0] for r in conn.execute("SELECT action FROM audit.events ORDER BY seq")]


# --- المستخدمون والأدوار والتدقيق ---


def test_tenant_bootstrap_and_user_management_are_audited(database, tenants):
    a, _ = tenants
    assert _actions(database, a.id) == [
        "tenant.created", "user.created", "user.role_assigned", "user.invitation_issued",
        "user.created", "user.invitation_issued", "user.role_assigned",
    ]  # fmt: skip
    with database.app_scope(a.id) as conn:
        assert check_chain(conn, a.id).intact
        admin = users.get_user(conn, a.admin(), a.admin_id)
        password_hash = conn.execute(
            "SELECT password_hash FROM identity.users WHERE id = %s", (a.admin_id,)
        ).fetchone()[0]
        invited = conn.execute(
            "SELECT count(*) FROM identity.invitations WHERE used_at IS NULL"
        ).fetchone()[0]
    assert admin.grants == frozenset({Grant(Role.SYSTEM_ADMIN)})
    assert password_hash is None  # Q-17: كلمة المرور يعيّنها المستخدم عند قبول الدعوة
    assert invited == 2


def test_duplicate_role_or_email_and_revocation(database, tenants):
    a, _ = tenants
    grant = Grant(Role.REVIEWER, Scope(ScopeKind.CRITERION, "1.1"))
    before = len(_actions(database, a.id))
    with database.app_scope(a.id) as conn:
        assert users.assign_role(conn, a.admin(), a.member_id, grant) is False
        with pytest.raises(users.DuplicateEmail):
            users.create_user(
                conn,
                a.admin(),
                email=users.get_user(conn, a.admin(), a.member_id).email.upper(),
                display_name="x",
            )
        assert users.revoke_role(conn, a.admin(), a.member_id, grant) is True
        assert users.revoke_role(conn, a.admin(), a.member_id, grant) is False
        assert users.assign_role(conn, a.admin(), a.member_id, grant) is True
        with pytest.raises(ValueError):
            users.assign_role(
                conn,
                a.admin(),
                a.member_id,
                Grant(Role.SYSTEM_ADMIN, Scope(ScopeKind.CRITERION, "1.1")),
            )
    assert _actions(database, a.id)[before:] == ["user.role_revoked", "user.role_assigned"]


def test_load_grants_reads_current_roles(database, tenants):
    a, _ = tenants
    with database.app_scope(a.id) as conn:
        assert users.load_grants(conn, a.member_id) == frozenset(
            {Grant(Role.REVIEWER, Scope(ScopeKind.CRITERION, "1.1"))}
        )


def test_app_role_cannot_delete_users_or_tenants(database, tenants):
    a, _ = tenants
    for statement in (
        "DELETE FROM identity.users",
        "DELETE FROM identity.tenants",
        "UPDATE identity.users SET email = 'x@y.z'",
    ):
        with pytest.raises(psycopg.errors.InsufficientPrivilege), database.app_scope(a.id) as c:
            c.execute(statement)


# --- التسرب: SQL مباشر بدور التطبيق ---


@pytest.mark.parametrize(("table", "column"), sorted(TENANT_TABLES.items()))
def test_sql_reads_only_the_scoped_tenant(database, tenants, table, column):
    a, b = tenants
    with database.app_scope(a.id) as conn:
        seen = {r[0] for r in conn.execute(f"SELECT {column} FROM {table}")}  # noqa: S608
        assert seen == {a.id}
        other = conn.execute(
            f"SELECT count(*) FROM {table} WHERE {column} = %s",  # noqa: S608
            (b.id,),
        ).fetchone()[0]
    assert other == 0


@pytest.mark.parametrize("table", sorted(TENANT_TABLES))
def test_without_a_tenant_scope_nothing_is_visible(database, tenants, table):
    with database.app_conn() as conn:
        assert conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0] == 0  # noqa: S608


def test_row_security_cannot_be_switched_off_by_the_app(database, tenants):
    a, _ = tenants
    with pytest.raises(psycopg.errors.InsufficientPrivilege), database.app_scope(a.id) as conn:
        conn.execute("SET LOCAL row_security = off")
        conn.execute("SELECT count(*) FROM identity.users")


def _writes_into(b: Tenant) -> list[tuple[str, tuple]]:
    return [
        ("INSERT INTO identity.tenants (id, slug, name) VALUES (%s, %s, 'x')",
         (b.id, f"evil-{uuid.uuid4().hex[:6]}")),
        ("INSERT INTO identity.users (tenant_id, id, email, display_name, password_hash) "
         "VALUES (%s, %s, 'evil@x.test', 'x', '$argon2id$x')", (b.id, uuid.uuid4())),
        ("INSERT INTO identity.role_assignments (tenant_id, user_id, role, scope_kind, granted_by) "
         "VALUES (%s, %s, 'system_admin', 'tenant', %s)", (b.id, b.member_id, b.admin_id)),
        ("INSERT INTO identity.invitations (tenant_id, id, user_id, token_hash, expires_at) "
         "VALUES (%s, %s, %s, repeat('a', 64), now())", (b.id, uuid.uuid4(), b.member_id)),
    ]  # fmt: skip


@pytest.mark.parametrize("index", range(4))
def test_sql_cannot_insert_into_another_tenant(database, tenants, index):
    a, b = tenants
    statement, params = _writes_into(b)[index]
    with pytest.raises(psycopg.errors.InsufficientPrivilege), database.app_scope(a.id) as conn:
        conn.execute(statement, params)


def test_sql_cannot_update_or_delete_another_tenants_rows(database, tenants):
    a, b = tenants
    with database.app_scope(a.id) as conn:
        assert (
            conn.execute(
                "UPDATE identity.users SET display_name = 'x' WHERE tenant_id = %s", (b.id,)
            ).rowcount
            == 0
        )
        assert (
            conn.execute(
                "DELETE FROM identity.role_assignments WHERE tenant_id = %s", (b.id,)
            ).rowcount
            == 0
        )
    with database.app_scope(b.id) as conn:
        assert users.get_user(conn, b.admin(), b.member_id).display_name == "عضو"


def test_sql_cannot_move_a_row_to_another_tenant(database, tenants):
    a, b = tenants
    for statement in (
        "UPDATE identity.users SET tenant_id = %s",
        "UPDATE identity.role_assignments SET tenant_id = %s",
        "UPDATE identity.tenants SET id = %s",
    ):
        with pytest.raises(psycopg.errors.InsufficientPrivilege), database.app_scope(a.id) as c:
            c.execute(statement, (b.id,))


def test_audit_chain_of_another_tenant_cannot_be_extended(database, tenants):
    a, b = tenants
    with database.app_scope(a.id) as conn:
        assert check_chain(conn, b.id).checked == 0  # لا يرى سلسلة غيره أصلاً
    with database.app_scope(b.id) as conn:
        assert check_chain(conn, b.id).intact


# --- التسرب: دوال الخدمة ---


def test_service_cannot_reach_another_tenants_users(database, tenants):
    a, b = tenants
    with database.app_scope(a.id) as conn:
        assert {u.id for u in users.list_users(conn, a.admin())} == {a.admin_id, a.member_id}
        for call in (
            lambda: users.get_user(conn, a.admin(), b.member_id),
            lambda: users.assign_role(conn, a.admin(), b.member_id, Grant(Role.REVIEWER)),
            lambda: users.revoke_role(conn, a.admin(), b.member_id, Grant(Role.REVIEWER)),
        ):
            with pytest.raises(users.UserNotFound):
                call()


# --- نقاط API: مصفوفة الدور × العملية × النطاق ---


SUBJECT_KINDS = {
    "system_admin": [Grant(Role.SYSTEM_ADMIN)],
    "criterion_owner": [Grant(Role.CRITERION_OWNER)],
    "evidence_contributor@1.1": [
        Grant(Role.EVIDENCE_CONTRIBUTOR, Scope(ScopeKind.CRITERION, "1.1"))
    ],
    "reviewer": [Grant(Role.REVIEWER)],
    "no_roles": [],
    "other_tenant_admin": [Grant(Role.SYSTEM_ADMIN)],
}
OPERATIONS = ["list", "create", "get", "update", "assign", "revoke"]


def _call(client, operation, target):
    grant = {"role": "reviewer", "scope_kind": "criterion", "scope_id": "7.7"}
    if operation == "list":
        return client.get("/users")
    if operation == "create":
        email = f"new-{uuid.uuid4().hex[:8]}@x.test"
        return client.post("/users", json={"email": email, "display_name": "جديد"})
    if operation == "get":
        return client.get(f"/users/{target}")
    if operation == "update":
        return client.patch(f"/users/{target}", json={"display_name": "عضو"})
    if operation == "assign":
        return client.post(f"/users/{target}/roles", json=grant)
    return client.post(f"/users/{target}/roles/revoke", json=grant)


@pytest.fixture(scope="module")
def client(database):
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = StaticLicence()
    return app, TestClient(app)


@pytest.mark.parametrize(("kind", "operation"), list(itertools.product(SUBJECT_KINDS, OPERATIONS)))
def test_api_permission_matrix(client, tenants, kind, operation):
    app, http = client
    a, b = tenants
    home = b if kind == "other_tenant_admin" else a
    subject = Subject(home.admin_id, home.id, frozenset(SUBJECT_KINDS[kind]))
    app.dependency_overrides[routes.current_subject] = lambda: subject
    try:
        response = _call(http, operation, a.member_id)
    finally:
        app.dependency_overrides.clear()
    if kind == "system_admin":
        assert response.status_code in {200, 201}, response.text
    elif kind == "other_tenant_admin":
        # مستأجر آخر: لا يرى مستخدمي a (404)، وما ينشئه أو يسرده يخصه وحده.
        if operation in {"get", "update", "assign", "revoke"}:
            assert response.status_code == 404, response.text
        else:
            assert response.status_code in {200, 201}
            if operation == "list":
                assert {u["id"] for u in response.json()} >= {str(b.admin_id)}
                assert str(a.member_id) not in {u["id"] for u in response.json()}
    else:
        assert response.status_code == 403, response.text


def test_api_validation_and_conflicts(client, tenants):
    app, http = client
    a, _ = tenants
    app.dependency_overrides[routes.current_subject] = a.admin
    try:
        bad_scope = http.post(
            f"/users/{a.member_id}/roles", json={"role": "reviewer", "scope_kind": "criterion"}
        )
        admin_on_criterion = http.post(
            f"/users/{a.member_id}/roles",
            json={"role": "system_admin", "scope_kind": "criterion", "scope_id": "1"},
        )
        bad_status = http.patch(f"/users/{a.member_id}", json={"status": "gone"})
        self_disable = http.patch(f"/users/{a.admin_id}", json={"status": "disabled"})
        member = http.get(f"/users/{a.member_id}").json()
        dup = http.post("/users", json={"email": member["email"], "display_name": "d"})
        unknown = http.get(f"/users/{uuid.uuid4()}")
    finally:
        app.dependency_overrides.clear()
    assert bad_scope.status_code == 422
    assert admin_on_criterion.status_code == 422
    assert bad_status.status_code == 422 and self_disable.status_code == 422
    assert dup.status_code == 409
    assert unknown.status_code == 404
    grant = {"role": "reviewer", "scope_kind": "criterion", "scope_id": "1.1"}
    assert {**grant, "manages_structure": False} in member["roles"]
    assert "password" not in str(member) and "argon2" not in str(member)
