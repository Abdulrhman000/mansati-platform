"""موقع كامل لاختبار القبول (T-214): عمليتا ``api`` و ``worker`` الحقيقيتان تحت حارس الاتصال،
وقاعدة الاختبار، ونموذج وهمي محلي، ومستخدمون يدخلون بكلمة مرور و TOTP عبر HTTP."""

from __future__ import annotations

import base64
import contextlib
import http.client
import json
import os
import secrets
import socket
import subprocess
import sys
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlsplit

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.audit.api import Actor
from app.audit.export import KEY_FILE_ENV
from app.commercial.api import LicenseService, encode_public_key
from app.commercial.licensing.signing import DEV_PUBLIC_KEY_ENV, sign
from app.commercial.licensing.state import LicensingSettings
from app.identity import mfa, users
from app.identity.settings import identity_settings
from app.identity.web import CSRF_HEADER
from app.integration.store import FILES_DIR_ENV
from app.policy.api import Role
from app.policy.capability.catalog import load_catalog
from tests.capability_helpers import tier_entitlement
from tests.isolation import ROOT
from tests.licensing_helpers import dev_trust, payload
from tests.model_stub import ModelStub

LICENCE_KEY, EXPORT_KEY = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
PASSWORD = "correct horse battery"  # noqa: S105 - كلمة مرور اختبار
SETTINGS = {
    "drafting.pending_retry_seconds": 1, "jobs.poll_interval_seconds": 0.05,
    "model_gateway.breaker.open_seconds": 1, "policy.opa.decision_timeout_ms": 5000,
}  # fmt: skip
"""مدد أقصر للاختبار، ومهلة OPA للاختبار كما في ``tests/conftest.py`` (Q-193)."""
ROUTING = """\
version: 1
currency: USD
adapters:
  local:
    class: local
    endpoint: {endpoint}
    allow_insecure_http: true
    models: {{stub: {{g2_certified: true}}}}
task_types:
"""
TASK = """\
  {name}:
    timeout_seconds: 1
    reasoning_effort: medium
    arabic_drafting: true
    fallback_chain: [{{adapter: local, model: stub}}]
"""


def wait_for(what: str, ready: Callable[[], Any], seconds: float = 60) -> Any:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = ready()
        if found:
            return found
        time.sleep(0.1)
    raise AssertionError(f"لم يحدث خلال {seconds:g} ثانية: {what}")


@dataclass
class Site:
    database: Any
    folder: Path
    model: ModelStub
    env: dict[str, str]
    api_port: int
    tenant_id: uuid.UUID = field(default_factory=uuid.uuid4)
    slug: str = ""
    processes: dict[str, subprocess.Popen[bytes]] = field(default_factory=dict)

    @property
    def egress_log(self) -> Path:
        return self.folder / "egress.log"

    def attempts(self) -> str:
        return self.egress_log.read_text("utf-8") if self.egress_log.exists() else ""

    def start(self, role: str) -> subprocess.Popen[bytes]:
        with (self.folder / f"{role}.log").open("ab") as log:
            process = subprocess.Popen(  # noqa: S603 - مفسر الاختبار نفسه
                [sys.executable, "-m", "tests.isolated_process", role], cwd=ROOT, env=self.env,
                stdout=log, stderr=log,
            )  # fmt: skip
        self.processes[role] = process
        return process

    def output(self) -> str:
        return "\n".join(p.read_text("utf-8", "replace") for p in self.folder.glob("*.log"))

    def alive(self) -> None:
        for role, process in self.processes.items():
            assert process.poll() is None, f"{role} توقف:\n{self.output()[-4000:]}"

    def close(self) -> None:
        for process in self.processes.values():
            process.kill()
            process.wait(10)

    # --- المستخدمون ---

    def boot(self) -> Person:
        """المستأجر، ثم رخصته (``api`` لا يقلع بلاها)، ثم العمليتان؛ يعيد جلسة مدير النظام."""
        slug = self.slug = f"site-{secrets.token_hex(4)}"
        with self.database.app_conn() as conn:
            made = users.create_tenant(conn, slug=slug, name="جهة الاختبار", market="ae",
                                       admin_email=f"admin@{slug}.test",
                                       admin_name="مدير")  # fmt: skip
        self.tenant_id = made.tenant_id
        licence(self)
        self.start("api")
        wait_for("إقلاع api", self._listening)
        self.start("worker")
        return self._enter(made.admin_id, f"admin@{slug}.test", made.invitation.token)

    def _listening(self) -> bool:
        self.alive()
        try:
            return Person(self.api_port).send("GET", "/auth/session")[0] == 401
        except OSError:
            return False

    def invite(self, admin: Person, role: Role, criterion: str | None = None) -> Person:
        email = f"{role.value}-{secrets.token_hex(3)}@{self.slug}.test"
        made = admin.ok("POST", "/users", {"email": email, "display_name": "عضو"}, 201)
        grant = {"role": role.value}
        if criterion:
            grant |= {"scope_kind": "criterion", "scope_id": criterion}
        admin.ok("POST", f"/users/{made['id']}/roles", grant)
        return self._enter(uuid.UUID(made["id"]), email, made["invitation"]["token"])

    def _enter(self, user_id: uuid.UUID, email: str, token: str) -> Person:
        person = Person(self.api_port)
        secret = person.ok("POST", "/auth/invitation/begin", {"token": token})["secret"]

        def code() -> str:
            """الرمز الآن؛ حارس إعادة الاستعمال يُمحى كي لا ينتظر الاختبار نصف دقيقة."""
            with self.database.owner_conn() as conn:
                conn.execute("UPDATE identity.users SET mfa_last_step = NULL WHERE id = %s",
                             (user_id,))  # fmt: skip
            return mfa.current_code(secret, identity_settings(), datetime.now(UTC))

        person.ok("POST", "/auth/invitation/accept",
                  {"token": token, "password": PASSWORD, "code": code()})  # fmt: skip
        login = {"tenant": self.slug, "email": email, "password": PASSWORD}
        person.csrf = person.ok("POST", "/auth/login", login)["csrf_token"]
        person.csrf = person.ok("POST", "/auth/mfa/verify", {"code": code()})["csrf_token"]
        return person


class Person:
    """جلسة مستخدم على ``api`` بمقبس حقيقي؛ ملفات الارتباط بيده لأنها ``Secure`` والمنفذ محلي."""

    def __init__(self, port: int) -> None:
        self.port, self.csrf = port, ""
        self.cookies: dict[str, str] = {}

    def send(self, method: str, path: str, body: Any = None, headers: dict[str, str] | None = None
             ) -> tuple[int, dict[str, str], bytes]:  # fmt: skip
        sent, data = dict(headers or {}), body
        if body is not None and not isinstance(body, bytes):
            data, sent["Content-Type"] = json.dumps(body).encode(), "application/json"
        elif body is not None:
            sent["Content-Type"] = "application/octet-stream"
        return self.raw(method, path, data, sent)

    def raw(self, method: str, path: str, data: bytes | None, headers: dict[str, str]
            ) -> tuple[int, dict[str, str], bytes]:  # fmt: skip
        sent = {CSRF_HEADER: self.csrf, **headers}
        if self.cookies:
            sent["Cookie"] = "; ".join(f"{k}={v}" for k, v in self.cookies.items())
        link = http.client.HTTPConnection("127.0.0.1", self.port, timeout=60)
        with contextlib.closing(link):
            link.request(method, path, data, sent)
            response = link.getresponse()
            content = response.read()
            for name, value in response.getheaders():
                if name.lower() == "set-cookie":
                    key, _, rest = value.partition("=")
                    self.cookies[key] = rest.split(";")[0]
            return response.status, {k.lower(): v for k, v in response.getheaders()}, content

    def ok(self, method: str, path: str, body: Any = None, status: int = 200, **headers: str
           ) -> Any:  # fmt: skip
        named = {f"X-{k.replace('_', '-')}": v for k, v in headers.items()}
        got, _, content = self.send(method, path, body, named)
        assert got == status, f"{method} {path}: {got} {content[:600].decode('utf-8', 'replace')}"
        return json.loads(content) if content else None

    def upload(self, path: str, data: bytes, name: str, status: int = 200, **headers: str) -> Any:
        return self.ok("POST", path, data, status, File_Name=quote(name), **headers)

    def evidence(self, data: bytes, name: str, **fields: str) -> Any:
        encoded = base64.b64encode(json.dumps(fields).encode()).decode()
        return self.upload("/evidence", data, name, 201, Evidence_Fields=encoded)


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port: int = sock.getsockname()[1]
        return port


def build(database: Any, folder: Path, model: ModelStub) -> Site:
    """بيئة ``compose.yaml`` نفسها لقاعدة الاختبار، وملف توجيه للنموذج الوهمي."""
    db, api_port = database.app, free_port()
    routing = folder / "routing.yaml"
    names = ("draft_subcriterion", "editorial_critique", "framework_extraction", "agent_charter")
    routing.write_text(ROUTING.format(endpoint=model.endpoint)
                       + "".join(TASK.format(name=n) for n in names), "utf-8")  # fmt: skip
    export_key = folder / "export.pem"
    export_key.write_bytes(EXPORT_KEY.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption()))  # fmt: skip
    opa = os.environ.get("MANSATI_TEST_OPA_URL", "")
    allowed: list[tuple[str, int]] = [(db.host, db.port), ("127.0.0.1", model.port),
                                      ("127.0.0.1", api_port)]  # fmt: skip
    if opa:
        parts = urlsplit(opa)
        allowed.append((str(parts.hostname), parts.port or 80))
    env = {
        **os.environ, "PYTHONPATH": str(ROOT), "PYTHONIOENCODING": "utf-8",
        "MANSATI_DB_HOST": db.host, "MANSATI_DB_PORT": str(db.port), "MANSATI_DB_NAME": db.dbname,
        "MANSATI_DB_APP_USER": db.user, "MANSATI_DB_APP_PASSWORD": db.password,
        "MANSATI_DB_CONNECT_TIMEOUT_SECONDS": "10", "MANSATI_OPA_URL": opa,
        DEV_PUBLIC_KEY_ENV: encode_public_key(LICENCE_KEY.public_key()),
        FILES_DIR_ENV: str(folder / "files"), KEY_FILE_ENV: str(export_key),
        "WORKER_HEARTBEAT_PATH": str(folder / "beat"), "WORKER_HEARTBEAT_INTERVAL_SECONDS": "1",
        "WORKER_HEARTBEAT_MAX_AGE_SECONDS": "30", "MANSATI_TEST_ALLOWED": json.dumps(allowed),
        "MANSATI_TEST_EGRESS_LOG": str(folder / "egress.log"),
        "MANSATI_TEST_ROUTING": str(routing), "MANSATI_TEST_SETTINGS": json.dumps(SETTINGS),
        "MANSATI_TEST_API_PORT": str(api_port),
    }  # fmt: skip
    return Site(database, folder, model, env, api_port)


def licence(site: Site) -> None:
    """رخصة حقيقية موقعة لتثبيت جديد: ``api`` لا يقلع بلاها."""
    with site.database.owner_conn() as conn, conn.transaction():
        conn.execute("DELETE FROM commercial.licenses")
        conn.execute("DELETE FROM commercial.installation")
        installation = conn.execute("INSERT INTO commercial.installation DEFAULT VALUES"
                                    " RETURNING installation_id").fetchone()[0]  # fmt: skip
    now = datetime.now(UTC)
    body = payload(site.tenant_id, installation, valid_from=now - timedelta(days=1),
                   valid_until=now + timedelta(days=30),
                   **tier_entitlement(load_catalog(os.environ)))  # fmt: skip
    service = LicenseService(site.database.app, dev_trust(LICENCE_KEY),
                             LicensingSettings.from_defaults())  # fmt: skip
    service.install(sign(LICENCE_KEY, body), Actor(type="user", id="tester"), site.tenant_id)
