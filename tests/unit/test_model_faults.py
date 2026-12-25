"""T-214 (A8؛ DS-10.R031): أعطال خدمة النماذج على مقبس حقيقي، لا على نقل مبرمج.

يثبت: كل عطل من الخدمة ``AdapterError`` ضمن المهلة، فيراه القاطع وتُعلَّق الصياغة. لا يثبت: مصافحة
TLS مقطّرة ولا بطء حل الاسم (خارج المهلة الواحدة)، ولا سلوك خادم نماذج بعينه."""

from __future__ import annotations

import time

import pytest

from app.drafting.output import OutputInvalid, json_object
from app.framework.extract import parse_proposal
from app.model_gateway.adapters import parse_completion
from app.model_gateway.transport import AdapterError, HttpTransport
from app.studio.proposal import parse as parse_charter
from tests.model_stub import FAULTS, ModelStub
from tests.unit.test_model_gateway import Harness

TIMEOUT = 0.5
CODES = {
    "slow": {"timeout"}, "drip": {"timeout"}, "drip_head": {"timeout"}, "http_500": {"http_500"},
    "refuse_reply": {"unavailable"}, "reset": {"unavailable"}, "cut_chunk": {"unavailable"},
    "not_http": {"unavailable"}, "cut": {"bad_response", "unavailable"},
    "html": {"bad_response"}, "half_json": {"bad_response"}, "deep": {"bad_response"},
    "empty": {"bad_response"}, "wrong_shape": {"bad_response"},
}  # fmt: skip


def ask(stub):
    transport = HttpTransport(max_response_bytes=10**6, allow_insecure_http=True)
    url = f"{stub.endpoint}/chat/completions"
    return parse_completion(transport.post_json(url, {"messages": []}, {}, TIMEOUT))


def test_every_fault_of_the_stub_is_covered():
    assert set(CODES) == set(FAULTS)


@pytest.mark.parametrize("fault", FAULTS)
def test_a_service_fault_is_an_adapter_error_within_the_deadline(fault):
    with ModelStub() as stub:
        stub.mode = fault
        started = time.monotonic()
        with pytest.raises(AdapterError) as err:
            ask(stub)
        assert time.monotonic() - started < 5  # التقطير كان يمتد دقيقة على مهلة نصف ثانية
    assert err.value.code in CODES[fault]
    assert err.value.timeout == (fault in ("slow", "drip", "drip_head"))


def test_a_stopped_service_is_an_adapter_error_and_a_restarted_one_answers():
    stub = ModelStub().start()
    stub.content = lambda body: "نص"
    assert ask(stub).text == "نص"
    stub.stop()
    with pytest.raises(AdapterError):
        ask(stub)
    with stub.start():
        assert ask(stub).text == "نص"


class Failing:
    """نقل يرفع الأخطاء بترتيبها، ثم يرد."""

    def __init__(self, *errors):
        self.errors, self.calls = list(errors), []

    def post_json(self, url, body, headers, timeout):
        self.calls.append(url)
        if self.errors:
            raise self.errors.pop(0)
        return {"choices": [{"message": {"content": "نص"}}]}


def test_an_interrupted_trial_call_does_not_lock_the_model_out():
    """القاطع نصف المفتوح يحجز تجربة واحدة. خطأ ليس من المحول (فقد حجز المهمة مثلاً) أثناءها كان
    يبقي الحجز، فلا تعود الصياغة حتى إعادة تشغيل العامل."""
    down = AdapterError("unavailable")
    h = Harness(local=Failing(down, down, RuntimeError("lease lost")))
    for _ in range(2):
        assert h.generate("confidential").status == "drafting_pending"
    assert h.breakers.get("local").state == "open"
    h.clock.advance(31)
    with pytest.raises(RuntimeError):
        h.generate("confidential")
    assert h.generate("confidential").status == "generated"
    assert h.breakers.get("local").state == "closed"


DEEP = '{"a":' * 100_000 + "1" + "}" * 100_000


def test_deeply_nested_model_text_is_a_refusal_not_a_crash():
    """في القارئات الثلاثة لمخرج النموذج: المسودة والناقد، واستخراج الإطار، والميثاق."""
    with pytest.raises(OutputInvalid):
        json_object(DEEP)
    nodes, [issue] = parse_proposal(DEEP, 5)
    assert nodes == [] and issue.code == "unreadable_proposal"
    assert parse_charter(DEEP, None) == (None, "invalid_proposal")
