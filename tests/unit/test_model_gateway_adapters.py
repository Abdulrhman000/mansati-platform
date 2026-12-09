"""T-009b: النقل والمحولات بلا شبكة: فاتح (opener) ونقل محقونان (C9، DS-10.R002، DS-10.R009)."""

from __future__ import annotations

import io
import json
import urllib.error
import urllib.request
from email.message import Message

import pytest

from app.model_gateway.adapters import (
    AdapterConfigError,
    Completion,
    MockAdapter,
    OpenAICompatibleAdapter,
    Secret,
    build_adapters,
    parse_completion,
    read_api_key,
)
from app.model_gateway.routing import parse_routing
from app.model_gateway.transport import AdapterError, HttpTransport, _NoRedirect, default_opener
from tests.unit.test_model_gateway_routing import document

KEY = "sk-test-0123456789abcdefghij-not-real"  # noqa: S105 - قيمة اختبار


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()


class FakeOpener:
    def __init__(self, body: bytes = b"{}", error: Exception | None = None) -> None:
        self.body, self.error, self.requests = body, error, []

    def open(self, fullurl, data=None, timeout=None):
        self.requests.append((fullurl, timeout))
        if self.error is not None:
            raise self.error
        return FakeResponse(self.body)


def ok_body(text: str = "نص") -> bytes:
    doc = {
        "choices": [{"message": {"role": "assistant", "content": text}}],
        "usage": {"prompt_tokens": 7, "completion_tokens": 3},
    }
    return json.dumps(doc).encode()


def http_error(code: int) -> urllib.error.HTTPError:
    body = io.BytesIO(b"secret body")
    return urllib.error.HTTPError("https://x/v1", code, "err", Message(), body)


def transport(opener: FakeOpener, *, insecure: bool = False, cap: int = 1000) -> HttpTransport:
    return HttpTransport(max_response_bytes=cap, allow_insecure_http=insecure, opener=opener)


def test_post_json_sends_json_and_returns_object():
    opener = FakeOpener(b'{"ok": true}')
    result = transport(opener).post_json("https://m/v1", {"a": "ب"}, {"X-Y": "1"}, 4.0)
    assert result == {"ok": True}
    request, timeout = opener.requests[0]
    assert timeout == 4.0
    assert request.get_method() == "POST"
    assert json.loads(request.data) == {"a": "ب"}
    assert request.get_header("X-y") == "1"


@pytest.mark.parametrize("url", ["http://m/v1", "ftp://m/v1", "file:///etc/passwd"])
def test_https_only_unless_local_allows_http(url):
    with pytest.raises(AdapterError) as err:
        transport(FakeOpener()).post_json(url, {}, {}, 1)
    assert err.value.code == "insecure_url"


def test_http_allowed_when_explicitly_configured():
    assert transport(FakeOpener(), insecure=True).post_json("http://m/v1", {}, {}, 1) == {}


@pytest.mark.parametrize("code", [301, 302, 307, 308])
def test_redirect_is_refused(code):
    with pytest.raises(AdapterError) as err:
        transport(FakeOpener(error=http_error(code))).post_json("https://m/v1", {}, {}, 1)
    assert err.value.code == "redirect_refused"
    assert "secret body" not in str(err.value)


def test_redirect_handler_never_follows_and_env_proxies_are_ignored(monkeypatch):
    assert _NoRedirect().redirect_request(None, None, 302, "", {}, "https://evil/") is None
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.invalid:3128")
    handlers = default_opener().handlers
    assert any(isinstance(h, _NoRedirect) for h in handlers)
    # ProxyHandler({}) يحل محل الافتراضي الذي يقرأ البيئة، ولا يُسجَّل لأنه بلا بروتوكولات.
    assert not any(isinstance(h, urllib.request.ProxyHandler) for h in handlers)


def test_http_status_maps_to_code():
    with pytest.raises(AdapterError) as err:
        transport(FakeOpener(error=http_error(503))).post_json("https://m/v1", {}, {}, 1)
    assert err.value.code == "http_503"


@pytest.mark.parametrize(
    "error",
    [TimeoutError("slow"), urllib.error.URLError(TimeoutError("slow"))],
)
def test_timeout(error):
    with pytest.raises(AdapterError) as err:
        transport(FakeOpener(error=error)).post_json("https://m/v1", {}, {}, 0.5)
    assert err.value.code == "timeout" and err.value.timeout


@pytest.mark.parametrize("error", [urllib.error.URLError("refused"), ConnectionResetError("reset")])
def test_unavailable(error):
    with pytest.raises(AdapterError) as err:
        transport(FakeOpener(error=error)).post_json("https://m/v1", {}, {}, 1)
    assert err.value.code == "unavailable" and not err.value.timeout


def test_oversized_response_fails_closed():
    with pytest.raises(AdapterError) as err:
        transport(FakeOpener(b"{" + b" " * 2000 + b"}"), cap=1000).post_json(
            "https://m/v1", {}, {}, 1
        )
    assert err.value.code == "response_too_large"


@pytest.mark.parametrize("body", [b"not json", b"[1, 2]"])
def test_bad_json_is_bad_response(body):
    with pytest.raises(AdapterError) as err:
        transport(FakeOpener(body)).post_json("https://m/v1", {}, {}, 1)
    assert err.value.code == "bad_response"


def test_transport_rejects_non_positive_cap():
    with pytest.raises(ValueError):
        HttpTransport(max_response_bytes=0)


@pytest.mark.parametrize(
    "doc",
    [
        {},
        {"choices": []},
        {"choices": ["x"]},
        {"choices": [{"message": "x"}]},
        {"choices": [{"message": {"content": None}}]},
    ],
)
def test_parse_completion_rejects_malformed(doc):
    with pytest.raises(AdapterError):
        parse_completion(doc)


def test_parse_completion_tolerates_missing_or_bad_usage():
    doc = {"choices": [{"message": {"content": "x"}}], "usage": {"prompt_tokens": -1}}
    assert parse_completion(doc) == Completion("x", None, None)
    doc["usage"] = {"prompt_tokens": True, "completion_tokens": 2}
    assert parse_completion(doc) == Completion("x", None, 2)


def config():
    return parse_routing(document(), "development")


class RecordingTransport:
    def __init__(self, body: bytes) -> None:
        self.body, self.calls = body, []

    def post_json(self, url, body, headers, timeout):
        self.calls.append((url, body, dict(headers), timeout))
        return json.loads(self.body)


def test_openai_adapter_sends_reasoning_effort_only_when_supported():
    cfg = config()
    local = RecordingTransport(ok_body())
    adapter = OpenAICompatibleAdapter(cfg.adapters["local"], local, None)
    msgs = [{"role": "user", "content": "اكتب"}]
    result = adapter.complete(cfg.adapters["local"].models["m1"], msgs, 50, "high", 9)
    assert result == Completion("نص", 7, 3)
    url, body, headers, timeout = local.calls[0]
    assert url == "http://model-local:8000/v1/chat/completions"
    assert body["reasoning_effort"] == "high" and body["max_tokens"] == 50
    assert "Authorization" not in headers and timeout == 9
    sov = RecordingTransport(ok_body())
    adapter = OpenAICompatibleAdapter(cfg.adapters["sov"], sov, Secret(KEY))
    adapter.complete(cfg.adapters["sov"].models["s1"], msgs, 50, "high", 9)
    _, body, headers, _ = sov.calls[0]
    assert "reasoning_effort" not in body  # DS-10.R002: لا تُفترض قدرة لم يصرّح بها
    assert headers["Authorization"] == f"Bearer {KEY}"
    assert KEY not in repr(adapter)


def test_openai_adapter_needs_endpoint():
    with pytest.raises(AdapterConfigError):
        OpenAICompatibleAdapter(config().adapters["mock"], RecordingTransport(b"{}"), None)


def test_secret_is_never_rendered():
    secret = Secret(KEY)
    assert KEY not in repr(secret) and KEY not in str(secret) and KEY not in f"{secret}"
    assert secret.reveal() == KEY


def test_read_api_key_from_env_and_file(tmp_path):
    cfg = config()
    assert read_api_key(cfg.adapters["local"], {}) is None
    assert read_api_key(cfg.adapters["sov"], {"MANSATI_MODEL_SOV_KEY": KEY}).reveal() == KEY
    with pytest.raises(AdapterConfigError) as err:
        read_api_key(cfg.adapters["sov"], {})
    assert "MANSATI_MODEL_SOV_KEY" in str(err.value)
    key_file = tmp_path / "key"
    key_file.write_text(KEY + "\n", encoding="utf-8")
    spec = cfg.adapters["pub"]
    from dataclasses import replace

    assert read_api_key(replace(spec, api_key_file=str(key_file)), {}).reveal() == KEY
    with pytest.raises(AdapterConfigError):
        read_api_key(replace(spec, api_key_file=str(tmp_path / "missing")), {})


def test_build_adapters_uses_factory_and_fails_closed_without_key():
    cfg = config()
    built = []

    def factory(spec):
        built.append(spec.name)
        return RecordingTransport(ok_body())

    from dataclasses import replace

    cfg = replace(cfg, adapters={k: v for k, v in cfg.adapters.items() if k != "pub"})
    adapters = build_adapters(
        cfg, max_response_bytes=10, env={"MANSATI_MODEL_SOV_KEY": KEY}, transport_factory=factory
    )
    assert isinstance(adapters["mock"], MockAdapter)
    assert sorted(built) == ["local", "sov"]
    with pytest.raises(AdapterConfigError):
        build_adapters(cfg, max_response_bytes=10, env={})


def test_build_adapters_default_transport_is_http():
    from dataclasses import replace

    cfg = config()
    cfg = replace(cfg, adapters={"local": cfg.adapters["local"]})
    adapter = build_adapters(cfg, max_response_bytes=10, env={})["local"]
    assert isinstance(adapter._transport, HttpTransport)
    assert adapter._transport.allow_insecure_http is True


def test_mock_adapter_is_deterministic():
    cfg = config()
    adapter = MockAdapter(cfg.adapters["mock"])
    model = cfg.adapters["mock"].models["echo"]
    one = adapter.complete(model, [{"role": "user", "content": "أ ب ج"}], 3, "low", 1)
    assert one == adapter.complete(model, [{"role": "user", "content": "أ ب ج"}], 3, "low", 1)
    assert one.input_tokens == 3 and one.output_tokens == 3
