"""مرجع التكافؤ لـ T-018a و T-018e: قرار Python كما كان قبل OPA، ومحرك مرآة له للاختبارات بلا OPA.

- ``legacy_capability_decision`` و ``legacy_quota_decision`` (T-018e): نص ``capability_decision`` و
  ``quota_decision`` قبل نقلهما إلى Rego حرفياً (T-014b)، حَكَم تكافؤ C15.

- ``legacy_authorize``: نص ``authorize()`` قبل T-018 حرفياً (T-006a و T-014-cont)، على الكائنات.
  هو الحَكَم في اختبارات التكافؤ: قرار Rego يساويه في كل خلية من المصفوفة.
- ``ReferenceEngine``: المنطق نفسه على مدخل OPA (لا على الكائنات)، يُرجع نتيجة بشكل نتيجة Rego.
  ``tests/conftest.py`` يحقنه افتراضياً، فتجري الاختبارات بلا OPA (الـ CI الحالي بلا خدمة OPA)؛
  ومع ``MANSATI_TEST_POLICY_ENGINE=opa`` تجري الحزمة كلها على OPA حقيقي.
"""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from typing import Any

from app.commercial.api import ENFORCEMENT, LicenseState, Operation
from app.policy import authorize as az
from app.policy.authorize import Decision, Resource, Scope, ScopeKind, Subject
from app.policy.bundle import BUNDLE_REVISION
from app.policy.capability.catalog import Tier, TierCatalog
from app.policy.capability.entitlement import (
    CONNECTOR_PREFIX,
    QUOTA_KINDS,
    TRIGGERS,
    Entitlements,
    ThresholdRule,
    Trigger,
    _tier_limit,
)
from app.policy.capability.entitlement import (
    Decision as CapabilityDecision,
)


def _covers(scope: Scope, resource: Resource, action: str) -> bool:
    if action in az.PROJECT_ROLES:  # T-420، لا من النص قبل OPA: العضوية مكان النطاق
        return resource.project_role in az.PROJECT_ROLES[action]
    if action in az.ANY_SCOPE_ACTIONS:  # T-117، لا من النص قبل OPA
        return True
    if scope.kind is ScopeKind.TENANT:
        return True
    if scope.kind is ScopeKind.DEPARTMENT:  # Q-180 (T-102a)، لا من النص قبل OPA
        return resource.unit_path is not None and scope.id in resource.unit_path
    return resource.criterion_id is not None and scope.id == resource.criterion_id


def _holds(role: az.Role, kind: ScopeKind, action: str, structure: bool) -> bool:
    """الدور يملك الإجراء، أو منحة نطاق الإدارة بصلاحية الهيكل الصريحة (Q-298، T-101-cont3)."""
    return action in az.PERMISSIONS[role] or (
        structure and kind is ScopeKind.DEPARTMENT and action in az.DEPARTMENT_ACTIONS
    )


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
        return Decision(False, "فصل المهام: من رفع الدليل أو كتب المسودة لا يبتّ فيه")
    if subject.system:  # SYSTEM_SAFETY_ACTIONS من Q-210 (T-028)، لا من النص قبل OPA
        held = az.SYSTEM_ACTIONS | az.SYSTEM_SAFETY_ACTIONS
        granted = "system" if action in held else None
    else:
        granted = next(
            (f"{g.role}:{g.scope.kind}" for g in subject.grants
             if _holds(g.role, g.scope.kind, action, g.manages_structure)
             and _covers(g.scope, resource, action)),
            None,
        )  # fmt: skip
    if granted is None:
        return Decision(False, "لا منحة تغطي الإجراء في هذا النطاق")
    return _licensed(subject.license_state, action) or Decision(True, granted)


def _licensed(state: LicenseState | None, action: str) -> Decision | None:
    if action in az.LICENCE_EXEMPT:
        return None  # الاستثناء من Q-165 و Q-209 (T-026a، T-028)، لا من النص قبل OPA
    if state is None:
        return Decision(False, az.LICENSE_MESSAGES["unknown"], "unknown")
    if az.ACTION_OPERATIONS[action] in ENFORCEMENT[state]:
        return None
    return Decision(False, az.LICENSE_MESSAGES.get(state.value, state.value), state.value)


# --- C15 قبل T-018e (حرفياً، بأسماء legacy_*) ---


def _upgrade(catalog: TierCatalog, current: Tier | None, fits: Any) -> str | None:
    rank = -1 if current is None else current.rank
    return next((t.tier for t in catalog.ordered() if t.rank > rank and fits(t)), None)


def legacy_capability_decision(
    ent: Entitlements,
    catalog: TierCatalog,
    name: str,
    trigger: Trigger = "on_demand",
    signal: tuple[str, Decimal] | None = None,
) -> CapabilityDecision:
    if ent.problem is not None or ent.tier is None:
        return CapabilityDecision(False, ent.problem or "license_invalid")
    if Operation.TASK_START.value not in ent.operations:
        return CapabilityDecision(False, f"license_{ent.license_state}")
    if name.startswith(CONNECTOR_PREFIX):
        connector = name.removeprefix(CONNECTOR_PREFIX)
        if connector in ent.tier.connectors:
            return CapabilityDecision(True, "allowed")
        upgrade = _upgrade(catalog, ent.tier, lambda t: connector in t.connectors)
        return CapabilityDecision(False, "outside_tier", upgrade)
    if name in ent.outside_tier:
        upgrade = _upgrade(catalog, ent.tier, lambda t: t.feature(name) is not None)
        return CapabilityDecision(False, "outside_tier", upgrade)
    capability = ent.capabilities.get(name)
    if capability is None:
        return CapabilityDecision(False, "not_entitled")
    pack = name.split(".", 1)[0]
    if pack in catalog.packs() and pack not in ent.packs:
        return CapabilityDecision(False, "pack_not_enabled")
    if not capability.enabled:
        return CapabilityDecision(False, "disabled")
    if capability.activation not in capability.activations:
        return CapabilityDecision(False, "activation_outside_tier")
    if trigger not in TRIGGERS[capability.activation]:
        return CapabilityDecision(False, "activation_mode")
    if trigger == "threshold":
        rule = capability.threshold
        if rule is None or signal is None or not _fires(rule, signal):
            return CapabilityDecision(False, "threshold_not_crossed")
    return CapabilityDecision(True, "allowed", limit=capability.monthly_token_cap)


def _fires(rule: ThresholdRule, signal: tuple[str, Decimal]) -> bool:
    return signal[0] == rule.metric and rule.crossed(signal[1])


def legacy_threshold_activations(
    ent: Entitlements, catalog: TierCatalog, observations: Mapping[str, Decimal]
) -> list[str]:
    """القدرات التي تطلقها القراءات الآن (G-04): نمط ``threshold`` وعبرت قراءة مقياسها العتبة."""
    fired = []
    for name, capability in sorted(ent.capabilities.items()):
        rule = capability.threshold
        if capability.activation != "threshold" or rule is None or rule.metric not in observations:
            continue
        signal = (rule.metric, observations[rule.metric])
        if legacy_capability_decision(ent, catalog, name, "threshold", signal).allowed:
            fired.append(name)
    return fired


def legacy_quota_decision(
    ent: Entitlements, catalog: TierCatalog, kind: str, amount: int, used: int
) -> CapabilityDecision:
    if kind not in QUOTA_KINDS:
        raise ValueError(f"نوع حصة غير معروف: {kind}")
    if amount < 0 or used < 0:
        raise ValueError("الكمية والمستهلك لا يكونان سالبين")
    if ent.problem is not None:
        return CapabilityDecision(False, ent.problem)
    if Operation.WRITE.value not in ent.operations:
        return CapabilityDecision(False, f"license_{ent.license_state}")
    limit = ent.quotas[kind]
    if limit is None or used + amount <= limit:
        return CapabilityDecision(True, "allowed", limit=limit)

    def fits(tier: Tier) -> bool:
        bound = _tier_limit(tier, kind)
        return bound is None or used + amount <= bound

    return CapabilityDecision(False, "quota_exceeded", _upgrade(catalog, ent.tier, fits), limit)


class ReferenceEngine:
    """مرآة ``authz.rego`` في Python على مدخل OPA؛ تقرأ جداول ``authorize.py`` وقت الاستدعاء."""

    revision = BUNDLE_REVISION

    def decide(self, document: Mapping[str, Any], query: str = "authz") -> Mapping[str, Any]:
        if query == "capability":
            return {**_EMPTY, **_capability(document), "revision": self.revision}
        if query == "quota":
            return {**_EMPTY, **_quota(document), "revision": self.revision}
        if query == "attribution":
            return {**_attribution(document), "revision": self.revision}
        if query == "promotion":
            reason = _promotion(document)
            return {"allowed": reason == "allowed", "reason": reason, "revision": self.revision}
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
        if action in az.LICENCE_EXEMPT:  # Q-165 و Q-209: أي حالة، ومنها المجهولة
            return {"allowed": True, "code": "granted", "granted": granted}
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
            held = az.SYSTEM_ACTIONS | az.SYSTEM_SAFETY_ACTIONS
            return "system" if action in held else None
        for grant in subject["grants"]:
            scope = grant["scope"]
            path = resource.get("unit_path")
            covers = (
                scope["kind"] == "tenant" or action in az.ANY_SCOPE_ACTIONS
                or (scope["kind"] == "criterion" and resource["criterion_id"] is not None
                    and scope["id"] == resource["criterion_id"])
                or (scope["kind"] == "department" and isinstance(path, list)
                    and scope["id"] in path)
            )  # fmt: skip
            if action in az.PROJECT_ROLES:  # T-420
                covers = resource.get("project_role") in az.PROJECT_ROLES[action]
            structure = grant.get("manages_structure") is True
            role, kind = az.Role(grant["role"]), ScopeKind(scope["kind"])
            if _holds(role, kind, action, structure) and covers:
                return f"{grant['role']}:{scope['kind']}"
        return None


# --- مرآة capability.rego و quota.rego على المدخل (T-018e) ---

_EMPTY = {"upgrade_tier": None, "limit": None}


def _upgrade_in(doc: Mapping[str, Any], rank: int, candidates: set[str]) -> str | None:
    return next((t["tier"] for t in doc["catalog"]["tiers"]
                 if t["rank"] > rank and t["tier"] in candidates), None)  # fmt: skip


def _outside(doc: Mapping[str, Any], rank: int, fits: set[str]) -> dict[str, Any]:
    upgrade = _upgrade_in(doc, rank, fits)
    return {"allowed": False, "reason": "outside_tier", "upgrade_tier": upgrade}


def _capability(doc: Mapping[str, Any]) -> dict[str, Any]:
    ent, name, tiers = doc["entitlement"], doc["name"], doc["catalog"]["tiers"]
    if ent["problem"] is not None or ent["tier"] is None:
        return {"allowed": False, "reason": ent["problem"] or "license_invalid"}
    if "task_start" not in ent["operations"]:
        return {"allowed": False, "reason": f"license_{ent['license_state']}"}
    rank = ent["tier"]["rank"]
    if name.startswith(CONNECTOR_PREFIX):
        connector = name.removeprefix(CONNECTOR_PREFIX)
        if connector in ent["tier"]["connectors"]:
            return {"allowed": True, "reason": "allowed"}
        fits = {t["tier"] for t in tiers if connector in t["connectors"]}
        return _outside(doc, rank, fits)
    if ent["outside_tier"]:
        fits = {t["tier"] for t in tiers if name in t["features"]}
        return _outside(doc, rank, fits)
    cap = ent["capability"]
    if cap is None:
        return {"allowed": False, "reason": "not_entitled"}
    pack = name.split(".", 1)[0]
    if pack in doc["catalog"]["packs"] and pack not in ent["packs"]:
        return {"allowed": False, "reason": "pack_not_enabled"}
    if cap["enabled"] is not True:
        return {"allowed": False, "reason": "disabled"}
    if cap["activation"] not in cap["activations"]:
        return {"allowed": False, "reason": "activation_outside_tier"}
    if doc["trigger"] not in TRIGGERS.get(cap["activation"], ()):
        return {"allowed": False, "reason": "activation_mode"}
    if doc["trigger"] == "threshold":
        rule, signal = cap["threshold"], doc["signal"]
        crossed = {"above": 1, "below": -1}
        if (rule is None or signal is None or signal["metric"] != rule["metric"]
                or signal["cmp"] != crossed[rule["direction"]]):  # fmt: skip
            return {"allowed": False, "reason": "threshold_not_crossed"}
    return {"allowed": True, "reason": "allowed", "limit": cap["monthly_token_cap"]}


def _attribution(doc: Mapping[str, Any]) -> dict[str, Any]:
    """مرآة ``attribution.rego`` (T-205)."""
    claimed, counted = doc["claim"]["operations"], doc["counted"]
    taken = {c["key"] for c in claimed for k in counted
             if k["key"] == c["key"] and k["from"] <= c["to"] and c["from"] <= k["to"]}  # fmt: skip
    if not claimed or any(not o["key"] or o["from"] > o["to"] for o in [*claimed, *counted]):
        return {"allowed": False, "reason": "attribution_malformed", "operations": []}
    if taken:
        return {"allowed": False, "reason": "double_count", "operations": sorted(taken)}
    gaps = [sum(s["shares"]) - s["saving"] for s in doc["claim"]["splits"]]
    if any(g != 0 for g in gaps):
        reason = "shares_exceed_saving" if max(gaps) > 0 else "shares_incomplete"
        return {"allowed": False, "reason": reason, "operations": []}
    return {"allowed": True, "reason": "allowed", "operations": []}


def _promotion(doc: Mapping[str, Any]) -> str:
    """مرآة ``promotion.rego`` (T-208): أول شرط ناقص."""
    approved = doc["approvals"]
    pair = {approved.get("supervisor"), approved.get("management")} - {None, ""}
    apply = doc["stage"] == "apply"
    steps = {"L0": "L1", "L1": "L2", "L2": "L3", "L3": "L4"}
    checks = [
        (not (doc["stage"] in ("request", "apply") and doc["threshold"] > 0 and doc["requester"]),
         "promotion_malformed"),
        (steps.get(doc["from"]) != doc["to"], "not_one_step"),
        (doc["score"] is None, "score_not_measured"),
        (not (doc["latest"] and doc["fresh"]), "score_not_current"),
        ((doc["score"] or 0) < doc["threshold"], "score_below_threshold"),
        (not doc["dry_run"], "dry_run_missing"),
        (doc["open_notice"], "notice_open"),
        (doc["to"] in ("L3", "L4") and not doc["delegation"], "delegation_missing"),
        (apply and not (approved.get("supervisor") and approved.get("management")),
         "approval_missing"),
        (apply and (len(pair) != 2 or doc["requester"] in pair), "approvers_not_separate"),
    ]  # fmt: skip
    return next((code for failed, code in checks if failed), "allowed")


def _quota(doc: Mapping[str, Any]) -> dict[str, Any]:
    ent, kind = doc["entitlement"], doc["kind"]
    if ent["problem"] is not None:
        return {"allowed": False, "reason": ent["problem"]}
    if "write" not in ent["operations"]:
        return {"allowed": False, "reason": f"license_{ent['license_state']}"}
    requested, limit = doc["used"] + doc["amount"], ent["quotas"][kind]
    if limit is None or requested <= limit:
        return {"allowed": True, "reason": "allowed", "limit": limit}
    fits = {t["tier"] for t in doc["catalog"]["tiers"]
            if (b := t["limits"].get(kind, 0)) is None or requested <= b}  # fmt: skip
    rank = -1 if ent["tier"] is None else ent["tier"]["rank"]
    upgrade = _upgrade_in(doc, rank, fits)
    return {"allowed": False, "reason": "quota_exceeded", "upgrade_tier": upgrade, "limit": limit}
