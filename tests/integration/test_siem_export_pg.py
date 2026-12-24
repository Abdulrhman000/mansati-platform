"""T-210 على PostgreSQL حقيقي ومستقبل TLS محلي: من حفظ الوجهة إلى وصول الحدث وفحصه عند المستقبل.

الساعة محقونة إلا في اختبار الستين ثانية: ساعة الانقطاع تُحاكى بتقديمها، لا بانتظار ساعة.
"""

from __future__ import annotations

import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.audit.api import Actor, append, check_chain
from app.audit.jobs import JobSettings, JobWorker, Registry
from app.audit.siem import check, delivery
from app.audit.siem.awaiting import SiemApprovals
from app.audit.siem.delivery import Exporter
from app.audit.siem.settings import SiemSettings
from app.commercial.licensing.state import LicenseState
from app.identity import web
from app.main import create_app
from app.policy.api import Grant, Role, Scope, ScopeKind, Subject
from tests.inbox_helpers import ids, waiting
from tests.integration.test_audit_api_pg import States
from tests.integration.test_auth_pg import _org
from tests.licensing_helpers import StaticLicence
from tests.proposed_contracts import siem_contracts, without_siem_contracts  # noqa: F401
from tests.siem_receiver import HOST, Authority, Receiver

pytestmark = pytest.mark.usefixtures("siem_contracts")
SETTINGS = SiemSettings.from_defaults()
JOBS = JobSettings.from_defaults()
DELIVERED, FAILED = "audit.siem_delivered", "audit.siem_failed"


class Clock:
    def __init__(self) -> None:
        self.now = datetime.now(UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **delta: float) -> None:
        self.now += timedelta(**delta)


@pytest.fixture(autouse=True)
def clean(database):
    with database.owner_conn() as conn:
        conn.execute("DELETE FROM audit.jobs; DELETE FROM audit.siem_state")
    yield
    delivery.configure(None)


@pytest.fixture(scope="module")
def authority():
    return Authority()


@pytest.fixture
def receiver(tmp_path, authority):
    made = Receiver(tmp_path, authority)
    yield made
    made.close()


class Bench:
    """جهة ومديرها ومعتمدها، وعامل بساعة محقونة."""

    def __init__(self, database, receiver, authority, name="siem") -> None:
        self.database, self.receiver, self.authority = database, receiver, authority
        self.org, self.clock, self.licence = _org(database, name), Clock(), StaticLicence()
        self.registry = Registry()
        delivery.install(self.registry)
        app = create_app()
        app.state.db_settings, app.state.licensing = database.app, States()
        self.http = TestClient(app, base_url="https://testserver")
        self.admin = self.org.admin()
        self.reviewer = self.subject(Role.REVIEWER)
        self.exporter = self.use()

    def use(self, settings=SETTINGS, deployment="on_premise", **network) -> Exporter:
        self.exporter = Exporter(settings, lambda _: deployment, self.receiver.network(**network))
        delivery.configure(self.exporter)
        return self.exporter

    def subject(self, role, user_id=None):
        return Subject(user_id or uuid.uuid4(), self.org.id, frozenset({Grant(role)}),
                       LicenseState.ACTIVE)  # fmt: skip

    def call(self, subject, method, path="", **kw):
        self.http.app.dependency_overrides[web.current_subject] = lambda: subject
        return self.http.request(method, f"/audit/siem{path}", **kw)

    def body(self, **changes):
        return {"host": HOST, "port": 6514, "trust_anchors": self.authority.pem} | changes

    def configure(self, **changes):
        """مسودة من المدير واعتماد من المراجع."""
        saved = self.call(self.admin, "PUT", "/destination", json=self.body(**changes))
        assert saved.status_code == 200, saved.text
        return self.approve(saved.json()["draft"])

    def approve(self, draft, subject=None):
        body = {k: draft[k] for k in ("version", "content_sha256")}
        return self.call(subject or self.reviewer, "POST", "/approve", json=body)

    def status(self):
        return self.call(self.admin, "GET").json()["delivery"]

    def write(self, count=1, **details):
        with self.database.app_scope(self.org.id) as conn:
            for n in range(count):
                append(conn, tenant_id=self.org.id, actor=Actor(type="user", id="u-1"),
                       action="user.updated", resource_type="user", resource_id=str(n),
                       details={"n": n, **details}, now=self.clock())  # fmt: skip

    def worker(self):
        return JobWorker(
            lambda: self.database.app.connect(), self.registry, JOBS, licensing=self.licence,
            clock=self.clock,
            pre_steps=[lambda c, now: self.exporter.dispatch(c, self.registry, JOBS, now)],
        )  # fmt: skip

    def run(self, limit=60) -> int:
        """يعمل حتى لا تبقى مهمة مستحقة الآن. يعيد عدد المهام."""
        worker = self.worker()
        try:
            for done in range(limit):
                if worker.step() is None:
                    return done
        finally:
            worker.close()
        raise AssertionError("العامل لا يهدأ: حلقة إرسال")

    def events(self, action=None):
        with self.database.app_scope(self.org.id) as conn:
            return conn.execute(
                "SELECT seq, hash, details FROM audit.events"
                " WHERE %s::text IS NULL OR action = %s ORDER BY seq", (action, action),
            ).fetchall()  # fmt: skip

    def sent(self, first=None):
        """فاحص المستقبل على ما وصله."""
        reports, unread = check.check(self.receiver.lines, first)
        assert unread == 0 and set(reports) == {str(self.org.id)}
        return reports[str(self.org.id)]


@pytest.fixture
def bench(database, receiver, authority):
    return Bench(database, receiver, authority)


# --- الوصول ---


def test_an_event_reaches_the_receiver_within_sixty_real_seconds(bench, record_property):
    """قبول CR-003 §6 البند 1 بالساعة الحقيقية وإعدادات العامل الافتراضية."""
    assert bench.configure().status_code == 200
    bench.clock = lambda: datetime.now(UTC)
    worker, stop = bench.worker(), threading.Event()

    def loop():
        while not stop.is_set():
            if worker.step() is None:
                stop.wait(JOBS.poll_interval_seconds)

    thread = threading.Thread(target=loop)
    thread.start()
    try:
        time.sleep(JOBS.poll_interval_seconds)
        bench.write(note="العلامة")
        started = time.monotonic()
        while time.monotonic() - started < 60:
            if any("العلامة" in line for line in bench.receiver.lines):
                break
            time.sleep(0.05)
        elapsed = time.monotonic() - started
    finally:
        stop.set()
        thread.join()
        worker.close()
    assert any("العلامة" in line for line in bench.receiver.lines)
    record_property("seconds", round(elapsed, 2))
    print(f"\nsiem-latency-seconds={elapsed:.2f}")
    assert elapsed < 60


def test_the_export_starts_at_the_approval_and_replay_starts_at_the_beginning(bench):
    bench.write(3)
    before = bench.events()[-1][0]
    bench.configure()
    bench.run()
    approval = bench.events("audit.siem_destination_approved")[0][0]
    assert approval > before and bench.sent().first_seq == before + 2 == approval  # بعد حفظ المسودة
    current = bench.call(bench.admin, "GET").json()["destination"]["version"]
    assert bench.configure(replay=True, base_version=current).status_code == 200
    bench.run()
    report = bench.sent(first=1)
    assert report.sound and report.first_seq == 1 and approval in report.duplicates


def test_status_reports_lag_and_position_for_the_checker(bench):
    assert bench.call(bench.admin, "GET").json() == {
        "destination": None, "delivery": None, "draft": None}  # fmt: skip
    bench.configure()
    first = bench.status()
    assert first["last_delivered_seq"] is None and first["waiting_events"] == 1
    bench.run()
    bench.clock.now = datetime.now(UTC) - timedelta(minutes=10)
    bench.write(2)
    status = bench.status()
    assert status["waiting_events"] == 2 and 600 <= status["oldest_waiting_seconds"] < 700
    bench.clock.now = datetime.now(UTC)
    bench.run()
    status = bench.status()
    assert (status["waiting_events"], status["oldest_waiting_seconds"]) == (0, None)
    head = (status["last_delivered_seq"], status["last_delivered_hash"])
    reports, _ = check.check(bench.receiver.lines, None, head)
    assert reports[str(bench.org.id)].sound


# --- الانقطاع والاستئناف ---


def test_an_hour_of_outage_loses_nothing_and_does_not_use_up_job_attempts(bench):
    """قبول CR-003 §6 البند 2. الساعة محقونة: ستون دقيقة تُقدَّم، ولا تُنتظر."""
    bench.configure()
    bench.run()
    bench.receiver.up = False
    down = bench.clock.now
    for _ in range(120):
        bench.clock.advance(seconds=30)
        bench.write()  # الكتابة لا تتوقف
        bench.run()
    status = bench.status()
    assert status["circuit_open"] and status["waiting_events"] == 120
    assert status["last_error"]["code"] == "unreachable" and "رفض المضيف" in (
        status["last_error"]["message"])  # fmt: skip
    assert 10 <= status["failures"] <= 20  # تراجع: لا محاولة كل دورة
    tried, failed = status["failures"], bench.events(FAILED)
    assert len(failed) == 1 and failed[0][2]["failures"] == SETTINGS.breaker_failures
    with bench.database.app_scope(bench.org.id) as conn:
        assert conn.execute("SELECT DISTINCT status, attempts FROM audit.jobs WHERE job_type = %s",
                            (delivery.JOB_TYPE,)).fetchall() == [("succeeded", 1)]  # fmt: skip

    bench.receiver.up = True
    bench.clock.advance(seconds=SETTINGS.backoff_max_seconds)
    bench.run()
    report = bench.sent()
    assert report.sound and not report.duplicates
    status = bench.status()
    assert status["waiting_events"] == 0 and not status["circuit_open"]
    assert status["failing_since"] is None and status["failures"] == 0
    recovered = bench.events(DELIVERED)[-1][2]
    assert datetime.fromisoformat(recovered["failing_since"]) >= down
    assert recovered["failures"] == tried
    bench.clock.advance(seconds=SETTINGS.report_interval_seconds)
    bench.write()
    bench.run()
    seqs = {int(check.parse(line)["cn1"]) for line in bench.receiver.lines}
    assert {row[0] for row in failed} <= seqs  # وحدث الانقطاع نفسه وصل


def test_a_long_outage_repeats_the_failure_event_hourly(bench):
    bench.configure()
    bench.receiver.up = False
    for _ in range(4 * 12):
        bench.clock.advance(minutes=5)
        bench.run()
    assert 4 <= len(bench.events(FAILED)) <= 5


def test_a_break_in_mid_batch_repeats_with_the_same_identifiers(bench):
    bench.configure()
    bench.run()
    bench.write(200, pad="x" * 3000)
    bench.receiver.behaviour, bench.receiver.after = "reset", 5
    bench.run()
    assert bench.status()["failures"] == 1 and bench.status()["waiting_events"] == 200
    bench.receiver.behaviour = None
    bench.clock.advance(seconds=SETTINGS.backoff_base_seconds)
    bench.run()
    report = bench.sent()
    assert report.sound and 1 <= len(report.duplicates) <= 5 and not report.gaps
    assert bench.status()["waiting_events"] == 0


def test_a_crash_between_delivery_and_commit_repeats_the_batch(bench, monkeypatch):
    bench.configure()
    bench.run()
    bench.write(3)
    real = Exporter._advance

    def crash(*args):
        raise RuntimeError("انقطاع بعد الإرسال")

    monkeypatch.setattr(Exporter, "_advance", crash)
    bench.run()
    monkeypatch.setattr(Exporter, "_advance", real)
    bench.clock.advance(seconds=JOBS.backoff_base_seconds)
    bench.run()
    report = bench.sent()
    # الثلاثة وحدث التسليم الأول الذي كان ينتظر معها
    assert report.sound and len(report.duplicates) == 4


def test_an_internal_error_waits_and_does_not_stop_the_export_for_good(bench, monkeypatch):
    bench.configure()
    with monkeypatch.context() as patch:
        patch.setattr(delivery, "destination", lambda *a: 1 / 0)
        for _ in range(3):
            bench.run()
            bench.clock.advance(seconds=JOBS.backoff_max_seconds)
    status = bench.status()
    assert status["last_error"]["code"] == "internal" and status["failures"] == 1
    bench.run()
    assert bench.status()["waiting_events"] == 0 and bench.sent().sound


def test_the_batch_limits_hold(bench):
    small = SiemSettings(**{f: getattr(SETTINGS, f) for f in SETTINGS.__dataclass_fields__}
                         | {"batch_events": 4, "batch_bytes": 2500})  # fmt: skip
    bench.use(small)
    bench.configure()
    bench.write(9)
    connections = bench.receiver.connections
    bench.run()
    assert bench.sent().sound and bench.receiver.connections - connections >= 5


# --- لا حلقة ---


def test_delivery_events_do_not_feed_the_export(bench):
    bench.configure()
    bench.run()
    assert len(bench.events(DELIVERED)) == 1
    calls = bench.receiver.connections
    for _ in range(20):  # خمس ساعات بلا حدث جديد
        bench.clock.advance(minutes=15)
        assert bench.run() == 0
    assert bench.receiver.connections == calls and len(bench.events(DELIVERED)) == 1
    for _ in range(30):  # نشاط متصل: حدث تسليم واحد لكل فاصل لا لكل دفعة
        bench.clock.advance(minutes=1)
        bench.write()
        bench.run()
    assert len(bench.events(DELIVERED)) <= 4
    bench.clock.advance(minutes=15)
    assert bench.run() <= 1  # التقرير الأخير وحده، بلا اتصال جديد
    calls = bench.receiver.connections
    bench.clock.advance(hours=5)
    assert bench.run() == 0 and bench.receiver.connections == calls
    assert bench.sent().sound


# --- التزامن والعزل ---


def test_two_workers_send_once_and_in_order(bench):
    bench.configure()
    bench.write(1200)
    errors = []

    def work():
        try:
            bench.run()
        except Exception as exc:  # pragma: no cover - يُعرض عند الفشل
            errors.append(exc)

    threads = [threading.Thread(target=work) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    bench.run()
    assert not errors
    report = bench.sent()
    assert report.sound and not report.duplicates and report.events >= 1200
    order = [int(check.parse(line)["cn1"]) for line in bench.receiver.lines]
    assert order == sorted(order)


def test_writing_is_not_blocked_while_a_batch_is_being_sent(bench, monkeypatch):
    bench.configure()
    sending, release = threading.Event(), threading.Event()

    def slow(*args, **kwargs):
        sending.set()
        assert release.wait(10)

    monkeypatch.setattr(delivery, "send", slow)
    thread = threading.Thread(target=bench.run)
    thread.start()
    assert sending.wait(10)
    started = time.monotonic()
    bench.write()
    assert time.monotonic() - started < 2
    assert bench.call(bench.admin, "POST", "/stop").status_code == 200
    release.set()
    thread.join()
    status = bench.status()
    assert not status["enabled"] and status["waiting_events"] >= 1


def test_a_destination_changed_during_a_send_keeps_the_new_position(bench, monkeypatch):
    bench.write(3)
    bench.configure()

    def change(*args, **kwargs):
        monkeypatch.undo()
        assert bench.configure(replay=True, base_version=1).status_code == 200

    monkeypatch.setattr(delivery, "send", change)
    worker = bench.worker()
    worker.step()
    worker.close()
    assert bench.status()["last_delivered_at"] is None  # المهمة القديمة لم تقدّم الموضع الجديد
    delivery.configure(bench.exporter)


def test_each_tenant_goes_to_its_own_receiver_only(bench, database, tmp_path, authority):
    other = Receiver(tmp_path, authority)
    try:
        second = Bench(database, other, authority, "siem-b")
        bench.configure()
        second.configure()
        networks = {bench.org.id: bench.receiver, second.org.id: other}

        class ByTenant(Exporter):
            def deliver(self, ctx):
                self._network = networks[ctx.tenant_id].network()
                super().deliver(ctx)

        exporter = ByTenant(SETTINGS, lambda _: "on_premise")
        delivery.configure(exporter)
        bench.exporter = second.exporter = exporter
        bench.write(3, mine="أ")
        second.write(3, mine="ب")
        bench.run()
        assert bench.sent().sound and second.sent().sound
        assert not any('"mine":"ب"' in line for line in bench.receiver.lines)
        with database.app_scope(second.org.id) as conn:
            for table in ("siem_destinations", "siem_state"):
                rows = conn.execute(f"SELECT DISTINCT tenant_id FROM audit.{table}").fetchall()  # noqa: S608
                assert rows == [(second.org.id,)]
    finally:
        other.close()


# --- العنوان والشهادة ---


def test_a_refused_address_is_reported_and_nothing_is_sent(bench):
    bench.configure()
    bench.use(address="169.254.169.254")
    bench.run()
    assert bench.status()["last_error"]["code"] == "address_refused"
    for mode in ("air_gapped", None):  # رخصة لا تُقرأ: كالمعزول
        bench.use(address="93.184.216.34", deployment=mode)
        bench.clock.advance(minutes=6)
        bench.run()
        assert bench.status()["last_error"]["code"] == "not_internal"
    assert bench.receiver.connections == 0


def test_a_wrong_certificate_holds_the_events_until_the_anchor_is_fixed(bench):
    good, bench.authority = bench.authority, Authority("other")
    bench.configure()
    bench.run()
    assert bench.status()["last_error"]["code"] == "untrusted" and not bench.receiver.messages
    bench.authority = good
    assert bench.configure(base_version=1).status_code == 200
    bench.run()  # الاعتماد الجديد يمسح انتظار التراجع
    report = bench.sent()
    assert report.sound and bench.status()["waiting_events"] == 0


def test_the_client_key_is_stored_encrypted_and_never_shown(bench, tmp_path, authority):
    certificate, key = authority.issue("mansati.example.test", client=True)
    bench.receiver.close()
    bench.receiver = Receiver(tmp_path, authority, client_ca=authority.pem)
    bench.use()
    response = bench.configure(client_certificate=certificate, client_key=key)
    bench.run()
    assert bench.sent().sound
    secret = key.splitlines()[1]
    shown = response.text + bench.call(bench.admin, "GET").text
    assert secret not in shown and "client_key" not in shown
    assert response.json()["destination"]["client_certificate"]["subject"] == (
        "CN=mansati.example.test")  # fmt: skip
    with bench.database.owner_conn() as conn:
        stored = conn.execute("SELECT d::text FROM audit.siem_destinations d").fetchall()
        logged = conn.execute("SELECT details::text FROM audit.events").fetchall()
        queued = conn.execute("SELECT j::text FROM audit.jobs j").fetchall()
    assert not any(secret in row[0] or HOST in row[0] for row in logged + queued)
    assert not any(secret in row[0] for row in stored)
    assert not any(secret in line for line in bench.receiver.lines)
    bench.receiver.close()


# --- الإعداد والاعتماد ---


def test_the_editor_cannot_approve_and_the_approved_text_is_the_one_read(bench):
    both = bench.subject(Role.SYSTEM_ADMIN)
    as_reviewer = bench.subject(Role.REVIEWER, both.user_id)
    draft = bench.call(both, "PUT", "/destination", json=bench.body()).json()["draft"]
    assert bench.approve(draft, as_reviewer).status_code == 403
    second = bench.call(bench.admin, "PUT", "/destination",
                        json=bench.body(port=6515, base_version=1)).json()["draft"]  # fmt: skip
    assert (second["version"], second["port"]) == (1, 6515)
    assert bench.approve(second, as_reviewer).status_code == 403  # بقي محرراً
    stale = bench.approve(draft)
    assert stale.status_code == 409 and stale.json()["detail"]["code"] == "destination_changed"
    assert bench.run() == 0 and bench.receiver.connections == 0  # لا اتصال قبل الاعتماد
    assert bench.approve(second).json()["delivery"]["enabled"] is True
    assert bench.approve(second).status_code == 409
    old = bench.call(bench.admin, "PUT", "/destination", json=bench.body())
    assert old.status_code == 409


def test_bad_input_is_refused_without_echoing_the_key(bench, authority):
    certificate, key = authority.issue("a.example.test", client=True)
    _, other_key = authority.issue("b.example.test", client=True)
    marker = key.splitlines()[1]

    def refused(**changes):
        response = bench.call(bench.admin, "PUT", "/destination", json=bench.body(**changes))
        assert response.status_code == 422 and marker not in response.text
        detail = response.json()["detail"]
        return detail["field"] if isinstance(detail, dict) else detail[0]["loc"][-1]

    assert refused(host="127.0.0.1") == "host"
    assert refused(host="localhost") == "host"
    assert refused(trust_anchors="ليست شهادة") == "trust_anchors"
    assert refused(trust_anchors=key) == "trust_anchors"
    assert refused(trust_anchors=authority.pem * 11) == "trust_anchors"
    assert refused(client_key=key) == "client_key"
    assert refused(client_certificate=certificate, client_key=other_key) == "client_key"
    assert refused(client_certificate=certificate, client_key="x") == "client_key"
    assert refused(client_certificate=certificate, client_key=key, port=0) == "port"
    assert refused(client_certificate=certificate, client_key=key, verify=False) == "verify"
    body = bench.body(client_certificate=certificate, client_key=key)
    del body["host"]
    missing = bench.call(bench.admin, "PUT", "/destination", json=body)
    assert missing.status_code == 422 and marker not in missing.text
    assert bench.events("audit.siem_destination_saved") == []


def test_stop_holds_the_events_and_resume_sends_them_all(bench):
    assert bench.call(bench.admin, "POST", "/stop").status_code == 409  # لا وجهة
    bench.configure()
    bench.run()
    bench.write()
    bench.exporter.dispatch(bench.database.app.connect(), bench.registry, JOBS, bench.clock())
    assert bench.call(bench.admin, "POST", "/stop").json()["delivery"]["enabled"] is False
    seen = len(bench.receiver.messages)
    bench.write(3)
    bench.run()  # مهمة أُدرجت قبل الإيقاف تُستهلك ولا ترسل
    assert len(bench.receiver.messages) == seen
    assert bench.call(bench.admin, "POST", "/stop").status_code == 409
    assert bench.call(bench.admin, "POST", "/resume").status_code == 200
    bench.run()
    report = bench.sent()
    assert report.sound and not report.duplicates and bench.status()["waiting_events"] == 0


ACTIONS = {"read": ("GET", ""), "manage": ("PUT", "/destination"), "approve": ("POST", "/approve"),
           "resume": ("POST", "/resume"), "stop": ("POST", "/stop")}  # fmt: skip
ALLOWED = {Role.SYSTEM_ADMIN: {"read", "manage", "resume", "stop"},
           Role.REVIEWER: {"read", "approve"}}  # fmt: skip


@pytest.mark.parametrize("role", list(Role))
@pytest.mark.parametrize("scope", ["tenant", "department", "criterion"])
def test_role_by_operation_by_scope(bench, role, scope):
    scopes = {"tenant": Scope(ScopeKind.TENANT),
              "department": Scope(ScopeKind.DEPARTMENT, str(uuid.uuid4())),
              "criterion": Scope(ScopeKind.CRITERION, "c-1")}  # fmt: skip
    grant = Grant(role, scopes[scope])
    subject = Subject(uuid.uuid4(), bench.org.id, frozenset({grant}), LicenseState.ACTIVE)
    allowed = ALLOWED.get(role, set()) if scope == "tenant" else set()
    bodies = {"manage": bench.body(host="127.0.0.1"),  # يُرفض بعد الصلاحية: لا أثر
              "approve": {"version": 9, "content_sha256": "0" * 64}}  # fmt: skip
    for name, (method, path) in ACTIONS.items():
        response = bench.call(subject, method, path, json=bodies.get(name))
        assert (response.status_code != 403) == (name in allowed), (name, response.text)
    assert bench.events() == [] or bench.events("audit.siem_switched") == []


@pytest.mark.parametrize(("state", "read", "write", "stop", "sends"), [
    (LicenseState.EXPIRED, 200, 403, 409, True),
    (LicenseState.CLOCK_ROLLBACK, 200, 403, 409, True),
    (LicenseState.INVALID, 403, 403, 403, False),
])  # fmt: skip
def test_licence_states(bench, state, read, write, stop, sends):
    """المنتهية: التصدير يستمر والقراءة تعمل، ولا وجهة جديدة. والباطلة: ينتظر ولا يضيع شيء."""
    bench.configure()
    bench.licence.state = bench.http.app.state.licensing.state = state
    subject = Subject(bench.admin.user_id, bench.org.id, frozenset({Grant(Role.SYSTEM_ADMIN)}),
                      state)  # fmt: skip
    assert bench.call(subject, "GET").status_code == read
    assert bench.call(subject, "PUT", "/destination", json=bench.body()).status_code == write
    if stop != 409:
        assert bench.call(subject, "POST", "/stop").status_code == stop
    bench.run()
    assert bool(bench.receiver.messages) == sends
    bench.licence.state = bench.http.app.state.licensing.state = LicenseState.ACTIVE
    bench.clock.advance(seconds=JOBS.license_deferral_seconds)
    bench.run()
    assert bench.sent().sound and bench.status()["waiting_events"] == 0


# --- القاعدة، وما قبل ضم العقد ---


def test_the_database_enforces_the_same_rules(bench):
    bench.configure()
    bench.run()

    def refused(statement, params=()):
        with pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.InsufficientPrivilege)):
            with bench.database.app_scope(bench.org.id) as conn:
                conn.execute(statement, params)

    refused("UPDATE audit.siem_destinations SET host = 'other.test'")
    refused("DELETE FROM audit.siem_destinations")
    refused("DELETE FROM audit.siem_state")
    refused("UPDATE audit.siem_state SET position = 0")
    refused("UPDATE audit.siem_state SET epoch = epoch - 1")
    bench.call(bench.admin, "PUT", "/destination", json=bench.body(base_version=1))
    refused("UPDATE audit.siem_state SET version = 2, epoch = epoch + 1")  # مسودة
    now = datetime.now(UTC)
    approve = ("UPDATE audit.siem_destinations SET status = 'approved', approved_at = %s,"
               " approved_by = %s")  # fmt: skip
    where = " WHERE status = 'draft'"
    refused(approve + where, (now, bench.admin.user_id))
    refused(approve + ", port = 1" + where, (now, uuid.uuid4()))
    refused(
        "UPDATE audit.siem_destinations SET editors = %s"  # noqa: S608
        + where,
        ([uuid.uuid4()],),
    )
    with bench.database.app_scope(bench.org.id) as conn:
        assert check_chain(conn, bench.org.id).intact


def test_before_the_contract_merge_nothing_is_written_or_sent(bench, without_siem_contracts):  # noqa: F811
    saved = bench.call(bench.admin, "PUT", "/destination", json=bench.body())
    assert saved.status_code == 409 and saved.json()["detail"]["code"] == "contract_pending"
    assert bench.call(bench.reviewer, "PUT", "/destination", json=bench.body()).status_code == 403
    assert bench.call(bench.admin, "GET").json()["draft"] is None
    assert bench.run() == 0


def test_an_unconfigured_worker_retries_and_the_step_configures_it(bench, database):
    bench.configure()
    delivery.configure(None)
    bench.run()
    assert not bench.receiver.messages

    class Licence:
        claims = None

        def status(self):
            return self

    step = delivery.step_from(Licence(), bench.registry, JOBS)
    with database.app.connect() as conn:
        assert step(conn, bench.clock()) == 0  # المهمة قائمة بالمفتاح نفسه
    assert delivery.deployment_from(Licence())(bench.org.id) is None
    Licence.claims = SimpleNamespace(tenant_id=bench.org.id,
                                     entitlement={"deployment_mode": "air_gapped"})  # fmt: skip
    of = delivery.deployment_from(Licence())
    assert of(bench.org.id) == "air_gapped" and of(uuid.uuid4()) is None


# --- صندوق الاعتماد (T-211-cont) ---


def test_who_approves_a_destination_sees_where_the_whole_log_goes(bench, authority):
    service, both = SiemApprovals(), Subject(
        uuid.uuid4(), bench.org.id, frozenset({Grant(Role.SYSTEM_ADMIN), Grant(Role.REVIEWER)}),
        LicenseState.ACTIVE)  # fmt: skip
    db, seen = bench.database, lambda who: waiting(bench.database, service, who)
    draft = bench.call(both, "PUT", "/destination", json=bench.body()).json()["draft"]
    assert ids(seen(both)) == (set(), 1) and seen(bench.admin) == ([], 0)
    assert seen(Bench(db, bench.receiver, authority, "siem-b").reviewer) == ([], 0)
    [[item], _] = seen(bench.reviewer)
    assert item["destination"] == draft and item["current"] is None
    assert (draft["host"], draft["port"]) == (HOST, 6514) and draft["trust_anchors"]
    assert "PRIVATE KEY" not in str(item) and "BEGIN" not in str(item)
    assert bench.approve(item["destination"]).status_code == 200
    assert seen(bench.reviewer) == ([], 0)
    changed = bench.call(
        bench.admin, "PUT", "/destination", json=bench.body(port=6515, base_version=1)
    )
    assert changed.status_code == 200
    [[item], _] = seen(bench.reviewer)
    assert (item["current"]["port"], item["destination"]["port"]) == (6514, 6515)
