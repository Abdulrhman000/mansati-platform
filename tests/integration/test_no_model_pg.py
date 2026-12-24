"""T-207-cont على PostgreSQL حقيقي: إقرار أن الإجراء لا يستعمل نموذجاً (C31؛ DS-07.R003، Q-339).
بدليل، وبيد شخصين، ويسقط بأول استدعاء مربوط؛ وبلا إقرار قائم لا صافي. الخدمة والقاعدة
تفرضان ذلك معاً."""

from __future__ import annotations

import itertools
import uuid
from datetime import UTC, datetime

import psycopg
import pytest

from app.measurement import net, statements
from app.measurement.statements import EVENTS
from app.shared.contracts import load_schema
from tests.inbox_helpers import ids, waiting
from tests.integration.test_measurement_pg import (  # noqa: F401
    CONTRIBUTOR,
    OWNER,
    REVIEWER,
    http,
    org_http,
    two_roles,
    world,
    zb_http,
)
from tests.integration.test_net_saving_pg import (
    LOCAL,
    compute,
    lacking,
    linked,
    shown,
    verified,
)
from tests.integration.test_organization_api_pg import _as
from tests.integration.test_zb_baseline_pg import (  # noqa: F401
    ROLES,
    audits,
    orgs,
    person,
)
from tests.integration.test_zb_triage_pg import ok, refused
from tests.proposed_contracts import (  # noqa: F401
    cost_contracts,
    no_model_contracts,
    roi_contracts,
    without_no_model_contracts,
    zb_contracts,
)

MARCH = datetime(2026, 3, 5, 9, 0, tzinfo=UTC)


@pytest.fixture
def desk(world, no_model_contracts):  # noqa: F811
    return world


def path(desk):
    return f"/measurement/procedures/{desk.doc['id']}/no-model-statements"


def state(desk, who=None, evidence=None):
    item = evidence or desk.evidence()
    _as(desk.http, who or person(desk.org, CONTRIBUTOR))
    return desk.http.post(path(desk), json={"evidence_item_id": item})


def decide(desk, made, verb="approve", who=None, **body):
    _as(desk.http, who or person(desk.org, REVIEWER))
    return desk.http.post(f"/measurement/no-model-statements/{made['id']}/{verb}", json=body)


def stated(desk):
    return ok(decide(desk, ok(state(desk))))


def rows(desk, sql):
    with desk.db.app_scope(desk.org.id) as conn:
        return conn.execute(sql).fetchall()


# --- الأثر على الصافي ---


def test_the_net_appears_only_after_a_second_person_approves(desk):
    entry = desk.counted_saving()
    assert lacking(desk, entry) == ["no_linked_calls"]
    made = ok(state(desk))
    assert (made["status"], made["void"]) == ("pending", False)
    assert lacking(desk, entry) == ["no_linked_calls"]  # المعلق لا يكفي
    ok(decide(desk, made))
    assert lacking(desk, entry) == ["not_computed"]
    done = ok(compute(desk, entry))["net"]
    assert (done["model_cost"], done["amount"]) == ("0.00", "100.50")
    assert done["label_ar"] == net.STATED_AR and done["no_model_statement_id"] == made["id"]
    assert made["evidence_item_id"] in done["proof"]["output"]["evidence_item_ids"]
    assert verified(desk, entry)["net"]["engine_id"] == net.STATED_ENGINE
    [total] = desk.summary()["currencies"]
    assert (total["net"]["amount"], total["net"]["label_ar"]) == ("100.50", net.STATED_AR)
    assert ok(compute(desk, entry))["net"] == done  # لا سجل ثانياً بالمدخلات نفسها
    assert rows(desk, "SELECT count(*) FROM measurement.net_savings") == [(1,)]


@pytest.mark.parametrize("when", [None, MARCH], ids=["in_the_period", "after_the_period"])
def test_the_first_linked_call_voids_it(desk, when):
    entry, made = desk.counted_saving(), stated(desk)
    ok(compute(desk, entry))
    linked(desk, status="blocked_by_cap", input_tokens=None, output_tokens=None)
    assert shown(desk, entry)["net"]["amount"] == "100.50"  # الممنوع لم يشغّل نموذجاً
    linked(desk, **({} if when is None else {"started_at": when}))
    assert lacking(desk, entry) == ["local_cost_unset" if when is None else "statement_void"]
    assert refused(compute(desk, entry)) == "net_incomplete"
    _as(desk.http, person(desk.org, REVIEWER))
    [item] = ok(desk.http.get(path(desk)))["items"]
    assert item["void"] and item["void_ar"] == statements.VOID_AR and item["status"] == "approved"
    ok(decide(desk, made, "withdraw", note_ar="شُغّل نموذج"))
    assert refused(state(desk)) == "model_ran"  # ولا إقرار بعده


def test_a_net_from_calls_replaces_the_stated_one(desk):
    entry = desk.counted_saving()
    stated(desk)
    ok(compute(desk, entry))
    linked(desk)
    desk.reference(**LOCAL)
    assert lacking(desk, entry) == ["not_computed"]
    done = ok(compute(desk, entry))["net"]
    assert (done["amount"], done["label_ar"]) == ("85.50", net.NET_AR)
    assert done["no_model_statement_id"] is None


def test_a_call_between_the_two_people_stops_the_approval(desk):
    made = ok(state(desk))
    linked(desk)
    assert refused(decide(desk, made)) == "model_ran"
    ok(decide(desk, made, "reject", note_ar="شُغّل نموذج"))


def test_a_withdrawn_statement_or_a_lapsed_evidence_removes_the_net(desk):
    entry, made = desk.counted_saving(), stated(desk)
    ok(compute(desk, entry))
    desk.reject_evidence(made["evidence_item_id"])
    assert lacking(desk, entry) == ["statement_lapsed"]
    assert refused(state(desk)) == "already_stated"
    ok(decide(desk, made, "withdraw", note_ar="توقف الدليل"))
    assert lacking(desk, entry) == ["no_linked_calls"]
    stated(desk)
    assert lacking(desk, entry) == ["not_computed"]  # إقرار آخر يعني حساباً آخر


# --- الدليل والقرار ---


def test_it_needs_counted_evidence_and_a_reason_to_end_it(desk):
    item = desk.evidence()
    desk.reject_evidence(item)
    assert refused(state(desk, evidence=item)) == "evidence_not_approved"
    made = ok(state(desk))
    assert decide(desk, made, "reject").status_code == 422
    assert refused(decide(desk, made, "withdraw", note_ar="سبب")) == "not_decidable"
    ok(decide(desk, made))
    assert refused(decide(desk, made)) == "not_decidable"
    assert decide(desk, {"id": uuid.uuid4()}).status_code == 404
    _as(desk.http, person(desk.org, CONTRIBUTOR))
    assert desk.http.post(path(desk), json={"evidence_item_id": item, "x": 1}).status_code == 422


def test_who_recorded_it_does_not_decide_it(desk):
    both = two_roles(desk.org)
    made = ok(state(desk, both))
    assert decide(desk, made, who=both).status_code == 403
    ok(decide(desk, made))
    assert decide(desk, made, "withdraw", who=both, note_ar="سبب").status_code == 403


@pytest.mark.parametrize(
    ("role", "scope"), list(itertools.product(ROLES, ["tenant", "department", "other_department"]))
)
def test_permission_matrix(desk, role, scope):
    item = desk.evidence(unit_id=str(desk.units["S1.D1"]))
    made = ok(state(desk, evidence=item))
    who, reach = person(desk.org, role, scope, desk.units), scope != "other_department"
    decides, records = role == REVIEWER and reach, role in (OWNER, CONTRIBUTOR) and reach
    _as(desk.http, who)
    assert desk.http.get(path(desk)).status_code == (200 if decides or records else 403)
    assert decide(desk, made, who=who).status_code == (200 if decides else 403)
    if not decides:
        ok(decide(desk, made))
    assert decide(desk, made, "withdraw", who, note_ar="سبب").status_code == (
        200 if decides else 403)  # fmt: skip
    if not decides:
        ok(decide(desk, made, "withdraw", note_ar="سبب"))
    assert state(desk, who, item).status_code == (200 if records else 403)


# --- القاعدة ---


def _insert(desk, by=None, status="pending"):
    return ("INSERT INTO measurement.no_model_statements (tenant_id, id, procedure_id,"
            " evidence_item_id, status, created_by, created_at) VALUES (%s,%s,%s,%s,%s,%s, now())",
            (desk.org.id, uuid.uuid4(), desk.doc["id"], desk.evidence(), status,
             by or uuid.uuid4()))  # fmt: skip


def _fails(desk, sql, params=()):
    with (
        pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.InsufficientPrivilege)),
        desk.db.app_scope(desk.org.id) as conn,
    ):
        conn.execute(sql, params)


def test_the_database_holds_the_same_rules(desk):
    _fails(desk, *_insert(desk, status="approved"))
    made, by = (
        ok(state(desk)),
        rows(desk, "SELECT created_by FROM measurement.no_model_statements")[0][0],
    )
    decide_sql = ("UPDATE measurement.no_model_statements SET status = 'approved', decided_by = %s,"
                  " decided_at = now()")  # fmt: skip
    _fails(desk, decide_sql, (by,))  # من سجله
    _fails(
        desk, "UPDATE measurement.no_model_statements SET evidence_item_id = %s", (uuid.uuid4(),)
    )
    _fails(desk, "DELETE FROM measurement.no_model_statements")
    linked(desk)
    _fails(desk, decide_sql, (uuid.uuid4(),))  # بعد استدعاء مربوط
    ok(decide(desk, made, "reject", note_ar="شُغّل نموذج"))
    _fails(desk, *_insert(desk))


def test_the_database_refuses_a_net_without_calls_or_a_standing_statement(desk):
    entry = desk.counted_saving()
    made = ok(state(desk))
    record = shown(desk, entry)["decision_record_id"]
    sql = ("INSERT INTO measurement.net_savings (tenant_id, entry_id, model_cost, amount, currency,"
           " decision_record_id, no_model_statement_id, created_by, created_at)"
           " VALUES (%s, %s, %s, %s, 'XTS', %s, %s, %s, now())")  # fmt: skip
    row = (desk.org.id, entry["id"], "0.00", "100.50", record)
    _fails(desk, sql, (*row, None, uuid.uuid4()))
    _fails(desk, sql, (*row, made["id"], uuid.uuid4()))  # معلق
    ok(decide(desk, made))
    cost = (desk.org.id, entry["id"], "1.00", "99.50", record)
    _fails(desk, sql, (*cost, made["id"], uuid.uuid4()))  # الإقرار تكلفته صفر
    linked(desk)
    _fails(desk, sql, (*row, made["id"], uuid.uuid4()))  # سقط


def test_another_tenant_sees_nothing(desk, orgs):  # noqa: F811
    made = stated(desk)
    _as(desk.http, person(orgs[1], REVIEWER))
    assert desk.http.get(path(desk)).status_code in (403, 404)
    assert decide(desk, made, "withdraw", who=person(orgs[1], REVIEWER),
                  note_ar="سبب").status_code == 404  # fmt: skip
    with desk.db.app_scope(orgs[1].id) as conn:
        found = conn.execute("SELECT count(*) FROM measurement.no_model_statements").fetchone()
    assert found == (0,)


# --- التدقيق والعقد ---


def test_every_step_is_audited_without_the_note(desk):
    made = stated(desk)
    ok(decide(desk, made, "withdraw", note_ar="نص السبب"))
    assert decide(desk, made).status_code == 409
    for event in EVENTS:
        found = audits(desk.db, desk.org, event)
        assert len(found) == (event != "roi.no_model_rejected"), event
        assert all(e["resource"]["id"] == made["id"] and "نص السبب" not in str(e) for e in found)
    refusals = audits(desk.db, desk.org, "roi.write_rejected")
    assert refusals[-1]["details"] == {"operation": "no_model_approved", "code": "not_decidable"}


def test_nothing_is_written_before_the_contract(world, without_no_model_contracts):  # noqa: F811
    entry = world.counted_saving()
    assert refused(state(world)) == "contract_pending"
    _as(world.http, person(world.org, REVIEWER))
    assert refused(world.http.get(path(world))) == "contract_pending"
    assert lacking(world, entry) == ["no_linked_calls"]
    assert rows(world, "SELECT count(*) FROM measurement.no_model_statements") == [(0,)]


def test_the_events_are_the_proposed_ones(desk):
    assert set(EVENTS) <= set(load_schema("audit-event")["properties"]["action"]["enum"])


# --- صندوق الاعتماد (T-211-cont) ---


def test_a_statement_and_a_series_link_wait_for_another_person(desk):
    service, both = desk.http.app.state.measurement, two_roles(desk.org)
    made = ok(state(desk, who=both))
    assert ids(waiting(desk.db, service, both, "statements")) == (set(), 1)
    assert waiting(desk.db, service, person(desk.org, CONTRIBUTOR), "statements") == ([], 0)
    reviewer = person(desk.org, REVIEWER)
    [[item], _] = waiting(desk.db, service, reviewer, "statements")
    assert (item["id"], item["evidence_item_ids"]) == (made["id"], [made["evidence_item_id"]])
    assert item["title_ar"] == desk.doc["title_ar"]
    ok(decide(desk, made))
    assert waiting(desk.db, service, reviewer, "statements") == ([], 0)


def test_a_pending_series_link_waits_with_the_evidence_of_its_series(desk):
    service, reviewer = desk.http.app.state.measurement, person(desk.org, REVIEWER)
    series = desk.series("hours", "lower_is_better", {"2026-02": "2.5"})
    link = desk.link_series(series, "duration", approve=False)
    [[item], _] = waiting(desk.db, service, reviewer, "series_links")
    assert item["id"] == link["id"] and item["evidence_item_ids"]
    ok(desk.decide_series(link))
    assert waiting(desk.db, service, reviewer, "series_links") == ([], 0)
