"""الواجهة العامة لسياق policy: نقطة القرار ``authorize`` (S10) وأنواعها."""

from app.policy.authorize import (
    TENANT_SCOPE,
    Decision,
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

__all__ = [
    "TENANT_SCOPE",
    "Decision",
    "Grant",
    "PermissionDenied",
    "Resource",
    "Role",
    "Scope",
    "ScopeKind",
    "Subject",
    "authorize",
    "require",
]
