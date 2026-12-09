"""T-025d: الإخفاء قبل ``hosted_public`` وحواجز المدخلات والمخرجات داخل البوابة (C9؛ DS-11.R002،
DS-11.R003). معيار T-025: لا يصل محولاً مستضافاً رقم هوية أو IBAN بنصه."""

from __future__ import annotations

import json
import logging
import uuid
from dataclasses import replace

import pytest

from app.audit.api import Actor
from app.model_gateway.api import CallContext, GatewayError, GuardrailRefused
from app.model_gateway.breaker import BreakerState
from app.model_gateway.guardrails import GuardrailSettings
from app.model_gateway.interface import SYSTEM_ACTOR
from app.model_gateway.invocations import OUTPUT_GUARDRAIL_CODES, audit_action
from app.model_gateway.transport import AdapterError
from tests.unit.test_model_gateway import OTHER_TENANT, TENANT, Harness, Scripted, routing
from tests.unit.test_model_gateway_adapters import ok_body
from tests.unit.test_model_gateway_pii import SA_IBAN, SA_ID, UAE_ID

ID_ARABIC = SA_ID.translate(str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩"))
PII = [SA_ID, ID_ARABIC, SA_IBAN, UAE_ID, "+966 50 123 4567", "ali@gov.example.sa"]
MESSAGES = [
    {"role": "system", "content": f"ملف الموظف {SA_ID} وبريده ali@gov.example.sa"},
    {
        "role": "user",
        "content": f"اكتب عن {ID_ARABIC} وحسابه {SA_IBAN} وهويته {UAE_ID} وجواله +966 50 123 4567",
    },
]
MASKED = [
    {"role": "system", "content": "ملف الموظف [ID_1] وبريده [EMAIL_1]"},
    {"role": "user", "content": "اكتب عن [ID_1] وحسابه [IBAN_1] وهويته [ID_2] وجواله [PHONE_1]"},
]
SOV_FIRST = [{"adapter": "sov", "model": "s1"}, {"adapter": "local", "model": "m1"}]


def run(h: Harness, messages=MESSAGES, classification="internal", **ctx):
    ctx.setdefault("tenant_id", TENANT)
    return h.gateway.generate(
        "draft_subcriterion",
        messages,
        100,
        classification,
        "executive_staff",
        ctx=CallContext(**ctx),
    )


def sent(h: Harness, name: str, index: int = 0):
    return h.transports[name].calls[index]["body"]["messages"]


def test_hosted_public_receives_only_masked_text():
    h = Harness()
    result = run(h)
    assert result.adapter == "pub"
    assert sent(h, "pub") == MASKED
    body = json.dumps(h.transports["pub"].calls[0]["body"], ensure_ascii=False)
    for value in PII:
        assert value not in body


def test_local_and_sovereign_receive_the_text_unmasked():
    h = Harness(routing(fallback_chain=SOV_FIRST), sov=Scripted(AdapterError("unavailable")))
    assert run(h).adapter == "local"
    assert sent(h, "sov") == MESSAGES
    assert sent(h, "local") == MESSAGES


def test_fallback_after_hosted_failure_sends_original_text_to_local():
    h = Harness(pub=Scripted(AdapterError("unavailable")))
    assert run(h).adapter == "local"
    assert sent(h, "pub") == MASKED
    assert sent(h, "local") == MESSAGES


def test_confidential_never_masks_because_hosted_is_never_called():
    h = Harness()
    assert run(h, classification="confidential").adapter == "local"
    assert h.calls("pub") == 0
    assert sent(h, "local") == MESSAGES


def test_generated_text_keeps_placeholders():
    h = Harness(pub=Scripted(ok_body("العميل [ID_1] وحسابه [IBAN_1]")))
    assert run(h).text == "العميل [ID_1] وحسابه [IBAN_1]"


def test_each_call_has_its_own_mapping():
    h = Harness()
    run(h, messages=[{"role": "user", "content": f"{SA_IBAN} و {SA_ID}"}])
    run(h, messages=[{"role": "user", "content": f"{SA_ID}"}], tenant_id=uuid.uuid4())
    assert sent(h, "pub", 0) == [{"role": "user", "content": "[IBAN_1] و [ID_1]"}]
    assert sent(h, "pub", 1) == [{"role": "user", "content": "[ID_1]"}]


def test_probe_of_a_hosted_model_is_masked_too():
    h = Harness()
    entry = next(e for e in h.config.candidates() if e.adapter == "pub")
    h.gateway.probe(entry, MESSAGES, 50, "customer", ctx=CallContext(TENANT))
    assert sent(h, "pub") == MASKED


def test_mapping_never_reaches_logs_records_or_audit(caplog):
    caplog.set_level(logging.DEBUG)
    h = Harness(pub=Scripted(ok_body("ملخص [ID_1]")))
    result = run(h)
    surfaces = [caplog.text, repr(result), repr(h.gateway.__dict__)]
    for record in h.log.records:
        surfaces += [repr(record), json.dumps(record.to_contract(), ensure_ascii=False)]
        surfaces.append(json.dumps(record.audit_details(), ensure_ascii=False))
    blob = "\n".join(surfaces)
    for value in PII:
        assert value not in blob
    assert "PiiVault" not in blob


# --- حاجز المخرجات ---


@pytest.mark.parametrize("leak", [SA_ID, ID_ARABIC, SA_IBAN, "0501234567", "x@y.com"])
def test_pii_in_a_hosted_reply_is_refused_and_recorded(leak):
    h = Harness(pub=Scripted(ok_body(f"النص {leak}")))
    with pytest.raises(GuardrailRefused) as err:
        run(h)
    assert err.value.code == "output_pii_leak"
    assert [(a.adapter, a.outcome, a.error_code) for a in err.value.attempts] == [
        ("pub", "error", "output_pii_leak")
    ]
    assert h.calls("local") == 0  # رفض سياسة، لا انتقال ولا "الصياغة معلقة"
    (record,) = h.log.records
    assert (record.status, record.error_code) == ("error", "output_pii_leak")
    assert (record.input_tokens, record.output_tokens) == (7, 3)
    assert h.breakers.get("pub").state is BreakerState.CLOSED
    assert leak not in repr(err.value)


def test_pii_in_a_local_reply_is_not_a_leak():
    h = Harness(routing(fallback_chain=[{"adapter": "local", "model": "m1"}]))
    h.transports["local"].responses = [ok_body(f"الموظف {SA_ID}")]
    assert run(h).text == f"الموظف {SA_ID}"


def test_oversized_output_is_refused_for_any_adapter():
    h = Harness(routing(fallback_chain=[{"adapter": "local", "model": "m1"}]))
    h.gateway._guardrails = GuardrailSettings(10_000, 10, 5)
    with pytest.raises(GuardrailRefused) as err:
        run(h)
    assert err.value.code == "output_too_large"
    assert isinstance(err.value, GatewayError)
    assert [(r.status, r.error_code) for r in h.log.records] == [("error", "output_too_large")]


def test_guardrail_refusal_releases_a_half_open_trial():
    h = Harness(
        pub=Scripted(AdapterError("unavailable"), AdapterError("unavailable"), ok_body(SA_ID))
    )
    run(h)
    run(h)  # قاطع pub يفتح بعد فشلين
    assert h.breakers.get("pub").state is BreakerState.OPEN
    h.clock.advance(31)
    with pytest.raises(GuardrailRefused):
        run(h)
    assert h.breakers.get("pub").state is BreakerState.CLOSED


# --- حاجز المدخلات ---


@pytest.mark.parametrize(
    ("limits", "messages", "code"),
    [
        ((10, 10, 100), [{"role": "user", "content": "x" * 11}], "input_too_large"),
        ((100, 1, 100), [{"role": "user", "content": "a"}] * 2, "too_many_messages"),
    ],
)
def test_input_guardrail_refuses_before_license_and_calls(limits, messages, code):
    h = Harness()
    h.gateway._guardrails = GuardrailSettings(*limits)
    with pytest.raises(GuardrailRefused) as err:
        run(h, messages=messages)
    assert err.value.code == code
    assert h.license.calls == []
    assert h.calls("pub") == h.calls("local") == 0
    assert h.log.records == []
    assert h.log.refusals == [(TENANT, SYSTEM_ACTOR, code, h.clock.now)]  # حدث واحد (Q-93)


def test_input_refusal_is_audited_for_the_context_tenant_and_actor():
    h = Harness()
    h.gateway._guardrails = GuardrailSettings(1, 10, 100)
    actor = Actor(type="user", id="u-1")
    with pytest.raises(GuardrailRefused):
        run(h, tenant_id=OTHER_TENANT, actor=actor)
    refusals = [(t, a, c) for t, a, c, _ in h.log.refusals]
    assert refusals == [(OTHER_TENANT, actor, "input_too_large")]


def test_output_refusal_codes_map_to_the_guardrail_audit_action():
    assert OUTPUT_GUARDRAIL_CODES == {"output_too_large", "output_pii_leak"}
    h = Harness(routing(fallback_chain=[{"adapter": "local", "model": "m1"}]))
    h.gateway._guardrails = GuardrailSettings(10_000, 10, 5)
    with pytest.raises(GuardrailRefused):
        run(h)
    (record,) = h.log.records
    assert audit_action(record) == ("model.guardrail_refused", "denied")
    assert h.log.refusals == []  # رفض المخرجات حدثه حدث صفه، لا حدث ثانٍ
    assert audit_action(replace(record, error_code="http_500")) == ("model.invoked", "failure")
