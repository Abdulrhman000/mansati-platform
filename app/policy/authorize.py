"""نقطة القرار ``authorize(subject, action, resource, context)`` (S10، C21؛ T-006a).

**القرار في OPA/Rego (T-018a؛ C21، DS-11.R010)** خلف التوقيع نفسه: هذا الملف يحمل الجداول (مصدرها
الوحيد؛ ``app/policy/bundle.py`` يولّد منها ``data.json`` للحزمة)، ويبني مدخل OPA، ويترجم رمز
القرار إلى ``Decision`` بالأسباب العربية. المنطق في ``app/policy/rego/mansati/*.rego``.
**فشل مغلق:** OPA غير متاح، أو مهلة، أو خطأ، أو نتيجة غير معرّفة، أو حزمة أو إصدار غير صالح ←
رفض بسبب داخلي مميز (``FAILURE_REASONS``) وسجل خطأ (``app/policy/opa.py``).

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

import logging
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any
from uuid import UUID

from app.commercial.api import LicenseState, Operation
from app.policy.opa import FAILURE_CODES, OpaEngine, OpaSettings, PolicyEngine, PolicyFailure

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


DENIAL_REASONS: Mapping[str, str] = {
    "cross_tenant": "المورد لمستأجر آخر",
    "separation_of_duties": "فصل المهام: من رفع الدليل لا يبتّ فيه",
    "no_grant": "لا منحة تغطي الإجراء في هذا النطاق",
}
# أسباب الرفض حين يتعذر القرار نفسه (فشل مغلق). الرمز بين القوسين للسجلات والدعم،
# و 403 يبقى "غير مصرح".
FAILURE_REASONS: Mapping[str, str] = {
    code: f"تعذّر قرار السياسة فرُفض الإجراء ({code})" for code in sorted(FAILURE_CODES)
}
_log = logging.getLogger("mansati.policy")
_engine: PolicyEngine | None = None


class PermissionDenied(PermissionError):
    def __init__(self, decision: Decision) -> None:
        super().__init__(decision.reason)
        self.decision = decision


def configure_engine(engine: PolicyEngine | None) -> None:
    """يضبط محرك القرار (الاختبارات تحقن بديلاً)؛ ``None`` يعيد OPA من البيئة عند أول قرار."""
    global _engine
    _engine = engine


def _current_engine() -> PolicyEngine:
    global _engine
    if _engine is None:
        _engine = OpaEngine(OpaSettings.from_env())
    return _engine


def authorize(
    subject: Subject,
    action: str,
    resource: Resource,
    context: Mapping[str, object] | None = None,
) -> Decision:
    """القرار من OPA (T-018a). أي تعذّر ← رفض بسبب داخلي مميز (``FAILURE_REASONS``)."""
    document = _input(subject, action, resource, context or {})
    try:
        return _decision(_current_engine().decide(document), action)
    except PolicyFailure as exc:
        code = exc.code
    except Exception:  # فشل مغلق: خلل غير متوقع في المحرك لا يصير قبولاً
        _log.exception("policy engine raised")
        code = "policy_error"
    _log.error("policy decision failed closed: %s (action=%s)", code, action)
    return Decision(False, FAILURE_REASONS[code])


def _input(
    subject: Subject, action: str, resource: Resource, context: Mapping[str, object]
) -> dict[str, Any]:
    """مدخل OPA. المنح بترتيب تكرار المجموعة نفسه، فالسبب يسمي المنحة نفسها التي كان يسميها
    القرار في Python. ``submitted_by`` يُرسل فقط إن كان UUID (غيره لا يساوي فاعلاً أبداً)."""
    submitted_by = context.get("submitted_by")
    return {
        "action": action,
        "subject": {
            "user_id": str(subject.user_id),
            "tenant_id": str(subject.tenant_id),
            "system": bool(subject.system),
            "license_state": None if subject.license_state is None else subject.license_state.value,
            "grants": [{"role": g.role.value,
                        "scope": {"kind": g.scope.kind.value, "id": g.scope.id}}
                       for g in subject.grants],
        },
        "resource": {"type": resource.type, "tenant_id": str(resource.tenant_id),
                     "id": resource.id, "criterion_id": resource.criterion_id},
        "context": {"submitted_by": str(submitted_by) if isinstance(submitted_by, UUID) else None},
    }  # fmt: skip


def _decision(result: Mapping[str, Any], action: str) -> Decision:
    """يترجم رمز OPA إلى ``Decision``. نتيجة لا تطابق الشكل المتوقع ← ``policy_error``."""
    code, allowed = result.get("code"), result.get("allowed")
    if code == "granted" and allowed is True and isinstance(result.get("granted"), str):
        return Decision(True, result["granted"])
    if allowed is not False:
        raise PolicyFailure("policy_error")
    if code == "unknown_action":
        return Decision(False, f"إجراء غير معروف: {action}")
    if code == "license" and isinstance(state := result.get("license_state"), str):
        return Decision(False, LICENSE_MESSAGES.get(state, state), state)
    if isinstance(code, str) and code in DENIAL_REASONS:
        return Decision(False, DENIAL_REASONS[code])
    raise PolicyFailure("policy_error")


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
