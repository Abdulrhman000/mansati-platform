# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-208 على PostgreSQL حقيقي: بطاقة أداء الوكيل من سجلاته، ودرجته بسجل قرار يُعاد، وبوابة الترقية
التي لا تمر بشرط واحد في الخدمة ولا في القاعدة، واقتراحات التخفيض والإيقاف بيد المشرف
(C24، A15؛ DS-09.R003، DS-09.R005، DS-09.R013، Q-335 البند 5)."""

from __future__ import annotations

import itertools
import uuid
from dataclasses import replace
from datetime import timedelta

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.agents import record as agent_record
from app.agents.api import AgentDefinition
from app.audit.api import Actor
from app.cockpit.api import CockpitService
from app.cockpit.api import Ports as CockpitPorts
from app.engines.api import v1_hub
from app.main import create_app
from app.maturity import gate
from app.maturity.api import MaturityService, PolicyService
from app.model_gateway.invocations import PgInvocationLog
from app.policy.api import Grant, Role, Subject
from app.shared.contracts import validate
from app.shared.tenancy import tenant_scope
from app.zero_bureaucracy import hooks
from app.zero_bureaucracy.api import on_path_change
from tests import zb_triage_samples as t
from tests.agent_helpers import agent_template
from tests.evidence_helpers import ledger, publish_framework
from tests.evidence_helpers import person as licensed
from tests.integration.test_agent_spec_pg import (  # noqa: F401
    SKILLS,
    newer_baseline,
    ready_draft,
    replaced,
    step,
    triaged,
    world,
)
from tests.integration.test_evidence_pg import run, upload
from tests.integration.test_organization_api_pg import _as
from tests.integration.test_organization_api_pg import http as org_http  # noqa: F401
from tests.integration.test_organization_pg import T0
from tests.integration.test_position_holders_pg import user
from tests.integration.test_zb_baseline_pg import (  # noqa: F401
    ROLES,
    SCOPES,
    audits,
    orgs,
    person,
)
from tests.integration.test_zb_baseline_pg import http as zb_http  # noqa: F401
from tests.integration.test_zb_triage_pg import http, ok, refused  # noqa: F401
from tests.proposed_contracts import (  # noqa: F401
    link_contracts,
    maturity_contracts,
    spec_contracts,
    without_maturity_contracts,
    zb_contracts,
)
from tests.unit.test_model_gateway_invocations import invocation

OWNER, ADMIN, REVIEWER = Role.CRITERION_OWNER, Role.SYSTEM_ADMIN, Role.REVIEWER
UNLINKED = {"value": "0", "basis": "entity", "source_ar": "قرار الجهة: لا سجل يربطه بالوكيل بعد"}
HANDOFF = t.BY_PATH["agentic_handoff"]


class Clock:
    now = T0

    def __call__(self):
        return self.now


class Desk:
    """جهة بوكيل منشور من المصنع على مسار معتمد، وأشخاصها: المشرف والمدير والطالب."""

    def __init__(self, database, http, world):
        self.db, self.http, self.world, self.org = database, http, world, world[0]
        self.clock = Clock()
        app = http.app
        app.state.maturity = MaturityService(v1_hub(clock=self.clock), self.clock)
        app.state.maturity_policy = PolicyService(clock=self.clock)
        on_path_change("maturity", app.state.maturity.path_changed)
        self.admin, self.owner = self.someone(ADMIN), self.someone(OWNER)

    def someone(self, *roles, user_id=None):
        grants = frozenset(Grant(r) for r in roles)
        return Subject(user_id or user(self.db, self.org), self.org.id, grants)

    def deploy(self):
        build, (supervisor, _), _, self.doc = ready_draft(self.http, self.db, self.world)
        _as(self.http, self.world[4])
        view = step(self.http, build, "dry-run")
        self.http.patch(f"/studio/builds/{build}", json={
            "decisions": dict.fromkeys(view["dry_run"]["unresolved"], "review")})  # fmt: skip
        step(self.http, build, "dry-run")
        step(self.http, build, "submit")
        self.finish(build, supervisor)
        return self

    def finish(self, build, supervisor):
        self.supervisor = self.someone(REVIEWER, user_id=supervisor)
        _as(self.http, self.supervisor)
        step(self.http, build, "supervisor-decision", decision="approved")
        _as(self.http, self.org.admin())
        step(self.http, build, "management-decision", decision="approved")
        step(self.http, build, "deploy")
        with self.db.app_scope(self.org.id) as conn:
            [ids] = conn.execute("SELECT agent_ids FROM studio.builds WHERE id = %s",
                                 (build,)).fetchone()  # fmt: skip
        [self.agent] = ids.values()

    def policy(self, impact=UNLINKED, efficiency=UNLINKED):
        platform = ok(self.post(self.admin, "/maturity/policy", {"base_sha256": None}))
        content = platform["content"]
        content["weights"] |= {k: v for k, v in (("impact", impact), ("efficiency", efficiency))
                               if v is not None}  # fmt: skip
        draft = ok(self.post(self.admin, "/maturity/policy", {
            "content": content, "base_sha256": platform["content_sha256"]}))  # fmt: skip
        ok(self.post(self.someone(REVIEWER), "/maturity/policy/approve", {
            "version": draft["version"], "content_sha256": draft["content_sha256"]}))  # fmt: skip
        return self

    def post(self, who, path, body=None):
        _as(self.http, who)
        return self.http.post(path, json=body)

    def get(self, who, path):
        _as(self.http, who)
        return self.http.get(path)

    def work(self, reviews, violations=0, agent=None):
        """تشغيلات ومقترحات حقيقية في القاعدة، بحكم إنسان: ``a`` قبول و ``r`` رفض و ``-`` ينتظر."""
        agent, now, who = agent or self.agent, self.clock.now, self.owner.user_id
        with self.db.app_scope(self.org.id) as conn:
            [source] = conn.execute(
                "SELECT id FROM engines.decision_records WHERE engine_id = 'triage.ladder' LIMIT 1"
            ).fetchone()
            for n, mark in enumerate(reviews):
                item = uuid.uuid4()
                conn.execute(
                    "INSERT INTO advisor.proposals (tenant_id, id, subject_id, kind, code,"
                    " skill_id, lens, status, detail, evidence_item_ids, decision_record_id,"
                    " engine_id, engine_version, suggested_register, situation, requested_by,"
                    " created_at, updated_at) VALUES (%s,%s,%s,'skill','benchmark_behind',"
                    " 'excellence.benchmarking','macro','open','{}','{}',%s,'triage.ladder',"
                    " '1.0.0',"
                    " 'x','x',%s,%s,%s)",
                    (self.org.id, item, uuid.uuid4(), source, who, now, now),
                )
                codes = ["reference_refused"] if n < violations else []
                conn.execute(
                    "INSERT INTO advisor.skill_runs (tenant_id, id, agent_id, skill_id, outcome,"
                    " violations, proposal_ids, run_by, run_at)"
                    " VALUES (%s,%s,%s,'excellence.benchmarking','completed',%s,%s,%s,%s)",
                    (self.org.id, uuid.uuid4(), agent, codes, [item], who, now),
                )
                if mark != "-":
                    verdict = "accepted" if mark == "a" else "rejected"
                    conn.execute(
                        "INSERT INTO advisor.proposal_decisions (tenant_id, id, proposal_id,"
                        " decision, reason, decided_by, decided_at)"
                        " VALUES (%s,%s,%s,%s,'سبب مسجل',%s,%s)",
                        (self.org.id, uuid.uuid4(), item, verdict, who, now),
                    )
                    conn.execute("UPDATE advisor.proposals SET status = %s, updated_at = %s"
                                 " WHERE id = %s", (verdict, now, item))  # fmt: skip
        return self

    def score(self, status=200, who=None):
        return ok(self.post(who or self.owner, f"/agents/{self.agent}/scorecards"), status)

    def card(self, who=None):
        return ok(self.get(who or self.admin, f"/agents/{self.agent}/performance"))

    def request(self, to="L1", card=None, who=None, **body):
        card = card or self.card()["scorecard"]
        return self.post(
            who or self.owner,
            f"/agents/{self.agent}/promotion-requests",
            {"to_level": to, "scorecard_id": card["id"], "reason_ar": "درجة ثابتة", **body},
        )

    def decide(self, request, who, decision="approved", **body):
        return self.post(who, f"/promotion-requests/{request['id']}/decision",
                         {"decision": decision, **body})  # fmt: skip

    def promote(self, to="L1", **body):
        made = ok(self.request(to, self.score(), **body))
        ok(self.decide(made, self.supervisor))
        return ok(self.decide(made, self.admin))

    def level(self):
        with self.db.app_scope(self.org.id) as conn:
            return conn.execute(
                "SELECT maturity_level, autonomy_level, execution_mode, status, version"
                " FROM agents.agent_definitions WHERE id = %s",
                (self.agent,),
            ).fetchone()

    def notice(self, notice, decision="accepted", who=None, reason="راجعت السجلات"):
        return self.post(who or self.supervisor, f"/agent-notices/{notice['id']}/decision",
                         {"decision": decision, "reason_ar": reason})  # fmt: skip

    def execute(self, sql, args=()):
        with self.db.app_scope(self.org.id) as conn:
            conn.execute(sql, args)


@pytest.fixture
def desk(database, http, world, maturity_contracts):
    yield Desk(database, http, world)
    hooks._hooks.pop("maturity", None)


@pytest.fixture
def ready(desk):
    return desk.deploy().policy()


# --- البطاقة ---


def test_a_new_agent_shows_not_measured_and_every_figure_links_to_its_records(ready):
    card = ready.card(ready.supervisor)
    assert card["scorecard"] is None and card["identity"]["maturity_level"] == "L0"
    assert all(f == {"value": None, "reason": f["reason"], "record_ids": []} and f["reason"]
               for f in card["figures"].values())  # fmt: skip
    ready.work("aar-", violations=1)
    figures = ready.card()["figures"]
    values = {k: f["value"] for k, f in figures.items()}
    assert values == {
        "runs": 4,
        "runs_with_violations": 1,
        "proposals": 4,
        "reviewed": 3,
        "accepted": 2,
        "service_level": None,
        "tokens": None,
        "impact": None,
    }
    assert all(len(f["record_ids"]) == f["value"] for f in figures.values() if f["reason"] is None)
    [reason] = ready.card()["refusal_reasons"]
    assert (reason["code"], reason["run_ids"]) == (
        "reference_refused", figures["runs_with_violations"]["record_ids"])  # fmt: skip
    made = ready.score()
    validate("maturity-scorecard", made)
    assert (made["maturity_score"], made["eligible_level"]) == (None, None)
    assert made["missing"] == ["accuracy", "compliance", "stability"]
    assert refused(ready.request(card=made)) == "score_not_measured"


def test_tokens_come_from_the_calls_linked_to_the_agent_alone(ready, database):
    """T-205-cost: توكنز الوكيل من استدعاءاته بمعرّفاتها، ولا تصير درجة كفاءة (Q-336)."""

    def call(**fields):
        made = invocation(**{"tenant_id": ready.org.id, "started_at": ready.clock.now, **fields})
        PgInvocationLog(database.app).record(made, Actor(type="system", id="model_gateway"))
        return str(made.id)

    agent = uuid.UUID(ready.agent)
    call(), call(agent_id=uuid.uuid4()), call(procedure_id=uuid.uuid4())
    assert ready.card()["figures"]["tokens"]["reason"] == "not_linked"
    call(agent_id=agent, status="timeout", input_tokens=None, output_tokens=None)
    assert ready.card()["figures"]["tokens"] == {
        "value": None, "reason": "usage_unknown", "record_ids": [],
        "calls_without_usage": 1}  # fmt: skip
    mine = {
        call(agent_id=agent),
        call(agent_id=agent, status="error", error_code="output_pii_leak"),
    }
    old = call(agent_id=agent, started_at=ready.clock.now - timedelta(days=90))
    found = ready.card(ready.supervisor)["figures"]["tokens"]
    assert (found["value"], found["reason"], found["calls_without_usage"]) == (24, None, 1)
    assert set(found["record_ids"]) == mine and old not in mine
    ready.work("a" * 25)
    efficiency = ready.score()["dimensions"]["efficiency"]
    assert efficiency["value"] is None and efficiency["reason"] == "not_linked"


def test_records_outside_the_window_do_not_count(ready):
    ready.work("a" * 3)
    ready.clock.now = T0 + timedelta(days=89)
    assert ready.card()["figures"]["runs"]["value"] == 3
    ready.clock.now = T0 + timedelta(days=90)
    assert ready.card()["figures"]["runs"]["reason"] == "no_records"


def test_the_window_uses_the_day_of_the_tenant(ready):
    """22:30 بتوقيت UTC يوم 11 هو يوم 12 في الرياض: يبقى التشغيل في الفترة يوماً أطول."""
    with ready.db.owner_conn() as conn:
        conn.execute("UPDATE identity.tenants SET timezone = 'Asia/Riyadh' WHERE id = %s",
                     (ready.org.id,))  # fmt: skip
    ready.clock.now = T0.replace(hour=22, minute=30)
    ready.work("a")
    ready.clock.now = T0 + timedelta(days=90)
    assert ready.card()["figures"]["runs"]["value"] == 1


def test_a_score_writes_a_record_that_recomputes_to_the_same_hash(ready):
    made = ready.work("a" * 36 + "r" * 4, violations=2).score()
    assert made["maturity_score"] == "89.64" and made["eligible_level"] == "L2"
    assert len(made["dimensions"]["accuracy"]["record_ids"]) == 40
    again = ok(ready.get(ready.admin, f"/agents/{ready.agent}/scorecards/verification"))
    assert again == {
        "scorecard_id": made["id"],
        "reproduced": True,
        "input_hash": made["input_hash"],
        "output_hash": made["output_hash"],
    }
    assert ready.score()["card_no"] == 2  # الأحدث برقمه ولو تساوى الوقت
    [first, _] = audits(ready.db, ready.org, "agent.maturity_scored")
    assert first["details"]["decision_record_id"] == made["decision_record_id"]
    assert ready.level()[:3] == ("L0", "L0", "dry_run")  # الدرجة لا ترقّي


def test_platform_weights_leave_unlinked_dimensions_unmeasured(desk):
    desk.deploy().policy(impact=None, efficiency=None).work("a" * 40)
    made = desk.score()
    assert made["maturity_score"] is None and made["missing"] == ["impact", "efficiency"]


# --- السياسة ---


def test_no_score_before_a_policy_another_person_approved(desk):
    desk.deploy()
    assert refused(desk.post(desk.owner, f"/agents/{desk.agent}/scorecards")) == "no_policy"
    both = desk.someone(ADMIN, REVIEWER)
    draft = ok(desk.post(both, "/maturity/policy", {"base_sha256": None}))
    own = {"version": draft["version"], "content_sha256": draft["content_sha256"]}
    ok(desk.post(both, "/maturity/policy/approve", own), 403)
    assert refused(desk.post(desk.admin, "/maturity/policy", {"base_sha256": "0" * 64})) == (
        "draft_changed")  # fmt: skip
    ok(desk.post(desk.someone(REVIEWER), "/maturity/policy/approve", own))
    with pytest.raises(psycopg.errors.CheckViolation, match="immutable"):
        desk.execute("UPDATE maturity.policies SET editors = editors")


# --- البوابة ---


def test_a_promotion_needs_the_score_and_two_people_and_changes_one_level(ready):
    made = ready.work("a" * 40).score()
    request = ok(ready.request(card=made))
    assert refused(ready.request(card=made)) == "already_requested"
    assert ready.level()[0] == "L0"
    first = ok(ready.decide(request, ready.supervisor))
    assert (first["status"], ready.level()[0]) == ("pending", "L0")  # موافقة واحدة لا تكفي
    assert refused(ready.decide(request, ready.supervisor)) == "already_decided"
    done = ok(ready.decide(request, ready.admin))
    assert done["status"] == "approved" and [d["kind"] for d in done["decisions"]] == [
        "management", "supervisor"]  # fmt: skip
    assert ready.level() == ("L1", "L1", "dry_run", "deployed", 2)
    [event] = audits(ready.db, ready.org, "agent.promotion_approved")
    assert event["details"]["decision_record_id"] == made["decision_record_id"]
    assert event["details"]["approved_by"] == {
        "supervisor": str(ready.supervisor.user_id),
        "management": str(ready.admin.user_id),
    }
    assert len(audits(ready.db, ready.org, "maturity.promotion_reviewed")) == 2
    # الدرجة نفسها لا ترقّي مرتين، ولا قفز فوق مستوى
    assert refused(ready.request("L2", made)) == "score_not_current"
    assert refused(ready.request("L3", ready.score())) == "not_one_step"


def test_the_same_records_do_not_promote_twice(ready):
    """بعد الترقية تبدأ فترة رصد جديدة: لا درجة حتى يعمل الوكيل في مستواه."""
    ready.work("a" * 60)
    ready.promote("L1")
    again = ready.score()
    assert again["maturity_score"] is None
    assert again["missing"] == ["accuracy", "compliance", "stability"]
    assert again["window_start"] == T0.date().isoformat()  # يوم الترقية
    assert refused(ready.request("L2")) == "score_not_measured"
    fresh = ready.work("a" * 40).score()
    assert len(fresh["dimensions"]["compliance"]["record_ids"]) == 40
    assert ready.card()["figures"]["runs"]["value"] == 100  # البطاقة تعرض الفترة كلها
    ok(ready.request("L2"))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        ready.execute("UPDATE maturity.promotion_requests SET runs_through = 0")


def test_approvals_do_not_replace_a_score(ready):
    low = ready.work("ar" * 10 + "a" * 5 + "r" * 15).score()
    assert low["maturity_score"] is not None and low["eligible_level"] == "L0"
    assert refused(ready.request(card=low)) == "score_below_threshold"
    codes = [e["details"]["code"] for e in audits(ready.db, ready.org, "maturity.write_rejected")]
    assert codes == ["score_below_threshold"]
    assert audits(ready.db, ready.org, "agent.promotion_requested") == []


def test_neither_approver_is_the_requester(ready):
    ready.work("a" * 40)
    assert refused(ready.request(card=ready.score(), who=ready.someone(
        OWNER, user_id=ready.supervisor.user_id))) == "requester_is_supervisor"  # fmt: skip
    request = ok(ready.request(who=ready.admin))
    ok(ready.decide(request, ready.admin), 403)
    ok(ready.decide(request, ready.supervisor))
    ok(ready.decide(request, ready.owner), 403)  # مالك المعيار ليس الإدارة
    assert ready.level()[0] == "L0"
    ok(ready.decide(request, ready.someone(ADMIN)))
    assert ready.level()[0] == "L1"


@pytest.mark.parametrize("by", ["supervisor", "admin"])
def test_one_rejection_with_a_reason_ends_the_request(ready, by):
    ready.work("a" * 40).score()
    request = ok(ready.request())
    who = getattr(ready, by)
    ok(ready.decide(request, who, "rejected"), 422)
    assert (
        ok(ready.decide(request, who, "rejected", reason_ar="العينة ضيقة"))["status"] == "rejected"
    )
    other = ready.admin if by == "supervisor" else ready.supervisor
    assert refused(ready.decide(request, other)) == "already_decided"
    assert ready.level()[0] == "L0"
    ok(ready.request())


def test_the_score_must_be_the_latest_and_recent(ready):
    old = ready.work("a" * 40).score()
    ready.score()
    assert refused(ready.request(card=old)) == "score_not_current"
    request = ok(ready.request())
    ok(ready.decide(request, ready.supervisor))
    ready.clock.now = T0 + timedelta(days=31)  # valid_days = 30
    assert refused(ready.decide(request, ready.admin)) == "score_not_current"
    assert ready.level()[0] == "L0"


def delegation(desk, evidence, **over):
    return {"level": "L3", "operations_ar": "تصنيف الطلبات الواردة",
            "reference_ar": "قرار 7 لسنة 2026",
            "evidence_item_id": evidence, "starts_on": "2026-01-01", "ends_on": "2099-12-31",
            **over}  # fmt: skip


def test_l3_needs_a_written_delegation_with_approved_evidence(ready, tmp_path):
    svc = ledger(tmp_path)
    nodes = publish_framework(ready.db, ready.org, tmp_path)["nodes"]
    for level in ("L1", "L2"):
        ready.work("a" * 60)
        ready.promote(level)
    ready.work("a" * 60).score()
    assert refused(ready.request("L3")) == "delegation_missing"
    path, reader = f"/agents/{ready.agent}/delegations", licensed(ready.org, OWNER)
    reader = replace(reader, user_id=ready.owner.user_id)
    item = uuid.UUID(upload(ready.db, {"org": ready.org, "nodes": nodes, "svc": svc},
                            "تفويض,1\n".encode(), "mandate.csv")["id"])  # fmt: skip
    body = delegation(ready, str(item))
    assert refused(ready.post(reader, path, body)) == "evidence_not_approved"
    run(ready.db, svc.submit, licensed(ready.org, Role.EVIDENCE_CONTRIBUTOR), item)
    run(ready.db, svc.approve, licensed(ready.org, REVIEWER), item)
    ok(ready.post(reader, path, {**body, "ends_on": "2025-01-01"}), 422)
    past = ok(ready.post(reader, path, {**body, "ends_on": "2026-02-01"}))
    assert refused(ready.request("L3", delegation_id=past["id"])) == "delegation_missing"
    held = ok(ready.post(reader, path, body))
    assert ready.promote("L3", delegation_id=held["id"])["status"] == "approved"
    assert ready.level()[:3] == ("L3", "L3", "dry_run")
    with ready.db.app_scope(ready.org.id) as conn:
        assert conn.execute(
            "SELECT autonomy_mandate_ref FROM agents.agent_definitions WHERE id = %s",
            (ready.agent,),
        ).fetchone() == (held["id"],)
    ready.work("a" * 60).score()  # تفويض L3 لا يغطي L4
    assert refused(ready.request("L4", delegation_id=held["id"])) == "delegation_missing"


def test_an_agent_without_a_factory_dry_run_is_not_promoted(ready):
    ready.agent = plain(ready)
    ready.work("a" * 40).score()
    assert refused(ready.request()) == "dry_run_missing"


# --- القاعدة وحدها، بلا الخدمة ولا OPA ---

LEVEL = ("UPDATE agents.agent_definitions SET maturity_level = %s, autonomy_level = %s,"
         " maturity_score = %s, version = version + 1 WHERE id = %s")  # fmt: skip


def test_the_database_refuses_a_level_without_both_conditions(ready):
    ready.work("a" * 40).score()
    with pytest.raises(psycopg.errors.CheckViolation, match="only through the gate"):
        ready.execute(LEVEL, ("L1", "L1", 100, ready.agent))
    request = ok(ready.request())
    approve = "UPDATE maturity.promotion_requests SET status = 'approved' WHERE id = %s"
    with pytest.raises(psycopg.errors.CheckViolation, match="human approvals"):
        ready.execute(approve, (request["id"],))  # درجة بلا موافقات
    ok(ready.decide(request, ready.supervisor))
    with pytest.raises(psycopg.errors.CheckViolation, match="human approvals"):
        ready.execute(approve, (request["id"],))  # وموافقة واحدة
    review = (
        "INSERT INTO maturity.promotion_decisions (tenant_id, request_id, kind, decision,"
        " decided_by, decided_at) VALUES (%s, %s, 'management', 'approved', %s, now())"
    )
    for forged in (ready.owner, ready.supervisor):  # الطالب، ثم المشرف بصفة الإدارة
        with pytest.raises(psycopg.errors.CheckViolation, match="decision refused"):
            ready.execute(review, (ready.org.id, request["id"], forged.user_id))
    ok(ready.decide(request, ready.admin))
    with pytest.raises(psycopg.errors.CheckViolation, match="only through the gate"):
        ready.execute(LEVEL, ("L2", "L2", 100, ready.agent))  # الاعتماد لا يُستعمل مرتين
    with pytest.raises(psycopg.errors.CheckViolation, match="only through the gate"):
        ready.execute(LEVEL, ("L0", "L0", None, ready.agent))  # ولا تخفيض بلا قرار
    with pytest.raises(psycopg.errors.CheckViolation, match="immutable"):
        ready.execute("UPDATE maturity.promotion_requests SET status = 'pending'")


def test_approvals_alone_are_refused_by_the_database_even_if_the_policy_is_bypassed(
    ready, monkeypatch
):
    monkeypatch.setattr(gate, "promotion_check", lambda *a: None)
    ready.work("ar" * 20).score()  # 78.57 يبلغ L1، ثم درجة أدنى لا تبلغها
    ready.work("r" * 40).score()
    request = ok(ready.request())
    ok(ready.decide(request, ready.supervisor))
    with pytest.raises(psycopg.errors.CheckViolation, match="measured score"):
        ready.decide(request, ready.admin)
    assert ready.level()[0] == "L0"


def test_a_failed_policy_engine_promotes_nobody(ready, monkeypatch):
    ready.work("a" * 40).score()
    monkeypatch.setattr(gate, "promotion_check", lambda *a: "policy_unavailable")
    assert refused(ready.request()) == "policy_unavailable"


def test_history_is_append_only_and_an_agent_starts_at_l0(ready):
    ready.work("a" * 40)
    ready.promote()
    for change in ("DELETE FROM maturity.scorecards", "UPDATE maturity.scorecards SET card_no = 9",
                   "DELETE FROM maturity.promotion_decisions", "DELETE FROM advisor.skill_runs",
                   "UPDATE maturity.promotion_requests SET agent_version = 9"):  # fmt: skip
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            ready.execute(change)
    with pytest.raises(psycopg.errors.CheckViolation, match="starts at L0"):
        plain(ready, maturity_level="L1")


# --- التخفيض والإيقاف: اقتراح ---


def fall(desk):
    """وكيل رُقي إلى L1 ثم هبط أداؤه تحت أمانه (60)."""
    desk.work("a" * 40)
    desk.promote()
    desk.work("r" * 60).score()
    [notice] = desk.card()["notices"]
    return notice


def test_a_drop_proposes_a_demotion_that_only_the_supervisor_decides(ready):
    notice = fall(ready)
    assert (notice["cause"], notice["proposal"], notice["status"]) == (
        "score_below_safety", "demote", "open")  # fmt: skip
    assert ready.level()[0] == "L1"  # لا تغيير صامت
    ready.score()
    assert len(ready.card()["notices"]) == 1  # لا يتكرر وهو مفتوح
    ok(ready.notice(notice, who=ready.admin), 404)
    ok(ready.notice(notice, reason="x"), 422)
    with pytest.raises(psycopg.errors.CheckViolation, match="supervisor decides"):
        ready.execute("UPDATE maturity.notices SET status = 'accepted', agent_version = 2,"
                      " decided_by = %s, decided_at = now(), reason_ar = 'تجاوز'",
                      (ready.admin.user_id,))  # fmt: skip
    assert ok(ready.notice(notice))["status"] == "accepted"
    assert ready.level() == ("L0", "L0", "dry_run", "deployed", 3)
    [event] = audits(ready.db, ready.org, "agent.demotion_approved")
    assert (event["details"]["from_level"], event["details"]["to_level"]) == ("L1", "L0")
    assert refused(ready.notice(notice)) == "already_decided"


def test_an_open_notice_stops_a_promotion_until_it_is_declined(ready):
    notice = fall(ready)
    ready.work("a" * 400).score()
    assert refused(ready.request("L2")) == "notice_open"
    assert ok(ready.notice(notice, "declined"))["status"] == "declined"
    assert ready.level()[0] == "L1"
    ok(ready.request("L2"))


@pytest.mark.parametrize(
    ("change", "code"), [(replaced, "path_replaced"), (newer_baseline, "baseline_superseded")]
)
def test_a_replaced_path_notifies_the_supervisor_and_does_not_stop_the_agent(ready, change, code):
    change(ready.http, ready.org, ready.doc)
    inbox = ok(ready.get(ready.supervisor, "/maturity/inbox"))
    [notice] = inbox["notices"]
    assert (notice["cause"], notice["code"], notice["proposal"], notice["for_me"]) == (
        "handoff_ineffective", code, "suspend", True)  # fmt: skip
    assert "لم يتغير الوكيل" in notice["text_ar"] and ready.level()[3] == "deployed"
    [raised] = audits(ready.db, ready.org, "maturity.notice_raised")
    assert raised["details"]["supervisor_user_id"] == str(ready.supervisor.user_id)
    replaced(ready.http, ready.org, {**ready.doc, "version": 2 if change is newer_baseline else 1})
    assert len(ready.card()["notices"]) == 1  # مرة لكل مسار
    ok(ready.notice(notice))
    assert ready.level()[3] == "suspended"
    [event] = audits(ready.db, ready.org, "agent.suspended")
    assert (event["details"]["reason"], event["details"]["notice_id"]) == (
        "supervisor_decision", notice["id"])  # fmt: skip


def test_a_supervisor_may_keep_the_agent(ready):
    replaced(ready.http, ready.org, ready.doc)
    [notice] = ok(ready.get(ready.supervisor, "/maturity/inbox"))["notices"]
    ok(ready.notice(notice, "declined"))
    assert ready.level()[3] == "deployed"
    assert ok(ready.get(ready.supervisor, "/maturity/inbox"))["notices"] == []


def test_an_agent_already_suspended_needs_no_suspension(ready):
    replaced(ready.http, ready.org, ready.doc)
    [notice] = ready.card()["notices"]
    with ready.db.app_scope(ready.org.id) as conn:
        agent = agent_record.load(conn, uuid.UUID(ready.agent))
        agent_record.update(conn, agent.changed(T0, status="suspended"))
    assert refused(ready.notice(notice)) == "not_deployed"
    assert refused(ready.post(ready.owner, f"/agents/{ready.agent}/scorecards")) == "not_deployed"
    ok(ready.notice(notice, "declined"))


# --- الصلاحيات والعزل والعقد ---


PLAIN_CODES = itertools.count(1)
"""أكواد متتابعة: العشوائية تكررت أحياناً حين يُنشأ مئات الوكلاء لجهة واحدة."""


def plain(desk, unit=None, **over):
    """وكيل منشور مباشرة في القاعدة، بلا مصنع."""
    placement = None if unit is None else {"organization_unit_id": str(unit)}
    supervisor = getattr(desk, "supervisor", desk.admin).user_id
    doc = agent_template(supervisor, code=f"PLN-{next(PLAIN_CODES):06d}", skills=SKILLS,
                         **over) | {
        "id": str(uuid.uuid4()), "tenant_id": str(desk.org.id), "status": "deployed", "version": 1,
        "placement": placement, "created_at": agent_record.format_timestamp(T0)}  # fmt: skip
    with desk.db.app_scope(desk.org.id) as conn:
        agent_record.insert(conn, AgentDefinition.from_contract(doc, T0))
    return doc["id"]


@pytest.mark.parametrize("role", ROLES)
def test_permission_matrix(desk, role):
    units = desk.world[1]
    desk.policy()
    agent = desk.agent = plain(desk, units["S1.D1"])
    missing = str(uuid.uuid4())
    for scope in SCOPES:
        who = person(desk.org, role, scope, units)
        tenant, near = scope == "tenant", scope in ("tenant", "department")
        reads = near and role in (ADMIN, REVIEWER)
        expected = {
            ("GET", f"/agents/{agent}/performance"): reads,
            ("GET", f"/agents/{agent}/scorecards/verification"): reads,
            ("GET", "/maturity/policy"): tenant and role in (ADMIN, REVIEWER),
            ("POST", f"/agents/{agent}/scorecards"): near and role in (ADMIN, OWNER, REVIEWER),
            ("POST", f"/agents/{agent}/promotion-requests"): near and role in (ADMIN, OWNER),
            ("POST", f"/agents/{agent}/delegations"): near and role is OWNER,
            ("POST", f"/promotion-requests/{missing}/decision"): tenant and role is ADMIN,
            ("POST", f"/agent-notices/{missing}/decision"): tenant and role in (
                ADMIN, OWNER, REVIEWER, Role.EVIDENCE_CONTRIBUTOR),
            ("POST", "/maturity/policy"): tenant and role is ADMIN,
            ("POST", "/maturity/policy/approve"): tenant and role is REVIEWER,
        }  # fmt: skip
        _as(desk.http, who)
        for (method, path), allowed in expected.items():
            status = desk.http.request(method, path, json={"x": 1} if method == "POST" else None)
            assert (status.status_code != 403) is allowed, (scope, method, path, status.json())


def test_a_supervisor_reads_and_decides_only_their_own_agents(desk):
    desk.policy()
    contributor = Role.EVIDENCE_CONTRIBUTOR
    desk.supervisor = desk.someone(contributor)
    mine = plain(desk)
    ok(desk.get(desk.supervisor, f"/agents/{mine}/performance"))
    ok(desk.get(desk.someone(contributor), f"/agents/{mine}/performance"), 403)
    ok(desk.get(desk.supervisor, f"/agents/{uuid.uuid4()}/performance"), 403)
    assert ok(desk.get(desk.supervisor, "/maturity/inbox")) == {
        "notices": [], "promotion_requests": []}  # fmt: skip
    ok(desk.get(Subject(desk.supervisor.user_id, desk.org.id), "/maturity/inbox"), 403)


def test_another_tenant_sees_nothing(ready, orgs):
    b = orgs[1]
    ready.work("a" * 40).score()
    request = ok(ready.request())
    replaced(ready.http, ready.org, ready.doc)
    [notice] = ready.card()["notices"]
    other = person(b, ADMIN)
    ok(ready.get(other, f"/agents/{ready.agent}/performance"), 404)
    for path in (f"/agents/{ready.agent}/scorecards",
                 f"/promotion-requests/{request['id']}/decision",
                 f"/agent-notices/{notice['id']}/decision"):  # fmt: skip
        ok(ready.post(other, path, {"decision": "approved"}), 404)
    assert ok(ready.get(other, "/maturity/inbox")) == {"notices": [], "promotion_requests": []}
    with ready.db.app_conn() as conn, tenant_scope(conn, b.id):
        for table in ("advisor.skill_runs", "maturity.policies", "maturity.scorecards",
                      "maturity.delegations", "maturity.promotion_requests",
                      "maturity.promotion_decisions", "maturity.notices"):  # fmt: skip
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,)  # noqa: S608


def test_before_the_contract_nothing_is_written(desk, without_maturity_contracts):
    desk.deploy()
    replaced(desk.http, desk.org, desk.doc)  # الفرز يعمل، ولا تنبيه قبل ضم حدثه
    for name in ("scorecards", "promotion-requests", "delegations"):
        path = f"/agents/{desk.agent}/{name}"
        ok(desk.post(person(desk.org, Role.EVIDENCE_CONTRIBUTOR), path, {}), 403)
        assert refused(desk.post(desk.owner, path, {})) == "contract_pending"
    assert refused(desk.get(desk.admin, "/maturity/inbox")) == "contract_pending"
    assert refused(desk.post(desk.admin, "/maturity/policy", {})) == "contract_pending"
    with desk.db.app_scope(desk.org.id) as conn:
        assert conn.execute(
            "SELECT (SELECT count(*) FROM maturity.notices),"
            " (SELECT count(*) FROM maturity.policies)"
        ).fetchone() == (0, 0)


def test_without_the_service_the_routes_answer_503(database, orgs):
    app = create_app()
    client = TestClient(app)
    app.state.db_settings = database.app
    _as(client, person(orgs[0], ADMIN))
    assert client.get("/maturity/inbox").status_code == 503


# --- صندوق الاعتماد (T-211) ---


def waiting(desk, who):
    desk.http.app.state.cockpit = CockpitService(
        CockpitPorts(maturity=desk.http.app.state.maturity)
    )
    found = {g["kind"]: g for g in ok(desk.get(who, "/cockpit/inbox"))["groups"]}
    return found["promotion_request"], found["agent_notice"]


def test_the_inbox_offers_a_promotion_to_each_missing_approver_once(ready):
    request = ok(ready.request(card=ready.work("a" * 40).score()))
    for who, role in ((ready.supervisor, "supervisor"), (ready.admin, "management")):
        [item] = waiting(ready, who)[0]["items"]
        assert (item["id"], item["role"]) == (request["id"], role)
    asked = waiting(ready, ready.owner)[0]
    assert asked["items"] == []  # الطالب لا يبت
    assert waiting(ready, ready.someone(REVIEWER))[0]["items"] == []
    ok(ready.decide(request, ready.supervisor))
    assert waiting(ready, ready.supervisor)[0]["items"] == []  # قرر فلا يُسأل ثانية
    assert waiting(ready, ready.admin)[0]["total"] == 1
    ok(ready.decide(request, ready.admin))
    assert waiting(ready, ready.admin)[0]["total"] == 0


def test_the_inbox_offers_a_notice_to_the_supervisor_alone(ready):
    notice = fall(ready)
    [item] = waiting(ready, ready.supervisor)[1]["items"]
    assert item["id"] == notice["id"] and item["agent_id"] == ready.agent
    assert waiting(ready, ready.admin)[1]["total"] == 0
    ok(ready.notice(notice, decision="declined"))
    assert waiting(ready, ready.supervisor)[1]["total"] == 0
