"""T-020 على PostgreSQL حقيقي: ``GET /audit`` و ``POST /audit/verify`` و ``GET /audit/export``.

الصفحات بالمؤشر حتمية، والعزل بين المستأجرين، والحجب، والتحقق بموضع الكسر وسببه، والحدود
(العدد والزمن ← مهمة)، والتصدير الموقع ذهاباً وإياباً دون اتصال، وتدقيق التحقق والتصدير،
ومصفوفة الرخصة عبر HTTP.
"""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from fastapi.testclient import TestClient

from app.audit import export as ex
from app.audit import routes as audit_routes
from app.audit.api import Actor, append, check_chain
from app.audit.jobs import JobContext
from app.audit.jobs import verify as verify_job
from app.audit.query import MASK
from app.audit.settings import AuditApiSettings
from app.commercial.api import LicenseState
from app.identity import web
from app.main import create_app
from app.policy.api import Grant, Role, Subject
from tests.integration.test_auth_pg import _org

KEY = Ed25519PrivateKey.generate()
OPEN = {LicenseState.ACTIVE, LicenseState.GRACE, LicenseState.EXPIRED, LicenseState.CLOCK_ROLLBACK}


class States:
    def __init__(self, state=LicenseState.ACTIVE):
        self.state = state

    def state_for(self, tenant_id):
        return self.state


@pytest.fixture
def org(database):
    return _org(database, "audit-api")


@pytest.fixture
def http(database):
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = States()
    app.state.audit_export_signer = ex.ExportSigner(KEY)
    return TestClient(app, base_url="https://testserver")


def _as(http, subject):
    http.app.dependency_overrides[web.current_subject] = lambda: subject


def _reviewer(org):
    return Subject(uuid.uuid4(), org.id, frozenset({Grant(Role.REVIEWER)}), LicenseState.ACTIVE)


def _fill(database, org, count, *, start=None):
    start = start or datetime(2026, 12, 1, tzinfo=UTC)
    with database.app_scope(org.id) as conn:
        for i in range(count):
            append(conn, tenant_id=org.id, action="user.updated", resource_type="user",
                   actor=Actor(type="user", id=f"u-{i % 3}", ip="10.0.0.9"),
                   resource_id=f"r-{i}", details={"i": i},
                   now=start + timedelta(hours=i))  # fmt: skip


def _tamper(database, statement, params=()):
    with database.owner_conn() as conn, conn.transaction():
        conn.execute("SET LOCAL session_replication_role = replica")
        conn.execute(statement, params)


def _seqs(http, **params):
    out, cursor = [], None
    while True:
        query = params | ({"cursor": cursor} if cursor else {})
        body = http.get("/audit", params=query).json()
        out.append([e["seq"] for e in body["items"]])
        cursor = body["next_cursor"]
        if cursor is None:
            return out


def _last(database, org, action):
    with database.app_scope(org.id) as conn:
        return conn.execute(
            "SELECT actor, outcome, details FROM audit.events WHERE action = %s"
            " ORDER BY seq DESC LIMIT 1", (action,)).fetchone()  # fmt: skip


# --- GET /audit ---


def test_keyset_pages_are_complete_disjoint_and_stable(database, http, org):
    _fill(database, org, 7)
    _as(http, org.admin())
    pages = _seqs(http, limit=3)
    flat = [s for page in pages for s in page]
    assert flat == sorted(flat, reverse=True) and len(flat) == len(set(flat)) == flat[0]
    assert [len(p) for p in pages[:-1]] == [3] * (len(pages) - 1)
    second = http.get("/audit", params={"limit": 3, "cursor": pages[0][-1]}).json()
    _fill(database, org, 2)
    again = http.get("/audit", params={"limit": 3, "cursor": pages[0][-1]}).json()
    assert again == second
    ascending = [s for page in _seqs(http, limit=4, order="asc") for s in page]
    assert ascending == list(range(1, len(ascending) + 1))  # متصلة بلا فجوة
    # كل قراءة غير مقنّعة تُدقَّق (Q-198، audit-event 1.15.0): ما بعد الأحداث المُدخلة قراءات فقط
    actions = [e["action"] for e in http.get("/audit", params={"limit": 500, "order": "asc"})
               .json()["items"] if e["seq"] in ascending]  # fmt: skip
    assert len([a for a in actions if a != "audit.personal_read"]) == len(flat) + 2
    assert actions.count("audit.personal_read") >= 1


def test_filters_by_action_actor_resource_and_time(database, http, org):
    _fill(database, org, 6)
    _as(http, org.admin())

    def seqs(**params):
        return [e["seq"] for e in http.get("/audit", params=params).json()["items"]]

    updated = seqs(action="user.updated", order="asc")
    assert len(updated) == 6
    assert seqs(actor_id="u-1", order="asc") == [updated[1], updated[4]]
    users = http.get("/audit", params={"actor_type": "user", "limit": 500}).json()["items"]
    assert {e["actor"]["type"] for e in users} == {"user"}
    assert http.get("/audit", params={"actor_type": "robot"}).status_code == 422
    assert seqs(resource_type="user", resource_id="r-2") == [updated[2]]
    window = {"since": "2026-12-01T01:00:00+00:00", "until": "2026-12-01T03:00:00+00:00"}
    assert seqs(order="asc", **window) == updated[1:3]
    assert http.get("/audit", params={"since": "2026-12-01T01:00:00"}).status_code == 422
    assert http.get("/audit", params={"limit": 10_000}).status_code == 422
    assert http.get("/audit", params={"cursor": 0}).status_code == 422


def test_personal_fields_are_masked_unless_the_role_may_see_them(database, http, org):
    _fill(database, org, 1)
    _as(http, _reviewer(org))
    body = http.get("/audit", params={"action": "user.updated"}).json()
    assert body["masked"] is True
    assert body["items"][0]["actor"] == {"type": "user", "id": MASK, "ip": MASK}
    assert body["items"][0]["details"] == {"i": 0}
    _as(http, org.admin())
    body = http.get("/audit", params={"action": "user.updated"}).json()
    assert body["masked"] is False
    assert body["items"][0]["actor"] == {"type": "user", "id": "u-0", "ip": "10.0.0.9"}


def test_no_cross_tenant_reads(database, http, org):
    other = _org(database, "audit-api-b")
    _fill(database, org, 3)
    _as(http, other.admin())
    items = http.get("/audit", params={"limit": 500}).json()["items"]
    assert items and {e["tenant_id"] for e in items} == {str(other.id)}
    assert http.get("/audit", params={"resource_id": "r-1"}).json()["items"] == []


# --- POST /audit/verify ---


def test_verify_intact_chain_and_the_verification_is_audited(database, http, org):
    _fill(database, org, 3)
    _as(http, org.admin())
    body = http.post("/audit/verify").json()
    assert body["status"] == "done" and body["intact"] and body["first_broken_seq"] is None
    actor, outcome, details = _last(database, org, "audit.verified")
    assert actor["id"] == str(org.admin_id) and outcome == "success"
    assert details["checked"] == body["checked"]


@pytest.mark.parametrize(
    ("statement", "reason"),
    [
        ("UPDATE audit.events SET details = '{\"i\": 99}' WHERE tenant_id = %s AND seq = 3",
         "hash"),
        ("UPDATE audit.events SET prev_hash = repeat('c', 64) WHERE tenant_id = %s AND seq = 3",
         "prev_hash"),
        ("DELETE FROM audit.events WHERE tenant_id = %s AND seq = 3", "gap"),
    ],
)  # fmt: skip
def test_verify_reports_the_exact_broken_link(database, http, org, statement, reason):
    _fill(database, org, 4)
    _tamper(database, statement, (org.id,))
    _as(http, org.admin())
    body = http.post("/audit/verify").json()
    assert (body["intact"], body["first_broken_seq"], body["reason"]) == (False, 3, reason)
    _, outcome, details = _last(database, org, "audit.verified")
    assert outcome == "failure" and details["first_broken_seq"] == 3 and details["reason"] == reason


def test_verify_a_range_and_reject_ranges_outside_the_chain(database, http, org):
    _fill(database, org, 5)
    _tamper(database, "UPDATE audit.events SET outcome = 'denied' WHERE tenant_id = %s AND seq = 2",
            (org.id,))  # fmt: skip
    _as(http, org.admin())
    assert http.post("/audit/verify", json={"from_seq": 3, "to_seq": 5}).json()["intact"]
    assert http.post("/audit/verify", json={"from_seq": 1, "to_seq": 4}).json()[
        "first_broken_seq"] == 2  # fmt: skip
    assert http.post("/audit/verify", json={"from_seq": 1, "to_seq": 9999}).status_code == 422
    assert http.post("/audit/verify", json={"from_seq": 5, "to_seq": 4}).status_code == 422
    assert http.post("/audit/verify", json={"bogus": 1}).status_code == 422


def _queued(database, org, job_id):
    with database.app_scope(org.id) as conn:
        return conn.execute("SELECT job_type, status FROM audit.jobs WHERE id = %s",
                            (job_id,)).fetchone()  # fmt: skip


@pytest.mark.parametrize("bound", ["events", "seconds"])
def test_long_verification_becomes_a_job_that_records_its_result(database, http, org, bound):
    _fill(database, org, 4)
    limits = {
        "events": dict(verify_sync_max_events=2),
        "seconds": dict(verify_sync_max_seconds=1e-9),
    }
    http.app.state.audit_settings = replace(AuditApiSettings.from_defaults(), **limits[bound])
    _as(http, org.admin())
    response = http.post("/audit/verify")
    assert response.status_code == 202 and response.json()["status"] == "queued"
    job_id = uuid.UUID(response.json()["job_id"])
    assert _queued(database, org, job_id) == (verify_job.JOB_TYPE, "queued")
    if bound == "seconds":
        assert _last(database, org, "audit.verified") is None  # المهلة لا تسجل نتيجة ناقصة
    payload = verify_job.VerifyPayload(from_seq=1, to_seq=response.json()["to_seq"],
                                       requested_by=org.admin_id)  # fmt: skip
    beats = []
    with database.app_scope(org.id) as conn:
        ctx = JobContext(conn, org.id, job_id, verify_job.JOB_TYPE, 1, datetime.now(UTC),
                         lambda: beats.append(1))  # fmt: skip
        verify_job.handle(ctx, payload)
    actor, outcome, details = _last(database, org, "audit.verified")
    assert actor["id"] == str(org.admin_id) and outcome == "success" and details["intact"]


def test_verify_job_heartbeats_on_long_runs(database, org, monkeypatch):
    _fill(database, org, 3)
    monkeypatch.setattr(verify_job, "HEARTBEAT_EVERY", 2)
    beats = []
    with database.app_scope(org.id) as conn:
        ctx = JobContext(conn, org.id, uuid.uuid4(), verify_job.JOB_TYPE, 1, datetime.now(UTC),
                         lambda: beats.append(1))  # fmt: skip
        verify_job.handle(ctx, verify_job.VerifyPayload(from_seq=1, requested_by=org.admin_id))
    assert beats


# --- GET /audit/export ---


def _download(http, **params):
    response = http.get("/audit/export", params=params)
    assert response.status_code == 200, response.text
    assert response.headers["content-type"].startswith("application/jsonl")
    return response.content


def test_export_round_trip_verifies_offline_and_is_audited(database, http, org):
    _fill(database, org, 4)
    _as(http, org.admin())
    data = _download(http)
    report = ex.verify_export(data, [KEY.public_key()])
    assert report.manifest["tenant_id"] == str(org.id) and report.manifest["from_seq"] == 1
    assert report.manifest["head"]["seq"] == report.manifest["to_seq"] == report.count
    actor, outcome, details = _last(database, org, audit_routes.export_action())
    assert actor["id"] == str(org.admin_id) and outcome == "success"
    assert details["count"] == report.count and details["kid"] == report.kid
    assert details["events_sha256"] == report.manifest["events_sha256"]
    with database.app_scope(org.id) as conn:
        assert check_chain(conn, org.id).intact
    again = ex.verify_export(_download(http, to_seq=report.count), [KEY.public_key()])
    assert data.split(b"\n")[: report.count] == _download(http, to_seq=report.count).split(b"\n")[
        : report.count] and again.count == report.count  # fmt: skip


def test_export_segment_links_to_the_previous_one(database, http, org):
    _fill(database, org, 5)
    _as(http, org.admin())
    first = ex.verify_export(_download(http, from_seq=1, to_seq=3), [KEY.public_key()])
    second = ex.verify_export(_download(http, from_seq=4, to_seq=6), [KEY.public_key()])
    assert second.manifest["prev_hash"] == first.manifest["last_hash"]
    assert second.manifest["head"]["seq"] > 6


def test_export_of_a_tampered_chain_fails_offline(database, http, org):
    _fill(database, org, 3)
    _tamper(database, "UPDATE audit.events SET details = '{\"i\": 7}' WHERE tenant_id = %s"
            " AND seq = 2", (org.id,))  # fmt: skip
    _as(http, org.admin())
    with pytest.raises(ex.ExportInvalid) as info:
        ex.verify_export(_download(http), [KEY.public_key()])
    assert info.value.code == "hash"


def test_export_bounds(database, http, org):
    _fill(database, org, 3)
    http.app.state.audit_settings = replace(AuditApiSettings.from_defaults(), export_max_events=2)
    _as(http, org.admin())
    assert http.get("/audit/export").status_code == 422
    assert http.get("/audit/export", params={"from_seq": 2, "to_seq": 3}).status_code == 200
    assert http.get("/audit/export", params={"to_seq": 9999}).status_code == 422
    assert http.get("/audit/export", params={"from_seq": 3, "to_seq": 2}).status_code == 422


# --- الرخصة × الواجهات عبر HTTP ---


@pytest.mark.parametrize("state", list(LicenseState))
def test_licence_states_over_http(database, http, org, state):
    _fill(database, org, 1)
    http.app.state.licensing = States(state)
    _as(http, org.admin())
    expected = 200 if state in OPEN else 403
    assert http.get("/audit").status_code == expected
    assert http.post("/audit/verify").status_code == expected
    assert http.get("/audit/export").status_code == expected
    _as(http, _reviewer(org))
    assert http.get("/audit").status_code == expected
    assert http.post("/audit/verify").status_code == 403
    assert http.get("/audit/export").status_code == 403
