"""الواجهة العامة لسياق model_gateway (C9، T-009): ما تستورده السياقات الأخرى (الصياغة، وأداة G2).

مثال معالج صياغة (مهمة طويلة، Q-70):

    result = gateway.generate(
        "draft_subcriterion", messages, 2000, "internal", register,
        ctx=CallContext(tenant_id, agent_id=..., procedure_id=..., heartbeat=job.extend_lease),
    )
    if result.status == "drafting_pending":
        ...  # المسار الحتمي يستمر، ويُعاد إدراج الصياغة بعد result.retry_after
"""

from app.model_gateway.caps import (
    CapLimit,
    CapSource,
    EntitlementCapSource,
    TokenBudgetSource,
    TokenCapReached,
    UsageSource,
)
from app.model_gateway.gateway import ModelGateway
from app.model_gateway.guardrails import GuardrailRefused
from app.model_gateway.interface import (
    PENDING_MESSAGE,
    Attempt,
    CallContext,
    GatewayError,
    GenerationResult,
    InvalidRequest,
    LicenseStates,
    RoutingBlocked,
    SovereignApprovalSource,
    WorkLinks,
)
from app.model_gateway.routing import ChainEntry, RoutingConfig, RoutingConfigError, load_routing
from app.model_gateway.usage import LinkedCall, Unattributed, linked_calls, model_ran, unattributed

__all__ = [
    "PENDING_MESSAGE",
    "Attempt",
    "CallContext",
    "CapLimit",
    "CapSource",
    "EntitlementCapSource",
    "ChainEntry",
    "GatewayError",
    "GenerationResult",
    "GuardrailRefused",
    "InvalidRequest",
    "LicenseStates",
    "LinkedCall",
    "ModelGateway",
    "RoutingBlocked",
    "RoutingConfig",
    "RoutingConfigError",
    "SovereignApprovalSource",
    "TokenBudgetSource",
    "TokenCapReached",
    "Unattributed",
    "UsageSource",
    "linked_calls",
    "load_routing",
    "model_ran",
    "unattributed",
    "WorkLinks",
]
