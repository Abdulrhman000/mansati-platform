"""بوابة النماذج: ``generate`` بقواعد قبل الاستدعاء، والقاطع، والتدرج (C9، T-009e).

``generate(task_type, messages, max_tokens, data_classification, register, *, ctx)``:

0. **حاجز المدخلات (DS-11.R002):** عدد الرسائل ومجموع أحرفها ضمن الحدود، وإلا ``GuardrailRefused``
   بعد حدث ``model.guardrail_refused`` واحد (Q-93) لمستأجر ``ctx`` وفاعله: السياق إلزامي في كل
   استدعاء، فالمستأجر معروف قبل أي محول.
1. **الرخصة (C11، Q-57، Q-80):** ``authorize()`` بفاعل النظام لمستأجر السياق والإجراء
   ``model.generate`` (فئة ``TASK_START``)؛ ``expired`` و ``clock_rollback`` و ``invalid`` ←
   ``LicenseDenied`` قبل أي شيء (القراءة والتصدير لا تمر بالبوابة أصلاً).
2. **قواعد كل مدخل في ``fallback_chain`` (قبل أي اتصال):**
   - ``confidential`` و ``secret`` إلى ``local`` أو ``sovereign_private`` فقط (CLAUDE.md §3.7)؛
   - طلب يحمل نصاً من مكتبة المراجع ``confidential`` على الأقل أياً كان تصنيفه المعلن، ومثله
     ``probe`` (CR-005، ``effective_classification``)؛
   - ``sovereign_private`` لمحول اعتمده المستأجر صراحة في إعداداته (``sovereign_adapters``، Q-83)؛
   - الصياغة العربية (``register`` ممرَّر، أو ``arabic_drafting`` للنوع) إلى نموذج
     ``g2_certified`` فقط (P-09، DS-05.R007).
   منع التصنيف والاعتماد يُسجَّل ``blocked_by_classification``، ومنع G2 يُسجَّل ``blocked_by_g2``
   (Q-82)، كلٌّ صفاً واحداً لكل مدخل ممنوع مع حدث تدقيقه. لا مدخل صالح ←
   ``RoutingBlocked`` (منع سياسة، لا عطل؛ لا ينفع فيه الانتظار).
3. **السقوف:** المستأجر والإدارة والقدرة من الاستحقاق والباقة (C15، Q-85)؛ التجاوز ← سجل
   ``blocked_by_cap`` و ``TokenCapReached``.
4. **الاستدعاء بالترتيب:** محول قاطعه مفتوح يُتخطى؛ الفشل يُسجَّل ويُعد في قاطعه، ثم المدخل التالي.
   محول ``hosted_public`` يتلقى نسخة مخفاة البيانات الشخصية (``pii.py``، DS-11.R003)، والربط في
   الذاكرة لهذا الاستدعاء فقط؛ ``local`` و ``sovereign_private`` و ``mock`` تتلقى النص كما هو.
   **النص المولَّد يبقى بعناصره النائبة** (``[ID_1]``...): لا C9 ولا DS-11.R003 يطلب الاستعادة.
   حاجز المخرجات (الطول، وأي بيانات شخصية مكشوفة في رد ``hosted_public``) يسجل الاستدعاء ``error``
   برمز المخالفة ثم يرفع ``GuardrailRefused`` بلا انتقال إلى مدخل آخر.
5. **التدرج (A8، G-10، DS-10.R027):** فشل كل المدخلات ← ``drafting_pending`` برسالة إنسانية لا خطأ
   تقني، و ``retry_after`` أقرب موعد تجربة لقاطع. المسارات الحتمية لا تمر بالبوابة فتستمر.

النص المولَّد يُوسم ``llm_assisted`` ويمر بالمراجعة البشرية (CLAUDE.md §3.2). ``ctx.heartbeat``
(``JobContext.extend_lease`` في المعالجات، Q-70) يُستدعى قبل كل استدعاء خارجي.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Literal
from uuid import uuid4

from app.commercial.api import LicenseDecision, LicenseDenied
from app.identity.api import SovereignApprovals
from app.model_gateway.adapters import Adapter, Message, build_adapters
from app.model_gateway.breaker import BreakerBoard, BreakerSettings
from app.model_gateway.caps import (
    CapSource,
    EntitlementCapSource,
    TokenBudgetSource,
    TokenCapReached,
    check_caps,
)
from app.model_gateway.guardrails import (
    GuardrailRefused,
    GuardrailSettings,
    check_input,
    output_violation,
)
from app.model_gateway.interface import (
    CONFIDENTIAL,
    PENDING_MESSAGE,
    PRIVATE_CLASSES,
    Attempt,
    AttemptOutcome,
    CallContext,
    GenerationResult,
    InvalidRequest,
    LicenseStates,
    RoutingBlocked,
    SovereignApprovalSource,
    WorkLinks,
    effective_classification,
    validate_request,
)
from app.model_gateway.invocations import (
    Classification,
    Invocation,
    InvocationLog,
    PgInvocationLog,
    Status,
    prompt_fingerprint,
)
from app.model_gateway.pii import mask_messages
from app.model_gateway.routing import (
    ROUTING_PATH,
    AdapterClass,
    ChainEntry,
    ModelSpec,
    RoutingConfig,
    RoutingConfigError,
    TaskRoute,
    load_routing,
)
from app.model_gateway.transport import AdapterError
from app.policy.api import Resource, Subject, authorize
from app.shared.config import load_defaults
from app.shared.db import DbSettings


@dataclass(frozen=True)
class _Call:
    task_type: str
    route: TaskRoute
    messages: Sequence[Message]
    max_tokens: int
    classification: Classification
    ctx: CallContext


class ModelGateway:
    def __init__(
        self,
        routing: RoutingConfig,
        adapters: Mapping[str, Adapter],
        log: InvocationLog,
        licensing: LicenseStates,
        caps: CapSource,
        breakers: BreakerBoard,
        clock: Callable[[], datetime],
        monotonic: Callable[[], float] = time.monotonic,
        guardrails: GuardrailSettings | None = None,
        *,
        approvals: SovereignApprovalSource,
        links: WorkLinks | None = None,
    ) -> None:
        missing = sorted(set(routing.adapters) - set(adapters))
        if missing:
            raise RoutingConfigError(f"محولات بلا تنفيذ: {', '.join(missing)}")
        self.routing, self._adapters, self._log = routing, adapters, log
        self._license, self._caps, self._breakers = licensing, caps, breakers
        self._approvals, self._links = approvals, links
        self._clock, self._monotonic = clock, monotonic
        self._guardrails = guardrails or GuardrailSettings.from_defaults()

    @classmethod
    def from_env(
        cls,
        licensing: LicenseStates,
        budgets: TokenBudgetSource,
        env: Mapping[str, str] | None = None,
        routing_path: Path = ROUTING_PATH,
        *,
        links: WorkLinks | None = None,
    ) -> ModelGateway:
        """الإعداد من ``config/`` والبيئة؛ أي خطأ فيه يمنع البناء (فشل مغلق). السقوف من
        ``budgets`` (``CapabilityService``، Q-85)، والاعتماد السيادي من إعدادات المستأجر (Q-83)."""
        env = os.environ if env is None else env
        defaults = load_defaults()
        routing = load_routing(env.get("MANSATI_ENVIRONMENT", ""), routing_path)
        max_bytes = int(defaults["model_gateway.http.max_response_bytes"].value)

        def now() -> datetime:
            return datetime.now(UTC)

        db = DbSettings.from_env("app", env)
        return cls(
            routing,
            build_adapters(routing, max_response_bytes=max_bytes, env=env),
            PgInvocationLog(db),
            licensing,
            EntitlementCapSource.from_defaults(budgets, defaults),
            BreakerBoard(BreakerSettings.from_defaults(defaults), now),
            now,
            guardrails=GuardrailSettings.from_defaults(defaults),
            approvals=SovereignApprovals(db),
            links=links,
        )

    def generate(
        self,
        task_type: str,
        messages: Sequence[Message],
        max_tokens: int,
        data_classification: Classification,
        register: str | None,
        *,
        ctx: CallContext,
    ) -> GenerationResult:
        call = self._prepare(task_type, messages, max_tokens, data_classification, ctx)
        arabic = register is not None or call.route.arabic_drafting
        attempts: list[Attempt] = []
        eligible = [
            entry
            for entry in call.route.fallback_chain
            if self._permitted(call, entry, attempts, require_g2=arabic)
        ]
        if not eligible:
            raise RoutingBlocked("no_eligible_adapter", attempts)
        return self._run(call, eligible, attempts)

    def probe(
        self,
        entry: ChainEntry,
        messages: Sequence[Message],
        max_tokens: int,
        register: str,
        *,
        ctx: CallContext,
        task_type: str = "draft_subcriterion",
    ) -> GenerationResult:
        """استدعاء نموذج بعينه بلا سلسلة لأداة تقييم G2 (T-010): يتجاوز شرط ``g2_certified`` وحده
        لأنه ما يُقاس، بنص اختبار ``public`` فقط؛ الرخصة والاعتماد والسقف والقاطع والسجل كما هي.
        ``register`` السجل المقيَّم، يحمله المستدعي في الموجّه."""
        if entry not in self.routing.candidates():
            raise InvalidRequest("unknown_candidate")
        call = self._prepare(task_type, messages, max_tokens, "public", ctx)
        attempts: list[Attempt] = []
        if not self._permitted(call, entry, attempts, require_g2=False):
            raise RoutingBlocked("no_eligible_adapter", attempts)
        return self._run(call, [entry], attempts)

    def _prepare(
        self,
        task_type: str,
        messages: Sequence[Message],
        max_tokens: int,
        classification: Classification,
        ctx: CallContext,
    ) -> _Call:
        validate_request(messages, max_tokens, classification)
        classification = effective_classification(messages, classification)
        try:
            check_input(messages, self._guardrails)
        except GuardrailRefused as exc:
            self._log.refused(ctx.tenant_id, ctx.actor, exc.code, self._clock())
            raise
        try:
            route = self.routing.route(task_type)
        except RoutingConfigError:
            raise InvalidRequest("unknown_task_type") from None
        state = self._license.state_for(ctx.tenant_id)
        subject = Subject.for_system(ctx.tenant_id, state)
        decision = authorize(subject, "model.generate", Resource("model_invocation", ctx.tenant_id))
        if not decision.allowed:
            raise LicenseDenied(LicenseDecision(False, state, decision.reason))
        self._check_links(ctx)
        return _Call(task_type, route, messages, max_tokens, classification, ctx)

    def _check_links(self, ctx: CallContext) -> None:
        """وكيل بُني على مسار إجراء يُستدعى له بمعرّف الإجراء نفسه (T-205-link). البوابة تفحص ما مرره
        المستدعي قبل أي تكلفة، ولا تكمله: الصلة الناقصة رفض لا تخمين."""
        if ctx.agent_id is None:
            return
        if self._links is None:
            raise InvalidRequest("links_unavailable")
        built_on = self._links.procedure_of(ctx.tenant_id, ctx.agent_id)
        if built_on is not None and ctx.procedure_id != built_on:
            raise InvalidRequest("procedure_link_missing" if ctx.procedure_id is None
                                 else "procedure_link_mismatch")  # fmt: skip

    def _permitted(
        self, call: _Call, entry: ChainEntry, attempts: list[Attempt], *, require_g2: bool
    ) -> bool:
        spec = self.routing.adapters[entry.adapter]
        if call.classification in CONFIDENTIAL and spec.adapter_class not in PRIVATE_CLASSES:
            outcome: AttemptOutcome = "blocked_by_classification"
        elif (
            spec.adapter_class is AdapterClass.SOVEREIGN_PRIVATE
            and entry.adapter not in self._approvals.approved(call.ctx.tenant_id)
        ):
            outcome = "sovereign_not_approved"
        elif require_g2 and not self.routing.model(entry).g2_certified:
            outcome = "blocked_by_g2"
        else:
            return True
        attempts.append(Attempt(entry.adapter, entry.model, outcome))
        status: Status = (
            "blocked_by_g2" if outcome == "blocked_by_g2" else "blocked_by_classification"
        )
        self._record(call, entry, status, error_code=outcome)
        return False

    def _run(
        self, call: _Call, eligible: list[ChainEntry], attempts: list[Attempt]
    ) -> GenerationResult:
        ctx = call.ctx
        try:
            check_caps(
                self._caps,
                self._log,
                tenant_id=ctx.tenant_id,
                department_id=None if ctx.department_id is None else str(ctx.department_id),
                capability=ctx.capability,
                requested=call.max_tokens,
                now=self._clock(),
            )
        except TokenCapReached as exc:
            self._record(call, eligible[0], "blocked_by_cap", error_code=exc.cap.scope)
            raise
        masked: list[dict[str, str]] | None = None
        for entry in eligible:
            breaker = self._breakers.get(entry.adapter)
            if not breaker.allow():
                attempts.append(Attempt(entry.adapter, entry.model, "circuit_open"))
                continue
            messages: Sequence[Message] = call.messages
            if self._hosted(entry):
                if masked is None:  # ربط واحد للاستدعاء، في الذاكرة فقط
                    masked, _ = mask_messages(call.messages)
                messages = masked
            try:
                result = self._invoke(call, entry, messages, attempts)
            except GuardrailRefused:
                breaker.record_success()  # المحول رد سليماً؛ الرفض سياسة لا عطل
                raise
            except BaseException:
                breaker.release()
                raise
            if result is not None:
                breaker.record_success()
                return result
            breaker.record_failure()
        retry = [self._breakers.get(e.adapter).retry_at() for e in eligible]
        pending = [moment for moment in retry if moment is not None]
        return GenerationResult(
            status="drafting_pending",
            text=None,
            attempts=tuple(attempts),
            message=PENDING_MESSAGE,
            retry_after=min(pending) if pending else None,
        )

    def _hosted(self, entry: ChainEntry) -> bool:
        return self.routing.adapters[entry.adapter].adapter_class is AdapterClass.HOSTED_PUBLIC

    def _invoke(
        self,
        call: _Call,
        entry: ChainEntry,
        messages: Sequence[Message],
        attempts: list[Attempt],
    ) -> GenerationResult | None:
        model = self.routing.model(entry)
        if call.ctx.heartbeat is not None:
            call.ctx.heartbeat()
        started, tick = self._clock(), self._monotonic()
        try:
            completion = self._adapters[entry.adapter].complete(
                model,
                messages,
                call.max_tokens,
                call.route.reasoning_effort,
                call.route.timeout_seconds,
            )
        except AdapterError as exc:
            status: Literal["timeout", "error"] = "timeout" if exc.timeout else "error"
            attempts.append(Attempt(entry.adapter, entry.model, status, exc.code))
            self._record(call, entry, status, error_code=exc.code, started=started, tick=tick)
            return None
        cost = _cost(completion.input_tokens, completion.output_tokens, model)
        violation = output_violation(completion.text, self._guardrails, hosted=self._hosted(entry))
        invocation = self._record(
            call,
            entry,
            "success" if violation is None else "error",
            error_code=violation,
            started=started,
            tick=tick,
            tokens=(completion.input_tokens, completion.output_tokens),
            cost=cost,
        )
        if violation is not None:
            attempts.append(Attempt(entry.adapter, entry.model, "error", violation))
            raise GuardrailRefused(violation, attempts)
        attempts.append(Attempt(entry.adapter, entry.model, "success"))
        return GenerationResult(
            status="generated",
            text=completion.text,
            attempts=tuple(attempts),
            adapter=entry.adapter,
            model=entry.model,
            invocation_id=invocation.id,
            input_tokens=completion.input_tokens,
            output_tokens=completion.output_tokens,
            cost=cost,
        )

    def _record(
        self,
        call: _Call,
        entry: ChainEntry,
        status: Status,
        *,
        error_code: str | None = None,
        started: datetime | None = None,
        tick: float | None = None,
        tokens: tuple[int | None, int | None] = (None, None),
        cost: Decimal | None = None,
    ) -> Invocation:
        digest, chars = prompt_fingerprint(call.messages)
        finished = self._clock() if started is not None else None
        latency = None if tick is None else max(0, round((self._monotonic() - tick) * 1000))
        invocation = Invocation(
            id=uuid4(),
            tenant_id=call.ctx.tenant_id,
            task_type=call.task_type,
            adapter_name=entry.adapter,
            adapter_class=self.routing.adapters[entry.adapter].adapter_class,
            model=entry.model,
            data_classification=call.classification,
            reasoning_effort=call.route.reasoning_effort,
            max_tokens=call.max_tokens,
            status=status,
            started_at=started or self._clock(),
            department_id=call.ctx.department_id,
            capability=call.ctx.capability,
            prompt_sha256=digest,
            prompt_chars=chars,
            input_tokens=tokens[0],
            output_tokens=tokens[1],
            cost=cost,
            currency=self.routing.currency if cost is not None else None,
            latency_ms=latency,
            error_code=error_code,
            finished_at=finished,
            agent_id=call.ctx.agent_id,
            procedure_id=call.ctx.procedure_id,
        )
        self._log.record(invocation, call.ctx.actor)
        return invocation


_COST_STEP = Decimal("0.000001")


def _cost(input_tokens: int | None, output_tokens: int | None, model: ModelSpec) -> Decimal | None:
    """التكلفة من أسعار التوجيه لكل 1000 توكن؛ بلا توكنز معروفة ← ``None``."""
    if input_tokens is None and output_tokens is None:
        return None
    total = Decimal(input_tokens or 0) * model.input_cost_per_1k
    total += Decimal(output_tokens or 0) * model.output_cost_per_1k
    return (total / 1000).quantize(_COST_STEP)
