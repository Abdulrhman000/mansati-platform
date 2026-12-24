"""T-214 (A7): حارس الاتصال الخارجي نفسه. حارس لا يمنع يجعل اختبار العزل بلا معنى، فهذه ضوابطه
السلبية. وقائمة ما يفتح اتصالاً في ``app/``: مسار جديد يظهر هنا بالاسم."""

from __future__ import annotations

import ast
import socket
import subprocess
import sys
import urllib.request

import psycopg
import pytest

from tests.isolated_process import OUTSIDE
from tests.isolation import ROOT, OutsideConnection, isolated

OUT = "192.0.2.1"


def swallowed(attempt):
    """المحاولة داخل كود يبتلع خطأها: لا يبقى منها إلا السجل."""
    with pytest.raises(AssertionError) as err, isolated(("127.0.0.1", 9)) as guard:
        try:
            attempt()
        except (OSError, psycopg.Error):
            pass
        assert len(guard.attempts) == 1
    return str(err.value)


def udp():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.sendto(b"x", (OUT, 53))


@pytest.mark.parametrize(
    ("attempt", "named"),
    [
        (lambda: socket.create_connection((OUT, 443), 1), OUT),
        (lambda: urllib.request.urlopen(OUTSIDE, timeout=1), OUT),  # noqa: S310
        (lambda: urllib.request.urlopen("https://updates.example.com/", timeout=1),
         "updates.example.com"),
        (lambda: socket.gethostbyname("telemetry.example.com"), "telemetry.example.com"),
        (udp, f"{OUT}:53"),
        (lambda: psycopg.connect(host=OUT, port=5432, connect_timeout=1), f"{OUT}:5432"),
        (lambda: socket.create_connection(("127.0.0.1", 10), 1), "127.0.0.1:10"),
        (lambda: subprocess.run([sys.executable, "-V"], check=False), "تشغيل عملية"),
    ],
)  # fmt: skip
def test_an_attempt_fails_by_name_even_if_the_code_swallows_it(attempt, named):
    assert named in swallowed(attempt)


def test_the_named_addresses_still_work_and_the_guard_ends():
    with socket.create_server(("127.0.0.1", 0)) as server:
        port = server.getsockname()[1]
        with isolated(("127.0.0.1", port)):
            socket.create_connection(("127.0.0.1", port), 2).close()
            left, right = socket.socketpair()
            left.close(), right.close()
        with pytest.raises(OutsideConnection), isolated():
            socket.create_connection(("127.0.0.1", port), 2)
    with socket.create_server(("127.0.0.1", 0)) as server:
        socket.create_connection(server.getsockname(), 2).close()


NETWORK = {"socket", "ssl", "http.client", "urllib.request", "smtplib", "ftplib", "asyncio",
           "requests", "httpx", "aiohttp", "websockets", "boto3"}  # fmt: skip
OUTBOUND = {
    "app/audit/jobs/worker.py": "اسم الجهاز وحده (gethostname)",
    "app/audit/siem/address.py": "SIEM الجهة: عنوان يضبطه مديرها",
    "app/audit/siem/transport.py": "SIEM الجهة: عنوان يضبطه مديرها",
    "app/identity/oidc.py": "مزود هوية يضبطه مدير الجهة",
    "app/model_gateway/transport.py": "عناوين config/model-routing.yaml وحدها",
    "app/policy/opa.py": "MANSATI_OPA_URL",
}


def test_every_module_that_can_open_a_connection_is_known():
    """لا يثبت أنها لا تتصل؛ يثبت أن لا مسار سابعاً دخل بلا مراجعة."""
    found = set()
    for path in (ROOT / "app").rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                names = [node.module or "", *(f"{node.module}.{a.name}" for a in node.names)]
            if NETWORK & {n for name in names for n in (name, name.split(".")[0])}:
                found.add(path.relative_to(ROOT).as_posix())
    assert found == set(OUTBOUND)
