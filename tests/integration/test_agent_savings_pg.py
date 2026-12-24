# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-208-cont على PostgreSQL حقيقي: أثر الوكيل حصته من وفر مقيس معتمد سماه مساهماً، ولا شيء غيرها
(C24، C31؛ DS-07.R008، DS-09.R005، Q-336 البند 2)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime

import pytest

from app.maturity.api import RndFactory
from app.policy.api import Role
from tests.integration.test_maturity_pg import Desk, plain
from tests.integration.test_measurement_pg import (  # noqa: F401
    FEB,
    MAR,
    http,
    org_http,
    orgs,
    person,
    roi_contracts,
    shared_by_two,
    world,
    zb_contracts,
    zb_http,
)
from tests.integration.test_zb_triage_pg import ok, refused
from tests.proposed_contracts import (  # noqa: F401
    link_contracts,
    maturity_contracts,
    rnd_contracts,
    rnd_factory_contracts,
    spec_contracts,
)

EMPTY = {"value": None, "reason": "not_linked", "record_ids": []}


@pytest.fixture
def desk(database, world, maturity_contracts):
    """وكيل منشور على إجراء القياس، عمل في فبراير، وبطاقته في 10 مارس."""
    made = Desk(database, world.http, (world.org,))
    made.clock.now = datetime(2026, 2, 10, 9, tzinfo=UTC)
    made.policy()
    made.agent = plain(made)
    built(made, made.agent, world.doc["id"])
    made.work("a")
    made.clock.now = datetime(2026, 3, 10, 9, tzinfo=UTC)
    return made


def built(desk, agent, procedure):
    """بناء منشور لهذا الوكيل من مسار الإجراء، قيداً مباشراً: للمصنع اختباراته."""
    by, now = desk.admin.user_id, desk.clock.now
    with desk.db.owner_conn() as conn:
        conn.execute("SET session_replication_role = replica")
        conn.execute(
            "INSERT INTO studio.builds (tenant_id, id, source, domain, status, body, editors,"
            " revision, seal, created_by, created_at, updated_at, submitted_by, submitted_at,"
            " deployed_by, deployed_at, agent_ids) VALUES (%s,%s,'agent_spec','excellence',"
            "'deployed',%s,%s,1,repeat('a',64),%s,%s,%s,%s,%s,%s,%s,%s)",
            (desk.org.id, uuid.uuid4(), json.dumps({"spec": {"procedure_id": procedure}}), [by],
             by, now, now, by, now, by, now, json.dumps({"one": agent})))  # fmt: skip


def named(world, agent, **fields):
    """وفر يشترك فيه نموذج موحد والوكيل المسمى."""
    body = {**world.ready(), **shared_by_two(world), **fields}
    body["contributors"][1]["agent_id"] = agent
    return body


def impact(desk, who=None):
    return desk.card(who or desk.someone(Role.REVIEWER))["figures"]["impact"]


def test_the_card_shows_the_approved_share_of_the_agent_alone(desk, world):
    entry = ok(world.record(named(world, desk.agent)))
    assert {c["key"]: c["agent_id"] for c in entry["contributors"]} == {
        "form": None, "agent": desk.agent}  # fmt: skip
    assert impact(desk) == EMPTY  # لا أثر قبل اعتماد شخص آخر
    ok(world.decide(entry))
    found = impact(desk)
    assert (found["value"], found["record_ids"]) == ("2.0000", [entry["id"]])
    assert found["amounts"] == [{"currency": "XTS", "amount": "40.20"}]
    assert "قبل خصم تكلفة" in found["label_ar"]
    other, desk.agent = desk.agent, plain(desk)
    assert impact(desk) == EMPTY  # وكيل آخر لا يحمله
    desk.agent = other
    score = desk.score()  # ولا يصير درجة أثر بلا معادلة معتمدة
    assert score["dimensions"]["impact"]["value"] is None
    desk.clock.now = datetime(2026, 12, 20, 9, tzinfo=UTC)
    assert impact(desk) == EMPTY  # قيد خارج فترة البطاقة


def test_an_unnamed_saving_on_its_procedure_is_not_its_impact(desk, world):
    ok(world.decide(ok(world.record({**world.ready(), **shared_by_two(world)}))))
    assert impact(desk) == EMPTY


def test_hours_without_a_cost_have_no_amount(desk, world):
    world.link()
    body = {**world.body(**world.measured_period()), **shared_by_two(world)}
    body["contributors"][1]["agent_id"] = desk.agent
    ok(world.decide(ok(world.record(body))))
    assert (impact(desk)["value"], impact(desk)["amounts"]) == ("2.0000", [])


def test_a_lapsed_saving_leaves_the_card(desk, world):
    entry = ok(world.decide(ok(world.record(named(world, desk.agent)))))
    world.reject_evidence(entry["evidence_item_ids"][0])
    assert impact(desk) == EMPTY


def test_a_share_the_reader_may_not_see_is_not_shown_as_a_partial_total(desk, world):
    ok(world.decide(ok(world.record(named(world, desk.agent)))))
    assert impact(desk, desk.admin) == {**EMPTY, "reason": "not_permitted"}  # بلا roi.read
    desk.agent = plain(desk)
    assert impact(desk, desk.admin) == EMPTY


def test_only_an_agent_that_worked_on_the_procedure_may_be_named(desk, world):
    body = named(world, plain(desk))
    assert refused(world.record(body)) == "agent_not_on_procedure"
    body["contributors"][1]["agent_id"] = str(uuid.uuid4())
    assert refused(world.record(body)) == "agent_not_on_procedure"
    body["contributors"][1]["agent_id"] = "x"
    assert ok(world.record(body), 422)["detail"]["field"] == "agent_id"
    for item in body["contributors"]:
        item["agent_id"] = desk.agent
    assert ok(world.record(body), 422)["detail"]["field"] == "agent_id"
    body["contributors"][0].pop("agent_id")
    assert refused(world.record({**body, "period": MAR})) == "agent_did_not_run"
    ok(world.record({**body, "period": FEB}))


def test_another_tenant_has_no_impact(desk, world, orgs):
    ok(world.decide(ok(world.record(named(world, desk.agent)))))
    other = person(orgs[1], Role.SYSTEM_ADMIN)
    ok(desk.get(other, f"/agents/{desk.agent}/performance"), 404)


# --- أرقام البحث والتطوير (T-209-cont): «ثبت أثره» من الدفتر وحده ---


def implemented(desk, old, new, procedure):
    """دراسة اجتازت لوكيل ``old`` ونُشر منها ``new``، قيداً مباشراً: للمصنع اختباراته."""
    by, now, study, build = desk.admin.user_id, desk.clock.now, uuid.uuid4(), uuid.uuid4()
    with desk.db.owner_conn() as conn:
        conn.execute("SET session_replication_role = replica")
        conn.execute(
            "INSERT INTO maturity.rnd_studies (tenant_id, id, signal, subject_key, agent_id,"
            " policy_version, decision_record_id, value, status, opened_at)"
            " VALUES (%s,%s,'drift',%s,%s,1,%s,50,'passed',%s)",
            (desk.org.id, study, f"agent:{old}:rejection", old, uuid.uuid4(), now))  # fmt: skip
        conn.execute(
            "INSERT INTO studio.builds (tenant_id, id, source, domain, status, body, editors,"
            " revision, seal, created_by, created_at, updated_at, submitted_by, submitted_at,"
            " deployed_by, deployed_at, agent_ids) VALUES (%s,%s,'rnd_study','excellence',"
            "'deployed',%s,%s,1,repeat('b',64),%s,%s,%s,%s,%s,%s,%s,%s)",
            (desk.org.id, build, json.dumps({"study": {"procedure_id": procedure}}), [by],
             by, now, now, by, now, by, now, json.dumps({"one": new})))  # fmt: skip
        conn.execute("INSERT INTO studio.study_links VALUES (%s,%s,%s)",
                     (desk.org.id, build, study))  # fmt: skip
    return str(study)


def test_an_improvement_is_proven_only_by_a_counted_entry_of_the_new_agent(
    database, world, rnd_factory_contracts
):
    desk = Desk(database, world.http, (world.org,))
    desk.clock.now = datetime(2026, 1, 31, 9, tzinfo=UTC)
    old, new = plain(desk), plain(desk)
    study = implemented(desk, old, new, world.doc["id"])
    desk.clock.now = datetime(2026, 2, 10, 9, tzinfo=UTC)
    desk.work("a", agent=new)
    desk.clock.now = datetime(2026, 3, 10, 9, tzinfo=UTC)
    world.http.app.state.rnd = RndFactory(clock=desk.clock)

    def proven(who=None):
        path = f"/rnd/agents/{old}/figures"
        return ok(desk.get(who or desk.someone(Role.REVIEWER), path))["proven"]

    entry = ok(world.record(named(world, new)))
    assert (proven()["value"], proven()["reason"]) == (None, "no_counted_entry")  # لم يُعتمد بعد
    ok(world.decide(entry))
    assert (proven()["value"], proven()["studies"], proven()["entries"]) == (
        1, [study], [entry["id"]])  # fmt: skip
    ok(desk.get(desk.admin, f"/rnd/agents/{old}/figures"), 403)
    world.reject_evidence(entry["evidence_item_ids"][0])  # سقط دليله
    assert (proven()["value"], proven()["entries"]) == (None, [])
