# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-202-cont على PostgreSQL حقيقي: ربط المستخدم بوظيفته بتاريخين، يسجله شخص ويعتمده آخر، وتقاطع
الفترات، والشغور، والإنهاء، والبيانات الشخصية، والعزل، والقاعدة نفسها
(C2؛ DS-02.R008، DS-04.R006)."""

from __future__ import annotations

import itertools
import json
import threading
import uuid
from datetime import UTC, date, datetime

import psycopg
import pytest

from app.commercial.api import LicenseState
from app.identity import users
from app.organization import holders_record
from app.organization.holders import HolderService
from app.organization.knowledge import KnowledgeSettings
from app.policy.api import Grant, Role, Scope, ScopeKind, Subject
from app.shared.tenancy import tenant_scope
from tests.inbox_helpers import ids, waiting
from tests.integration.test_organization_api_pg import _as
from tests.integration.test_organization_api_pg import http as org_http  # noqa: F401
from tests.integration.test_organization_pg import T0
from tests.integration.test_zb_baseline_pg import (  # noqa: F401
    ROLES,
    SCOPES,
    audits,
    http,
    orgs,
    person,
    seeded,
)
from tests.proposed_contracts import (  # noqa: F401
    link_contracts,
    without_link_contracts,
    zb_contracts,
)

NAME = "سارة بنت خالد"
GONE = "2026-02-29"  # يوم لا وجود له


def ok(response, status=200):
    assert response.status_code == status, response.json()
    return response.json()


def refused(response, status=409):
    return ok(response, status)["detail"]["code"]


def fields(response):
    return {e["field"] for e in ok(response, 422)["detail"]["errors"]}


def user(database, org, name=NAME):
    """مستخدم حقيقي في الجهة، بمعرّفه."""
    email = f"u-{uuid.uuid4().hex[:10]}@{org.slug}.test"
    with database.app_scope(org.id) as conn:
        return users.create_user(conn, org.admin(), email=email, display_name=name)[0].id


def positions(database, org):
    with database.app_scope(org.id) as conn:
        rows = conn.execute("SELECT id FROM organization.positions ORDER BY code").fetchall()
    return [str(r[0]) for r in rows]


def propose(http, org, position, who, starts="2026-01-01", ends=None, by=None):
    _as(http, by or person(org, Role.SYSTEM_ADMIN))
    body = {"position_id": str(position), "user_id": str(who), "starts_on": starts}
    return http.post(
        "/org/position-links", json=body if ends is None else {**body, "ends_on": ends}
    )


def verdict(http, org, link, decision="approve", by=None, kind="links", **body):
    _as(http, by or person(org, Role.SYSTEM_ADMIN))
    return http.post(f"/org/position-{kind}/{link}/decision", json={"decision": decision, **body})


def linked(http, org, position, who, starts="2026-01-01", ends=None):
    """ربط سجله مدير واعتمده آخر."""
    made = ok(propose(http, org, position, who, starts, ends), 201)
    return ok(verdict(http, org, made["id"]))


def end(http, org, link, on, by=None):
    _as(http, by or person(org, Role.SYSTEM_ADMIN))
    return http.post(f"/org/position-links/{link}/endings",
                     json={"ends_on": on, "reason_ar": "انتقال إلى إدارة أخرى"})  # fmt: skip


def on(http, position, day):
    return ok(http.get(f"/org/positions/{position}/holder", params={"on": day}))


@pytest.fixture
def ready(http, orgs, link_contracts, database):
    a, _ = orgs
    seeded(http, a)
    return a, positions(database, a), user(database, a)


# --- الصلاحيات والعزل ---


@pytest.mark.parametrize(("role", "scope"), list(itertools.product(ROLES, SCOPES)))
def test_permission_matrix(http, orgs, link_contracts, database, role, scope):
    a, _ = orgs
    units = seeded(http, a)
    (first, second, *_), who = positions(database, a), user(database, a)
    held = linked(http, a, first, who)
    pending = ok(propose(http, a, second, who), 201)["id"]
    ending = ok(end(http, a, held["id"], "2026-06-30"), 201)["endings"][0]["id"]
    subject = person(a, role, scope, units)
    _as(http, subject)
    reads = role is not None and scope == "tenant"
    writes = reads and role is Role.SYSTEM_ADMIN
    for path in ("/org/position-links", f"/org/positions/{first}/holder"):
        assert http.get(path).status_code == (200 if reads else 403)
    if reads:
        [shown] = http.get("/org/position-links").json()["items"]
        assert shown["user_name_ar"] == (NAME if writes else "***")
        assert shown["user_id"] == (str(who) if writes else "***")
        assert (shown["note_ar"] == "***") is not writes
    assert propose(http, a, second, who, by=subject).status_code == (201 if writes else 403)
    assert verdict(http, a, pending, by=subject).status_code == (200 if writes else 403)
    assert verdict(http, a, ending, by=subject, kind="endings").status_code == (
        200 if writes else 403)  # fmt: skip
    assert end(http, a, held["id"], "2026-03-01", by=subject).status_code == (
        201 if writes else 403)  # fmt: skip


def test_an_expired_licence_reads_and_does_not_write(http, ready):
    a, (first, *_), who = ready
    linked(http, a, first, who)
    http.app.state.licensing.state = LicenseState.EXPIRED
    assert propose(http, a, first, who).status_code == 403
    assert ok(http.get("/org/position-links"))["total"] == 1


def test_another_tenant_sees_and_links_nothing(http, ready, orgs, database):
    a, (first, *_), who = ready
    _, b = orgs
    seeded(http, b)
    theirs = positions(database, b)[0]
    held = linked(http, a, first, who)
    pending = ok(end(http, a, held["id"], "2026-06-30"), 201)["endings"][0]["id"]
    assert propose(http, b, first, user(database, b)).status_code == 404
    assert propose(http, b, theirs, who).status_code == 404
    assert verdict(http, b, held["id"]).status_code == 404
    assert verdict(http, b, pending, kind="endings").status_code == 404
    assert end(http, b, held["id"], "2026-03-01").status_code == 404
    assert http.get(f"/org/positions/{first}/holder").status_code == 404
    assert ok(http.get("/org/position-links"))["items"] == []


# --- التسجيل والاعتماد ---


def test_a_link_takes_effect_only_after_another_person_approves_it(http, ready, database):
    a, (first, *_), who = ready
    clerk = person(a, Role.SYSTEM_ADMIN)
    made = ok(propose(http, a, first, who, ends="2026-12-31", by=clerk), 201)
    assert (made["status"], made["starts_on"], made["ends_on"]) == (
        "pending", "2026-01-01", "2026-12-31")  # fmt: skip
    assert on(http, first, "2026-05-01") == {
        "position_id": first, "on": "2026-05-01", "state": "vacant", "holder": None}  # fmt: skip
    assert verdict(http, a, made["id"], by=clerk).status_code == 403  # فصل المهام
    holder = Subject(who, a.id, frozenset({Grant(Role.SYSTEM_ADMIN)}))
    assert refused(verdict(http, a, made["id"], by=holder)) == "own_position"
    assert ok(verdict(http, a, made["id"]))["status"] == "approved"
    assert refused(verdict(http, a, made["id"], "reject", note_ar="رجوع")) == "wrong_status"
    states = {d: on(http, first, d)["state"]
              for d in ("2025-12-31", "2026-01-01", "2026-12-31", "2027-01-01")}  # fmt: skip
    assert list(states.values()) == ["vacant", "held", "held", "vacant"]  # الطرفان داخلان
    assert on(http, first, "2026-05-01")["holder"]["user_id"] == str(who)
    assert ok(http.get(f"/org/positions/{first}/holder"))["on"]  # اليوم إن لم يُذكر


def test_a_rejected_link_needs_a_reason_and_has_no_effect(http, ready):
    a, (first, *_), who = ready
    made = ok(propose(http, a, first, who), 201)
    assert fields(verdict(http, a, made["id"], "reject")) == {"note_ar"}
    assert fields(verdict(http, a, made["id"], "maybe")) == {"decision"}
    done = ok(verdict(http, a, made["id"], "reject", note_ar="وظيفة أخرى"))
    assert (done["status"], done["note_ar"]) == ("rejected", "وظيفة أخرى")
    assert on(http, first, "2026-05-01")["state"] == "vacant"


def test_a_bad_request_names_its_fields(http, ready):
    a, (first, *_), who = ready
    _as(http, person(a, Role.SYSTEM_ADMIN))
    response = http.post("/org/position-links", json={"starts_on": GONE, "email": "x@y.test"})
    assert fields(response) == {"position_id", "user_id", "starts_on", "email"}
    assert fields(propose(http, a, "س", who, ends="2025-12-31")) == {"position_id", "ends_on"}
    assert fields(propose(http, a, first, who, starts="20260101")) == {"starts_on"}
    assert refused(http.get("/org/position-links", params={"status": "x"}), 422) == "invalid_page"


def test_no_link_is_inferred_from_a_name(http, ready, database):
    """في الهيكل شخص بوظيفة، ومستخدم بالاسم نفسه: الوظيفة شاغرة حتى يُسجل الربط."""
    a, _, _ = ready
    with database.app_scope(a.id) as conn:
        name, position = conn.execute(
            "SELECT name_ar, position_id FROM organization.people WHERE position_id IS NOT NULL"
        ).fetchone()
    user(database, a, name)
    assert on(http, position, "2026-05-01")["state"] == "vacant"


def test_the_account_and_the_unit_are_checked_again_at_approval(http, ready, database):
    a, (first, second, *_), who = ready
    assert propose(http, a, uuid.uuid4(), who).status_code == 404
    assert propose(http, a, first, uuid.uuid4()).status_code == 404
    made, other = ok(propose(http, a, first, who), 201), user(database, a)
    later = ok(propose(http, a, second, other), 201)
    with database.app_scope(a.id) as conn:
        conn.execute("UPDATE identity.users SET status = 'disabled' WHERE id = %s", (who,))
        unit = "(SELECT unit_id FROM organization.positions WHERE id = %s)"
        conn.execute(
            "UPDATE organization.units SET status = 'inactive' WHERE id = " + unit,  # noqa: S608
            (second,),
        )
    assert refused(verdict(http, a, made["id"])) == "user_disabled"
    assert refused(propose(http, a, first, who)) == "user_disabled"
    assert refused(verdict(http, a, later["id"])) == "position_inactive"


# --- التقاطع ---


def test_a_position_has_one_holder_a_day(http, ready, database):
    a, (first, *_), who = ready
    other = user(database, a, "علي")
    rival = ok(propose(http, a, first, other, "2026-06-01"), 201)  # معلقان متنافسان
    linked(http, a, first, who, "2026-01-01", "2026-06-30")
    response = verdict(http, a, rival["id"])
    assert refused(response) == "position_taken"
    assert "2026-01-01" in response.json()["detail"]["message"]
    for starts, ends in [("2026-06-30", None), ("2025-01-01", "2026-01-01"),
                         ("2025-01-01", None), ("2026-02-01", "2026-02-02")]:  # fmt: skip
        assert refused(propose(http, a, first, other, starts, ends)) == "position_taken"
        assert refused(propose(http, a, first, who, starts, ends)) == "position_taken"
    linked(http, a, first, other, "2026-07-01")
    assert on(http, first, "2026-07-01")["holder"]["user_id"] == str(other)
    assert refused(propose(http, a, first, who, "2027-01-01")) == "position_taken"


def test_one_person_in_two_positions_is_allowed_and_shown(http, ready):
    a, (first, second, *_), who = ready
    linked(http, a, first, who, "2026-01-01", "2026-06-30")
    apart = ok(propose(http, a, second, who, "2026-07-01"), 201)
    assert apart["also_holds"] == []
    both = ok(propose(http, a, second, who, "2026-06-01"), 201)
    assert both["also_holds"] == [first]
    assert ok(verdict(http, a, both["id"]))["also_holds"] == [first]


def test_two_approvals_at_once_leave_one_holder(http, ready, database):
    a, (first, *_), who = ready
    made = [ok(propose(http, a, first, u), 201)["id"] for u in (who, user(database, a))]
    results, gate = [], threading.Barrier(2)

    def approve(link):
        with database.app_conn() as conn:
            gate.wait()
            try:
                with tenant_scope(conn, a.id):
                    holders_record.decide(conn, "position_holders", uuid.UUID(link), "approved",
                                          uuid.uuid4(), T0, None)  # fmt: skip
                results.append("approved")
            except psycopg.errors.ExclusionViolation:
                results.append("refused")

    threads = [threading.Thread(target=approve, args=(link,)) for link in made]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == ["approved", "refused"]


# --- الإنهاء والشغور ---


def test_an_ending_needs_another_person_and_leaves_the_position_vacant(http, ready, database):
    a, (first, *_), who = ready
    link = linked(http, a, first, who)["id"]
    clerk = person(a, Role.SYSTEM_ADMIN)
    asked = ok(end(http, a, link, "2026-03-31", by=clerk), 201)
    [pending] = asked["endings"]
    assert asked["ends_on"] is None and pending["status"] == "pending"
    assert on(http, first, "2026-04-01")["state"] == "held"  # المقترح لا أثر له
    assert refused(end(http, a, link, "2026-02-01")) == "ending_pending"
    assert verdict(http, a, pending["id"], by=clerk, kind="endings").status_code == 403
    holder = Subject(who, a.id, frozenset({Grant(Role.SYSTEM_ADMIN)}))
    assert refused(verdict(http, a, pending["id"], by=holder, kind="endings")) == "own_position"
    done = ok(verdict(http, a, pending["id"], kind="endings"))
    assert (done["ends_on"], done["endings"][0]["status"]) == ("2026-03-31", "approved")
    assert on(http, first, "2026-03-31")["state"] == "held"
    assert on(http, first, "2026-04-01")["state"] == "vacant"
    assert refused(verdict(http, a, pending["id"], kind="endings")) == "wrong_status"
    linked(http, a, first, user(database, a), "2026-04-01")


def test_an_ending_only_shortens_an_approved_link(http, ready):
    a, (first, second, *_), who = ready
    waiting = ok(propose(http, a, second, who), 201)["id"]
    assert refused(end(http, a, waiting, "2026-03-31")) == "wrong_status"
    link = linked(http, a, first, who, "2026-02-01", "2026-06-30")["id"]
    for day in ("2026-06-30", "2026-08-01", "2026-01-30", GONE):
        assert fields(end(http, a, link, day)) == {"ends_on"}
    [kept] = ok(end(http, a, link, "2026-03-31"), 201)["endings"]
    ok(verdict(http, a, kept["id"], "reject", kind="endings", note_ar="ما زال في وظيفته"))
    assert on(http, first, "2026-06-30")["state"] == "held"
    asked = ok(end(http, a, link, "2026-01-31"), 201)["endings"][-1]
    ok(verdict(http, a, asked["id"], kind="endings"))  # اليوم السابق للبداية: أُلغي كله
    assert on(http, first, "2026-02-01")["state"] == "vacant"
    linked(http, a, first, who, "2026-01-01")


# --- البيانات الشخصية والتدقيق والعقد ---


def test_every_write_is_audited_without_names_or_text(http, ready, database):
    a, (first, *_), who = ready
    link = linked(http, a, first, who)["id"]
    asked = ok(end(http, a, link, "2026-03-31"), 201)["endings"][0]["id"]
    ok(verdict(http, a, asked, "reject", kind="endings", note_ar="سبب سري"))
    refused(propose(http, a, first, who))
    base = {"position_id": first, "user_id": str(who), "starts_on": "2026-01-01", "ends_on": None}
    ending = {"ending_id": asked, "ending_on": "2026-03-31", "status": "approved", **base}
    expected = {
        "org.position_link_saved": {**base, "status": "pending"},
        "org.position_link_decided": {**base, "status": "approved"},
        "org.position_ending_saved": {**ending, "ending_status": "pending"},
        "org.position_ending_decided": {**ending, "ending_status": "rejected"},
        "org.write_rejected": {"operation": "position_link_save", "code": "position_taken",
                               "errors": 0},
    }  # fmt: skip
    seen = []
    for action, details in expected.items():
        [event] = audits(database, a, action)
        assert event["details"] == details
        seen.append(event)
    text = json.dumps(seen, ensure_ascii=False)
    assert NAME not in text and "سبب سري" not in text and "انتقال" not in text


def test_the_audit_names_the_ending_written_when_the_clock_does_not_move(
    http, ready, database, monkeypatch
):
    """إنهاءات متتابعة في لحظة واحدة: كل حدث يسمي إنهاءه، لا أحدث صف بالساعة."""
    a, (first, *_), who = ready
    link = linked(http, a, first, who)["id"]
    now = datetime.now(UTC)
    monkeypatch.setattr(HolderService.__init__, "__defaults__", (lambda: now,))
    days = [f"2026-0{month}-01" for month in range(3, 9)]
    for day in days:
        asked = ok(end(http, a, link, day), 201)["endings"]
        [pending] = [e["id"] for e in asked if e["status"] == "pending"]
        ok(verdict(http, a, pending, "reject", kind="endings", note_ar="سبب"))
    for action in ("org.position_ending_saved", "org.position_ending_decided"):
        assert sorted(e["details"]["ending_on"] for e in audits(database, a, action)) == days


def test_revealing_a_holder_is_audited_and_masking_is_not(http, ready, database):
    a, (first, *_), who = ready
    linked(http, a, first, who)
    before = len(audits(database, a, "org.personal_read"))
    _as(http, person(a, Role.REVIEWER))
    masked = on(http, first, "2026-05-01")
    assert masked["state"] == "held" and NAME not in json.dumps(masked, ensure_ascii=False)
    assert str(who) not in json.dumps(masked)
    assert len(audits(database, a, "org.personal_read")) == before
    _as(http, a.admin())
    assert on(http, first, "2026-05-01")["holder"]["user_name_ar"] == NAME
    assert len(audits(database, a, "org.personal_read")) == before + 1


def test_nothing_is_linked_before_the_contract(http, orgs, without_link_contracts, database):
    a, _ = orgs
    seeded(http, a)
    first, who = positions(database, a)[0], user(database, a)
    assert refused(propose(http, a, first, who)) == "contract_pending"
    assert refused(http.get("/org/position-links")) == "contract_pending"
    assert refused(http.get(f"/org/positions/{first}/holder")) == "contract_pending"
    assert refused(verdict(http, a, uuid.uuid4())) == "contract_pending"
    assert refused(end(http, a, uuid.uuid4(), "2026-03-01")) == "contract_pending"
    with database.app_scope(a.id) as conn:
        assert conn.execute("SELECT count(*) FROM organization.position_holders").fetchone() == (0,)


# --- القاعدة نفسها ---


def test_the_database_keeps_the_links(http, ready, database):
    a, (first, second, *_), who = ready
    link = linked(http, a, first, who, "2026-01-01", "2026-12-31")["id"]
    waiting = ok(propose(http, a, second, who), 201)["id"]
    asked = ok(end(http, a, link, "2026-03-31"), 201)["endings"][0]["id"]
    links = "UPDATE organization.position_holders SET "
    endings = "UPDATE organization.position_endings SET "
    free = "status = 'approved', decided_at = now(), decided_by = "
    refusals = [
        links + f"ends_on = '2026-02-01' WHERE id = '{link}'",  # بلا إنهاء معتمد
        links + f"ends_on = NULL WHERE id = '{link}'",
        links + f"user_id = '{a.admin_id}' WHERE id = '{link}'",
        links + f"position_id = '{first}' WHERE id = '{waiting}'",
        links + free + f"created_by WHERE id = '{waiting}'",
        links + free + f"user_id WHERE id = '{waiting}'",
        links + f"status = 'rejected', decided_at = now(), decided_by = '{link}'"
        f" WHERE id = '{waiting}'",  # رفض بلا سبب
        endings + free + f"created_by WHERE id = '{asked}'",
        endings + free + f"'{who}' WHERE id = '{asked}'",
        endings + f"ends_on = '2026-01-05' WHERE id = '{asked}'",
        f"DELETE FROM organization.position_endings WHERE id = '{asked}'",  # noqa: S608
        f"DELETE FROM organization.position_holders WHERE id = '{waiting}'",  # noqa: S608
        "INSERT INTO organization.position_holders"  # noqa: S608
        " (tenant_id, id, position_id, user_id, starts_on,"
        " status, created_by, created_at, decided_by, decided_at) SELECT tenant_id,"
        " gen_random_uuid(), position_id, user_id, '2030-01-01', 'approved', created_by, now(),"
        f" gen_random_uuid(), now() FROM organization.position_holders WHERE id = '{link}'",
        "INSERT INTO organization.position_endings"  # noqa: S608
        " (tenant_id, id, holder_id, ends_on, reason_ar,"
        " created_by, created_at) SELECT tenant_id, gen_random_uuid(), id, '2026-03-01', 'س',"
        f" created_by, now() FROM organization.position_holders WHERE id = '{waiting}'",
    ]
    with database.owner_conn() as conn:
        for statement in refusals:
            with pytest.raises(psycopg.errors.CheckViolation), tenant_scope(conn, a.id):
                conn.execute(statement)
    with database.app_scope(a.id) as conn:
        held = holders_record.holder_on(conn, uuid.UUID(first), date(2026, 12, 31))
    assert held is not None and str(held.id) == link


def test_the_department_scope_never_links(http, orgs, link_contracts, database):
    """منحة إدارة بصلاحية الهيكل تكتب هيكل إدارتها ولا تربط به أحداً."""
    a, _ = orgs
    units = seeded(http, a)
    scope = Scope(ScopeKind.DEPARTMENT, units["S1.D1"])
    keeper = Subject(
        uuid.uuid4(), a.id, frozenset({Grant(Role.CRITERION_OWNER, scope, manages_structure=True)})
    )
    first, who = positions(database, a)[0], user(database, a)
    assert propose(http, a, first, who, by=keeper).status_code == 403


# --- صندوق الاعتماد (T-211-cont) ---


def test_links_and_endings_wait_for_a_third_person_without_naming_the_user(ready, http, database):
    org, places, who = ready
    service = HolderService(KnowledgeSettings.from_defaults())
    admin, other = person(org, Role.SYSTEM_ADMIN), person(org, Role.SYSTEM_ADMIN)
    link = ok(propose(http, org, places[0], who, by=admin), 201)
    holder = Subject(who, org.id, frozenset({Grant(Role.SYSTEM_ADMIN)}))
    assert ids(waiting(database, service, admin, "links")) == (set(), 1)
    assert ids(waiting(database, service, holder, "links")) == (set(), 1)  # يخص وظيفته
    assert waiting(database, service, person(org, Role.REVIEWER), "links") == ([], 0)
    [[item], _] = waiting(database, service, other, "links")
    assert (item["id"], item["position_id"]) == (link["id"], places[0])
    assert NAME not in str(item) and str(who) not in str(item)
    assert waiting(database, service, other, "endings") == ([], 0)
    ok(verdict(http, org, link["id"], by=other))
    assert waiting(database, service, other, "links") == ([], 0)
    ending = ok(end(http, org, link["id"], "2026-06-30", by=admin), 201)
    [[item], _] = waiting(database, service, other, "endings")
    assert item["link_id"] == link["id"] and "2026-06-30" in item["text_ar"]
    ok(verdict(http, org, item["id"], by=other, kind="endings"))
    assert waiting(database, service, other, "endings") == ([], 0) and ending
