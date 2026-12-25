"""T-214-cont (A8): مهلة الطلب واحدة للاتصال والترويسات والمتن، على HTTP و HTTPS بمقبس حقيقي."""

from __future__ import annotations

import contextlib
import socket
import ssl
import threading
import time
from datetime import UTC, datetime, timedelta

import pytest
import yaml

from app.model_gateway.breaker import BreakerSettings, CircuitBreaker
from app.model_gateway.routing import ROUTING_PATH
from app.model_gateway.transport import AdapterError, HttpTransport
from tests.siem_receiver import Authority

HEAD = b"HTTP/1.1 200 OK\r\nContent-Length: 8\r\n"
BODY = b'{"a": 1}'


@contextlib.contextmanager
def server(chunks, pause, context=None):
    """يرسل ``chunks`` بفاصل ``pause`` ثانية لكل اتصال."""
    listener = socket.create_server(("127.0.0.1", 0))
    listener.settimeout(0.1)  # على Linux لا يوقظ إغلاق المقبس ``accept`` في خيط آخر
    stopped = threading.Event()

    def run():
        while not stopped.is_set():
            with contextlib.suppress(TimeoutError):
                conn, _ = listener.accept()
                conn.settimeout(10)
                with contextlib.suppress(OSError):
                    if context is not None:
                        conn = context.wrap_socket(conn, server_side=True)
                    got = b""  # الطلب كاملاً: إغلاق مقبس فيه ما لم يُقرأ يقطع الرد
                    while not got.endswith(BODY) and (part := conn.recv(65536)):
                        got += part
                    for chunk in chunks:
                        conn.sendall(chunk)
                        time.sleep(pause)
                conn.close()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    try:
        yield listener.getsockname()[1]
    finally:
        stopped.set()
        thread.join(15)
        listener.close()
        assert not thread.is_alive()


def ask(port, timeout, scheme="http"):
    transport = HttpTransport(max_response_bytes=1000, allow_insecure_http=True)
    return transport.post_json(f"{scheme}://127.0.0.1:{port}/", {"a": 1}, {"X-Key": "k"}, timeout)


def test_a_slow_reply_inside_the_deadline_is_read_whole():
    with server([HEAD, b"X-A: 1\r\n\r\n", b'{"a"', b": 1}"], 0.05) as port:
        assert ask(port, 10) == {"a": 1}


@pytest.mark.parametrize(
    "chunks",
    [
        [HEAD, *[b"X-A: 1\r\n"] * 40],
        [b"H", b"T", *[b"T"] * 40],
        [HEAD, *[b"X-A: 1\r\n"] * 5, b"\r\n", *[b" "] * 40],
    ],
    ids=["headers", "status-line", "headers-then-body"],
)
def test_one_deadline_covers_the_headers_and_the_body(chunks):
    with server(chunks, 0.1) as port:
        started = time.monotonic()
        with pytest.raises(AdapterError) as err:
            ask(port, 0.8)
        took = time.monotonic() - started
    assert err.value.timeout and 0.7 < took < 2.5  # كل قطعة قبل المهلة، ومجموعها أربع ثوان


@pytest.fixture
def tls(tmp_path, monkeypatch):
    authority = Authority()
    certificate, key = authority.issue("127.0.0.1")
    for name, text in (("ca", authority.pem), ("cert", certificate), ("key", key)):
        (tmp_path / name).write_text(text, encoding="utf-8")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(tmp_path / "cert", tmp_path / "key")
    return context, lambda: monkeypatch.setenv("SSL_CERT_FILE", str(tmp_path / "ca"))


def test_https_keeps_certificate_checks_and_the_same_deadline(tls):
    context, trust = tls
    with server([HEAD, b"\r\n", b'{"a": 1}'], 0, context) as port:
        with pytest.raises(AdapterError, match="unavailable"):
            ask(port, 5, "https")  # شهادة لا يوثق بها
        trust()
        assert ask(port, 5, "https") == {"a": 1}
    with server([HEAD, *[b"X-A: 1\r\n"] * 40], 0.1, context) as port:
        with pytest.raises(AdapterError) as err:
            ask(port, 0.8, "https")
    assert err.value.timeout


def test_a_hanging_model_opens_the_breaker_even_for_one_worker():
    """نموذج معلق حتى المهلة وعامل واحد: لا تدفع كل مهمة منتظرة مهلة كاملة وتؤخر غيرها."""
    tasks = yaml.safe_load(ROUTING_PATH.read_text(encoding="utf-8"))["task_types"]
    longest = max(t["timeout_seconds"] for t in tasks.values())
    settings, now = BreakerSettings.from_defaults(), datetime(2026, 1, 1, tzinfo=UTC)
    breaker, calls = CircuitBreaker(settings, lambda: now), 0
    for _ in range(40):  # أربعون مهمة حان موعدها معاً
        if breaker.allow():
            calls += 1
            now += timedelta(seconds=longest)
            breaker.record_failure()
    assert calls == settings.failure_threshold
