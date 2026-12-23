"""T-017 على PostgreSQL حقيقي: سجل الوكلاء تحت RLS، والمشرف من المستأجر نفسه ونشط،
وقيود الهجرة 0025، وحصة الوكلاء النشطين لكل باقة، وواجهة ``/agents`` بالصلاحيات والرخصة."""

from __future__ import annotations

import os
import uuid
from dataclasses import replace
from datetime import UTC, datetime

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.agents import record
from app.agents.api import (
    AgentDefinition,
    AgentNotFound,
    AgentRegistry,
    AgentRejected,
    LoaderSettings,
    audit_wired,
)
from app.commercial.api import LicenseState
from app.identity import routes, users
from app.main import create_app
from app.policy.api import CapabilityService, Grant, PermissionDenied, Role, Subject
from app.policy.capability.catalog import load_catalog
from app.zero_bureaucracy import hooks
from tests.agent_helpers import agent_template, team_catalog
from tests.capability_helpers import FakeLicensing, licence_status, tier_entitlement
from tests.integration.test_auth_pg import _member, _org

URL = "/agents"


class BootableLicensing(FakeLicensing):
    def ensure_bootable(self):
        return self.current


@pytest.fixture(scope="module")
def catalog():
    return load_catalog(os.environ)


@pytest.fixture(scope="module")
def orgs(database):
    return _org(database, "agents-a"), _org(database, "agents-b")


@pytest.fixture
def licensing(catalog, orgs):
    return BootableLicensing(licence_status(tier_entitlement(catalog, "core"), orgs[0].id))


@pytest.fixture
def registry(database, catalog, licensing):
    caps = CapabilityService(catalog, licensing, database.app)
    return AgentRegistry(team_catalog(), caps, LoaderSettings.from_defaults())


@pytest.fixture
def http(database, licensing, registry):
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = licensing
    app.state.capabilities = registry._caps
    app.state.agents = registry
    return TestClient(app, base_url="https://testserver")


def _as(http, subject):
    http.app.dependency_overrides[routes.current_subject] = lambda: subject


def _code() -> str:
    return f"EXC-{uuid.uuid4().int % 10**6:06d}"


def register(database, registry, org, **over):
    with database.app_conn() as conn:
        return registry.register(conn, org.admin(), agent_template(org.admin_id, code=_code(),
                                                                   **over))  # fmt: skip


def bulk_deployed(database, org, count):
    """وكلاء منشورون مباشرة في القاعدة (لاختبار الحصة دون تسجيل كل واحد)."""
    now = datetime.now(UTC)
    with database.app_scope(org.id) as conn:
        for i in range(count):
            doc = agent_template(org.admin_id, code=f"BLK-{i:04d}") | {
                "id": str(uuid.uuid4()), "tenant_id": str(org.id), "status": "deployed",
                "version": 1, "created_at": record.format_timestamp(now)}  # fmt: skip
            record.insert(conn, AgentDefinition.from_contract(doc, now))


def _audits(database, org, agent_id, action):
    with database.app_scope(org.id) as conn:
        return conn.execute(
            "SELECT outcome, details FROM audit.events WHERE action = %s AND resource->>'id' = %s",
            (action, str(agent_id)),
        ).fetchall()


# --- السجل والقاعدة ---


def test_registered_agent_round_trips_and_writes_supervisor_audit(database, registry, orgs):
    a, _ = orgs
    agent = register(database, registry, a)
    with database.app_scope(a.id) as conn:
        loaded = record.load(conn, agent.id)
    assert loaded.to_contract() == agent.to_contract() and loaded.status == "validated"
    assert _audits(database, a, agent.id, "agent.supervisor_assigned")[0][1] == {
        "supervisor_user_id": str(a.admin_id)}  # fmt: skip
    assert bool(_audits(database, a, agent.id, "agent.registered")) == audit_wired(
        "agent.registered")  # fmt: skip


def test_other_tenant_sees_and_writes_nothing(database, registry, orgs):
    a, b = orgs
    agent = register(database, registry, a)
    with database.app_scope(b.id) as conn:
        assert all(x.tenant_id == b.id for x in record.list_agents(conn))
        with pytest.raises(AgentNotFound):
            record.load(conn, agent.id)
        conn.execute("UPDATE agents.agent_definitions SET status = 'retired' WHERE id = %s",
                     (agent.id,))  # fmt: skip
    with database.app_scope(a.id) as conn:
        assert record.load(conn, agent.id).status == "validated"
    with pytest.raises(psycopg.errors.InsufficientPrivilege), database.app_scope(b.id) as conn:
        record.insert(conn, replace(agent, id=uuid.uuid4(), code=_code()))  # RLS WITH CHECK


def test_supervisor_from_another_tenant_is_refused_by_service_and_database(
    database, registry, orgs
):
    a, b = orgs
    with pytest.raises(AgentRejected) as info:
        register(database, registry, a, supervisor_user_id=str(b.admin_id))
    assert info.value.code == "supervisor_unknown"
    agent = register(database, registry, a)
    with pytest.raises(psycopg.errors.ForeignKeyViolation), database.app_scope(a.id) as conn:
        record.insert(conn, replace(agent, id=uuid.uuid4(), code=_code(),
                                    supervisor_user_id=b.admin_id))  # fmt: skip


def test_inactive_supervisor_is_refused(database, registry, orgs):
    a, _ = orgs
    user_id, _ = _member(database, a)
    with database.owner_conn() as conn:
        conn.execute("UPDATE identity.users SET status = 'disabled' WHERE id = %s", (user_id,))
    with pytest.raises(AgentRejected) as info:
        register(database, registry, a, supervisor_user_id=str(user_id))
    assert info.value.code == "supervisor_inactive"
    agent = register(database, registry, a)
    with pytest.raises(AgentRejected) as info, database.app_conn() as conn:
        registry.assign_supervisor(conn, a.admin(), agent.id, user_id)
    assert info.value.code == "supervisor_inactive"


def test_app_role_cannot_change_maturity_or_delete(database, registry, orgs):
    a, _ = orgs
    agent = register(database, registry, a)
    errors = psycopg.errors
    for sql, error in (  # المستوى عبر بوابة النضج وحدها منذ 0061 (T-208)
        ("UPDATE agents.agent_definitions SET maturity_level = 'L3' WHERE id = %s",
         errors.CheckViolation),
        ("UPDATE agents.agent_definitions SET execution_mode = 'live' WHERE id = %s",
         errors.InsufficientPrivilege),
        ("DELETE FROM agents.agent_definitions WHERE id = %s", errors.InsufficientPrivilege),
    ):  # fmt: skip
        with pytest.raises(error), database.app_scope(a.id) as conn:
            conn.execute(sql, (agent.id,))


@pytest.mark.parametrize(
    "over",
    [{"autonomy_level": "L1"}, {"lens": "front_office"}, {"perimeter": "dmz"},
     {"autonomy_level": "L3", "maturity_level": "L4"}],
)  # fmt: skip
def test_database_constraints_back_the_loader(database, registry, orgs, over):
    a, _ = orgs
    agent = register(database, registry, a)
    bad = replace(agent, id=uuid.uuid4(), code=_code(), **over)
    with pytest.raises(psycopg.errors.CheckViolation), database.app_scope(a.id) as conn:
        conn.execute(record._INSERT, (
            bad.tenant_id, bad.id, bad.code, bad.name_ar, bad.goal_ar, bad.pack, list(bad.skills),
            bad.lens, bad.perimeter, None, bad.supervisor_user_id, bad.maturity_level, None, [],
            bad.autonomy_level, None, bad.execution_mode, None, bad.status, 1, bad.created_at,
            bad.updated_at))  # fmt: skip


def test_loader_rejection_writes_nothing(database, registry, orgs):
    a, _ = orgs
    with database.app_scope(a.id) as conn:
        before = len(record.list_agents(conn))
    with pytest.raises(AgentRejected) as info:
        register(database, registry, a, skills=["excellence.benchmark"])
    assert info.value.rule == "R1"
    with database.app_scope(a.id) as conn:
        assert len(record.list_agents(conn)) == before


# --- الحصة لكل باقة ---


@pytest.mark.parametrize("tier", ["pilot", "core", "gov", "sovereign"])
def test_active_agent_quota_per_tier(database, catalog, licensing, registry, tier):
    org = _org(database, f"quota-{tier}")
    licensing.current = licence_status(tier_entitlement(catalog, tier), org.id)
    limit = catalog.tiers[tier].max_active_agents
    bulk_deployed(database, org, (limit or 60) - 1)
    last, extra = register(database, registry, org), register(database, registry, org)
    with database.app_conn() as conn:
        assert registry.deploy(conn, org.admin(), last.id).status == "deployed"  # عند الحد
        if limit is None:
            assert registry.deploy(conn, org.admin(), extra.id).status == "deployed"
            return
        with pytest.raises(AgentRejected) as info:
            registry.deploy(conn, org.admin(), extra.id)  # فوق الحد
    assert (info.value.code, info.value.limit) == ("quota_exceeded", limit)
    assert info.value.upgrade_tier is not None
    with database.app_scope(org.id) as conn:
        assert record.count_deployed(conn) == limit and record.load(conn, extra.id).status == (
            "validated")  # fmt: skip


# --- الواجهة ---


def test_api_lifecycle_and_supervisor(database, http, registry, orgs):
    a, _ = orgs
    _as(http, a.admin())
    agent = register(database, registry, a)
    path = f"{URL}/{agent.id}"
    assert http.get(path).json()["code"] == agent.code
    assert agent.code in {x["code"] for x in http.get(URL, params={"status": "validated"}).json()}
    assert http.post(f"{path}/deploy").json()["status"] == "deployed"
    assert http.post(f"{path}/deploy").status_code == 409
    assert http.post(f"{path}/suspend").json()["status"] == "suspended"
    user_id, _ = _member(database, a)
    body = http.patch(f"{path}/supervisor", json={"supervisor_user_id": str(user_id)}).json()
    assert (body["supervisor_user_id"], body["version"]) == (str(user_id), 2)
    assert http.post(f"{path}/retire").json()["status"] == "retired"
    assert http.get(URL, params={"status": "sleeping"}).status_code == 422
    assert http.post(f"{path}/explode").status_code == 422
    assert http.patch(f"{path}/supervisor", json={"x": 1}).status_code == 422


def test_api_rejections_carry_codes(database, http, registry, orgs, catalog, licensing):
    a, b = orgs
    _as(http, a.admin())
    agent = register(database, registry, a)
    response = http.patch(f"{URL}/{agent.id}/supervisor",
                          json={"supervisor_user_id": str(b.admin_id)})  # fmt: skip
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "supervisor_unknown"
    caps = [{"name": "iso.draft", "activation": "lean"}]  # الرخصة لا تسمي excellence.draft
    licensing.current = licence_status(tier_entitlement(catalog, "core", capabilities=caps), a.id)
    detail = http.post(f"{URL}/{agent.id}/deploy").json()["detail"]
    assert (detail["code"], detail["rule"]) == ("not_entitled", "entitlement")
    assert http.get(f"{URL}/{uuid.uuid4()}").status_code == 404


ROLES = [None, Role.CRITERION_OWNER, Role.EVIDENCE_CONTRIBUTOR, Role.REVIEWER, Role.SYSTEM_ADMIN]


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("op", ["list", "get", "suspend", "supervisor"])
def test_permission_matrix(database, http, registry, orgs, role, op):
    a, _ = orgs
    agent = register(database, registry, a)
    grants = frozenset() if role is None else frozenset({Grant(role)})
    _as(http, Subject(a.admin_id, a.id, grants, LicenseState.ACTIVE))
    path = f"{URL}/{agent.id}"
    response = {
        "list": lambda: http.get(URL),
        "get": lambda: http.get(path),
        "suspend": lambda: http.post(f"{path}/retire"),
        "supervisor": lambda: http.patch(f"{path}/supervisor",
                                         json={"supervisor_user_id": str(a.admin_id)}),
    }[op]()  # fmt: skip
    assert response.status_code == (200 if role is Role.SYSTEM_ADMIN else 403), response.text


@pytest.mark.parametrize("state", [LicenseState.EXPIRED, LicenseState.CLOCK_ROLLBACK])
def test_read_only_licence_reads_and_refuses_changes(
    database, http, registry, orgs, catalog, licensing, state
):
    a, _ = orgs
    agent = register(database, registry, a)
    licensing.current = licence_status(tier_entitlement(catalog, "core"), a.id, state)
    _as(http, a.admin())
    assert http.get(f"{URL}/{agent.id}").status_code == 200
    response = http.post(f"{URL}/{agent.id}/deploy")
    assert response.status_code == 403
    assert response.json()["detail"]["code"] == f"license_{state.value}"


def test_other_tenant_admin_reaches_nothing(database, http, registry, orgs, catalog, licensing):
    a, b = orgs
    agent = register(database, registry, a)
    _as(http, b.admin())  # مستأجر بلا رخصة هنا (invalid): لا قراءة ولا تغيير
    for response in (http.get(f"{URL}/{agent.id}"), http.post(f"{URL}/{agent.id}/retire")):
        assert response.json()["detail"]["code"] == "license_invalid"
    licensing.current = licence_status(tier_entitlement(catalog, "core"), b.id)
    assert http.get(f"{URL}/{agent.id}").status_code == 404  # برخصته: RLS يخفي وكيل غيره
    assert http.post(f"{URL}/{agent.id}/retire").status_code == 404
    assert str(agent.id) not in {x["id"] for x in http.get(URL).json()}


def test_agents_without_registry_are_unavailable(database, orgs, licensing):
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = licensing
    http = TestClient(app, base_url="https://testserver")
    _as(http, orgs[0].admin())
    assert http.get(URL).status_code == 503


def test_api_boots_with_the_shipped_skills_directory(database, licensing, orgs):
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = licensing
    with TestClient(app, base_url="https://testserver") as http:
        _as(http, orgs[0].admin())
        assert http.get(URL).status_code == 200
    assert isinstance(app.state.agents, AgentRegistry)
    assert hooks._hooks["maturity"] == app.state.maturity.path_changed  # Q-335 البند 5


# --- T-026a: إيقاف الوكيل إجراء أمان (Q-165)، والإيقاف التلقائي عند تعطيل المشرف (Q-164) ---


def _deployed(database, registry, org, **over):
    agent = register(database, registry, org, **over)
    with database.app_conn() as conn:
        return registry.deploy(conn, org.admin(), agent.id)


@pytest.mark.parametrize("state", [LicenseState.EXPIRED, LicenseState.CLOCK_ROLLBACK,
                                   LicenseState.INVALID])  # fmt: skip
def test_suspend_is_exempt_from_the_licence_block(
    database, http, registry, orgs, catalog, licensing, state
):
    """Q-165: الإيقاف يقلّص القدرة فيبقى متاحاً؛ النشر والتقاعد يحجبهما الرخصة."""
    a, _ = orgs
    agent = _deployed(database, registry, a)
    licensing.current = licence_status(tier_entitlement(catalog, "core"), a.id, state)
    _as(http, a.admin())
    assert http.post(f"{URL}/{agent.id}/retire").json()["detail"]["code"] == f"license_{state}"
    assert http.post(f"{URL}/{agent.id}/suspend").json()["status"] == "suspended"
    assert [row[0] for row in _audits(database, a, agent.id, "agent.suspended")] == (
        ["success"] if audit_wired("agent.suspended") else [])  # fmt: skip


@pytest.mark.parametrize("role", ROLES)
def test_suspend_permission_matrix(database, http, registry, orgs, role):
    a, _ = orgs
    agent = _deployed(database, registry, a)
    grants = frozenset() if role is None else frozenset({Grant(role)})
    _as(http, Subject(a.admin_id, a.id, grants, LicenseState.EXPIRED))
    response = http.post(f"{URL}/{agent.id}/suspend")
    assert response.status_code == (200 if role is Role.SYSTEM_ADMIN else 403), response.text


def test_disabling_a_supervisor_suspends_their_deployed_agents(database, registry, orgs):
    """Q-164: في معاملة التعطيل نفسها، بتدقيق ``agent.suspended``؛ وكلاء غيره لا يُمسّون."""
    a, _ = orgs
    supervisor, _ = _member(database, a)
    mine = _deployed(database, registry, a, supervisor_user_id=str(supervisor))
    validated = register(database, registry, a, supervisor_user_id=str(supervisor))
    other = _deployed(database, registry, a)
    with pytest.raises(RuntimeError), database.app_scope(a.id) as conn:  # تراجع: لا شيء يبقى
        users.update_user(conn, a.admin(), supervisor, status="disabled")
        raise RuntimeError("rollback")
    with database.app_scope(a.id) as conn:
        assert record.load(conn, mine.id).status == "deployed"
        users.update_user(conn, a.admin(), supervisor, status="disabled")
    with database.app_scope(a.id) as conn:
        statuses = {x: record.load(conn, x).status for x in (mine.id, validated.id, other.id)}
    assert statuses == {mine.id: "suspended", validated.id: "validated", other.id: "deployed"}
    audits = _audits(database, a, mine.id, "agent.suspended")
    assert [d for _, d in audits] == ([{"from": "deployed", "to": "suspended",
                                        "reason": "supervisor_disabled",
                                        "disabled_by": str(a.admin_id)}]
                                      if audit_wired("agent.suspended") else [])  # fmt: skip
    assert not _audits(database, a, other.id, "agent.suspended")
    if audit_wired("agent.suspended"):  # Q-210: بهوية النظام لا بهوية المدير
        with database.app_scope(a.id) as conn:
            actor = conn.execute(
                "SELECT actor FROM audit.events WHERE action = 'agent.suspended' "
                "AND resource->>'id' = %s", (str(mine.id),)).fetchone()[0]  # fmt: skip
        assert actor == {"type": "system", "id": "agents.supervisor_guard"}


@pytest.mark.skipif(os.environ.get("MANSATI_TEST_POLICY_ENGINE") == "opa",
                    reason="يعدّل جدول الصلاحيات في الذاكرة؛ حزمة OPA ثابتة")  # fmt: skip
def test_disable_succeeds_and_suspends_even_if_the_admin_cannot_suspend(
    database, registry, orgs, monkeypatch
):
    """Q-210: مدير يملك ``user.update`` ولا يملك ``agent.suspend``: التعطيل لا يتراجع، والإيقاف
    الآلي يجري بهوية النظام."""
    from app.policy import authorize as az

    a, _ = orgs
    supervisor, _ = _member(database, a)
    mine = _deployed(database, registry, a, supervisor_user_id=str(supervisor))
    monkeypatch.setitem(az.PERMISSIONS, Role.SYSTEM_ADMIN,
                        az.PERMISSIONS[Role.SYSTEM_ADMIN] - {"agent.suspend"})  # fmt: skip
    with database.app_conn() as conn, pytest.raises(PermissionDenied):
        registry.suspend(conn, a.admin(), mine.id)
    with database.app_scope(a.id) as conn:
        disabled = users.update_user(conn, a.admin(), supervisor, status="disabled")
    assert disabled.status == "disabled"
    with database.app_scope(a.id) as conn:
        assert record.load(conn, mine.id).status == "suspended"


def test_re_enabling_the_supervisor_does_not_redeploy(database, registry, orgs):
    """Q-210: إعادة التمكين لا تعيد النشر؛ إعادة النشر قرار بشري صريح (``agent.manage``)."""
    a, _ = orgs
    supervisor, _ = _member(database, a)
    mine = _deployed(database, registry, a, supervisor_user_id=str(supervisor))
    with database.app_scope(a.id) as conn:
        users.update_user(conn, a.admin(), supervisor, status="disabled")
    with database.app_scope(a.id) as conn:
        assert users.update_user(conn, a.admin(), supervisor, status="active").status == "active"
    with database.app_scope(a.id) as conn:
        assert record.load(conn, mine.id).status == "suspended"
    deployed = _audits(database, a, mine.id, "agent.deployed")
    assert len(deployed) == int(audit_wired("agent.deployed"))
    with database.app_conn() as conn:  # النشر الصريح يعمل بعد إعادة التمكين
        assert registry.deploy(conn, a.admin(), mine.id).status == "deployed"


def test_suspend_is_allowed_when_the_licence_state_is_unknown(database, registry, orgs):
    """Q-209: تعطل خدمة الرخص لا يمنع إيقاف وكيل؛ وكل تغيير آخر يبقى فشلاً مغلقاً."""
    a, _ = orgs
    agent = _deployed(database, registry, a)
    unknown = replace(a.admin(), license_state=None)
    with database.app_conn() as conn, pytest.raises(PermissionDenied) as info:
        registry.retire(conn, unknown, agent.id)
    assert info.value.decision.license_state == "unknown"
    with database.app_conn() as conn:
        assert registry.suspend(conn, unknown, agent.id).status == "suspended"
    with database.app_conn() as conn, pytest.raises(PermissionDenied):
        registry.deploy(conn, unknown, agent.id)
