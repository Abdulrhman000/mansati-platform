# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-208-cont على PostgreSQL حقيقي: سقوط التفويض وسحبه، والدرجة المجدولة، وأثر الوكيل من الوفر الذي
يسميه (C24، C31؛ DS-09.R005، DS-09.R013، Q-336 البنود 2 و 10 و 11)."""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import timedelta

import psycopg
import pytest

from app.agents.api import load_agent
from app.audit.jobs import REGISTRY, JobContext, fire_due
from app.maturity import jobs, service
from app.maturity.api import configure_jobs, lapse_code
from app.policy.api import Role
from app.shared.tenancy import tenant_scope
from tests.evidence_helpers import ledger, publish_framework
from tests.evidence_helpers import person as licensed
from tests.integration.test_evidence_pg import run, upload
from tests.integration.test_jobs_pg import LICENCE, SETTINGS
from tests.integration.test_maturity_pg import (  # noqa: F401
    ADMIN,
    OWNER,
    REVIEWER,
    T0,
    Desk,
    audits,
    delegation,
    desk,
    http,
    link_contracts,
    maturity_contracts,
    ok,
    org_http,
    orgs,
    person,
    plain,
    ready,
    refused,
    spec_contracts,
    world,
    zb_contracts,
    zb_http,
)
from tests.integration.test_zb_baseline_pg import ROLES, SCOPES
from tests.proposed_contracts import without_withdrawal_contract  # noqa: F401


class Held:
    """وكيل على L3 بتفويض مسجل دليله معتمد."""

    def __init__(self, desk, tmp_path):
        self.desk, self.svc = desk, ledger(tmp_path)
        self.nodes = publish_framework(desk.db, desk.org, tmp_path)["nodes"]
        reader = licensed(desk.org, OWNER)
        self.reader = replace(reader, user_id=desk.owner.user_id)
        for level in ("L1", "L2"):
            desk.work("a" * 60)
            desk.promote(level)
        self.item = self.evidence()
        self.first = self.delegate(self.item)
        desk.work("a" * 60)
        desk.promote("L3", delegation_id=self.first["id"])

    def evidence(self):
        desk = self.desk
        shelf = {"org": desk.org, "nodes": self.nodes, "svc": self.svc}
        data = f"تفويض,{uuid.uuid4()}\n".encode()
        item = uuid.UUID(upload(desk.db, shelf, data, f"{uuid.uuid4()}.csv")["id"])
        run(desk.db, self.svc.submit, licensed(desk.org, Role.EVIDENCE_CONTRIBUTOR), item)
        run(desk.db, self.svc.approve, licensed(desk.org, REVIEWER), item)
        return str(item)

    def delegate(self, item=None, **over):
        path = f"/agents/{self.desk.agent}/delegations"
        body = delegation(self.desk, item or self.item, **over)
        return ok(self.desk.post(self.reader, path, body))

    def withdraw(self, made=None, who=None, **body):
        body = body or {"reason_ar": "انتهت الحاجة إليه"}
        path = f"/delegations/{(made or self.first)['id']}/withdrawal"
        return self.desk.post(who or self.desk.admin, path, body)

    def open(self):
        return [n for n in self.desk.card()["notices"] if n["status"] == "open"]

    def mandate(self):
        with self.desk.db.app_scope(self.desk.org.id) as conn:
            return conn.execute("SELECT autonomy_mandate_ref FROM agents.agent_definitions"
                                " WHERE id = %s", (self.desk.agent,)).fetchone()[0]  # fmt: skip


@pytest.fixture
def held(ready, tmp_path):
    return Held(ready, tmp_path)


@pytest.fixture
def scheduled():
    configure_jobs(LICENCE)
    yield
    configure_jobs(None)


def acts(database, org, action):
    """أحداث التدقيق ومعها فاعلها."""
    with database.owner_conn() as conn, tenant_scope(conn, org.id):
        rows = conn.execute("SELECT actor FROM audit.events WHERE tenant_id = %s AND action = %s"
                            " ORDER BY seq", (org.id, action)).fetchall()  # fmt: skip
    return [{**e, "actor": a} for e, (a,) in zip(audits(database, org, action), rows, strict=True)]


def fire(desk, handler, org=None):
    tenant = (org or desk.org).id
    with desk.db.app_conn() as conn, tenant_scope(conn, tenant):
        handler(JobContext(conn, tenant, uuid.uuid4(), "maturity.test", 1, desk.clock.now,
                           lambda: desk.clock.now), jobs.NoPayload())  # fmt: skip


# --- سقوط التفويض ---


def test_an_expired_delegation_opens_one_proposal_and_changes_nothing(held, scheduled):
    desk = held.desk
    short = held.delegate(level="L3", ends_on="2026-12-31")
    held.withdraw(held.first)
    [notice] = held.open()
    ok(desk.notice(notice, "declined"))  # يبقى على L3 بالتفويض الآخر الساري
    assert held.mandate() == short["id"]
    before = desk.level()
    desk.clock.now = T0.replace(day=31)
    fire(desk, jobs.watch)
    assert held.open() == []  # آخر يوم في مدته سارٍ
    desk.clock.now = T0.replace(day=31) + timedelta(days=1)
    fire(desk, jobs.watch)
    fire(desk, jobs.watch)
    [notice] = held.open()
    assert (notice["cause"], notice["code"], notice["proposal"]) == (
        "delegation_lapsed", "delegation_expired", "demote")  # fmt: skip
    assert "لم يتغير الوكيل" in notice["text_ar"]
    assert desk.level() == before and before[:3] == ("L3", "L3", "dry_run")
    raised = acts(desk.db, desk.org, "maturity.notice_raised")[-1]
    assert raised["actor"]["type"] == "system"
    assert raised["details"]["supervisor_user_id"] == str(desk.supervisor.user_id)
    [mine] = ok(desk.get(desk.supervisor, "/maturity/inbox"))["notices"]
    assert mine["id"] == notice["id"] and mine["for_me"]


def test_evidence_that_no_longer_counts_opens_a_proposal(held, scheduled):
    desk = held.desk
    with desk.db.owner_conn() as conn:
        conn.execute("ALTER TABLE evidence.items DISABLE TRIGGER USER")
        conn.execute("UPDATE evidence.items SET status = 'rejected', rejection_reason_ar = 'سبب'"
                     " WHERE id = %s", (held.item,))  # fmt: skip
        conn.execute("ALTER TABLE evidence.items ENABLE TRIGGER USER")
    fire(desk, jobs.watch)
    [notice] = held.open()
    assert notice["code"] == "delegation_evidence_lapsed"
    assert desk.card()["delegations"][0]["state"] == "delegation_evidence_lapsed"
    assert refused(desk.notice(notice, "declined")) == "delegation_missing"
    ok(desk.notice(notice))
    assert desk.level()[:4] == ("L2", "L2", "dry_run", "deployed") and held.mandate() is None
    fire(desk, jobs.watch)
    assert held.open() == []  # L2 لا يلزمه تفويض


def test_the_code_that_stops_a_run_names_why_the_delegation_does_not_hold(held):
    """ما يسأل عنه منفذ الخطوات (T-435): لا شيء ما دام سارياً، ثم سبب سقوطه."""
    desk = held.desk

    def seen(moment=desk.clock.now):
        with desk.db.app_scope(desk.org.id) as conn:
            return lapse_code(conn, load_agent(conn, desk.agent), moment)

    assert seen() is None
    assert seen(desk.clock.now + timedelta(days=40000)) == "delegation_expired"
    ok(held.withdraw())
    assert seen() == "delegation_withdrawn"


def test_the_level_stays_only_with_another_delegation_in_force(held):
    desk = held.desk
    ok(held.withdraw())
    [notice] = held.open()
    assert refused(desk.notice(notice, "declined")) == "delegation_missing"
    with pytest.raises(psycopg.errors.CheckViolation, match="without a delegation in force"):
        desk.execute("UPDATE maturity.notices SET status = 'declined', agent_version = %s,"
                     " decided_by = %s, decided_at = now(), reason_ar = 'تجاوز' WHERE id = %s",
                     (desk.level()[4], desk.supervisor.user_id, notice["id"]))  # fmt: skip
    second, level = held.delegate(), desk.level()
    ok(desk.notice(notice, "declined"))
    assert held.mandate() == second["id"]
    assert desk.level() == (*level[:4], level[4] + 1)
    decided = audits(desk.db, desk.org, "maturity.notice_decided")[-1]
    assert decided["details"]["delegation_id"] == second["id"]
    with pytest.raises(psycopg.errors.CheckViolation, match="only through the gate"):
        desk.execute("UPDATE agents.agent_definitions SET autonomy_mandate_ref = %s,"
                     " version = version + 1 WHERE id = %s",
                     (held.first["id"], desk.agent))  # fmt: skip
    ok(held.withdraw(second))  # سقوط ثانٍ بعد الحسم يُرفع من جديد
    assert [n["code"] for n in held.open()] == ["delegation_withdrawn"]


def test_l4_falls_to_the_highest_level_still_delegated(held):
    desk = held.desk
    fourth = held.delegate(level="L4")
    desk.work("a" * 60)
    desk.promote("L4", delegation_id=fourth["id"])
    ok(held.withdraw(fourth))
    [notice] = held.open()
    ok(desk.notice(notice))
    assert desk.level()[:3] == ("L3", "L3", "dry_run") and held.mandate() == held.first["id"]
    event = audits(desk.db, desk.org, "agent.demotion_approved")[-1]
    assert event["details"]["delegation_id"] == fourth["id"]
    assert held.open() == []


# --- السحب ---


def test_a_withdrawal_needs_a_reason_and_happens_once(held):
    desk, before = held.desk, held.desk.level()
    ok(held.withdraw(reason_ar=" "), 422)
    assert desk.card()["delegations"][0]["state"] == "in_force"
    made = ok(held.withdraw(who=desk.owner, reason_ar="صدر قرار بديل"))
    assert (made["state"], made["withdrawn_reason_ar"], made["withdrawn_by"]) == (
        "delegation_withdrawn", "صدر قرار بديل", str(desk.owner.user_id))  # fmt: skip
    assert refused(held.withdraw()) == "already_withdrawn"
    [event] = acts(desk.db, desk.org, "maturity.delegation_withdrawn")
    assert event["actor"]["id"] == str(desk.owner.user_id) and "بديل" not in str(event["details"])
    assert (event["details"]["delegation_id"], event["details"]["in_use"]) == (made["id"], True)
    assert desk.level() == before and len(held.open()) == 1
    ok(held.withdraw({"id": uuid.uuid4()}), 404)
    for change in ("DELETE FROM maturity.delegation_withdrawals",
                   "UPDATE maturity.delegation_withdrawals SET reason_ar = 'غيره'"):  # fmt: skip
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            desk.execute(change)


def test_a_withdrawn_delegation_approves_no_promotion(held):
    desk = held.desk
    fourth = held.delegate(level="L4")
    desk.work("a" * 60)
    desk.score()
    request = ok(desk.request("L4", delegation_id=fourth["id"]))
    ok(desk.decide(request, desk.supervisor))
    ok(held.withdraw(fourth))
    assert held.open() == []  # الوكيل يعمل بالتفويض الآخر
    assert refused(desk.decide(request, desk.admin)) == "delegation_missing"
    assert desk.level()[0] == "L3"


@pytest.mark.parametrize("role", ROLES)
def test_who_may_withdraw(desk, role):
    units = desk.world[1]
    desk.policy()
    agent, made = plain(desk, units["S1.D1"]), str(uuid.uuid4())
    with desk.db.owner_conn() as conn:  # الصلاحية وحدها هي المفحوصة، فالدليل قيد مباشر
        conn.execute("SET session_replication_role = replica")
        conn.execute(
            "INSERT INTO maturity.delegations (tenant_id, id, agent_id, level, operations_ar,"
            " reference_ar, evidence_item_id, starts_on, ends_on, recorded_by, recorded_at)"
            " VALUES (%s,%s,%s,'L3','تصنيف','قرار 7',%s,'2026-01-01','2099-12-31',%s,now())",
            (desk.org.id, made, agent, uuid.uuid4(), desk.owner.user_id))  # fmt: skip
    for scope in SCOPES:
        near = scope in ("tenant", "department")
        for target, allowed in ((made, near), (str(uuid.uuid4()), scope == "tenant")):
            answer = desk.post(person(desk.org, role, scope, units),
                               f"/delegations/{target}/withdrawal", {"x": 1})  # fmt: skip
            assert (answer.status_code != 403) is (allowed and role in (ADMIN, OWNER)), (
                scope, answer.json())  # fmt: skip


def test_withdrawal_waits_for_its_contract_and_the_watch_does_not(
    held, scheduled, without_withdrawal_contract
):
    desk = held.desk
    ok(held.withdraw(who=person(desk.org, Role.EVIDENCE_CONTRIBUTOR)), 403)
    assert refused(held.withdraw()) == "contract_pending"
    assert desk.card()["delegations"][0]["state"] == "in_force"
    desk.clock.now = T0.replace(year=2100)
    fire(desk, jobs.watch)
    with desk.db.app_scope(desk.org.id) as conn:
        assert conn.execute("SELECT detail_code FROM maturity.notices WHERE status = 'open'"
                            ).fetchall() == [("delegation_expired",)]  # fmt: skip


def test_another_tenant_neither_sees_nor_withdraws(held, orgs, scheduled):
    desk, b = held.desk, orgs[1]
    ok(held.withdraw(who=person(b, ADMIN)), 404)
    fire(desk, jobs.watch, b)
    ok(held.withdraw())
    with desk.db.app_conn() as conn, tenant_scope(conn, b.id):
        for table in ("maturity.delegation_withdrawals", "maturity.notices"):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,)  # noqa: S608
        found = conn.execute("SELECT maturity.delegation_in_force(%s, %s, NULL, 'L3')",
                             (desk.org.id, desk.agent)).fetchone()  # fmt: skip
        assert found == (False,)


# --- الدرجة المجدولة ---


def cards(desk):
    with desk.db.app_scope(desk.org.id) as conn:
        return conn.execute(
            "SELECT c.card_no, c.computed_by, d.triggered_by FROM maturity.scorecards c"
            " JOIN engines.decision_records d ON d.id = c.decision_record_id"
            " WHERE c.agent_id = %s ORDER BY c.card_no", (desk.agent,)).fetchall()  # fmt: skip


def test_the_schedule_scores_when_records_change_and_the_result_replays(ready, scheduled):
    fire(ready, jobs.score)
    assert cards(ready) == [(1, None, "schedule")]  # لا سجل: درجة غير مقيسة لا صفر
    assert ready.card()["scorecard"]["maturity_score"] is None
    fire(ready, jobs.score)
    assert len(cards(ready)) == 1  # المدخلات نفسها
    ready.work("a" * 36 + "r" * 4, violations=2)
    fire(ready, jobs.score)
    card = ready.card()["scorecard"]
    assert card["maturity_score"] == "89.64"
    asked = ready.score()  # طلب الإنسان للسجلات نفسها يعطي البصمتين نفسيهما
    assert [asked[k] for k in ("input_hash", "output_hash")] == [
        card[k] for k in ("input_hash", "output_hash")]  # fmt: skip
    again = ok(ready.get(ready.admin, f"/agents/{ready.agent}/scorecards/verification"))
    assert again["reproduced"]
    event = acts(ready.db, ready.org, "agent.maturity_scored")[-1]
    assert event["actor"] == {"type": "user", "id": str(ready.owner.user_id), "ip": "testclient"}
    ready.clock.now = T0 + timedelta(days=31)  # valid_days = 30
    fire(ready, jobs.score)
    assert acts(ready.db, ready.org, "agent.maturity_scored")[-1]["actor"]["type"] == "system"
    assert len(cards(ready)) == 4 and ready.level()[:3] == ("L0", "L0", "dry_run")


def test_a_pending_request_keeps_its_score_unless_safety_fell(ready, scheduled):
    ready.work("a" * 40)
    ready.promote()
    request = ok(ready.request("L2", ready.work("a" * 40).score()))
    count = len(cards(ready))
    ready.work("a")
    fire(ready, jobs.score)
    assert len(cards(ready)) == count
    ready.work("r" * 200)
    fire(ready, jobs.score)
    assert len(cards(ready)) == count + 1
    [notice] = ready.card()["notices"]
    assert notice["cause"] == "score_below_safety" and ready.level()[0] == "L1"
    assert refused(ready.decide(request, ready.supervisor)) == "score_not_current"


def test_one_failed_agent_is_audited_and_the_rest_are_scored(ready, scheduled, monkeypatch):
    broken, real = plain(ready), service.CardService._observed

    def observed(self, conn, subject, agent, policy):
        if str(agent.id) == broken:
            raise service.MaturityConflict("too_large", "سجلات كثيرة")
        return real(self, conn, subject, agent, policy)

    monkeypatch.setattr(service.CardService, "_observed", observed)
    fire(ready, jobs.score)
    assert len(cards(ready)) == 1
    [event] = acts(ready.db, ready.org, "maturity.write_rejected")
    assert event["details"] == {"operation": "score_scheduled", "code": "too_large"}
    assert event["resource"]["id"] == broken and event["actor"]["type"] == "system"


def test_approving_a_policy_plans_both_jobs_once(ready):
    query = ("SELECT name, enabled, cron, interval_seconds FROM audit.job_schedules"
             " WHERE tenant_id = %s ORDER BY name")  # fmt: skip
    expected = [("maturity.score_agents", True, "0 1 * * *", None),
                ("maturity.watch_delegations", True, None, 3600)]  # fmt: skip
    for _ in range(2):
        with ready.db.owner_conn() as conn:
            assert conn.execute(query, (ready.org.id,)).fetchall() == expected
        ready.work("a" * 40)
        if ready.level()[0] == "L0":
            ready.promote()
    assert len(audits(ready.db, ready.org, "job.schedule_created")) == 2
    with ready.db.app_conn() as conn:
        fired = fire_due(conn, REGISTRY, SETTINGS, now=T0 + timedelta(days=1), licensing=LICENCE)
    assert fired >= 2


def test_a_worker_without_a_licence_state_retries(ready):
    configure_jobs(None)
    with pytest.raises(jobs.MaturityNotConfigured):
        fire(ready, jobs.watch)


def test_before_the_contract_the_jobs_write_nothing(ready, scheduled, monkeypatch):
    monkeypatch.setattr(service, "wired", lambda: False)
    fire(ready, jobs.score)
    assert cards(ready) == []
