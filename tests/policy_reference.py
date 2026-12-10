"""مرجع التكافؤ لـ T-018a: قرار Python كما كان قبل OPA، ومحرك مرآة له للاختبارات بلا OPA.

- ``legacy_authorize``: نص ``authorize()`` قبل T-018 حرفياً (T-006a و T-014-cont)، على الكائنات.
  هو الحَكَم في اختبارات التكافؤ: قرار Rego يساويه في كل خلية من المصفوفة.
- ``ReferenceEngine``: المنطق نفسه على مدخل OPA (لا على الكائنات)، يُرجع نتيجة بشكل نتيجة Rego.
  ``tests/conftest.py`` يحقنه افتراضياً، فتجري الاختبارات بلا OPA (الـ CI الحالي بلا خدمة OPA)؛
  ومع ``MANSATI_TEST_POLICY_ENGINE=opa`` تجري الحزمة كلها على OPA حقيقي.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from app.commercial.api import ENFORCEMENT, LicenseState
from app.policy import authorize as az
from app.policy.authorize import Decision, Resource, Scope, ScopeKind, Subject
from app.policy.bundle import BUNDLE_REVISION


def _covers(scope: Scope, resource: Resource) -> bool:
    if scope.kind is ScopeKind.TENANT:
        return True
    return resource.criterion_id is not None and scope.id == resource.criterion_id


def legacy_authorize(
    subject: Subject,
    action: str,
    resource: Resource,
    context: Mapping[str, object] | None = None,
) -> Decision:
    if action not in az.ACTIONS:
        return Decision(False, f"إجراء غير معروف: {action}")
    if resource.tenant_id != subject.tenant_id:
        return Decision(False, "المورد لمستأجر آخر")
    context = context or {}
    if action in az.SEPARATION_OF_DUTIES and context.get("submitted_by") == subject.user_id:
        return Decision(False, "فصل المهام: من رفع الدليل لا يبتّ فيه")
    if subject.system:
        granted = "system" if action in az.SYSTEM_ACTIONS else None
    else:
        granted = next(
            (f"{g.role}:{g.scope.kind}" for g in subject.grants
             if action in az.PERMISSIONS[g.role] and _covers(g.scope, resource)),
            None,
        )  # fmt: skip
    if granted is None:
        return Decision(False, "لا منحة تغطي الإجراء في هذا النطاق")
    return _licensed(subject.license_state, action) or Decision(True, granted)


def _licensed(state: LicenseState | None, action: str) -> Decision | None:
    if state is None:
        return Decision(False, az.LICENSE_MESSAGES["unknown"], "unknown")
    if az.ACTION_OPERATIONS[action] in ENFORCEMENT[state]:
        return None
    return Decision(False, az.LICENSE_MESSAGES.get(state.value, state.value), state.value)


class ReferenceEngine:
    """مرآة ``authz.rego`` في Python على مدخل OPA؛ تقرأ جداول ``authorize.py`` وقت الاستدعاء."""

    revision = BUNDLE_REVISION

    def decide(self, document: Mapping[str, Any]) -> Mapping[str, Any]:
        return {**self._decision(document), "revision": self.revision}

    def _decision(self, doc: Mapping[str, Any]) -> dict[str, Any]:
        action, subject, resource = doc["action"], doc["subject"], doc["resource"]
        if action not in az.ACTIONS:
            return {"allowed": False, "code": "unknown_action"}
        if resource["tenant_id"] != subject["tenant_id"]:
            return {"allowed": False, "code": "cross_tenant"}
        submitted_by = doc["context"]["submitted_by"]
        if action in az.SEPARATION_OF_DUTIES and submitted_by == subject["user_id"]:
            return {"allowed": False, "code": "separation_of_duties"}
        granted = self._granted(action, subject, resource)
        if granted is None:
            return {"allowed": False, "code": "no_grant"}
        state = subject["license_state"]
        if state is None:
            return {"allowed": False, "code": "license", "license_state": "unknown"}
        if az.ACTION_OPERATIONS[action] not in ENFORCEMENT[LicenseState(state)]:
            return {"allowed": False, "code": "license", "license_state": state}
        return {"allowed": True, "code": "granted", "granted": granted}

    @staticmethod
    def _granted(
        action: str, subject: Mapping[str, Any], resource: Mapping[str, Any]
    ) -> str | None:
        if subject["system"]:
            return "system" if action in az.SYSTEM_ACTIONS else None
        for grant in subject["grants"]:
            scope = grant["scope"]
            covers = scope["kind"] == "tenant" or (
                resource["criterion_id"] is not None and scope["id"] == resource["criterion_id"]
            )
            if action in az.PERMISSIONS[az.Role(grant["role"])] and covers:
                return f"{grant['role']}:{scope['kind']}"
        return None
