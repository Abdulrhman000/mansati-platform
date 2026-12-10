"""T-017d: سجل الوكلاء بلا قاعدة: التسجيل، والمشرف، ودورة الحياة، والحصة لكل باقة، والصلاحية
والرخصة، والتدقيق خلف العقد. المخزن وكاتب التدقيق ونطاق المستأجر بدائل في الذاكرة."""

from __future__ import annotations

import os
import uuid
from contextlib import contextmanager
from datetime import UTC, datetime

import psycopg
import pytest

from app.agents import registry as registry_module
from app.agents.loader import LoaderSettings
from app.agents.record import AgentDefinition, AgentNotFound
from app.agents.registry import AgentRegistry, AgentRejected, audit_wired
from app.commercial.api import LicenseState
from app.policy.api import CapabilityService, Grant, PermissionDenied, Role, Subject
from app.policy.capability.entitlement import Decision
from app.shared.contracts import validate
from tests.agent_helpers import agent_template, team_catalog
from tests.capability_helpers import FakeLicensing, licence_status, signed_catalog, tier_entitlement

TENANT = uuid.UUID("22222222-2222-4222-8222-222222222222")
ADMIN = uuid.UUID("33333333-3333-4333-8333-333333333333")
BOSS, IDLE = uuid.uuid4(), uuid.uuid4()
T0 = datetime(2026, 12, 10, 9, 0, tzinfo=UTC)


def admin(state: LicenseState = LicenseState.ACTIVE) -> Subject:
    return Subject(ADMIN, TENANT, frozenset({Grant(Role.SYSTEM_ADMIN)}), state)


class Result:
    def __init__(self, row):
        self.row = row

    def fetchone(self):
        return self.row


class FakeConn:
    """يجيب استعلام المشرف من ``users``، ويقبل القفل الاستشاري."""

    def __init__(self) -> None:
        self.users = {ADMIN: "active", BOSS: "active", IDLE: "disabled"}

    def execute(self, sql, params=()):
        if "identity.users" in sql:
            status = self.users.get(params[0])
            return Result(None if status is None else (status,))
        return Result(None)


class FakeStore:
    def __init__(self, monkeypatch) -> None:
        self.rows: dict[uuid.UUID, AgentDefinition] = {}
        self.audits: list[dict] = []
        self.deployed: int | None = None
        record = registry_module.record
        monkeypatch.setattr(record, "insert", self.insert)
        monkeypatch.setattr(record, "load", self.load)
        monkeypatch.setattr(record, "update", self.update)
        monkeypatch.setattr(record, "list_agents", self.list_agents)
        monkeypatch.setattr(record, "count_deployed", self.count_deployed)
        monkeypatch.setattr(registry_module, "append", lambda conn, **kw: self.audits.append(kw))
        monkeypatch.setattr(registry_module, "tenant_scope", _scope)

    def insert(self, conn, agent):
        validate("agent-definition", agent.to_contract())
        if any(a.code == agent.code for a in self.rows.values()):
            raise psycopg.errors.UniqueViolation("code")
        self.rows[agent.id] = agent

    def load(self, conn, agent_id, *, for_update=False):
        try:
            return self.rows[agent_id]
        except KeyError:
            raise AgentNotFound("لا وكيل") from None

    def update(self, conn, agent):
        validate("agent-definition", agent.to_contract())
        self.rows[agent.id] = agent

    def list_agents(self, conn, status=None):
        return [a for a in self.rows.values() if status in (None, a.status)]

    def count_deployed(self, conn):
        if self.deployed is not None:
            return self.deployed
        return sum(a.status == "deployed" for a in self.rows.values())

    def actions(self):
        return [a["action"] for a in self.audits]


@contextmanager
def _scope(conn, tenant_id):
    yield conn


class Caps:
    """``capability_check`` قابل للضبط، و ``quota_check`` من خدمة القدرات الحقيقية والكتالوج."""

    def __init__(self, service: CapabilityService) -> None:
        self.service, self.denied = service, {}

    def capability_check(self, tenant_id, name):
        return self.denied.get(name, Decision(True, "allowed"))

    def quota_check(self, tenant_id, kind, amount, *, used, subject=None):
        return self.service.quota_check(tenant_id, kind, amount, used=used, subject=subject)


@pytest.fixture(scope="module")
def catalog(tmp_path_factory):
    return signed_catalog(tmp_path_factory.mktemp("tiers"))


@pytest.fixture
def licensing(catalog):
    return FakeLicensing(licence_status(tier_entitlement(catalog, "core"), TENANT))


@pytest.fixture
def store(monkeypatch):
    return FakeStore(monkeypatch)


@pytest.fixture
def caps(catalog, licensing):
    return Caps(CapabilityService(catalog, licensing, db=None))  # type: ignore[arg-type]


@pytest.fixture
def registry(store, caps):
    return AgentRegistry(team_catalog(), caps, LoaderSettings(7), clock=lambda: T0)


def register(registry, **over):
    return registry.register(FakeConn(), admin(), agent_template(BOSS, **over), ip="10.0.0.1")


def rejection(fn, *args, **kwargs) -> AgentRejected:
    with pytest.raises(AgentRejected) as info:
        fn(*args, **kwargs)
    return info.value


# --- التسجيل ---


def test_register_validates_and_stores_a_level_zero_agent(registry, store):
    agent = register(registry)
    assert (agent.status, agent.version, agent.maturity_level) == ("validated", 1, "L0")
    assert agent.tenant_id == TENANT and agent.created_at == T0
    validate("agent-definition", agent.to_contract())
    assert store.rows[agent.id] == agent
    assigned = store.audits[0]
    assert assigned["action"] == "agent.supervisor_assigned"
    assert assigned["details"] == {"supervisor_user_id": str(BOSS)}
    assert assigned["actor"].id == str(ADMIN) and assigned["actor"].ip == "10.0.0.1"
    assert store.actions() == ["agent.supervisor_assigned"] + (
        ["agent.registered"] if audit_wired("agent.registered") else []
    )  # التفعيل بوجود الإجراء في العقد


def test_register_writes_every_proposed_action_once_wired(registry, store, monkeypatch):
    monkeypatch.setattr(registry_module, "audit_wired", lambda action: True)
    agent = register(registry)
    registry.transition(FakeConn(), admin(), agent.id, "deploy")
    registry.suspend(FakeConn(), admin(), agent.id)
    registry.retire(FakeConn(), admin(), agent.id)
    assert store.actions() == ["agent.supervisor_assigned", "agent.registered", "agent.deployed",
                               "agent.suspended", "agent.retired"]  # fmt: skip
    assert store.audits[-1]["details"] == {"from": "suspended", "to": "retired"}


def test_proposed_actions_are_not_written_before_the_contract_has_them(registry, store):
    agent = register(registry)
    registry.deploy(FakeConn(), admin(), agent.id)
    written = set(store.actions())
    for action in ("agent.registered", "agent.deployed"):
        assert (action in written) == audit_wired(action)


@pytest.mark.parametrize(
    ("over", "code"),
    [
        ({"lens": "sideways"}, "contract"),
        ({"placement": {"organization_unit_id": "not-a-uuid"}}, "contract"),
        ({"code": "exc-1"}, "contract"),
        ({"supervisor_user_id": None}, "contract"),
        ({"maturity_level": "L2", "autonomy_level": "L1"}, "maturity_not_earned"),
        ({"status": "deployed"}, "field_not_allowed"),
        ({"maturity_score": 90}, "field_not_allowed"),
    ],
)
def test_register_rejects_invalid_templates(registry, store, over, code):
    error = rejection(register, registry, **over)
    assert error.code == code and error.kind == "invalid" and error.message
    assert store.rows == {}


def test_register_accepts_spec_placement(registry):
    placement = {"organization_unit_id": str(uuid.uuid4()), "digital_role": "محلل",
                 "mandate_refs": ["SOP-7"]}  # fmt: skip
    assert register(registry, placement=placement).placement == placement


@pytest.mark.parametrize(("user", "code"), [(IDLE, "supervisor_inactive"),
                                            (uuid.uuid4(), "supervisor_unknown")])  # fmt: skip
def test_supervisor_must_be_an_active_user_of_the_tenant(registry, store, user, code):
    error = rejection(registry.register, FakeConn(), admin(), agent_template(user))
    assert (error.code, error.rule) == (code, "supervisor") and store.rows == {}


def test_loader_rejection_is_unprocessable_and_audited_once_wired(registry, store, monkeypatch):
    error = rejection(register, registry, skills=["excellence.benchmark"])
    assert (error.rule, error.code, error.kind) == ("R1", "orphan_input", "invalid")
    assert store.rows == {}
    monkeypatch.setattr(registry_module, "audit_wired", lambda action: True)
    rejection(register, registry, skills=["excellence.benchmark"])
    denied = store.audits[-1]
    assert denied["action"] == "agent.load_rejected" and denied["outcome"] == "denied"
    assert denied["details"] == {"rule": "R1", "code": "orphan_input",
                                 "skill": "excellence.benchmark"}  # fmt: skip


def test_unentitled_skill_is_forbidden_with_the_upgrade(registry, caps):
    caps.denied["excellence.draft"] = Decision(False, "outside_tier", "gov")
    error = rejection(register, registry)
    assert (error.kind, error.code, error.upgrade_tier) == ("forbidden", "outside_tier", "gov")


def test_duplicate_code_is_a_conflict(registry):
    register(registry)
    error = rejection(register, registry)
    assert (error.code, error.kind) == ("code_taken", "conflict")


# --- دورة الحياة ---


def test_lifecycle_deploy_suspend_redeploy_retire(registry):
    conn, agent = FakeConn(), register(registry)
    assert registry.deploy(conn, admin(), agent.id).status == "deployed"
    assert registry.suspend(conn, admin(), agent.id).status == "suspended"
    assert registry.deploy(conn, admin(), agent.id).status == "deployed"
    retired = registry.retire(conn, admin(), agent.id)
    assert (retired.status, retired.version) == ("retired", 1)
    for step in ("deploy", "suspend", "retire"):
        error = rejection(registry.transition, conn, admin(), agent.id, step)
        assert (error.code, error.kind) == ("invalid_transition", "conflict")


def test_suspend_needs_a_deployed_agent(registry):
    agent = register(registry)
    assert rejection(registry.suspend, FakeConn(), admin(), agent.id).code == "invalid_transition"


def test_deploy_rechecks_supervisor_and_entitlement(registry, caps):
    conn, agent = FakeConn(), register(registry)
    conn.users[BOSS] = "disabled"
    assert rejection(registry.deploy, conn, admin(), agent.id).code == "supervisor_inactive"
    conn.users[BOSS] = "active"
    caps.denied["excellence.draft"] = Decision(False, "license_expired")
    assert rejection(registry.deploy, conn, admin(), agent.id).code == "license_expired"


@pytest.mark.parametrize("tier", ["pilot", "core", "gov", "sovereign"])
def test_active_agent_quota_at_and_over_the_tier_limit(registry, store, licensing, catalog, tier):
    licensing.current = licence_status(tier_entitlement(catalog, tier), TENANT)
    limit = catalog.tiers[tier].max_active_agents
    agent = register(registry)
    store.deployed = (limit - 1) if limit is not None else 10_000
    assert registry.deploy(FakeConn(), admin(), agent.id).status == "deployed"  # الأخير المسموح
    if limit is None:
        return  # غير محدود
    registry.suspend(FakeConn(), admin(), agent.id)
    store.deployed = limit
    error = rejection(registry.deploy, FakeConn(), admin(), agent.id)
    assert (error.code, error.kind, error.limit, error.rule) == ("quota_exceeded", "forbidden",
                                                                 limit, "quota")  # fmt: skip
    assert error.upgrade_tier is not None


def test_licence_quota_below_the_tier_wins(registry, store, licensing, catalog):
    quotas = {"max_users": 10, "max_active_agents": 2, "max_monthly_tokens": 10**9}
    licensing.current = licence_status(tier_entitlement(catalog, "gov", quotas=quotas), TENANT)
    agent = register(registry)
    store.deployed = 2
    assert rejection(registry.deploy, FakeConn(), admin(), agent.id).limit == 2


def test_unknown_agent_is_not_found(registry):
    with pytest.raises(AgentNotFound):
        registry.deploy(FakeConn(), admin(), uuid.uuid4())


# --- المشرف ---


def test_assign_supervisor_bumps_the_version_and_audits_both(registry, store):
    agent = register(registry)
    changed = registry.assign_supervisor(FakeConn(), admin(), agent.id, ADMIN, ip="10.0.0.2")
    assert (changed.supervisor_user_id, changed.version) == (ADMIN, 2)
    assert store.audits[-1]["details"] == {"supervisor_user_id": str(ADMIN),
                                           "previous_supervisor_user_id": str(BOSS)}  # fmt: skip
    count = len(store.audits)
    assert registry.assign_supervisor(FakeConn(), admin(), agent.id, ADMIN) == changed
    assert len(store.audits) == count  # لا تغيير ← لا حدث


def test_assign_supervisor_rejects_inactive_unknown_and_retired(registry):
    agent = register(registry)
    for user, code in ((IDLE, "supervisor_inactive"), (uuid.uuid4(), "supervisor_unknown")):
        assert rejection(registry.assign_supervisor, FakeConn(), admin(), agent.id,
                         user).code == code  # fmt: skip
    registry.retire(FakeConn(), admin(), agent.id)
    assert rejection(registry.assign_supervisor, FakeConn(), admin(), agent.id,
                     ADMIN).code == "retired"  # fmt: skip


# --- القراءة والفريق ---


def test_list_get_and_load_skills(registry):
    conn, agent = FakeConn(), register(registry)
    assert [a.id for a in registry.list_agents(conn, admin())] == [agent.id]
    assert registry.list_agents(conn, admin(), "deployed") == []
    assert registry.get(conn, admin(), agent.id) == agent
    assert rejection(registry.load_skills, conn, admin(), agent.id).code == "not_deployed"
    registry.deploy(conn, admin(), agent.id)
    team = registry.load_skills(conn, admin(), agent.id)
    assert [s.id for s in team.resolve_stage("think")] == ["excellence.core_issues"]


# --- الصلاحية والرخصة ---


@pytest.mark.parametrize("role", [None, Role.CRITERION_OWNER, Role.EVIDENCE_CONTRIBUTOR,
                                  Role.REVIEWER])  # fmt: skip
def test_only_the_system_admin_reads_or_changes_agents(registry, role):
    agent = register(registry)
    grants = frozenset() if role is None else frozenset({Grant(role)})
    other = Subject(uuid.uuid4(), TENANT, grants, LicenseState.ACTIVE)
    calls = [
        lambda: registry.list_agents(FakeConn(), other),
        lambda: registry.register(FakeConn(), other, agent_template(BOSS, code="EXC-002")),
        lambda: registry.deploy(FakeConn(), other, agent.id),
        lambda: registry.assign_supervisor(FakeConn(), other, agent.id, ADMIN),
        lambda: registry.load_skills(FakeConn(), other, agent.id),
    ]
    for call in calls:
        with pytest.raises(PermissionDenied):
            call()


@pytest.mark.parametrize("state", [LicenseState.EXPIRED, LicenseState.CLOCK_ROLLBACK])
def test_read_only_licence_reads_but_changes_nothing(registry, state):
    agent = register(registry)
    subject = admin(state)
    assert registry.get(FakeConn(), subject, agent.id) == agent
    for call in (
        lambda: registry.register(FakeConn(), subject, agent_template(BOSS, code="EXC-002")),
        lambda: registry.deploy(FakeConn(), subject, agent.id),
        lambda: registry.retire(FakeConn(), subject, agent.id),
        lambda: registry.assign_supervisor(FakeConn(), subject, agent.id, ADMIN),
    ):
        with pytest.raises(PermissionDenied) as info:
            call()
        assert info.value.decision.license_state == state.value


@pytest.mark.parametrize("state", [LicenseState.INVALID, None])
def test_invalid_or_unknown_licence_denies_even_reading(registry, state):
    with pytest.raises(PermissionDenied):
        registry.list_agents(FakeConn(), admin(state))  # type: ignore[arg-type]


@pytest.mark.skipif(
    os.environ.get("MANSATI_TEST_POLICY_ENGINE") == "opa",
    reason="يعدّل جداول authorize.py في الذاكرة؛ OPA يقرأ الحزمة المحمّلة (T-018a)",
)
def test_system_subject_registers_with_a_system_actor(registry, store, monkeypatch):
    from app.policy import authorize

    monkeypatch.setattr(authorize, "SYSTEM_ACTIONS", authorize.SYSTEM_ACTIONS | {"agent.register"})
    monkeypatch.setattr(authorize, "ACTIONS", authorize.ACTIONS | {"agent.register"})
    system = Subject.for_system(TENANT, LicenseState.ACTIVE)
    registry.register(FakeConn(), system, agent_template(BOSS))
    assert store.audits[0]["actor"].type == "system"
