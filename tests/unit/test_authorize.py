"""T-006a: ``authorize`` (S10): مصفوفة الدور × الإجراء × النطاق × المستأجر كاملة، والرفض افتراضي."""

import itertools
import re
import uuid
from pathlib import Path

import pytest

from app.commercial.api import ENFORCEMENT, LicenseState, Operation
from app.policy.authorize import (
    ACTION_OPERATIONS,
    ACTIONS,
    ANY_SCOPE_ACTIONS,
    DEPARTMENT_ACTIONS,
    LICENCE_EXEMPT,
    PERMISSIONS,
    PROJECT_ROLES,
    SYSTEM_ACTIONS,
    SYSTEM_SAFETY_ACTIONS,
    TENANT_SCOPE,
    Grant,
    PermissionDenied,
    Resource,
    Role,
    Scope,
    ScopeKind,
    Subject,
    authorize,
    denial_detail,
    require,
)

ROOT = Path(__file__).resolve().parents[2]
TENANT, OTHER_TENANT = uuid.uuid4(), uuid.uuid4()
USER = uuid.uuid4()
CRITERION = Scope(ScopeKind.CRITERION, "1.2")

# المتوقع (ADR-003 §4): ما يملكه كل دور. أي اختلاف عن PERMISSIONS يكسر الاختبار عمداً.
EXPECTED = {
    Role.SYSTEM_ADMIN: {
        "user.read", "user.create", "user.role.assign", "user.role.revoke", "user.mfa.reset",
        "user.update", "user.invitation.issue", "settings.read",
        "settings.manage", "license.manage", "sso.provider.read", "sso.provider.manage",
        "capability.read", "capability.manage",
        "agent.read", "agent.register", "agent.manage", "agent.suspend", "agent.supervisor.assign",
        "event.stream.read", "event.stream.manage",
        "audit.read", "audit.personal.read", "audit.verify", "audit.export",
        "org.read", "org.import", "org.manage", "org.personal.read",
        "org.lexicon.manage", "org.persona.manage", "org.persona.approve",
        "org.position_link.manage", "org.position_link.approve",
        "framework.read", "framework.published.read", "framework.manage",
        "framework.extract", "framework.publish",
        "framework.reference_verify", "framework.reference_approve",
        "studio.read", "studio.design", "studio.approve", "studio.supervise", "library.search",
        "zb.procedure.read", "zb.procedure.manage", "zb.triage.run", "zb.ruleset.manage",
        "agent.performance.read", "agent.score", "agent.supervise", "agent.promotion.request",
        "agent.promotion.approve", "maturity.policy.manage", "maturity.delegation.withdraw",
        "register.matrix.read", "register.matrix.manage", "rnd.policy.manage",
        "audit.siem.read", "audit.siem.manage", "audit.siem.stop",
        "audit.retention.read", "audit.retention.manage", "audit.retention.hold",
        "audit.tenant_exit.read", "audit.tenant_exit.request", "source.manage",
        "source.read",
    },
    Role.CRITERION_OWNER: {
        "criterion.read", "evidence.read", "evidence.link", "draft.request", "draft.approve",
        "draft.read", "project.create", "project.read", "project.manage",
        "task.read", "task.create", "task.manage", "run.read", "run.start",
        "run.stop", "run.resume", "run.answer",
        "org.read", "framework.read", "evidence.lock", "evidence.replace",
        "evidence.unlock", "framework.published.read",
        "gap.read", "gap.run", "gap.link", "org.lesson.record", "framework.clause_assess",
        "studio.read", "studio.design", "studio.supervise",
        "advisor.proposal.read", "advisor.proposal.decide", "advisor.run", "export.create",
        "library.search", "zb.procedure.read", "zb.procedure.manage", "zb.triage.run",
        "zb.ruleset.manage", "roi.read", "roi.entry.manage", "roi.reference.manage",
        "agent.score", "agent.supervise", "agent.promotion.request", "maturity.delegation.record",
        "maturity.delegation.withdraw", "register.matrix.read",
        "rnd.scan.run", "rnd.study.read", "rnd.study.assess",
    },
    Role.EVIDENCE_CONTRIBUTOR: {"criterion.read", "evidence.read", "evidence.submit", "org.read",
                                "framework.read", "gap.read", "studio.supervise",
                                "org.lesson.record", "advisor.proposal.read",
                                "framework.published.read", "zb.procedure.read",
                                "zb.procedure.manage", "zb.triage.run", "roi.read",
                                "roi.entry.manage", "agent.supervise",
                                "project.read", "task.read", "task.create", "task.manage",
                                "run.read", "run.stop", "run.answer"},
    Role.REVIEWER: {
        "criterion.read", "evidence.read", "evidence.approve", "evidence.reject",
        "evidence.conflict.resolve", "draft.read", "draft.review", "audit.read", "org.read",
        "framework.read", "framework.published.read",
        "evidence.personal.read", "gap.read", "gap.run", "studio.read", "studio.supervise",
        "org.lexicon.approve", "org.lesson.approve",
        "advisor.proposal.read", "advisor.proposal.decide", "advisor.run", "export.create",
        "library.search", "zb.procedure.read", "zb.baseline.freeze", "zb.decision.approve",
        "zb.ruleset.approve", "roi.read", "roi.entry.approve", "roi.reference.approve",
        "agent.performance.read", "agent.score", "agent.supervise", "maturity.policy.approve",
        "register.matrix.read", "register.matrix.approve",
        "rnd.policy.approve", "rnd.scan.run", "rnd.study.read",
        "audit.siem.read", "audit.siem.approve",
        "audit.retention.read", "audit.retention.hold", "audit.retention.approve",
        "audit.tenant_exit.read", "audit.tenant_exit.approve", "project.read", "task.read",
        "run.read", "run.stop",
    },
}  # fmt: skip


def _subject(*grants, state=LicenseState.ACTIVE):
    return Subject(USER, TENANT, frozenset(grants), state)


def test_permission_table_matches_adr_003():
    assert {role: set(actions) for role, actions in PERMISSIONS.items()} == EXPECTED
    assert not PERMISSIONS[Role.SYSTEM_ADMIN] & {"evidence.approve", "draft.approve"}


@pytest.mark.parametrize(
    ("role", "action", "scope", "resource_criterion", "tenant"),
    list(
        itertools.product(
            Role,
            sorted(ACTIONS - SYSTEM_ACTIONS),
            [TENANT_SCOPE, CRITERION],
            [None, "1.2", "9.9"],
            [TENANT, OTHER_TENANT],
        )
    ),
)
def test_full_matrix(role, action, scope, resource_criterion, tenant):
    resource = Resource("thing", tenant, "r1", resource_criterion)
    decision = authorize(_subject(Grant(role, scope)), action, resource)
    expected = (
        tenant == TENANT
        and action in EXPECTED[role]
        and action not in PROJECT_ROLES  # بلا عضوية: لا منحة تكفي (T-420)
        and (scope == TENANT_SCOPE or resource_criterion == scope.id or action in ANY_SCOPE_ACTIONS)
    )
    assert decision.allowed is expected, decision.reason


@pytest.mark.parametrize("role", list(Role))
def test_only_the_published_names_are_read_at_any_scope(role):
    """T-117: منحة المعيار أو الإدارة تقرأ قائمة الأسماء، ولا تصير بها قارئة الأطر كلها."""
    assert {"framework.published.read"} == ANY_SCOPE_ACTIONS
    names = Resource("framework", TENANT)
    for scope in (CRITERION, Scope(ScopeKind.DEPARTMENT, str(uuid.uuid4()))):
        subject = _subject(Grant(role, scope))
        assert authorize(subject, "framework.published.read", names).allowed
        assert not authorize(subject, "framework.read", names).allowed
        elsewhere = Resource("framework", OTHER_TENANT)
        assert not authorize(subject, "framework.published.read", elsewhere).allowed
    assert not authorize(_subject(), "framework.published.read", names).allowed
    system = Subject.for_system(TENANT, LicenseState.ACTIVE)
    assert not authorize(system, "framework.published.read", names).allowed


MEMBERS = {"owner", "member", "task_owner", "starter"}
CONTROLLERS = {"owner", "task_owner", "starter"}
PROJECT_EXPECTED = {
    "project.create": {"owner"}, "project.read": MEMBERS, "project.manage": {"owner"},
    "task.read": MEMBERS, "task.create": MEMBERS, "task.manage": {"owner", "task_owner"},
    "run.read": MEMBERS, "run.start": {"owner", "task_owner"},
    "run.stop": CONTROLLERS, "run.resume": CONTROLLERS, "run.answer": CONTROLLERS | {"asked"},
}  # fmt: skip


@pytest.mark.parametrize("role", list(Role))
@pytest.mark.parametrize("action", sorted(PROJECT_EXPECTED))
def test_project_actions_need_the_role_and_the_membership(role, action):
    """T-420: الدور في المنصة والدور في المشروع معاً، ونطاق المنحة لا يغير شيئاً."""
    assert PROJECT_EXPECTED == PROJECT_ROLES
    places = (None, "x", "asked", *MEMBERS)
    for scope, place in itertools.product((TENANT_SCOPE, CRITERION), places):
        subject, held = _subject(Grant(role, scope)), action in EXPECTED[role]
        here = authorize(subject, action, Resource("t", TENANT, project_role=place))
        assert here.allowed is (held and place in PROJECT_EXPECTED[action])
        elsewhere = Resource("t", OTHER_TENANT, project_role=place)
        assert not authorize(subject, action, elsewhere).allowed
    system = Subject.for_system(TENANT, LicenseState.ACTIVE)
    assert not authorize(system, action, Resource("t", TENANT, project_role="owner")).allowed


def test_no_grants_and_unknown_actions_are_denied():
    resource = Resource("user", TENANT)
    assert not authorize(_subject(), "user.read", resource).allowed
    admin = _subject(Grant(Role.SYSTEM_ADMIN))
    decision = authorize(admin, "user.delete_everything", resource)
    assert not decision.allowed and "غير معروف" in decision.reason


def test_separation_of_duties_blocks_deciding_on_own_evidence():
    reviewer = _subject(Grant(Role.REVIEWER))
    evidence = Resource("evidence", TENANT, "e1", "1.2")
    for action in ("evidence.approve", "evidence.reject", "evidence.conflict.resolve"):
        assert not authorize(reviewer, action, evidence, {"submitted_by": USER}).allowed
        assert authorize(reviewer, action, evidence, {"submitted_by": uuid.uuid4()}).allowed


def test_a_study_build_is_never_decided_by_its_requester_or_assessor():
    """Q-346 البند 3: ``studio.approve`` و ``studio.supervise`` بفصل المهام حين تُسمى الأيدي."""
    admin, build = _subject(Grant(Role.SYSTEM_ADMIN)), Resource("agent_build", TENANT)
    for action in ("studio.approve", "studio.supervise"):
        assert not authorize(admin, action, build, {"submitted_by": USER}).allowed
        assert authorize(admin, action, build, {"submitted_by": uuid.uuid4()}).allowed
        assert authorize(admin, action, build).allowed  # مسودة ليست من دراسة


def test_require_raises_with_the_decision():
    with pytest.raises(PermissionDenied) as exc:
        require(_subject(), "user.read", Resource("user", TENANT))
    assert exc.value.decision.allowed is False
    require(_subject(Grant(Role.SYSTEM_ADMIN)), "user.read", Resource("user", TENANT))


@pytest.mark.parametrize(("kind", "scope_id"), [(ScopeKind.TENANT, "x"), (ScopeKind.CRITERION, "")])
def test_scope_shape_is_validated(kind, scope_id):
    with pytest.raises(ValueError):
        Scope(kind, scope_id)


def test_database_role_list_matches_the_enum():
    sql = (ROOT / "migrations/0002_identity_tenancy.sql").read_text(encoding="utf-8")
    listed = re.search(r"CHECK \(role IN \(([^)]*)\)\)", sql).group(1)
    assert set(re.findall(r"'(\w+)'", listed)) == {role.value for role in Role}


# --- حالة الرخصة عبر authorize() (C11، Q-59، Q-71، Q-80؛ T-014-cont) ---

RESTRICTED = {
    LicenseState.EXPIRED: {"read", "audit", "export", "license_renew", "retention"},
    LicenseState.CLOCK_ROLLBACK: {"read", "audit", "export", "license_renew", "retention"},
    LicenseState.INVALID: {"license_renew"},
}
ALL_GRANTS = [Grant(role) for role in Role]


def test_every_action_has_one_operation_class():
    assert set(ACTION_OPERATIONS) == ACTIONS
    reads = {a for a, op in ACTION_OPERATIONS.items() if op is Operation.READ}
    assert all(a.endswith(".read") or a in ("job.run.read", "library.search") for a in reads)
    assert ACTION_OPERATIONS["license.manage"] is Operation.LICENSE_RENEW
    assert ACTION_OPERATIONS["model.generate"] is Operation.TASK_START
    assert ACTION_OPERATIONS["engine.run"] is Operation.TASK_START
    assert {"engine.run", "decision_record.read"} <= SYSTEM_ACTIONS


@pytest.mark.parametrize("state", list(LicenseState))
@pytest.mark.parametrize("action", sorted(ACTIONS - SYSTEM_ACTIONS))
def test_licence_matrix_every_user_action_by_every_state(state, action):
    subject = _subject(*ALL_GRANTS, state=state)
    resource = Resource("thing", TENANT, "r", "1.2", project_role="owner")
    decision = authorize(subject, action, resource)
    permitted = RESTRICTED.get(state, {o.value for o in Operation})
    allowed = ACTION_OPERATIONS[action].value in permitted or action in LICENCE_EXEMPT
    assert decision.allowed is allowed, (state, action, decision.reason)
    if not allowed:
        assert decision.license_state == state.value
        assert denial_detail(decision) == {"code": f"license_{state.value}",
                                           "message": decision.reason}  # fmt: skip


def test_expired_keeps_only_read_audit_export_renew_and_retention():
    for state, allowed in RESTRICTED.items():
        assert {op.value for op in ENFORCEMENT[state]} == allowed


def test_unknown_licence_state_denies_everything_even_reads():
    admin = _subject(Grant(Role.SYSTEM_ADMIN), state=None)
    for action in ("user.read", "license.manage", "user.create", "agent.manage", "user.update"):
        decision = authorize(admin, action, Resource("user", TENANT))
        assert not decision.allowed and decision.license_state == "unknown"
        assert denial_detail(decision)["code"] == "license_unknown"


def test_licence_is_checked_after_permission_so_strangers_learn_nothing():
    decision = authorize(_subject(state=LicenseState.EXPIRED), "user.create",
                         Resource("user", TENANT))  # fmt: skip
    assert not decision.allowed and decision.license_state is None
    assert denial_detail(decision) == "غير مصرح"


@pytest.mark.parametrize("state", list(LicenseState))
@pytest.mark.parametrize("action", sorted(SYSTEM_ACTIONS))
def test_system_subject_holds_system_actions_only_and_obeys_the_licence(state, action):
    system = Subject.for_system(TENANT, state)
    decision = authorize(system, action, Resource("job", TENANT))
    expected = ACTION_OPERATIONS[action].value in RESTRICTED.get(
        state, {o.value for o in Operation}
    )
    assert decision.allowed is expected
    assert not authorize(system, "user.read", Resource("user", TENANT)).allowed
    assert not authorize(system, action, Resource("job", OTHER_TENANT)).allowed


@pytest.mark.parametrize("action", sorted(SYSTEM_ACTIONS))
def test_no_user_role_holds_a_system_action(action):
    assert not authorize(_subject(*ALL_GRANTS), action, Resource("job", TENANT)).allowed


def test_agent_suspend_is_a_safety_action_exempt_from_every_licence_state():
    """Q-165، Q-209: إيقاف وكيل منشور يقلّص القدرة، فلا تحجبه الرخصة ولا تعطّل خدمتها."""
    assert LICENCE_EXEMPT == {"agent.suspend", "run.stop"}
    admin = Grant(Role.SYSTEM_ADMIN)
    for state in LicenseState:
        decision = authorize(_subject(admin, state=state), "agent.suspend",
                             Resource("agent", TENANT, "a"))  # fmt: skip
        assert decision.allowed, state
    manage = authorize(_subject(admin, state=LicenseState.EXPIRED), "agent.manage",
                       Resource("agent", TENANT, "a"))  # fmt: skip
    assert not manage.allowed and manage.license_state == "expired"
    unknown = authorize(_subject(admin, state=None), "agent.suspend", Resource("agent", TENANT))
    assert unknown.allowed and unknown.reason == "system_admin:tenant"
    stranger = authorize(_subject(Grant(Role.REVIEWER), state=LicenseState.EXPIRED),
                         "agent.suspend", Resource("agent", TENANT))  # fmt: skip
    assert not stranger.allowed and stranger.license_state is None
    unknown_stranger = authorize(_subject(Grant(Role.REVIEWER), state=None), "agent.suspend",
                                 Resource("agent", TENANT))  # fmt: skip
    assert not unknown_stranger.allowed and unknown_stranger.license_state is None


@pytest.mark.parametrize("state", [*LicenseState, None])
def test_stopping_a_run_is_exempt_from_every_licence_state_and_resuming_is_not(state):
    """T-437: الإيقاف متاح دائماً لمن يملكه، والاستئناف يبدأ عملاً فيحتاج رخصة."""
    subject = _subject(Grant(Role.CRITERION_OWNER), state=state)
    for place in ("owner", "starter", "member", None):
        run = Resource("run", TENANT, "r", project_role=place)
        assert authorize(subject, "run.stop", run).allowed is (place in CONTROLLERS)
    here = Resource("run", TENANT, "r", project_role="owner")
    working = state in (LicenseState.ACTIVE, LicenseState.GRACE)
    for action in ("run.resume", "run.answer"):
        assert authorize(subject, action, here).allowed is working


@pytest.mark.parametrize("action", sorted(ACTIONS - LICENCE_EXEMPT))
def test_unknown_licence_state_still_denies_every_other_action(action):
    """Q-209: الاستثناء لإيقاف الوكيل والتشغيل وحدهما؛ كل إجراء آخر فشل مغلق في الحالة المجهولة،
    للمستخدم ولفاعل النظام."""
    for subject in (_subject(*ALL_GRANTS, state=None), Subject.for_system(TENANT, None)):
        decision = authorize(subject, action, Resource("thing", TENANT, "r", "1.2"))
        assert not decision.allowed, (subject.system, action)
        assert decision.license_state in {"unknown", None}
        if decision.license_state is None:  # لا منحة: لا يعرف شيئاً عن الرخصة (Q-141)
            assert decision.reason == "لا منحة تغطي الإجراء في هذا النطاق"


@pytest.mark.parametrize("state", [*LicenseState, None])
def test_system_subject_holds_agent_suspend_in_every_licence_state(state):
    """Q-210: الإيقاف الآلي عند تعطيل المشرف بهوية النظام؛ إجراء أمان يملكه المدير أيضاً، ولا
    يمتد إلى غيره من إجراءات الوكلاء أو المستخدمين."""
    assert SYSTEM_SAFETY_ACTIONS == {"agent.suspend"} and not SYSTEM_SAFETY_ACTIONS & SYSTEM_ACTIONS
    assert "agent.suspend" in PERMISSIONS[Role.SYSTEM_ADMIN]
    system = Subject.for_system(TENANT, state)
    decision = authorize(system, "agent.suspend", Resource("agent", TENANT, "a"))
    assert decision.allowed and decision.reason == "system"
    assert not authorize(system, "agent.suspend", Resource("agent", OTHER_TENANT, "a")).allowed
    for other in ("agent.manage", "agent.register", "user.update", "user.role.revoke"):
        assert not authorize(system, other, Resource("agent", TENANT, "a")).allowed, other


# --- نطاق الإدارة (Q-180، Q-240؛ DS-02.R001؛ T-102a) ---


def test_department_scope_needs_a_canonical_unit_id():
    unit = str(uuid.uuid4())
    assert Scope(ScopeKind.DEPARTMENT, unit).id == unit
    for bad in ("", "S1.D1", unit.upper(), unit.replace("-", "")):
        with pytest.raises(ValueError, match="الإدارة"):
            Scope(ScopeKind.DEPARTMENT, bad)


def test_department_scope_covers_the_unit_and_its_descendants_only():
    unit, parent, other = (str(uuid.uuid4()) for _ in range(3))
    subject = Subject(uuid.uuid4(), TENANT, frozenset({Grant(Role.CRITERION_OWNER,
                      Scope(ScopeKind.DEPARTMENT, unit))}), LicenseState.ACTIVE)  # fmt: skip
    assert authorize(subject, "org.read", Resource("u", TENANT, unit_path=(unit,))).allowed
    child = Resource("u", TENANT, unit_path=(str(uuid.uuid4()), unit, parent))
    assert authorize(subject, "org.read", child).reason == "criterion_owner:department"
    for path in (None, (), (parent,), (other, parent)):
        assert not authorize(subject, "org.read", Resource("u", TENANT, unit_path=path)).allowed


# --- org.manage لمدير النظام ولمنحة إدارة بصلاحية الهيكل الصريحة (Q-298؛ T-101-cont3) ---


@pytest.mark.parametrize("role", list(Role))
def test_org_manage_needs_the_admin_or_an_explicit_department_permission(role):
    parent, unit, child, sibling = (str(uuid.uuid4()) for _ in range(4))
    scope = Scope(ScopeKind.DEPARTMENT, unit)
    plain, explicit = _subject(Grant(role, scope)), _subject(Grant(role, scope, True))

    def graph(*path):
        return Resource("org_graph", TENANT, unit_path=path or None)

    for path in ((unit, parent), (child, unit, parent)):
        assert authorize(explicit, "org.manage", graph(*path)).reason == f"{role}:department"
        # system_admin:department لا يُخزن (قيد القاعدة)، ودوره يملك الإجراء بذاته
        allowed = authorize(plain, "org.manage", graph(*path)).allowed
        assert allowed is (role is Role.SYSTEM_ADMIN)
    for path in ((), (parent,), (sibling, parent)):  # الجهة كلها، والأصل، والإدارة الأخت
        assert not authorize(explicit, "org.manage", graph(*path)).allowed
    for other in (TENANT_SCOPE, CRITERION):
        allowed = authorize(_subject(Grant(role, other)), "org.manage", graph(unit, parent)).allowed
        assert allowed is (role is Role.SYSTEM_ADMIN and other == TENANT_SCOPE), other
    assert {"org.manage"} == DEPARTMENT_ACTIONS
    assert [r for r in Role if "org.manage" in PERMISSIONS[r]] == [Role.SYSTEM_ADMIN]


@pytest.mark.parametrize("role", list(Role))
def test_the_structure_permission_adds_org_manage_and_nothing_else(role):
    """لا قراءة شخصية ولا اعتماد ولا منح أدوار: الفرق بين المنحتين إجراء واحد."""
    unit = str(uuid.uuid4())
    scope = Scope(ScopeKind.DEPARTMENT, unit)
    resource = Resource("thing", TENANT, "r", unit_path=(unit,))
    held = [
        {a for a in ACTIONS if authorize(_subject(Grant(role, scope, s)), a, resource).allowed}
        for s in (False, True)
    ]
    assert held[1] == held[0] | {"org.manage"}
    if role is not Role.SYSTEM_ADMIN:
        assert "org.manage" not in held[0]
        assert not held[1] & {"org.personal.read", "org.import", "user.role.assign"}


@pytest.mark.parametrize("scope", [TENANT_SCOPE, CRITERION])
def test_the_structure_permission_belongs_to_a_department_grant_only(scope):
    with pytest.raises(ValueError, match="إدارة محددة"):
        Grant(Role.REVIEWER, scope, manages_structure=True)
