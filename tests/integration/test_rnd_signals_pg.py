# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-209 على PostgreSQL حقيقي: الإشارات الأربع من سجلات الجهة، والدراسة التي لا تفتح إلا فوق عتبة
معتمدة، والأثر الصافي الذي يسقط بسبب محفوظ، بلا استدعاء نموذج (C24؛ DS-09.R007، DS-09.R009،
DS-09.R010)."""

from __future__ import annotations

import uuid
from datetime import timedelta
from decimal import Decimal
from time import perf_counter
from types import SimpleNamespace

import psycopg
import pytest

from app.advisor import record as proposals
from app.audit.events import EventBus, EventRegistry, EventSettings, dispatch_in
from app.audit.jobs import JobContext, JobWorker, Registry
from app.framework.api import (
    PUBLISHED_EVENT,
    FrameworkPublished,
    FrameworkService,
    FrameworkSettings,
    version_change,
)
from app.maturity import jobs, rnd_signals
from app.maturity.api import RndPolicyService, RndService, configure_jobs
from app.measurement.record import Reference, decide_reference, insert_reference
from app.model_gateway.api import ModelGateway
from app.policy.api import Subject
from app.shared.tenancy import tenant_scope
from tests import framework_samples as f
from tests.evidence_helpers import files, ledger, publish_framework
from tests.inbox_helpers import ids, waiting
from tests.integration.test_events_pg import JOBS, RETRY, drain
from tests.integration.test_evidence_pg import run
from tests.integration.test_jobs_pg import LICENCE
from tests.integration.test_maturity_links_pg import Held
from tests.integration.test_maturity_pg import (  # noqa: F401
    ADMIN,
    OWNER,
    REVIEWER,
    T0,
    Desk,
    audits,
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
from tests.integration.test_position_holders_pg import user
from tests.integration.test_zb_baseline_pg import ROLES, SCOPES
from tests.proposed_contracts import rnd_contracts, without_rnd_contracts  # noqa: F401

POLICY, SCANS, STUDIES = "/rnd/policy", "/rnd/scans", "/rnd/studies"
SMALL = {"min_records": 4, "dependent_units": 0}


class Lab:
    """جهة بوكيل منشور وعتبات بحث وتطوير معتمدة، وأربعة سجلات تكفي لنسبة."""

    def __init__(self, desk):
        self.desk, self.db, self.org, self.units = desk, desk.db, desk.org, desk.world[1]
        state = desk.http.app.state
        state.rnd = RndService(desk.http.app.state.maturity.hub, desk.clock)
        state.rnd_policy = RndPolicyService(clock=desk.clock)

    def policy(self, **values):
        first = ok(self.desk.post(self.desk.admin, POLICY, {"base_sha256": self.sha()}))
        content = first["content"]
        for name, value in {**SMALL, **values}.items():
            content[name] = {"value": value, "basis": "entity", "source_ar": "قرار الجهة للاختبار"}
        draft = ok(self.desk.post(self.desk.admin, POLICY, {
            "content": content, "base_sha256": first["content_sha256"]}))  # fmt: skip
        ok(self.desk.post(self.desk.someone(REVIEWER), f"{POLICY}/approve", {
            "version": draft["version"], "content_sha256": draft["content_sha256"]}))  # fmt: skip
        return self

    def sha(self):
        got = self.desk.get(self.desk.admin, POLICY)
        return None if got.status_code == 404 else ok(got)["content_sha256"]

    def scan(self, who=None):
        return ok(self.desk.post(who or self.desk.owner, SCANS))["signals"]

    def studies(self, who=None, **query):
        path = STUDIES + "".join(f"?{k}={v}" for k, v in query.items())
        return ok(self.desk.get(who or self.desk.owner, path))["items"]

    def drifted(self, before="aaaa", after="arrr"):
        """فترة سابقة ثم فترة حالية بنسبة رفض أعلى."""
        self.desk.work(before)
        self.desk.clock.now += timedelta(days=30)
        self.desk.work(after)
        return self

    def short(self, unit="S1.D1", code="missing_evidence", present=True):
        """فجوة بيانات قائمة في وحدة، كما يحفظها الرادار."""
        with self.db.app_scope(self.org.id) as conn:
            [source] = conn.execute(
                "SELECT id FROM engines.decision_records WHERE engine_id = 'triage.ladder' LIMIT 1"
            ).fetchone()
            subject, framework = uuid.uuid4(), uuid.uuid4()
            conn.execute("INSERT INTO framework.frameworks (tenant_id, id, code, framework_type,"
                         " created_by, created_at) VALUES (%s,%s,%s,'custom',%s,%s)",
                         (self.org.id, framework, f"FW-{framework.hex[:8]}",
                          self.desk.owner.user_id, T0))  # fmt: skip
            made = proposals.insert(conn, self.org.id, proposals.Draft(
                subject_id=subject, kind="gap_new", code=code, lens="micro",
                decision_record_id=source, engine_id="triage.ladder", engine_version="1.0.0",
                detail={}, framework_id=framework, unit_id=uuid.UUID(str(self.units[unit])),
                severity="high"), "x", "x", T0)  # fmt: skip
            proposals.observe(conn, self.org.id, framework, uuid.uuid4(), T0,
                              {subject: proposals.Sighting(made)}, uuid.uuid4())  # fmt: skip
            if not present:
                proposals.observe(conn, self.org.id, framework, uuid.uuid4(), T0, {}, uuid.uuid4())
        return framework, made

    def assess(self, study, who=None, **body):
        path = f"{STUDIES}/{study['id']}/assessments"
        return self.desk.post(who or self.desk.owner, path, body)


@pytest.fixture
def lab(ready, rnd_contracts):
    return Lab(ready).policy()


@pytest.fixture
def scheduled():
    configure_jobs(LICENCE)
    yield
    configure_jobs(None)


def context(lab):
    now = lab.desk.clock.now
    return lambda conn: JobContext(conn, lab.org.id, uuid.uuid4(), "rnd.test", 1, now, lambda: now)


def rows(lab, sql, args=()):
    with lab.db.app_scope(lab.org.id) as conn:
        return conn.execute(sql, args).fetchall()


# --- الانحراف ---


def test_a_rise_above_the_threshold_opens_one_study_with_its_records(lab):
    counts = lab.drifted().scan()
    assert counts["drift"] == {"measured": 2, "not_measured": 0, "exceeded": 1, "opened": 1,
                               "failed": 0}  # fmt: skip
    [study] = lab.studies()
    assert (study["signal"], study["agent_id"], study["status"]) == (
        "drift", lab.desk.agent, "open")  # fmt: skip
    figures = study["figures"]
    assert (figures["rate_before"], figures["rate_after"], figures["value"]) == (
        "0.00", "75.00", "75.00")  # fmt: skip
    assert len(study["records"]) == 8 and study["llm_assisted"] is False
    known = {str(r[0]) for r in rows(lab, "SELECT id FROM advisor.proposals")}
    assert set(study["records"]) <= known
    hub = lab.desk.http.app.state.rnd.hub
    with lab.db.app_scope(lab.org.id) as conn:
        system = rnd_system(lab)
        assert hub.replay(conn, system, uuid.UUID(study["proof"]["decision_record_id"])).reproduced
    [event] = audits(lab.db, lab.org, "rnd.study_opened")
    assert event["details"]["decision_record_id"] == study["proof"]["decision_record_id"]
    # الرصد مرة أخرى لا يفتح ثانية ولا يكتب سجل قرار
    before = rows(lab, "SELECT count(*) FROM engines.decision_records")
    assert lab.scan()["drift"]["opened"] == 0 and len(lab.studies()) == 1
    assert rows(lab, "SELECT count(*) FROM engines.decision_records") == before


def rnd_system(lab):
    return Subject.for_system(lab.org.id, LICENCE.state_for(lab.org.id))


@pytest.mark.parametrize(("before", "after", "measured", "exceeded"), [
    ("aaaa", "aaar", 2, 0),  # 25 نقطة تساوي العتبة
    ("aaa", "rrrr", 0, 0),  # ثلاثة سجلات في الفترة السابقة لا تكفي
    ("aaaa", "arr--", 1, 0),  # ما ينتظر قراراً ليس مرفوضاً
])  # fmt: skip
def test_the_threshold_itself_and_thin_records_open_nothing(
    ready, rnd_contracts, before, after, measured, exceeded
):
    lab = Lab(ready).policy(drift_points=25).drifted(before, after)
    drift = lab.scan()["drift"]
    assert (drift["measured"], drift["exceeded"]) == (measured, exceeded)
    assert drift["measured"] + drift["not_measured"] == 2 and lab.studies() == []


# --- الأقران ---


def test_a_peer_of_the_same_unit_level_and_skills_shows_the_gap(lab):
    mine, best = plain(lab.desk, lab.units["S1.D1"]), plain(lab.desk, lab.units["S1.D2"])
    same_unit = plain(lab.desk, lab.units["S1.D1"])
    lower = plain(lab.desk, lab.units["S1.D1.C1"])
    lab.desk.work("arrr", agent=mine).work("aaaa", agent=best)
    lab.desk.work("aaaa", agent=same_unit).work("aaaa", agent=lower)
    assert lab.scan()["peer"]["opened"] == 1
    [study] = lab.studies(agent_id=mine)
    assert study["figures"]["best_agent_id"] == best
    assert (study["figures"]["value"], study["signal"]) == ("75.00", "peer")
    names = {p["agent_id"] for p in rnd_inputs(lab, study)["peers"]}
    assert names == {best} and len(study["records"]) == 8 and study["peer_hidden"] is False
    # من نطاقه إدارة الوكيل وحدها يرى الفرق، لا هوية القرين ولا نسبته ولا سجلاته
    near = person(lab.org, OWNER, "department", lab.units)
    [seen] = lab.studies(near, agent_id=mine)
    assert seen == ok(lab.desk.get(near, f"{STUDIES}/{study['id']}"))
    assert seen["figures"] == {**study["figures"], "best_agent_id": None, "best_acceptance": None}
    assert seen["peer_hidden"] and len(seen["records"]) == 4
    assert best not in str(seen)


def rnd_inputs(lab, study):
    with lab.db.app_scope(lab.org.id) as conn:
        made = uuid.UUID(study["proof"]["decision_record_id"])
        return lab.desk.http.app.state.rnd.hub.get(conn, rnd_system(lab), made).inputs


def test_an_agent_of_another_tenant_is_never_a_peer(lab, orgs):
    """وكيل أفضل بالمهارات نفسها في جهة أخرى لا يدخل المقارنة ولا يُذكر."""
    mine = plain(lab.desk, lab.units["S1.D1"])
    lab.desk.work("arrr", agent=mine)
    boss = SimpleNamespace(user_id=user(lab.db, orgs[1]))
    plain(SimpleNamespace(org=orgs[1], db=lab.db, supervisor=boss, admin=boss), lab.units["S1.D2"])
    counts = lab.scan()["peer"]
    assert (counts["measured"], counts["not_measured"]) == (0, 0)  # لا مرشح أصلاً
    plain(lab.desk, lab.units["S1.D2"])  # والوكيل نفسه داخل الجهة قرين
    assert lab.scan()["peer"]["not_measured"] == 2


# --- الاختناق ---


def test_missing_data_in_a_unit_others_need_opens_and_closes_with_the_gap(lab):
    framework, made = lab.short("S1.D1")
    lab.short("S1.D2")  # لا أحد يعتمد عليها
    lab.short("S1.D1", present=False)
    lab.short("S1.D1", code="undocumented_practice")  # ليست بياناً ناقصاً
    counts = lab.scan()["bottleneck"]
    assert (counts["measured"], counts["opened"]) == (2, 1)
    [study] = lab.studies()
    assert (study["unit_id"], study["agent_id"]) == (str(lab.units["S1.D1"]), None)
    assert study["figures"]["waiting"] == [{"unit": "unit:S1.D2", "distance": 1}]
    assert study["records"] == [str(made)] and study["still_observed"]
    with lab.db.app_scope(lab.org.id) as conn:
        proposals.observe(conn, lab.org.id, framework, uuid.uuid4(), T0, {}, uuid.uuid4())
    lab.scan()
    [study] = lab.studies()
    assert study["still_observed"] is False and study["status"] == "open"


# --- فروق الأطر ---


@pytest.fixture
def standard(lab, tmp_path):
    """إطار بنسختين منشورتين تغيّر في الثانية بند 1.1.1، ووكيلان على الأولى والثانية."""
    fw = publish_framework(lab.db, lab.org, tmp_path)
    service = FrameworkService(files(tmp_path), FrameworkSettings.from_defaults(),
                               clock=lambda: T0)  # fmt: skip
    fid, first = fw["framework_id"], fw["nodes"]["1.1.1"].version_id
    old = plain(lab.desk, lab.units["S1.D1"], framework_refs=[str(first)])

    def publish():
        run(lab.db, service.new_version, lab.org.admin(), fid)
        draft = run(lab.db, service.version, lab.org.admin(), fid, 2)
        [node] = [n for n in draft["nodes"] if n["code"] == "1.1.1"]
        run(lab.db, service.update_node, lab.org.admin(), uuid.UUID(node["id"]),
            {"title_ar": "عنوان معدّل للبند"})  # fmt: skip
        run(lab.db, service.publish, f.publisher(lab.org), fid, 2)
        plain(lab.desk, lab.units["S1.D2"], framework_refs=[draft["version"]["id"]])

    return SimpleNamespace(fid=fid, agent=old, publish=publish)


def published(lab, fid, version=2):
    event = SimpleNamespace(payload=SimpleNamespace(framework_id=str(fid), version_no=version))
    with lab.db.app_conn() as conn, tenant_scope(conn, lab.org.id):
        jobs.on_published(context(lab)(conn), event)


def test_a_published_version_opens_a_study_once_for_each_affected_agent(lab, standard, scheduled):
    published(lab, standard.fid, 1)  # أول نشر: لا نسخة قبله
    assert lab.studies() == []
    standard.publish()
    published(lab, standard.fid)
    published(lab, standard.fid)  # إعادة التسليم
    [study] = lab.studies()
    assert (study["signal"], study["agent_id"]) == ("framework_change", standard.agent)
    assert study["figures"]["codes"] == ["1.1.1"]
    assert rnd_inputs(lab, study)["to_version"] == 2
    [event] = audits(lab.db, lab.org, "rnd.study_opened")
    assert event["details"]["signal"] == "framework_change"
    assert lab.scan()["framework_change"]["opened"] == 0  # الرصد يرى الفرق نفسه ولا يكرره


def test_an_agent_is_affected_only_through_its_own_criteria(lab, standard, monkeypatch):
    standard.publish()
    with lab.db.app_scope(lab.org.id) as conn:
        change = version_change(conn, standard.fid)
        [criterion] = change.by_criterion
        for mine, exceeded in (((criterion,), True), (("9.9",), False)):
            scope = rnd_signals.AgentScope(uuid.uuid4(), standard.fid, mine)
            monkeypatch.setattr(rnd_signals, "agent_scopes",
                                lambda _, s=scope: {uuid.UUID(standard.agent): s})  # fmt: skip
            content = {"framework_nodes": {"value": 0}}
            [c] = rnd_signals.framework_changes(conn, content, change)
            engine = lab.desk.http.app.state.rnd.hub.engine("framework.change")
            out = engine.compute(engine.inputs_model.model_validate(c.inputs), None).output
            assert out.exceeded is exceeded


def test_an_event_before_any_approved_threshold_waits_for_the_next_scan(
    ready, rnd_contracts, scheduled, tmp_path
):
    lab = Lab(ready)
    made = standard.__wrapped__(lab, tmp_path)
    made.publish()
    published(lab, made.fid)
    assert rows(lab, "SELECT count(*) FROM maturity.rnd_studies") == [(0,)]
    assert lab.policy().scan()["framework_change"]["opened"] == 1


# --- السياسة وفصل المهام ---


def test_no_scan_before_thresholds_another_person_approved(ready, rnd_contracts):
    lab = Lab(ready)
    assert refused(ready.post(ready.owner, SCANS)) == "no_policy"
    both = ready.someone(ADMIN, REVIEWER)
    draft = ok(ready.post(both, POLICY, {"base_sha256": None}))
    own = {"version": draft["version"], "content_sha256": draft["content_sha256"]}
    ok(ready.post(both, f"{POLICY}/approve", own), 403)
    assert refused(ready.post(ready.owner, SCANS)) == "no_policy"
    ok(ready.post(ready.someone(REVIEWER), f"{POLICY}/approve", own))
    ok(ready.post(ready.owner, SCANS))
    with pytest.raises(psycopg.errors.CheckViolation, match="immutable"):
        ready.execute("UPDATE maturity.rnd_policies SET editors = editors")
    names = [e["details"]["operation"] for e in audits(lab.db, lab.org, "maturity.write_rejected")]
    assert names == ["rnd_scan", "rnd_policy_approve", "rnd_scan"]
    schedule = rows(lab, "SELECT enabled, cron FROM audit.job_schedules WHERE name = %s",
                    ("maturity.scan_signals",))  # fmt: skip
    assert schedule == [(True, "0 2 * * *")]


def test_the_scheduled_scan_works_as_the_system(lab, scheduled):
    lab.drifted()
    with lab.db.app_conn() as conn, tenant_scope(conn, lab.org.id):
        jobs.scan(context(lab)(conn), jobs.NoPayload())
    [study] = lab.studies()
    assert study["signal"] == "drift"
    [event] = audits(lab.db, lab.org, "rnd.scan_run")
    assert event["details"]["triggered_by"] == "schedule"


# --- الأثر الصافي ---


@pytest.fixture
def studied(lab, tmp_path):
    """دراسة انحراف مفتوحة، ودليل معتمد يقرؤه مالك المعيار."""
    held = Held.__new__(Held)
    held.desk, held.svc = lab.desk, ledger(tmp_path)
    held.nodes = publish_framework(lab.db, lab.org, tmp_path)["nodes"]
    item = held.evidence()
    lab.drifted().scan()
    [study] = [s for s in lab.studies() if s["signal"] == "drift"]
    return SimpleNamespace(lab=lab, study=study, item=item)


def body(item, missing=(), **over):
    def figure(value, unit):
        return {"value": value, "unit": unit, "basis": "measured", "evidence_item_ids": [item]}

    figures = {"time_saved": figure(40, "hours"), "cost_saved": figure(500, "amount"),
               "sla_gain": figure(5, "hours"), "friction": figure(15, "hours"),
               "compliance_risk": figure(100, "amount"),
               "execution_cost": figure(300, "amount")}  # fmt: skip
    figures |= {k: {"value": None, "reason_ar": "لا قياس بعد"} for k in missing}
    return {"months": 12, "currency": "SAR", "figures": figures | over.pop("figures", {}),
            "mandate_conflicts": [], **over}  # fmt: skip


def test_unmeasured_inputs_keep_the_study_open_then_a_full_set_passes(studied):
    lab, study = studied.lab, studied.study
    first = ok(lab.assess(study, **body(studied.item, missing=["friction"])))
    [a] = first["assessments"]
    assert (first["status"], a["verdict"], a["result"]["missing"]) == (
        "open", "incomplete", ["friction"])  # fmt: skip
    assert a["result"]["net_hours"] is None and a["drop_reason"] is None
    unread = body(studied.item)
    del unread["mandate_conflicts"]
    assert ok(lab.assess(study, **unread))["status"] == "open"
    done = ok(lab.assess(study, **body(studied.item)))
    last = done["assessments"][-1]
    assert (done["status"], last["number"], last["result"]["net_hours"]) == ("passed", 3, "30.00")
    assert (last["result"]["net_amount"], last["result"]["net_total"]) == ("100.00", None)
    assert last["mine"] is True
    other = ok(lab.desk.get(lab.desk.someone(REVIEWER), f"{STUDIES}/{study['id']}"))
    assert other["assessments"][-1]["mine"] is False
    assert refused(lab.assess(study, **body(studied.item))) == "study_closed"
    # لا مقترح يُرفع ولا يُعتمد من هنا
    assert audits(lab.db, lab.org, "advisor.proposals_raised") == []
    assert lab.desk.level()[1:4] == ("L0", "dry_run", "deployed")


@pytest.mark.parametrize(("change", "reason"), [
    ({"mandate_conflicts": ["M"]}, "mandate_conflict"),
    ({"figures": {"friction": 46}}, "below_threshold"),
])  # fmt: skip
def test_a_dropped_study_is_silent_to_readers_and_kept_with_its_reason(studied, change, reason):
    lab, study, given = studied.lab, studied.study, body(studied.item)
    if "figures" in change:
        given["figures"]["friction"]["value"] = change["figures"]["friction"]
    else:
        given["mandate_conflicts"] = [mandate(lab)]
    dropped = ok(lab.assess(study, **given))
    assert (dropped["status"], dropped["assessments"][0]["drop_reason"]) == ("dropped", reason)
    assert lab.studies() == []  # لا يظهر بين القائم
    [kept] = lab.studies(status="dropped")
    assert kept["id"] == study["id"] and kept["assessments"][0]["reason_ar"]
    [event] = audits(lab.db, lab.org, "rnd.study_assessed")
    assert (event["details"]["verdict"], event["details"]["reason"]) == ("dropped", reason)
    assert audits(lab.db, lab.org, "advisor.proposals_raised") == []
    assert lab.scan()["drift"]["opened"] == 0  # الإشارة نفسها لا تعود
    lab.desk.work("rrrrrrrr")
    assert lab.scan()["drift"]["opened"] == 1  # زادت


def mandate(lab):
    [code] = rows(lab, "SELECT code FROM organization.mandates ORDER BY code LIMIT 1")[0]
    return code


def test_a_signal_that_went_away_and_came_back_opens_a_new_study(studied):
    lab = studied.lab
    ok(lab.assess(studied.study, **body(studied.item, mandate_conflicts=[mandate(lab)])))
    lab.desk.work("a" * 40)
    assert lab.scan()["drift"]["exceeded"] == 0
    lab.desk.work("r" * 40)
    assert lab.scan()["drift"]["opened"] == 1


def test_an_approved_hour_cost_joins_hours_and_money(studied):
    lab = studied.lab
    with lab.db.app_scope(lab.org.id) as conn:
        made = Reference(uuid.uuid4(), "hour_cost", "hour_cost", "تكلفة الساعة", Decimal("10.00"),
                         "SAR", None, "مصدر الجهة", uuid.UUID(studied.item), T0.date(), "pending",
                         lab.desk.owner.user_id, T0, None, None)  # fmt: skip
        insert_reference(conn, lab.org.id, made)
        approver = lab.desk.someone(REVIEWER).user_id
    with lab.db.app_scope(lab.org.id) as conn:
        decide_reference(conn, made.id, "approved", approver, T0, None)
    wrong = lab.assess(studied.study, **body(studied.item, currency="USD"))
    assert ok(wrong, 422)["detail"]["field"] == "currency"
    done = ok(lab.assess(studied.study, **body(studied.item)))["assessments"][0]
    assert done["result"]["net_total"] == "400.00"  # 30 ساعة × 10 + 100
    assert done["hour_rate"]["reference_id"] == str(made.id)


def test_figures_need_counted_evidence_and_known_mandates(studied):
    lab, study = studied.lab, studied.study
    assert refused(lab.assess(study, **body(str(uuid.uuid4())))) == "evidence_not_counted"
    item = studied.item
    for bad in (body("x"), body(item, mandate_conflicts=["لا وجود"]), body(item, months=0),
                {**body(item), "figures": {}}, body(item, figures={"friction": None}),
                body(item, extra=1)):  # fmt: skip
        assert lab.assess(study, **bad).status_code == 422
    assert rows(lab, "SELECT count(*) FROM maturity.rnd_assessments") == [(0,)]
    ok(lab.assess(study, who=lab.desk.someone(REVIEWER), **body(studied.item)), 403)
    ok(lab.assess({"id": uuid.uuid4()}, **body(studied.item)), 404)


# --- صفر نموذج ---


def test_no_step_calls_the_model_gateway(studied, monkeypatch, scheduled):
    """DS-09.R007: الرصد والدراسة والأثر بلا توكن. كل دوال البوابة العامة مفخخة، ولا سجل استدعاء."""
    lab, called = studied.lab, []
    for name in [n for n in vars(ModelGateway) if not n.startswith("__")]:
        if callable(getattr(ModelGateway, name)):
            monkeypatch.setattr(ModelGateway, name, lambda *a, n=name, **k: called.append(n))
    count = "SELECT count(*) FROM model_gateway.invocations"
    before = rows(lab, count)
    lab.short("S1.D1")
    lab.scan()
    ok(lab.assess(studied.study, **body(studied.item)))
    with lab.db.app_conn() as conn, tenant_scope(conn, lab.org.id):
        jobs.scan(context(lab)(conn), jobs.NoPayload())
    assert called == [] and rows(lab, count) == before


# --- القاعدة والعزل والصلاحيات والعقد ---


def test_the_database_refuses_a_study_or_a_verdict_without_its_record(studied):
    lab, study = studied.lab, studied.study
    [other] = rows(lab, "SELECT id FROM engines.decision_records WHERE engine_id = 'triage.ladder'"
                        " LIMIT 1")[0]  # fmt: skip
    copy = ("INSERT INTO maturity.rnd_studies (tenant_id, id, signal, subject_key, agent_id,"
            " policy_version, decision_record_id, value, opened_at) SELECT tenant_id,"
            " gen_random_uuid(), signal, 'agent:x', agent_id, policy_version, %s, value, opened_at"
            " FROM maturity.rnd_studies LIMIT 1")  # fmt: skip
    with pytest.raises(psycopg.errors.CheckViolation, match="approved threshold"):
        lab.desk.execute(copy, (other,))
    for status in ("passed", "dropped"):
        with pytest.raises(psycopg.errors.CheckViolation, match="net impact"):
            lab.desk.execute("UPDATE maturity.rnd_studies SET status = %s", (status,))
    with pytest.raises(psycopg.errors.CheckViolation, match="net impact"):
        lab.desk.execute(
            "INSERT INTO maturity.rnd_assessments (tenant_id, study_id, number, verdict,"
            " policy_version, decision_record_id, assessed_by, assessed_at)"
            " VALUES (%s,%s,1,'passed',1,%s,%s,now())",
            (lab.org.id, study["id"], other, lab.desk.owner.user_id),
        )
    ok(lab.assess(study, **body(studied.item, missing=["friction"])))
    with pytest.raises(psycopg.errors.CheckViolation, match="net impact"):
        lab.desk.execute("UPDATE maturity.rnd_studies SET status = 'passed'")
    for table in ("rnd_studies", "rnd_assessments"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            lab.desk.execute(f"DELETE FROM maturity.{table}")  # noqa: S608


def test_studies_are_isolated_between_tenants(studied, orgs):
    lab, other = studied.lab, orgs[1]
    ok(lab.assess(studied.study, **body(studied.item)))
    stranger = person(other, OWNER, "tenant", lab.units)
    assert ok(lab.desk.get(stranger, STUDIES))["items"] == []
    ok(lab.desk.get(stranger, f"{STUDIES}/{studied.study['id']}"), 404)
    with lab.db.app_scope(other.id) as conn:
        for table in ("rnd_policies", "rnd_studies", "rnd_assessments"):
            count = f"SELECT count(*) FROM maturity.{table}"  # noqa: S608
            assert conn.execute(count).fetchone() == (0,)
    with pytest.raises(psycopg.errors.InsufficientPrivilege), lab.db.app_scope(other.id) as conn:
        conn.execute("INSERT INTO maturity.rnd_policies (tenant_id, version, content,"
                     " content_sha256, editors, updated_at)"
                     " VALUES (%s, 9, '{}', %s, %s, now())",
                     (lab.org.id, "0" * 64, [uuid.uuid4()]))  # fmt: skip


@pytest.mark.parametrize("role", ROLES)
def test_permission_matrix(lab, role):
    mine = plain(lab.desk, lab.units["S1.D1"])
    lab.desk.work("aaaa", agent=mine)
    lab.desk.clock.now += timedelta(days=30)
    lab.desk.work("rrrr", agent=mine)
    lab.scan()
    [study] = lab.studies(agent_id=mine)
    for scope in SCOPES:
        who = person(lab.org, role, scope, lab.units)
        whole, near = scope == "tenant", scope in ("tenant", "department")
        reads = role in (OWNER, REVIEWER)
        for method, path, allowed in (
            ("get", POLICY, whole and role in (ADMIN, REVIEWER)),
            ("post", POLICY, whole and role is ADMIN),
            ("post", f"{POLICY}/approve", whole and role is REVIEWER),
            ("post", SCANS, whole and reads),
            ("get", f"{STUDIES}/{study['id']}", near and reads),
            ("get", STUDIES, near and reads),
            ("post", f"{STUDIES}/{study['id']}/assessments", near and role is OWNER),
        ):
            got = getattr(lab.desk, method)(who, path, *([{}] if method == "post" else []))
            assert (got.status_code != 403) is allowed, (role, scope, method, path, got.text)


def test_everything_waits_for_the_contract(ready, without_rnd_contracts, scheduled):
    lab = Lab(ready)
    assert refused(ready.post(ready.admin, POLICY, {"base_sha256": None})) == "contract_pending"
    assert refused(ready.post(ready.owner, SCANS)) == "contract_pending"
    published(lab, uuid.uuid4())
    with lab.db.app_conn() as conn, tenant_scope(conn, lab.org.id):
        jobs.scan(context(lab)(conn), jobs.NoPayload())
    assert rows(lab, "SELECT count(*) FROM maturity.rnd_policies") == [(0,)]
    ok(ready.get(ready.admin, "/maturity/policy"))  # بوابة النضج تعمل كما هي


def test_an_unconfigured_worker_retries_instead_of_losing_the_event(lab):
    configure_jobs(None)
    with pytest.raises(jobs.MaturityNotConfigured):
        published(lab, uuid.uuid4())


# --- التسليم من الصندوق الصادر، وزمن الرصد (Q-346) ---


def test_a_publication_reaches_the_subscriber_through_the_outbox(lab, standard, scheduled):
    """النشر يكتب الحدث في معاملته، والعامل يوصله: لا استدعاء مباشر للمعالج هنا."""
    events, registry = EventRegistry(), Registry()
    events.define(PUBLISHED_EVENT, FrameworkPublished)
    jobs.install(events)
    bus = EventBus(events, EventSettings(deliver_batch=100, dispatch_batch=100, **RETRY))
    bus.install(registry)

    def deliver():
        drain(JobWorker(lab.db.app_conn, registry, JOBS, licensing=LICENCE, worker_id="w-rnd",
                        clock=lab.desk.clock,
                        pre_steps=[dispatch_in(bus, registry, JOBS)]))  # fmt: skip

    standard.publish()
    assert lab.studies() == []  # النشر وحده لا يفتح شيئاً
    deliver()
    [study] = lab.studies()
    assert (study["signal"], study["agent_id"]) == ("framework_change", standard.agent)
    cursor = (
        "SELECT position FROM audit.event_cursors WHERE subscriber = 'maturity.framework_signal'"
    )
    assert rows(lab, cursor)[0][0] >= 2
    lab.desk.execute("UPDATE audit.event_cursors SET position = 0"
                     " WHERE subscriber = 'maturity.framework_signal'")  # fmt: skip
    deliver()  # أعيد التيار من أوله
    assert len(lab.studies()) == 1


AGENTS = 300


def test_a_scan_of_a_few_hundred_agents_reads_every_one(lab, record_property):
    """يسجل الزمن المقيس ولا يَعِد بهدف. لكل وكيل ثمانية أحكام في فترتين، وله أقران في وحدات
    المستوى نفسه."""
    units = [lab.units[c] for c in ("S1.D1", "S1.D2")]
    made = [plain(lab.desk, units[n % 2]) for n in range(AGENTS)]
    for period in range(2):
        for agent in made:
            lab.desk.work("aaaa" if period == 0 or agent != made[0] else "rrrr", agent=agent)
        lab.desk.clock.now += timedelta(days=30 * (1 - period))
    started = perf_counter()
    counts = lab.scan()
    spent = perf_counter() - started
    record_property("rnd_scan_seconds", round(spent, 1))
    print(f"rnd scan: {AGENTS} agents, {spent:.1f}s, {counts}")  # noqa: T201
    assert counts["drift"]["measured"] == 2 * AGENTS
    assert counts["peer"]["measured"] == AGENTS
    assert counts["drift"]["opened"] == 1


@pytest.mark.parametrize("path", ["/maturity/policy", POLICY])
def test_a_draft_policy_waits_for_another_person_with_its_changes(ready, path):
    lab, state = Lab(ready), ready.http.app.state
    service = state.rnd_policy if path == POLICY else state.maturity_policy
    both, reviewer = ready.someone(ADMIN, REVIEWER), ready.someone(REVIEWER)
    held = ready.get(ready.admin, path)
    base = ok(held)["content_sha256"] if held.status_code == 200 else None
    first = ok(ready.post(both, path, {"base_sha256": base}))
    assert ids(waiting(lab.db, service, both)) == (set(), 1)
    assert waiting(lab.db, service, ready.owner) == ([], 0)
    [[item], _] = waiting(lab.db, service, reviewer)
    draft = {k: item["draft"][k] for k in ("version", "content_sha256")}
    assert draft == {k: first[k] for k in draft} and item["draft"]["against_ar"]
    ok(ready.post(reviewer, f"{path}/approve", draft))
    assert waiting(lab.db, service, reviewer) == ([], 0)
    assert path != POLICY or item["draft"]["changes"]  # أول نسخة: كل قيمها جديدة
    assert all(c["before"] is None for c in item["draft"]["changes"] if path == POLICY)
