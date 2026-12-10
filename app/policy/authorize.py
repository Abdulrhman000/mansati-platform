"""نقطة القرار ``authorize(subject, action, resource, context)`` (S10، C21؛ T-006a).

V1.0 الأولى: RBAC + النطاق في Python. T-018 ينقل القرار إلى OPA خلف هذا التوقيع نفسه دون تغييره.

القواعد (ADR-003 §4):
- الرفض افتراضي: إجراء غير معروف، أو لا منحة تغطيه ← رفض.
- لا عبور بين مستأجرين: ``resource.tenant_id`` يساوي ``subject.tenant_id``
  (طبقة فوق عزل RLS في القاعدة).
- الصلاحية = الدور × النطاق: منحة بنطاق المستأجر تغطي كل موارده،
  ومنحة بنطاق معيار تغطي موارد ذلك المعيار فقط.
- فصل المهام: من رفع الدليل لا يعتمده ولا يرفضه (``context["submitted_by"]``).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from uuid import UUID


class Role(StrEnum):
    SYSTEM_ADMIN = "system_admin"
    CRITERION_OWNER = "criterion_owner"
    EVIDENCE_CONTRIBUTOR = "evidence_contributor"
    REVIEWER = "reviewer"


class ScopeKind(StrEnum):
    TENANT = "tenant"
    CRITERION = "criterion"


@dataclass(frozen=True)
class Scope:
    kind: ScopeKind
    id: str = ""

    def __post_init__(self) -> None:
        if (self.kind is ScopeKind.TENANT) != (self.id == ""):
            raise ValueError("نطاق المستأجر بلا معرّف، ونطاق المعيار بمعرّف إلزاماً")


TENANT_SCOPE = Scope(ScopeKind.TENANT)


@dataclass(frozen=True)
class Grant:
    role: Role
    scope: Scope = TENANT_SCOPE


@dataclass(frozen=True)
class Subject:
    user_id: UUID
    tenant_id: UUID
    grants: frozenset[Grant] = field(default_factory=frozenset)


@dataclass(frozen=True)
class Resource:
    type: str
    tenant_id: UUID
    id: str | None = None
    criterion_id: str | None = None
    """المعيار الذي ينتمي إليه المورد، إن وُجد؛ به تُطابق منح نطاق المعيار."""


@dataclass(frozen=True)
class Decision:
    allowed: bool
    reason: str


# مصفوفة الدور × الإجراء (ADR-003 §4). الإجراءات غير المذكورة هنا غير معروفة فتُرفض.
PERMISSIONS: Mapping[Role, frozenset[str]] = {
    Role.SYSTEM_ADMIN: frozenset(
        {
            "user.read",
            "user.create",
            "user.role.assign",
            "user.role.revoke",
            "user.mfa.reset",
            "user.invitation.issue",
            "user.update",
            "settings.manage",
            "sso.provider.manage",
            "license.manage",
            "capability.read",
            "capability.manage",
        }
    ),
    Role.CRITERION_OWNER: frozenset(
        {"criterion.read", "evidence.read", "evidence.link", "draft.request", "draft.approve"}
    ),
    Role.EVIDENCE_CONTRIBUTOR: frozenset({"criterion.read", "evidence.read", "evidence.submit"}),
    Role.REVIEWER: frozenset(
        {
            "criterion.read",
            "evidence.read",
            "evidence.approve",
            "evidence.reject",
            "draft.read",
            "draft.review",
        }
    ),
}
ACTIONS = frozenset().union(*PERMISSIONS.values())
SEPARATION_OF_DUTIES = frozenset({"evidence.approve", "evidence.reject"})


class PermissionDenied(PermissionError):
    def __init__(self, decision: Decision) -> None:
        super().__init__(decision.reason)
        self.decision = decision


def _covers(scope: Scope, resource: Resource) -> bool:
    if scope.kind is ScopeKind.TENANT:
        return True
    return resource.criterion_id is not None and scope.id == resource.criterion_id


def authorize(
    subject: Subject,
    action: str,
    resource: Resource,
    context: Mapping[str, object] | None = None,
) -> Decision:
    if action not in ACTIONS:
        return Decision(False, f"إجراء غير معروف: {action}")
    if resource.tenant_id != subject.tenant_id:
        return Decision(False, "المورد لمستأجر آخر")
    context = context or {}
    if action in SEPARATION_OF_DUTIES and context.get("submitted_by") == subject.user_id:
        return Decision(False, "فصل المهام: من رفع الدليل لا يبتّ فيه")
    for grant in subject.grants:
        if action in PERMISSIONS[grant.role] and _covers(grant.scope, resource):
            return Decision(True, f"{grant.role}:{grant.scope.kind}")
    return Decision(False, "لا منحة تغطي الإجراء في هذا النطاق")


def require(
    subject: Subject,
    action: str,
    resource: Resource,
    context: Mapping[str, object] | None = None,
) -> None:
    """مثل ``authorize`` لكنه يرفع ``PermissionDenied`` عند الرفض."""
    decision = authorize(subject, action, resource, context)
    if not decision.allowed:
        raise PermissionDenied(decision)
