"""T-009e: بوابة النماذج بنقل وساعة وسجل محقونة، بلا شبكة ولا قاعدة (C9؛ DS-10.R002، DS-10.R009،
DS-10.R027، DS-10.R031، DS-11.R002، DS-11.R003، DS-05.R007)."""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from app.commercial.api import LicenseDenied, LicenseState
from app.model_gateway import gateway as gateway_module
from app.model_gateway.adapters import MockAdapter, OpenAICompatibleAdapter, Secret
from app.model_gateway.api import (
    PENDING_MESSAGE,
    Attempt,
    CallContext,
    ChainEntry,
    InvalidRequest,
    ModelGateway,
    RoutingBlocked,
    RoutingConfigError,
    TokenCapReached,
)
from app.model_gateway.breaker import BreakerBoard, BreakerSettings
from app.model_gateway.caps import ConfigCapSource
from app.model_gateway.routing import parse_routing
from app.model_gateway.transport import AdapterError, HttpTransport
from app.policy.authorize import LICENSE_MESSAGES
from app.shared.contracts import validate
from tests.unit.test_model_gateway_adapters import FakeOpener, ok_body
from tests.unit.test_model_gateway_routing import TENANT, document

KEY = "sk-test-gateway-key-0123456789-not-real"  # noqa: S105 - قيمة اختبار
T0 = datetime(2026, 6, 1, tzinfo=UTC)
OTHER_TENANT = uuid.uuid4()
HR, IT, OPS = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
MSGS = [{"role": "system", "content": "أنت كاتب"}, {"role": "user", "content": "اكتب فقرة"}]


class Clock:
    def __init__(self) -> None:
        self.now = T0

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


class MemoryLog:
    """سجل في الذاكرة يتحقق من العقد كما ``PgInvocationLog``."""

    def __init__(self) -> None:
        self.records, self.actors, self.refusals = [], [], []

    def record(self, invocation, actor) -> None:
        validate("model-invocation", invocation.to_contract())
        self.records.append(invocation)
        self.actors.append(actor)

    def used(self, tenant_id, scope, scope_id, since) -> int:
        total = 0
        for r in self.records:
            if r.tenant_id != tenant_id or r.started_at < since:
                continue
            if scope == "department" and str(r.department_id) != scope_id:
                continue
            if scope == "capability" and r.capability != scope_id:
                continue
            total += (r.input_tokens or 0) + (r.output_tokens or 0)
        return total

    def refused(self, tenant_id, actor, code, now) -> None:
        self.refusals.append((tenant_id, actor, code, now))


class License:
    """``state_for`` كـ ``LicenseService``؛ القرار نفسه من ``authorize()`` في البوابة (Q-80)."""

    def __init__(self, state: LicenseState = LicenseState.ACTIVE) -> None:
        self.state, self.calls = state, []

    def state_for(self, tenant_id) -> LicenseState:
        self.calls.append(tenant_id)
        return self.state


class Approvals:
    """إعدادات المستأجر (Q-83): المحولات السيادية التي اعتمدها كل مستأجر."""

    def __init__(self, approved=None) -> None:
        self.by_tenant = {TENANT: frozenset({"sov"})} if approved is None else approved

    def approved(self, tenant_id) -> frozenset[str]:
        return self.by_tenant.get(tenant_id, frozenset())


class Links:
    """الإجراء الذي بُني عليه الوكيل كما في سجل المصنع (T-205-link)."""

    def __init__(self, procedure) -> None:
        self.procedure, self.asked = procedure, []

    def procedure_of(self, tenant_id, agent_id):
        self.asked.append((tenant_id, agent_id))
        return self.procedure


class Scripted:
    """نقل يرد بقائمة مبرمجة: بايتات رد، أو ``AdapterError``."""

    def __init__(self, *responses) -> None:
        self.responses, self.calls = list(responses), []

    def post_json(self, url, body, headers, timeout):
        self.calls.append({"url": url, "body": body, "headers": dict(headers), "timeout": timeout})
        response = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(response, Exception):
            raise response
        return json.loads(response)


def routing(**task_overrides):
    doc = document()
    doc["adapters"]["pub"]["models"]["p1"]["g2_certified"] = True
    doc["adapters"]["sov"]["models"]["s1"]["g2_certified"] = True
    doc["task_types"]["draft_subcriterion"].update(task_overrides)
    return parse_routing(doc, "development")


CHAIN_PUB_LOCAL = [{"adapter": "pub", "model": "p1"}, {"adapter": "local", "model": "m1"}]


class Harness:
    def __init__(
        self, config=None, *, license_state=LicenseState.ACTIVE, caps=None, approvals=None,
        **transports,
    ):  # fmt: skip
        self.config = config or routing(fallback_chain=CHAIN_PUB_LOCAL)
        self.clock, self.log, self.license = Clock(), MemoryLog(), License(license_state)
        self.approvals = approvals or Approvals()
        self.transports = {
            name: transports.get(name, Scripted(ok_body(f"من {name}")))
            for name in ("local", "sov", "pub")
        }
        adapters = {
            name: OpenAICompatibleAdapter(
                self.config.adapters[name], self.transports[name], Secret(KEY)
            )
            for name in self.transports
        }
        adapters["mock"] = MockAdapter(self.config.adapters["mock"])
        self.breakers = BreakerBoard(
            BreakerSettings(2, timedelta(seconds=60), timedelta(seconds=30)), self.clock
        )
        self.gateway = ModelGateway(
            self.config,
            adapters,
            self.log,
            self.license,
            caps or ConfigCapSource(timedelta(hours=24), 10_000, 10_000, 10_000),
            self.breakers,
            self.clock,
            monotonic=lambda: 0.0,
            approvals=self.approvals,
        )

    def generate(self, classification="internal", register="executive_staff", **ctx):
        ctx.setdefault("tenant_id", TENANT)
        return self.gateway.generate(
            "draft_subcriterion", MSGS, 100, classification, register, ctx=CallContext(**ctx)
        )

    def calls(self, name):
        return len(self.transports[name].calls)


# --- التوجيه حسب التصنيف ---


@pytest.mark.parametrize("classification", ["public", "internal"])
def test_non_confidential_follows_chain_order(classification):
    h = Harness()
    result = h.generate(classification)
    assert result.status == "generated" and result.adapter == "pub"
    assert result.text == "من pub" and result.llm_assisted
    assert h.calls("local") == 0
    assert [r.status for r in h.log.records] == ["success"]


@pytest.mark.parametrize("classification", ["confidential", "secret"])
def test_confidential_never_reaches_hosted_public(classification):
    h = Harness()
    result = h.generate(classification)
    assert result.adapter == "local"
    assert h.calls("pub") == 0
    blocked, success = h.log.records
    assert (blocked.adapter_name, blocked.status) == ("pub", "blocked_by_classification")
    assert blocked.error_code == "blocked_by_classification"
    assert success.status == "success" and success.data_classification == classification
    assert [a.outcome for a in result.attempts] == ["blocked_by_classification", "success"]


def test_the_link_is_what_the_caller_knows_on_every_record():
    """T-205-cost: يُكتب على النجاح والمنع معاً، ومن لا يعرف لا يُخمَّن له."""
    h, links = Harness(), {"agent_id": uuid.uuid4(), "procedure_id": uuid.uuid4()}
    h.gateway._links = Links(links["procedure_id"])
    h.generate("confidential", **links)
    assert [(r.agent_id, r.procedure_id) for r in h.log.records] == [tuple(links.values())] * 2
    h.generate(department_id=uuid.uuid4())
    assert (h.log.records[-1].agent_id, h.log.records[-1].procedure_id) == (None, None)


def test_reason_names_certification_only_when_it_is_the_last_block():
    g2 = Attempt("local", "m1", "blocked_by_g2")
    hosted = Attempt("pub", "p1", "blocked_by_classification")
    assert RoutingBlocked("no_eligible_adapter", [hosted, g2]).reason == "model_not_certified"
    assert RoutingBlocked("no_eligible_adapter", [hosted]).reason == "no_eligible_adapter"
    assert RoutingBlocked("other", [g2]).reason == "other"


def test_confidential_with_only_hosted_is_blocked_without_any_call():
    h = Harness(routing(fallback_chain=[{"adapter": "pub", "model": "p1"}]))
    with pytest.raises(RoutingBlocked) as err:
        h.generate("secret")
    assert err.value.code == "no_eligible_adapter"
    assert h.calls("pub") == 0
    assert [r.status for r in h.log.records] == ["blocked_by_classification"]


def test_confidential_is_refused_on_mock_too():
    h = Harness(routing(fallback_chain=[{"adapter": "mock", "model": "echo"}]))
    with pytest.raises(RoutingBlocked):
        h.generate("confidential", register=None)


def test_sovereign_private_only_for_approved_tenant():
    chain = [{"adapter": "sov", "model": "s1"}, {"adapter": "local", "model": "m1"}]
    h = Harness(routing(fallback_chain=chain))
    assert h.generate("confidential").adapter == "sov"
    result = h.generate("confidential", tenant_id=OTHER_TENANT)
    assert result.adapter == "local"
    blocked = h.log.records[1]
    assert (blocked.tenant_id, blocked.status) == (OTHER_TENANT, "blocked_by_classification")
    assert blocked.error_code == "sovereign_not_approved"
    assert result.attempts[0].outcome == "sovereign_not_approved"
    assert h.calls("sov") == 1


# --- G2 (P-09) ---


def test_arabic_drafting_never_routes_to_uncertified_model():
    config = routing(fallback_chain=[{"adapter": "sov", "model": "s1"}, *CHAIN_PUB_LOCAL])
    config = replace(
        config,
        adapters=config.adapters
        | {
            "sov": replace(
                config.adapters["sov"],
                models={"s1": replace(config.adapters["sov"].models["s1"], g2_certified=False)},
            )
        },
    )
    h = Harness(config)
    result = h.generate()
    assert result.adapter == "pub"
    assert h.calls("sov") == 0
    assert result.attempts[0].outcome == "blocked_by_g2"
    blocked, success = h.log.records  # Q-82: صف blocked_by_g2 واحد للمدخل الممنوع
    assert (blocked.adapter_name, blocked.status, blocked.error_code) == (
        "sov",
        "blocked_by_g2",
        "blocked_by_g2",
    )
    assert (blocked.input_tokens, blocked.finished_at) == (None, None)
    assert (success.adapter_name, success.status) == ("pub", "success")


def test_all_uncertified_blocks_arabic_drafting():
    h = Harness(routing(fallback_chain=[{"adapter": "mock", "model": "echo"}]))
    with pytest.raises(RoutingBlocked) as err:
        h.generate()
    assert [a.outcome for a in err.value.attempts] == ["blocked_by_g2"]
    assert [(r.adapter_name, r.status) for r in h.log.records] == [("mock", "blocked_by_g2")]
    assert [a.id for a in h.log.actors] == ["model_gateway"]


def test_g2_applies_to_arabic_task_type_even_without_register():
    h = Harness(routing(fallback_chain=[{"adapter": "mock", "model": "echo"}]))
    with pytest.raises(RoutingBlocked):
        h.generate(register=None)


def test_non_arabic_task_without_register_may_use_uncertified_model():
    h = Harness(
        routing(fallback_chain=[{"adapter": "mock", "model": "echo"}], arabic_drafting=False)
    )
    assert h.generate(register=None).adapter == "mock"
    with pytest.raises(RoutingBlocked):
        h.generate(register="customer")


# --- السقوف ---


def test_token_cap_rejects_before_any_call():
    h = Harness(caps=ConfigCapSource(timedelta(hours=24), 150, 10_000, 10_000))
    h.generate()  # 7 + 3 = 10 توكن
    with pytest.raises(TokenCapReached) as err:
        h.gateway.generate(
            "draft_subcriterion", MSGS, 141, "internal", None, ctx=CallContext(TENANT)
        )
    assert err.value.cap.scope == "tenant" and err.value.used == 10
    assert h.calls("pub") == 1
    blocked = h.log.records[-1]
    assert (blocked.status, blocked.error_code, blocked.adapter_name) == (
        "blocked_by_cap",
        "tenant",
        "pub",
    )


def test_department_and_capability_caps():
    h = Harness(caps=ConfigCapSource(timedelta(hours=24), 10_000, 105, 115))
    h.generate(department_id=HR, capability="drafting")
    with pytest.raises(TokenCapReached) as err:
        h.generate(department_id=HR, capability="drafting")
    assert err.value.cap.scope == "department"
    assert h.generate(department_id=IT, capability="drafting").status == "generated"
    with pytest.raises(TokenCapReached) as err:
        h.generate(department_id=OPS, capability="drafting")
    assert err.value.cap.scope == "capability"


# --- القاطع والتدرج ---


def test_fallback_to_next_adapter_on_failure():
    h = Harness(pub=Scripted(AdapterError("http_503")))
    result = h.generate()
    assert result.adapter == "local"
    assert [(r.adapter_name, r.status, r.error_code) for r in h.log.records] == [
        ("pub", "error", "http_503"),
        ("local", "success", None),
    ]


def test_all_failing_degrades_to_deterministic_mode():
    h = Harness(
        pub=Scripted(AdapterError("unavailable")),
        local=Scripted(AdapterError("timeout", timeout=True)),
    )
    result = h.generate()
    assert result.status == "drafting_pending" and result.text is None
    assert result.message == PENDING_MESSAGE and not result.llm_assisted
    assert "500" not in result.message and "Error" not in result.message
    assert [r.status for r in h.log.records] == ["error", "timeout"]
    assert result.retry_after is None  # فشل واحد لكل محول، والعتبة 2


def test_breaker_opens_then_half_opens_then_closes():
    pub = Scripted(AdapterError("http_502"), AdapterError("http_502"), ok_body("عاد"))
    h = Harness(pub=pub)
    h.generate()
    h.generate()  # فشلان ← القاطع مفتوح
    result = h.generate()
    assert result.adapter == "local"
    assert result.attempts[0].outcome == "circuit_open"
    assert h.calls("pub") == 2
    h.clock.advance(30)  # نصف مفتوح: محاولة تجريبية واحدة
    result = h.generate()
    assert result.adapter == "pub" and result.text == "عاد"
    assert h.breakers.get("pub").state == "closed"


def test_half_open_trial_failure_reopens():
    h = Harness(pub=Scripted(AdapterError("http_502")))
    h.generate()
    h.generate()
    h.clock.advance(30)
    h.generate()
    assert h.calls("pub") == 3
    assert h.breakers.get("pub").state == "open"


def test_all_breakers_open_gives_pending_with_retry_after():
    h = Harness(pub=Scripted(AdapterError("x")), local=Scripted(AdapterError("y")))
    h.generate()
    h.generate()
    h.clock.advance(5)
    result = h.generate()
    assert [a.outcome for a in result.attempts] == ["circuit_open", "circuit_open"]
    assert result.status == "drafting_pending"
    assert result.retry_after == T0 + timedelta(seconds=30)
    assert len(h.log.records) == 4  # القاطع المفتوح لا يسجل استدعاءً لم يقع


# --- النقل الحقيقي بفاتح محقون: المهلة، والحجم، والتحويل ---


def http_transport(opener, cap=10_000):
    return HttpTransport(max_response_bytes=cap, opener=opener)


@pytest.mark.parametrize(
    ("opener", "status", "code"),
    [
        (FakeOpener(error=TimeoutError()), "timeout", "timeout"),
        (FakeOpener(b"{" + b" " * 20_000 + b"}"), "error", "response_too_large"),
    ],
)
def test_transport_failures_are_recorded_and_fall_back(opener, status, code):
    h = Harness(pub=http_transport(opener))
    result = h.generate()
    assert result.adapter == "local"
    first = h.log.records[0]
    assert (first.status, first.error_code) == (status, code)
    assert opener.requests[0][1] == 30  # مهلة النوع من التوجيه


def test_redirect_is_refused_end_to_end():
    import io
    import urllib.error
    from email.message import Message

    redirect = urllib.error.HTTPError("https://x", 302, "Found", Message(), io.BytesIO(b""))
    h = Harness(pub=http_transport(FakeOpener(error=redirect)))
    h.generate()
    assert h.log.records[0].error_code == "redirect_refused"


# --- الرخصة ---


@pytest.mark.parametrize(
    "state", [LicenseState.EXPIRED, LicenseState.CLOCK_ROLLBACK, LicenseState.INVALID]
)
def test_no_generation_without_a_valid_license(state):
    h = Harness(license_state=state)
    with pytest.raises(LicenseDenied):
        h.generate()
    assert h.calls("pub") == h.calls("local") == 0
    assert h.log.records == []
    assert h.license.calls == [TENANT]


@pytest.mark.parametrize(
    "state", [LicenseState.EXPIRED, LicenseState.CLOCK_ROLLBACK, LicenseState.INVALID]
)
def test_licence_refusal_is_the_authorize_decision_for_the_system_subject(state, monkeypatch):
    """Q-80: البوابة لا تفحص الرخصة بنفسها؛ تسأل authorize() بإجراء model.generate."""
    seen = []
    real = gateway_module.authorize

    def spy(subject, action, resource, context=None):
        seen.append((subject.system, subject.license_state, action, resource.tenant_id))
        return real(subject, action, resource, context)

    monkeypatch.setattr(gateway_module, "authorize", spy)
    with pytest.raises(LicenseDenied) as exc:
        Harness(license_state=state).generate()
    assert seen == [(True, state, "model.generate", TENANT)]
    assert exc.value.decision.state is state
    assert exc.value.decision.reason == LICENSE_MESSAGES[state.value]


def test_sovereign_approval_is_per_adapter_and_read_per_call():
    chain = [{"adapter": "sov", "model": "s1"}, {"adapter": "local", "model": "m1"}]
    approvals = Approvals({TENANT: frozenset({"another-sov"})})
    h = Harness(routing(fallback_chain=chain), approvals=approvals)
    assert h.generate("confidential").adapter == "local"  # اعتماد محول آخر لا يكفي
    approvals.by_tenant[TENANT] = frozenset({"sov"})
    assert h.generate("confidential").adapter == "sov"  # يسري الاعتماد فوراً
    approvals.by_tenant[TENANT] = frozenset()
    assert h.generate("confidential").attempts[0].outcome == "sovereign_not_approved"


def test_grace_still_generates():
    assert Harness(license_state=LicenseState.GRACE).generate().status == "generated"


# --- الأسرار والسجل ---


def test_secrets_and_prompt_text_never_logged_or_recorded(caplog):
    caplog.set_level(logging.DEBUG)
    h = Harness(pub=Scripted(AdapterError("http_401")))
    result = h.generate("internal")
    assert h.transports["local"].calls[0]["headers"]["Authorization"] == f"Bearer {KEY}"
    surfaces = [caplog.text, repr(result), repr(h.gateway._adapters)]
    for record in h.log.records:
        surfaces += [repr(record), json.dumps(record.to_contract())]
        surfaces.append(json.dumps(record.audit_details()))
    blob = "\n".join(surfaces)
    assert KEY not in blob
    assert "اكتب فقرة" not in blob.replace(result.text or "", "")


def test_records_carry_fingerprint_tokens_cost_and_context():
    h = Harness()
    result = h.generate(department_id=HR, capability="drafting")
    record = h.log.records[0]
    assert len(record.prompt_sha256) == 64
    assert record.prompt_chars == len("أنت كاتب") + len("اكتب فقرة")
    assert (record.input_tokens, record.output_tokens) == (7, 3)
    assert record.cost == Decimal("0.006000") == result.cost  # 3 × 2 / 1000
    assert record.currency == "USD" and record.reasoning_effort == "high"
    assert (record.department_id, record.capability) == (HR, "drafting")
    assert record.latency_ms == 0 and record.finished_at == T0
    assert h.log.actors[0].id == "model_gateway"
    validate("model-invocation", record.to_contract())


def test_reasoning_effort_and_timeout_follow_route():
    h = Harness()
    h.generate()
    call = h.transports["pub"].calls[0]
    assert call["timeout"] == 30
    assert "reasoning_effort" not in call["body"]  # p1 لا يصرّح بدعمه


def test_cost_is_none_without_usage():
    h = Harness(pub=Scripted(json.dumps({"choices": [{"message": {"content": "x"}}]}).encode()))
    result = h.generate()
    assert result.cost is None and h.log.records[0].currency is None


def test_heartbeat_runs_before_each_external_call():
    beats = []
    h = Harness(pub=Scripted(AdapterError("x")))
    h.generate(heartbeat=lambda: beats.append(h.calls("pub") + h.calls("local")))
    assert beats == [0, 1]


def test_heartbeat_lease_lost_stops_the_call():
    class LeaseLost(Exception):
        pass

    def lost():
        raise LeaseLost

    h = Harness()
    with pytest.raises(LeaseLost):
        h.generate(heartbeat=lost)
    assert h.calls("pub") == 0


# --- الطلب ---


@pytest.mark.parametrize(
    ("kwargs", "code"),
    [
        ({"data_classification": "top_secret"}, "unknown_classification"),
        ({"max_tokens": 0}, "invalid_max_tokens"),
        ({"max_tokens": True}, "invalid_max_tokens"),
        ({"messages": []}, "empty_messages"),
        ({"messages": [{"role": "tool", "content": "x"}]}, "invalid_message"),
        ({"messages": [{"role": "user", "content": 5}]}, "invalid_message"),
        ({"messages": [{"role": "user", "content": "x", "name": "y"}]}, "invalid_message"),
        ({"task_type": "summarize"}, "unknown_task_type"),
    ],
)
def test_invalid_requests_are_rejected_before_license_and_calls(kwargs, code):
    h = Harness()
    args = {
        "task_type": "draft_subcriterion",
        "messages": MSGS,
        "max_tokens": 10,
        "data_classification": "internal",
        "register": None,
    } | kwargs
    with pytest.raises(InvalidRequest) as err:
        h.gateway.generate(**args, ctx=CallContext(TENANT))
    assert err.value.code == code
    assert h.license.calls == [] and h.log.records == []


def test_gateway_requires_an_adapter_for_every_routed_name():
    h = Harness()
    with pytest.raises(RoutingConfigError):
        ModelGateway(h.config, {}, h.log, h.license, None, h.breakers, h.clock,
                     approvals=h.approvals)  # fmt: skip


# --- أداة G2 (T-010) ---


def test_probe_measures_an_uncertified_model_with_public_text():
    h = Harness(routing(fallback_chain=[{"adapter": "mock", "model": "echo"}]))
    result = h.gateway.probe(ChainEntry("mock", "echo"), MSGS, 50, "top_leadership",
                             ctx=CallContext(TENANT))  # fmt: skip
    assert result.status == "generated" and result.adapter == "mock"
    assert h.log.records[0].data_classification == "public"


def test_probe_keeps_approval_license_and_known_candidates():
    h = Harness()
    with pytest.raises(InvalidRequest):
        h.gateway.probe(ChainEntry("pub", "nope"), MSGS, 50, "customer", ctx=CallContext(TENANT))
    with pytest.raises(RoutingBlocked):
        h.gateway.probe(
            ChainEntry("sov", "s1"), MSGS, 50, "customer", ctx=CallContext(OTHER_TENANT)
        )
    h.license.state = LicenseState.EXPIRED
    with pytest.raises(LicenseDenied):
        h.gateway.probe(ChainEntry("pub", "p1"), MSGS, 50, "customer", ctx=CallContext(TENANT))


# --- البناء من الإعداد ---


def test_from_env_builds_from_config_and_fails_closed(tmp_path):
    import yaml

    path = tmp_path / "routing.yaml"
    doc = document()
    path.write_text(yaml.safe_dump(doc), encoding="utf-8")
    env = {
        "MANSATI_ENVIRONMENT": "development",
        "MANSATI_MODEL_SOV_KEY": KEY,
        "MANSATI_DB_HOST": "db",
        "MANSATI_DB_PORT": "5432",
        "MANSATI_DB_NAME": "mansati",
        "MANSATI_DB_APP_USER": "app",
        "MANSATI_DB_APP_PASSWORD": "x",
        "MANSATI_DB_CONNECT_TIMEOUT_SECONDS": "5",
    }
    del doc["adapters"]["pub"]
    doc["task_types"]["draft_subcriterion"]["fallback_chain"] = [
        {"adapter": "mock", "model": "echo"}
    ]
    path.write_text(yaml.safe_dump(doc), encoding="utf-8")
    budgets = FixedBudgets()
    gateway = ModelGateway.from_env(License(), budgets, env, path)
    assert set(gateway.routing.adapters) == {"local", "sov", "mock"}
    assert gateway._clock().tzinfo is UTC
    caps = gateway._caps.limits(TENANT, None, "x.cap", gateway._clock())  # سقوف الاستحقاق (Q-85)
    assert [(c.scope, c.limit) for c in caps] == [("tenant", 7), ("capability", 3)]
    assert budgets.asked == [(TENANT, None, "x.cap")]
    with pytest.raises(RoutingConfigError):
        ModelGateway.from_env(License(), budgets, env | {"MANSATI_ENVIRONMENT": "production"}, path)


class FixedBudgets:
    def __init__(self):
        self.asked = []

    def token_budgets(self, tenant_id, department_id, capability):
        self.asked.append((tenant_id, department_id, capability))
        return [("tenant", str(tenant_id), 7), ("capability", capability, 3)]
