"""T-006a: ``authorize`` (S10): مصفوفة الدور × الإجراء × النطاق × المستأجر كاملة، والرفض افتراضي."""

import itertools
import re
import uuid
from pathlib import Path

import pytest

from app.policy.authorize import (
    ACTIONS,
    PERMISSIONS,
    TENANT_SCOPE,
    Grant,
    PermissionDenied,
    Resource,
    Role,
    Scope,
    ScopeKind,
    Subject,
    authorize,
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
        "user.update", "user.invitation.issue",
        "settings.manage", "license.manage", "sso.provider.manage", "capability.read",
        "capability.manage",
    },
    Role.CRITERION_OWNER: {
        "criterion.read", "evidence.read", "evidence.link", "draft.request", "draft.approve",
    },
    Role.EVIDENCE_CONTRIBUTOR: {"criterion.read", "evidence.read", "evidence.submit"},
    Role.REVIEWER: {
        "criterion.read", "evidence.read", "evidence.approve", "evidence.reject",
        "draft.read", "draft.review",
    },
}  # fmt: skip


def _subject(*grants):
    return Subject(USER, TENANT, frozenset(grants))


def test_permission_table_matches_adr_003():
    assert {role: set(actions) for role, actions in PERMISSIONS.items()} == EXPECTED
    assert not PERMISSIONS[Role.SYSTEM_ADMIN] & {"evidence.approve", "draft.approve"}


@pytest.mark.parametrize(
    ("role", "action", "scope", "resource_criterion", "tenant"),
    list(
        itertools.product(
            Role,
            sorted(ACTIONS),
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
        and (scope == TENANT_SCOPE or resource_criterion == scope.id)
    )
    assert decision.allowed is expected, decision.reason


def test_no_grants_and_unknown_actions_are_denied():
    resource = Resource("user", TENANT)
    assert not authorize(_subject(), "user.read", resource).allowed
    admin = _subject(Grant(Role.SYSTEM_ADMIN))
    decision = authorize(admin, "user.delete_everything", resource)
    assert not decision.allowed and "غير معروف" in decision.reason


def test_separation_of_duties_blocks_deciding_on_own_evidence():
    reviewer = _subject(Grant(Role.REVIEWER))
    evidence = Resource("evidence", TENANT, "e1", "1.2")
    for action in ("evidence.approve", "evidence.reject"):
        assert not authorize(reviewer, action, evidence, {"submitted_by": USER}).allowed
        assert authorize(reviewer, action, evidence, {"submitted_by": uuid.uuid4()}).allowed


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
