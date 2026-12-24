"""واجهة البوابة: السياق والنتيجة والأخطاء والتحقق من الطلب (C9، T-009e؛ DS-10.R027، DS-10.R031).

``GenerationResult.status``:
- ``generated``: نص من نموذج، يُوسم ``llm_assisted`` ويمر بالمراجعة البشرية (CLAUDE.md §3.2)؛
- ``drafting_pending``: تعذر كل محول (عطل أو قاطع مفتوح)، فالرسالة ``PENDING_MESSAGE`` للمستخدم
  بدل خطأ تقني، و ``retry_after`` أقرب موعد يُعاد فيه (A8، G-10).
  المسارات الحتمية لا تمر بالبوابة فتستمر.

الرفض بسبب لا يصلحه الانتظار يُرفع استثناءً: ``InvalidRequest`` و ``RoutingBlocked`` و
``TokenCapReached`` (``caps.py``) و ``GuardrailRefused`` (``guardrails.py``) و ``LicenseDenied``
(``app.commercial.api``، بقرار ``authorize()`` لفاعل النظام، Q-80).
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Literal, Protocol, get_args
from uuid import UUID

from app.audit.api import Actor
from app.commercial.api import LicenseState
from app.model_gateway.adapters import Message
from app.model_gateway.invocations import Classification
from app.model_gateway.routing import AdapterClass
from app.shared.library_text import carries

SYSTEM_ACTOR = Actor(type="system", id="model_gateway")
CONFIDENTIAL = frozenset({"confidential", "secret"})
PRIVATE_CLASSES = frozenset({AdapterClass.LOCAL, AdapterClass.SOVEREIGN_PRIVATE})
ROLES = frozenset({"system", "user", "assistant"})
PENDING_MESSAGE = (
    "الصياغة معلقة مؤقتاً لأن خدمة النماذج غير متاحة الآن. الحساب والتصدير والتدقيق تعمل كالمعتاد، "
    "وتُستأنف الصياغة عند عودة الخدمة."
)


class LicenseStates(Protocol):
    """``LicenseService.state_for`` من ``app.commercial.api``: حالة الرخصة لـ ``authorize()``."""

    def state_for(self, tenant_id: UUID) -> LicenseState: ...


class SovereignApprovalSource(Protocol):
    """``SovereignApprovals.approved`` من ``app.identity.api`` (إعدادات المستأجر، Q-83)."""

    def approved(self, tenant_id: UUID) -> frozenset[str]: ...


class WorkLinks(Protocol):
    """``AgentProcedures`` من ``app.studio.api``: الإجراء الذي بُني الوكيل على مساره المعتمد."""

    def procedure_of(self, tenant_id: UUID, agent_id: UUID) -> UUID | None: ...


class GatewayError(Exception):
    """رفض من البوابة برمز ثابت."""

    def __init__(self, code: str, attempts: Sequence[Attempt] = ()) -> None:
        super().__init__(code)
        self.code, self.attempts = code, tuple(attempts)

    @property
    def reason(self) -> str:
        """الرمز الذي يُعرض ويُدقَّق: ``model_not_certified`` بدل ``no_eligible_adapter`` حين يكون في
        السلسلة نموذج لم يمنعه إلا شرط G2. المنع نفسه لا يتغير."""
        if self.code == "no_eligible_adapter" and any(
            a.outcome == "blocked_by_g2" for a in self.attempts
        ):
            return "model_not_certified"
        return self.code


class InvalidRequest(GatewayError):
    """طلب لا يطابق الواجهة (لا يُسجَّل؛ خطأ مبرمج)."""


class RoutingBlocked(GatewayError):
    """كل مدخلات السلسلة ممنوعة بالسياسة (التصنيف أو الاعتماد أو G2)."""


@dataclass(frozen=True)
class CallContext:
    tenant_id: UUID
    department_id: UUID | None = None  # uuid كما في model-invocation 1.1.0
    capability: str | None = None
    actor: Actor = SYSTEM_ACTOR
    heartbeat: Callable[[], object] | None = field(default=None, compare=False)
    agent_id: UUID | None = None
    """الوكيل أو الإجراء الذي يُستدعى النموذج لأجله، حين يعرفه المستدعي وحده (Q-332). كل موضع في
    ``app`` يذكر الحقلين صراحة ولو بـ ``None`` (اختبار ``test_model_links``)."""
    procedure_id: UUID | None = None


AttemptOutcome = Literal[
    "success",
    "error",
    "timeout",
    "blocked_by_classification",
    "sovereign_not_approved",
    "blocked_by_g2",
    "circuit_open",
]


@dataclass(frozen=True)
class Attempt:
    adapter: str
    model: str
    outcome: AttemptOutcome
    error_code: str | None = None


@dataclass(frozen=True)
class GenerationResult:
    status: Literal["generated", "drafting_pending"]
    text: str | None
    attempts: tuple[Attempt, ...]
    adapter: str | None = None
    model: str | None = None
    invocation_id: UUID | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    cost: Decimal | None = None
    message: str | None = None
    retry_after: datetime | None = None

    @property
    def llm_assisted(self) -> bool:
        """نص احتمالي يمر بالمراجعة البشرية (CLAUDE.md §3.2)."""
        return self.status == "generated"


def effective_classification(
    messages: Sequence[Message], declared: Classification
) -> Classification:
    """تصنيف الطلب: المعلن، ولا يقل عن ``confidential`` إن حملت أي رسالة نصاً من مكتبة المراجع
    (CR-005 البند 5، T-120). يُرفع هنا ولا يُخفض، فلا يصل النص إلى ``hosted_public`` ولو أعلنه
    المستدعي ``public``."""
    if declared in CONFIDENTIAL or not any(carries(m["content"]) for m in messages):
        return declared
    return "confidential"


def validate_request(messages: Sequence[Message], max_tokens: int, classification: str) -> None:
    if classification not in get_args(Classification):
        raise InvalidRequest("unknown_classification")
    if isinstance(max_tokens, bool) or not isinstance(max_tokens, int) or max_tokens < 1:
        raise InvalidRequest("invalid_max_tokens")
    if not messages:
        raise InvalidRequest("empty_messages")
    for message in messages:
        if set(message) != {"role", "content"} or message["role"] not in ROLES:
            raise InvalidRequest("invalid_message")
        if not isinstance(message["content"], str):
            raise InvalidRequest("invalid_message")
