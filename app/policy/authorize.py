"""نقطة القرار ``authorize(subject, action, resource, context)`` (S10، C21؛ T-006a).

V1.0 الأولى: RBAC + النطاق في Python. T-018 ينقل القرار إلى OPA خلف هذا التوقيع نفسه دون تغييره.

القواعد (ADR-003 §4):
- الرفض افتراضي: إجراء غير معروف، أو لا منحة تغطيه ← رفض.
- لا عبور بين مستأجرين: ``resource.tenant_id`` يساوي ``subject.tenant_id``
  (طبقة فوق عزل RLS في القاعدة).
- الصلاحية = الدور × النطاق: منحة بنطاق المستأجر تغطي كل موارده،
  ومنحة بنطاق معيار تغطي موارد ذلك المعيار فقط.
- فصل المهام: من رفع الدليل لا يعتمده ولا يرفضه (``context["submitted_by"]``).
- **حالة الرخصة (C11، Q-59، Q-80، Q-71؛ T-014-cont):** لكل إجراء فئة عملية (``ACTION_OPERATIONS``)،
  ويُقبل فقط إن سمحت بها حالة رخصة مستأجر الفاعل (``ENFORCEMENT``): في ``expired`` و
  ``clock_rollback`` القراءة والتدقيق والتصدير وتجديد الرخصة (ومهام الاحتفاظ) وحدها، وفي ``invalid``
  تجديد الرخصة وحده. حالة غير معروفة (``Subject.license_state = None``) ← رفض (فشل مغلق).
  الحالة يملؤها ``identity.web.licensed_subject`` لكل طلب، والبوابة والعامل لفاعلهما النظامي.
- **فاعل النظام** (``Subject.for_system``): مكوّن لا مستخدم (البوابة، والعامل)، بلا منح؛ يملك
  ``SYSTEM_ACTIONS`` وحدها، ولا يملكها مستخدم.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from uuid import UUID

from app.commercial.api import ENFORCEMENT, LicenseState, Operation

SYSTEM_USER_ID = UUID(int=0)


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
    license_state: LicenseState | None = None
    """حالة رخصة المستأجر وقت الطلب (سمة بيئة، C11)؛ ``None`` = غير معروفة ← رفض كل إجراء."""
    system: bool = False

    @classmethod
    def for_system(cls, tenant_id: UUID, license_state: LicenseState | None) -> Subject:
        return cls(SYSTEM_USER_ID, tenant_id, frozenset(), license_state, system=True)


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
    license_state: str | None = None
    """حالة الرخصة إن كان الرفض بسببها (``unknown`` إن لم تُعرف)؛ ``None`` لغير ذلك."""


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
            "settings.read",
            "settings.manage",
            "sso.provider.read",
            "sso.provider.manage",
            "license.manage",
            "capability.read",
            "capability.manage",
            "agent.read",
            "agent.register",
            "agent.manage",
            "agent.supervisor.assign",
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
# إجراءات فاعل النظام وحده (Q-80، Q-71): الصياغة عبر البوابة، وتنفيذ المهام بفئتها، وتشغيل المحركات
# الحتمية وقراءة سجل القرار (C17، T-015): السياق المالك يصرّح للمستخدم بإجرائه ثم يشغّل المحرك.
# واستيراد الملفات وقراءتها (C19، T-016) كذلك: السياق المالك يصرّح للمستخدم ثم يستورد بفاعل النظام.
SYSTEM_ACTIONS = frozenset(
    {"model.generate", "job.run.read", "job.run.export", "job.run.retention", "job.run.other",
     "engine.run", "decision_record.read", "connector.import", "imported_file.read"}
)  # fmt: skip
ACTIONS = frozenset().union(*PERMISSIONS.values()) | SYSTEM_ACTIONS
SEPARATION_OF_DUTIES = frozenset({"evidence.approve", "evidence.reject"})

_R, _W = Operation.READ, Operation.WRITE
# فئة العملية لكل إجراء (C11): ما لا يغيّر حالة READ، والتغيير WRITE، والتجديد LICENSE_RENEW.
ACTION_OPERATIONS: Mapping[str, Operation] = {
    "user.read": _R, "user.create": _W, "user.role.assign": _W, "user.role.revoke": _W,
    "user.mfa.reset": _W, "user.invitation.issue": _W, "user.update": _W,
    "settings.read": _R, "settings.manage": _W,
    "sso.provider.read": _R, "sso.provider.manage": _W,
    "license.manage": Operation.LICENSE_RENEW,
    "capability.read": _R, "capability.manage": _W,
    "agent.read": _R, "agent.register": _W, "agent.manage": _W, "agent.supervisor.assign": _W,
    "criterion.read": _R, "evidence.read": _R, "draft.read": _R,
    "evidence.link": _W, "evidence.submit": _W, "evidence.approve": _W, "evidence.reject": _W,
    "draft.approve": _W, "draft.review": _W, "draft.request": Operation.TASK_START,
    "model.generate": Operation.TASK_START,
    "engine.run": Operation.TASK_START, "decision_record.read": _R,
    "connector.import": _W, "imported_file.read": _R,
    "job.run.read": _R, "job.run.export": Operation.EXPORT,
    "job.run.retention": Operation.RETENTION, "job.run.other": _W,
}  # fmt: skip
if set(ACTION_OPERATIONS) != ACTIONS:  # pragma: no cover - يكسر الاستيراد لا التشغيل
    raise RuntimeError("لكل إجراء فئة عملية واحدة في ACTION_OPERATIONS")

LICENSE_MESSAGES: Mapping[str, str] = {
    "expired": "انتهت الرخصة ومهلة السماح؛ المتاح القراءة والتدقيق والتصدير وتجديد الرخصة",
    "clock_rollback": "ساعة الخادم أقدم من آخر وقت مسجل؛ المتاح القراءة والتدقيق والتصدير حتى "
    "تصحيحها",
    "invalid": "لا رخصة صالحة لهذا المستأجر؛ المتاح تثبيت رخصة صالحة فقط",
    "unknown": "حالة الرخصة غير معروفة؛ رُفض الإجراء",
}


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
    if subject.system:
        granted = "system" if action in SYSTEM_ACTIONS else None
    else:
        granted = next(
            (f"{g.role}:{g.scope.kind}" for g in subject.grants
             if action in PERMISSIONS[g.role] and _covers(g.scope, resource)),
            None,
        )  # fmt: skip
    if granted is None:
        return Decision(False, "لا منحة تغطي الإجراء في هذا النطاق")
    return _licensed(subject.license_state, action) or Decision(True, granted)


def _licensed(state: LicenseState | None, action: str) -> Decision | None:
    """رفض بحالة الرخصة، أو ``None`` إن سمحت بفئة عملية الإجراء."""
    if state is None:
        return Decision(False, LICENSE_MESSAGES["unknown"], "unknown")
    if ACTION_OPERATIONS[action] in ENFORCEMENT[state]:
        return None
    return Decision(False, LICENSE_MESSAGES.get(state.value, state.value), state.value)


def denial_detail(decision: Decision) -> str | dict[str, str]:
    """تفاصيل 403: رفض الرخصة برمز ثابت ``license_<الحالة>`` ورسالة، وغيره "غير مصرح" وحده."""
    if decision.license_state is None:
        return "غير مصرح"
    return {"code": f"license_{decision.license_state}", "message": decision.reason}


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
