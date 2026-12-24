# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-115 على PostgreSQL حقيقي (C23؛ DS-03.R011، DS-03.R014، DS-03.R017، DS-03.R018، DS-03.R025):
فجوة مزروعة ← مقترح واحد بسجل قراره وأدلته، بلا تكرار؛ ولا مقترح بلا سجل قرار؛ ولا قرار لفاعل نظام.
ومعها الإنذار المبكر، والعدستان، والمهارات الخمس، ومصفوفة الصلاحيات، والعزل، والحجب قبل العقد."""

from __future__ import annotations

import itertools
import uuid
from dataclasses import replace
from types import SimpleNamespace

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import subscribers
from app.advisor import radar
from app.advisor import service as advisor_service
from app.advisor.api import AdvisorRejected, AdvisorService, AdvisorSettings, Ports, agent_history
from app.advisor.lens import COLUMNS
from app.advisor.skills import SKILLS
from app.agents import record as agent_record
from app.agents.api import AgentDefinition, AgentRegistry, LoaderSettings, SkillCatalog
from app.audit.events import EventBus, EventRegistry, EventSettings, dispatch_in
from app.audit.jobs import JobWorker, Registry
from app.cockpit.api import CockpitService
from app.cockpit.api import Ports as CockpitPorts
from app.engines import jobs as engine_jobs
from app.framework.api import PUBLISHED_EVENT, FrameworkPublished
from app.gap_engine.api import RUN_COMPLETED_EVENT, GapRunCompleted, gap_hub
from app.identity import routes
from app.main import create_app
from app.policy.api import Grant, PermissionDenied, Role, Subject, authorize
from app.policy.api import Resource as PolicyResource
from app.shared.contracts import validate
from tests.agent_helpers import agent_template
from tests.evidence_helpers import ACTIVE, KEY, OTHER_KEY, T0, person
from tests.integration.test_auth_pg import _member
from tests.integration.test_events_pg import JOBS, LICENCE, RETRY, Clock, drain
from tests.integration.test_evidence_cont_pg import publish_next
from tests.integration.test_evidence_pg import approved, run
from tests.integration.test_gap_engine_pg import (  # noqa: F401
    audits,
    detect,
    of,
    owner,
    spine,
    world,
)
from tests.integration.test_organization_api_pg import Licensing
from tests.integration.test_organization_pg import Gate
from tests.integration.test_organization_pg import service as org_service
from tests.proposed_contracts import (  # noqa: F401
    _tracking_change,
    proposed_advisor,
    tracking_contracts,
    without_advisor_contracts,
)

ROLES = [None, *Role]
READERS = {Role.CRITERION_OWNER, Role.EVIDENCE_CONTRIBUTOR, Role.REVIEWER}
DECIDERS = {Role.CRITERION_OWNER, Role.REVIEWER}


@pytest.fixture
def adv(database, world, tmp_path, spine):
    org = world["org"]
    org_svc = org_service(tmp_path)
    graph = run(database, org_svc.graph, owner(world))
    ids = {u["code"]: u["id"] for u in graph["units"]}
    user = _member(database, org, Grant(Role.CRITERION_OWNER))[0]
    registry = AgentRegistry(SkillCatalog.load(), Gate(), LoaderSettings.from_defaults())
    ports = Ports(world["svc"], world["gaps"], org_svc, registry, Gate())
    service = AdvisorService(ports, AdvisorSettings.from_defaults(), clock=Clock(T0))
    yield SimpleNamespace(
        **world, world=world, units=ids, service=service, user=user,
        owner=person(org, Role.CRITERION_OWNER, user=user),
    )  # fmt: skip
    engine_jobs.configure(None)
    radar.configure(None)


def deliver(database, adv):
    """المسار الفعلي: الصندوق الصادر ← الناقل ← الرادار، بعامل واحد."""
    subscribers.configure_engines(LICENCE)
    events, jobs = EventRegistry(), Registry()
    events.define(PUBLISHED_EVENT, FrameworkPublished)
    events.define(RUN_COMPLETED_EVENT, GapRunCompleted)
    subscribers.install(events)
    bus = EventBus(events, EventSettings(deliver_batch=100, dispatch_batch=100, **RETRY))
    bus.install(jobs)
    jobs.register(engine_jobs.JOB_TYPE, engine_jobs.RunPayload, engine_jobs.handle)
    drain(JobWorker(database.app_conn, jobs, JOBS, licensing=LICENCE, worker_id="w-adv",
                    clock=Clock(T0), pre_steps=[dispatch_in(bus, jobs, JOBS)]))  # fmt: skip


def box(database, adv, who=None, **where):
    return run(database, adv.service.proposals, who or adv.owner, where, 200)["items"]


def scanned(database, adv, view=None, **changes):
    """يشغّل الرادار على سجل فجوات التشغيل بعد تعديل فجواته: لشدة أو غياب لا يصنعه إطار الاختبار."""
    view = view or detect(database, adv.world)
    hub = gap_hub()

    class Changed:
        def get(self, conn, system, record_id):
            record = hub.get(conn, system, record_id)
            edit = changes.get("edit")
            if edit is None:
                return record
            gaps = [g for g in map(edit, record.output["gaps"]) if g is not None]
            return replace(record, output={**record.output, "gaps": gaps})

    record_id = view["gaps"][0]["decision_record_id"]
    event = GapRunCompleted(framework_id=str(adv.framework_id), version_id=str(uuid.uuid4()),
                            run_id=str(uuid.uuid4()), gap_record_id=record_id,
                            watch_record_id=None, gaps=0, warnings=0)  # fmt: skip
    system = Subject.for_system(adv.org.id, ACTIVE)
    with database.app_scope(adv.org.id) as conn:
        return radar.scan(conn, system, Changed(), event, T0)


def series(database, adv, values, *, code="3.1", target=None, unit=None, name="رضا المتعاملين"):
    svc, who = adv.svc, person(adv.org, Role.EVIDENCE_CONTRIBUTOR)
    source = str(approved(database, adv.world, code=code))
    body = {"subcriterion_id": str(adv.nodes[code].id), "name_ar": name, "unit": "percent",
            "direction": "higher_is_better"}  # fmt: skip
    if target is not None:
        body["target"] = target
    if unit is not None:
        body["unit_id"] = adv.units[unit]
    created = run(database, svc.create_series, who, body)
    run(database, svc.add_values, who, uuid.UUID(created["id"]),
        {"values": [{"period": p, "value": v, "source_evidence_item_id": source}
                    for p, v in values.items()]})  # fmt: skip
    item = uuid.UUID(created["evidence_id"])
    run(database, svc.submit, who, item)
    run(database, svc.approve, person(adv.org, Role.REVIEWER), item)
    return created


FALLING = {"2023": "95", "2024": "90", "2025": "85"}


# --- القبول: فجوة مزروعة ---


def test_a_planted_gap_raises_exactly_one_alert_with_its_record_and_evidence(
    database, adv, proposed_advisor
):
    # مؤشر تحت مستهدفه بلا تحسن: الفجوة المزروعة، ودليلها سلسلته المعتمدة
    planted = series(database, adv, {"2023": "70", "2024": "65", "2025": "60"}, target="80")
    view = detect(database, adv.world)
    deliver(database, adv)
    raised = box(database, adv)
    assert {p["subject_id"] for p in raised} == {g["id"] for g in view["gaps"]}
    assert len(raised) == len(view["gaps"])
    gaps = {g["id"]: g for g in view["gaps"]}
    for p in raised:
        validate("proposal", p)
        g = gaps[p["subject_id"]]
        assert (p["code"], p["severity"], p["kind"]) == (g["type"], g["severity"], "gap_new")
        assert p["decision_record_id"] == g["decision_record_id"]
        assert p["evidence_item_ids"] == g["evidence_item_ids"]
        assert p["status"] == "open" and p["still_observed"] is True and p["decisions"] == []
    assert any(planted["evidence_id"] in p["evidence_item_ids"] for p in raised)
    [(actor, _, details)] = audits(database, adv.org, "advisor.proposals_raised")
    assert actor == "system" and details["raised"] == {"gap_new": len(raised)}

    detect(database, adv.world)
    deliver(database, adv)
    assert [p["id"] for p in box(database, adv)] == [p["id"] for p in raised]
    assert len(audits(database, adv.org, "advisor.proposals_raised")) == 1


def test_a_redelivered_run_raises_nothing(database, adv, proposed_advisor):
    view = detect(database, adv.world)
    first = scanned(database, adv, view)
    assert first["gap_new"] == len(view["gaps"]) and scanned(database, adv, view) == {}


def test_a_worsened_gap_supersedes_its_open_alert_once(database, adv, proposed_advisor):
    view = detect(database, adv.world)
    target = of(view, "undocumented_practice")[0]["id"]

    def milder(g):  # كأن للبند أرقاماً معتمدة (Q-297)، ثم سقطت فاشتدت
        return {**g, "severity": "medium"} if g["id"] == target else g

    scanned(database, adv, view, edit=milder)
    assert scanned(database, adv, view) == {"gap_worsened": 1}
    assert scanned(database, adv, view) == {}
    old, new = sorted((p for p in box(database, adv) if p["subject_id"] == target),
                      key=lambda p: p["kind"])  # fmt: skip
    assert (old["status"], new["status"]) == ("superseded", "open")
    assert old["superseded_by"] == new["id"] and new["supersedes"] == old["id"]
    assert (new["previous_severity"], new["severity"]) == ("medium", "high")


def test_a_rejected_alert_stays_quiet_until_its_gap_goes_and_returns(
    database, adv, proposed_advisor
):
    gaps, fid = adv.gaps, adv.framework_id
    detect(database, adv.world)
    deliver(database, adv)

    def practice():
        return [p for p in box(database, adv) if p["sources"][0]["ref"] == "SOP-1"]

    [first] = practice()
    run(database, adv.service.decide, adv.owner, uuid.UUID(first["id"]), "rejected", "ممارسة قديمة")
    detect(database, adv.world)
    deliver(database, adv)
    assert len(practice()) == 1
    run(database, gaps.link, adv.owner, fid, "sop:SOP-1", "1.1.1")
    detect(database, adv.world)
    deliver(database, adv)
    [gone] = practice()
    assert gone["still_observed"] is False and gone["status"] == "rejected"
    run(database, gaps.unlink, adv.owner, fid, "sop:SOP-1", "1.1.1")
    detect(database, adv.world)
    deliver(database, adv)
    back = next(p for p in practice() if p["id"] != first["id"])
    assert (back["kind"], back["supersedes"]) == ("gap_returned", first["id"])


# --- الفجوة نفسها عبر نسخ الإطار (T-209-cont، Q-291 البند 10، Q-303 البند 6) ---


def next_run(database, adv, tmp_path):
    publish_next(database, adv.world, tmp_path)
    deliver(database, adv)
    view = detect(database, adv.world)
    deliver(database, adv)
    return view


def test_a_new_version_keeps_each_alert_flags_the_changed_and_closes_the_removed(
    database, adv, tmp_path, tracking_contracts
):
    """النسخة التالية: 1.1.2 تغيّر عنوانه، و 1.3.1 أُعيدت صياغة متطلبه، و 1.4.1 انتقل إلى معيار آخر،
    و 1.2.1 حُذف."""
    detect(database, adv.world)
    deliver(database, adv)
    before = {p["id"]: p for p in box(database, adv)}
    kept = next(p for p in before.values() if p["node_code"] == "1.1.1")
    run(database, adv.service.decide, adv.owner, uuid.UUID(kept["id"]), "rejected", "معروفة")
    view = next_run(database, adv, tmp_path)
    after = {p["id"]: p for p in box(database, adv)}
    for p in after.values():
        validate("proposal", p)
    fresh = [p for i, p in after.items() if i not in before]
    # لا إنذار جديد إلا لبند انتقل معياره أو لما لم يكن له مكان في النسخة السابقة
    assert {p["node_code"] for p in fresh} <= {"1.4.1", "1.5", None} | {
        n for n in {g["node_code"] for g in view["gaps"]}
        if n not in {p["node_code"] for p in before.values()}}  # fmt: skip
    assert len(fresh) < len(before)
    assert after[kept["id"]]["status"] == "rejected" and after[kept["id"]]["still_observed"]

    def at(code):
        return [p for i, p in after.items() if i in before and p["node_code"] == code]

    changed = at("1.1.2") + at("1.3.1")
    assert changed and all(
        (p["status"], p["still_observed"], p["framework_change"]["state"],
         p["framework_change"]["version_no"]) == ("open", True, "changed", 2)
        for p in changed)  # fmt: skip
    assert at("1.1.1")[0]["framework_change"] is None
    removed = at("1.2.1")
    assert removed and all(
        (p["status"], p["still_observed"], p["framework_change"]["state"], p["decisions"])
        == ("closed", False, "removed", []) for p in removed)  # fmt: skip
    assert at("1.4.1") and all(p["status"] == "superseded" for p in at("1.4.1"))
    [(actor, _, details)] = audits(database, adv.org, "advisor.proposals_closed")
    assert (actor, details["reason"], details["version_no"]) == ("system", "node_removed", 2)
    assert set(details["proposal_ids"]) == {p["id"] for p in after.values()
                                            if p["status"] == "closed"}  # fmt: skip
    with pytest.raises(AdvisorRejected) as info:
        run(database, adv.service.decide, adv.owner, uuid.UUID(removed[0]["id"]), "accepted",
            "بعد الإغلاق")  # fmt: skip
    assert info.value.code == "already_decided"
    detect(database, adv.world)  # تشغيل ثانٍ على النسخة نفسها: لا جديد
    deliver(database, adv)
    assert {p["id"] for p in box(database, adv)} == set(after)
    assert len(audits(database, adv.org, "advisor.proposals_closed")) == 1


def test_tracking_works_before_the_contract_and_closes_nothing(
    database, adv, tmp_path, proposed_advisor
):
    _tracking_change(proposed_advisor, add=False)
    detect(database, adv.world)
    deliver(database, adv)
    before = {p["id"] for p in box(database, adv)}
    next_run(database, adv, tmp_path)
    after = box(database, adv)
    assert len([p for p in after if p["id"] not in before]) < len(before)
    assert all("framework_change" not in p and p["status"] != "closed" for p in after)


def test_the_database_closes_only_an_alert_whose_node_was_removed(database, adv, proposed_advisor):
    detect(database, adv.world)
    deliver(database, adv)
    pid = next(p["id"] for p in box(database, adv) if p["node_code"])
    for reason, version in (("node_removed", 1), ("node_removed", 9), ("other", 1)):
        with database.app_scope(adv.org.id) as conn, pytest.raises(psycopg.errors.CheckViolation):
            conn.execute("UPDATE advisor.proposals SET status = 'closed', closed_reason = %s,"
                         " closed_version_no = %s WHERE id = %s",
                         (reason, version, pid))  # fmt: skip


def test_a_kpi_at_target_but_falling_is_a_warning_not_a_gap(database, adv, proposed_advisor):
    """Q-297: بلغ مستهدفه فهو فعّال؛ التراجع إنذار بأرقامه وأدلتها، بلا شدة."""
    created = series(database, adv, FALLING, target="80", unit="S1.D1")
    detect(database, adv.world)
    deliver(database, adv)
    [p] = box(database, adv, kind="early_warning")
    assert not [g for g in box(database, adv) if g["code"] == "existence_without_effectiveness"]
    validate("proposal", p)
    assert p["severity"] is None and p["engine_id"] == "kpi.early_warning"
    assert (p["lens"], p["unit_id"]) == ("micro", adv.units["S1.D1"])
    assert (p["suggested_register"], p["situation"]) == ("department_head", "early_warning")
    assert p["evidence_item_ids"] == [created["evidence_id"]]
    assert {f["key"]: f["value"] for f in p["facts"]} == {
        "first": "95", "last": "85", "target": "80"}  # fmt: skip
    assert not re_digits(p["title_ar"] + p["action_ar"])
    detect(database, adv.world)
    deliver(database, adv)
    assert len(box(database, adv, kind="early_warning")) == 1


def re_digits(text):
    return any(ch.isdigit() for ch in text)


def test_the_radar_reads_no_evidence_and_the_system_actor_decides_nothing(
    database, adv, proposed_advisor
):
    detect(database, adv.world)
    deliver(database, adv)
    p = box(database, adv)[0]
    system = Subject.for_system(adv.org.id, ACTIVE)
    resource = PolicyResource("proposal", adv.org.id, p["id"])
    for action in ("evidence.read", "advisor.proposal.decide", "advisor.proposal.read"):
        assert not authorize(system, action, resource).allowed
    with pytest.raises(AdvisorRejected) as info:
        run(database, adv.service.decide, system, uuid.UUID(p["id"]), "accepted", "قرار آلي")
    assert info.value.code == "human_only"
    with pytest.raises(PermissionDenied), database.app_scope(adv.org.id) as conn:
        radar.scan(conn, adv.owner, gap_hub(), GapRunCompleted(
            framework_id=str(adv.framework_id), version_id=p["id"], run_id=p["id"],
            gap_record_id=p["id"], watch_record_id=None, gaps=0, warnings=0), T0)  # fmt: skip
    with pytest.raises(psycopg.errors.ForeignKeyViolation):  # ولو تجاوز أحد الخدمة
        sql(
            database,
            adv,
            "INSERT INTO advisor.proposal_decisions VALUES (%s, %s, %s, 'accepted',"
            " 'قرار آلي', %s, now())",
            (adv.org.id, uuid.uuid4(), p["id"], system.user_id),
        )


# --- قواعد القاعدة ---


def sql(database, adv, query, params=()):
    with database.app_scope(adv.org.id) as conn:
        return conn.execute(query, params)


COPY = ("tenant_id, id, subject_id, kind, code, lens, status, detail, evidence_item_ids,"
        " decision_record_id, engine_id, engine_version, suggested_register, situation,"
        " created_at, updated_at")  # fmt: skip


def clone(**over):
    """نسخة من مقترح قائم بقيم مغيّرة: يصل الإدراج إلى قيود القاعدة وحدها."""
    values = {"id": "gen_random_uuid()", "subject_id": "gen_random_uuid()", "status": "'open'",
              **over}  # fmt: skip
    picked = ", ".join(values.get(c, c) for c in COPY.split(", "))
    return (f"INSERT INTO advisor.proposals ({COPY}) SELECT {picked}"  # noqa: S608
            " FROM advisor.proposals WHERE id = %s")  # fmt: skip


def test_no_proposal_exists_without_the_decision_record_of_its_engine(
    database, adv, proposed_advisor
):
    detect(database, adv.world)
    deliver(database, adv)
    pid = box(database, adv)[0]["id"]
    sql(database, adv, clone(), (pid,))  # النسخة السليمة تُقبل، فالرفض أدناه بسببه
    for error, over in (
        (psycopg.errors.CheckViolation, {"decision_record_id": "NULL"}),
        (psycopg.errors.CheckViolation, {"decision_record_id": "gen_random_uuid()"}),
        (psycopg.errors.CheckViolation, {"engine_id": "'graph.cascade'"}),
        (psycopg.errors.CheckViolation, {"engine_version": "'9.9.9'"}),
        (psycopg.errors.CheckViolation, {"status": "'accepted'"}),
        (psycopg.errors.UniqueViolation, {"subject_id": "subject_id"}),
    ):
        with pytest.raises(error):
            sql(database, adv, clone(**over), (pid,))


def test_a_status_never_changes_without_a_recorded_human_decision(database, adv, proposed_advisor):
    detect(database, adv.world)
    deliver(database, adv)
    pid = box(database, adv)[0]["id"]
    one = "UPDATE advisor.proposals SET {} WHERE id = %s"
    with pytest.raises(psycopg.errors.CheckViolation):
        sql(database, adv, one.format("status = 'accepted'"), (pid,))
    for denied in (one.format("code = 'missing_evidence'"),
                   one.format("decision_record_id = gen_random_uuid()"),
                   "DELETE FROM advisor.proposals WHERE id = %s"):  # fmt: skip
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            sql(database, adv, denied, (pid,))
    run(database, adv.service.decide, adv.owner, uuid.UUID(pid), "accepted", "سنعالجها")
    with pytest.raises(psycopg.errors.CheckViolation):  # المبتوت لا يعود
        sql(database, adv, one.format("status = 'open'"), (pid,))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        sql(database, adv, "UPDATE advisor.proposal_decisions SET reason = 'غيره'")
    with pytest.raises(psycopg.errors.CheckViolation):  # المالك أيضاً لا يغيّر المحتوى
        with database.owner_conn() as conn:
            conn.execute(one.format("code = 'changed_code'"), (pid,))
    with pytest.raises(psycopg.errors.CheckViolation):
        sql(
            database,
            adv,
            "INSERT INTO advisor.proposal_decisions VALUES (%s, %s, %s, 'rejected',"
            " 'رأي لاحق', %s, now())",
            (adv.org.id, uuid.uuid4(), pid, adv.user),
        )


# --- البت ---


def test_a_human_defers_then_accepts_and_nothing_is_executed(database, adv, proposed_advisor):
    detect(database, adv.world)
    deliver(database, adv)
    pid = uuid.UUID(box(database, adv)[0]["id"])

    def counts():
        with database.app_scope(adv.org.id) as conn:
            return [conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0]  # noqa: S608
                    for t in ("audit.jobs", "audit.domain_events", "engines.decision_records",
                              "agents.agent_definitions")]  # fmt: skip

    before = counts()
    decide = adv.service.decide
    deferred = run(database, decide, adv.owner, pid, "deferred", " بعد المراجعة ", ip="10.0.0.9")
    assert deferred["status"] == "deferred" and deferred["decisions"][0]["reason"] == "بعد المراجعة"
    accepted = run(database, decide, adv.owner, pid, "accepted", "نبدأ بها")
    assert [d["decision"] for d in accepted["decisions"]] == ["deferred", "accepted"]
    assert accepted["decisions"][0]["decided_by"] == str(adv.user)
    assert counts() == before
    with pytest.raises(AdvisorRejected) as info:
        run(database, decide, adv.owner, pid, "rejected", "تراجعنا")
    assert info.value.code == "already_decided"
    for decision, reason in (("accepted", "  "), ("executed", "سبب كافٍ")):
        with pytest.raises(AdvisorRejected) as info:
            run(database, decide, adv.owner, pid, decision, reason)
        assert info.value.kind == "invalid"
    rows = audits(database, adv.org, "advisor.proposal_decided")
    assert [(r[0], r[2]["decision"]) for r in rows] == [("user", "deferred"), ("user", "accepted")]
    assert "reason" not in rows[0][2]
    other = run(database, adv.service.proposal, person(adv.org, Role.REVIEWER), pid)
    assert {d["decided_by"] for d in other["decisions"]} == {"***"}


# --- العدستان ---


def tables(view):
    return {t["name"]: t for t in view["tables"]}


def test_lenses_follow_the_humans_permissions_and_the_unit(database, adv, proposed_advisor):
    mine = str(approved(database, adv.world, unit_id=adv.units["S1.D1"]))
    child = str(approved(database, adv.world, name="c.png", unit_id=adv.units["S1.D1.C1"]))
    other = str(approved(database, adv.world, name="d.png", unit_id=adv.units["S1.D2"]))
    detect(database, adv.world)
    lens, fid, unit = adv.service.lens, adv.framework_id, uuid.UUID(adv.units["S1.D1"])
    macro = tables(run(database, lens, adv.owner, "macro", fid))
    assert {r["evidence_id"] for r in macro["evidence"]["rows"]} == {mine, child, other}
    assert len(macro["units"]["rows"]) == 5 and macro["coverage"]["status"] == "ok"
    micro = tables(run(database, lens, adv.owner, "micro", fid, unit))
    assert {r["evidence_id"] for r in micro["evidence"]["rows"]} == {mine, child}
    assert {r["code"] for r in micro["units"]["rows"]} == {"S1.D1", "S1.D1.C1"}
    assert micro["coverage"]["status"] == "no_data"
    for table in (*macro.values(), *micro.values()):
        assert table["columns"] == list(COLUMNS[table["name"]])
    # منحة الإدارة: ترى وحدتها، و ``gap.read`` بنطاق الوحدة (Q-303 البند 5، T-108-cont2)
    head = person(adv.org, Role.CRITERION_OWNER, f"unit:{unit}")
    seen = tables(run(database, lens, head, "micro", fid, unit))
    assert {r["evidence_id"] for r in seen["evidence"]["rows"]} == {mine, child}
    assert seen["gaps"] == micro["gaps"] and seen["gaps"]["status"] == "no_data"
    for args in (("macro", fid), ("micro", fid, uuid.UUID(adv.units["S1.D2"]))):
        with pytest.raises(PermissionDenied):
            run(database, lens, head, *args)
    for args in (("macro", fid, unit), ("micro", fid)):
        with pytest.raises(AdvisorRejected):
            run(database, lens, adv.owner, *args)


# --- المهارات الخمس ---


def play(database, adv, skill, lens="macro", who=None, **kw):
    return run(database, adv.service.run, who or adv.owner, f"excellence.{skill}", lens,
               adv.framework_id, **kw)  # fmt: skip


def test_every_skill_runs_on_merged_engines_and_declares_what_is_missing(
    database, adv, proposed_advisor
):
    series(database, adv, FALLING, target="80", unit="S1.D1")
    detect(database, adv.world)
    codes = {}
    for skill_id in SKILLS:
        out = play(database, adv, skill_id.partition(".")[2])
        assert out["kind"] == "deterministic"
        assert any(s["status"] == "done" for s in out["steps"]), skill_id
        for s in out["steps"]:
            assert (s["status"] == "done") == (s["reason_ar"] is None)
        for ref in out["proposals"]:
            p = run(database, adv.service.proposal, adv.owner, uuid.UUID(ref["id"]))
            validate("proposal", p)
            assert p["skill_id"] == skill_id and p["still_observed"] is None
            codes[p["code"]] = p
    assert {"benchmark_behind", "scenario_exposure", "capability_missing",
            "issue_recurring_gap"} <= set(codes)  # fmt: skip
    exposed = {s["ref"] for s in codes["scenario_exposure"]["sources"]}
    assert adv.units["S1.D2"] in exposed  # S1.D2 تعتمد على S1.D1
    assert len(audits(database, adv.org, "advisor.skill_run")) == 5


def test_a_rerun_of_a_skill_returns_the_same_proposal_until_its_facts_change(
    database, adv, proposed_advisor
):
    detect(database, adv.world)
    [first] = play(database, adv, "institutional_innovation")["proposals"]
    [again] = play(database, adv, "institutional_innovation")["proposals"]
    assert (first["new"], again["new"], again["id"]) == (True, False, first["id"])
    own = series(database, adv, {"2025": "85"}, unit="S1.D1")
    others = [
        series(database, adv, {"2025": v}, name=n)["id"]
        for v, n in (("97", "رضا المتعاملين لدى جهة أولى"), ("99", "رضا المتعاملين لدى جهة ثانية"))
    ]
    refs = [{"series_id": own["id"], "reference_series_id": i, "kind": "leading"} for i in others]
    [old] = play(database, adv, "benchmarking", references=refs[:1])["proposals"]
    # مقارنة لم تكن: يحل مقترح جديد محل القائم
    [new] = play(database, adv, "benchmarking", references=refs)["proposals"]
    assert new["new"] is True and new["id"] != old["id"]
    before = run(database, adv.service.proposal, adv.owner, uuid.UUID(old["id"]))
    assert (before["status"], before["superseded_by"]) == ("superseded", new["id"])


def test_the_same_kpi_with_another_value_in_another_unit_is_a_conflict_not_a_benchmark(
    database, adv, proposed_advisor
):
    """Q-297 البند 4: المؤشر نفسه من إدارتين حقيقة واحدة، فاختلاف قيمتيه يُحسم قبل أن يُقارن."""
    series(database, adv, {"2024": "90", "2025": "85"}, unit="S1.D1")
    assert len(play(database, adv, "benchmarking")["proposals"]) == 1
    series(database, adv, {"2025": "99"}, unit="S1.D2")
    assert play(database, adv, "benchmarking")["proposals"] == []


def test_benchmarks_come_only_from_approved_series_of_the_ledger(database, adv, proposed_advisor):
    own = series(database, adv, {"2025": "85"}, unit="S1.D1")
    leading = series(database, adv, {"2025": "97"}, name="رضا المتعاملين لدى جهة رائدة")
    ref = {"series_id": own["id"], "reference_series_id": leading["id"], "kind": "leading"}
    out = play(database, adv, "benchmarking", references=[ref])
    assert {s["id"]: s["status"] for s in out["steps"]}["external"] == "done"
    p = run(database, adv.service.proposal, adv.owner, uuid.UUID(out["proposals"][0]["id"]))
    assert leading["evidence_id"] in p["evidence_item_ids"]

    pending = run(database, adv.svc.create_series, person(adv.org, Role.EVIDENCE_CONTRIBUTOR), {
        "subcriterion_id": str(adv.nodes["3.1"].id), "name_ar": "رقم لم يُعتمد", "unit": "percent",
        "direction": "higher_is_better"})  # fmt: skip
    for code, skill, change in (
        ("reference_unknown", "benchmarking", {"reference_series_id": str(uuid.uuid4())}),
        ("reference_not_approved", "benchmarking", {"reference_series_id": pending["id"]}),
        ("reference_mismatch", "benchmarking", {"series_id": str(uuid.uuid4())}),
        ("references_not_used", "value_chain", {}),
    ):
        with pytest.raises(AdvisorRejected) as info:
            play(database, adv, skill, references=[{**ref, **change}])
        assert info.value.code == code


def deployed(database, adv, **over):
    doc = agent_template(adv.org.admin_id, **over) | {
        "id": str(uuid.uuid4()), "tenant_id": str(adv.org.id), "status": "deployed", "version": 1,
        "created_at": agent_record.format_timestamp(T0)}  # fmt: skip
    with database.app_scope(adv.org.id) as conn:
        agent_record.insert(conn, AgentDefinition.from_contract(doc, T0))
    return uuid.UUID(doc["id"])


def test_an_agent_narrows_the_lens_to_its_unit_and_its_team(database, adv, proposed_advisor):
    d1, d2 = (uuid.UUID(adv.units[c]) for c in ("S1.D1", "S1.D2"))
    placement = {"organization_unit_id": str(d1)}
    agent = deployed(database, adv, code="ADV-001", lens="micro", placement=placement,
                     skills=["excellence.benchmarking"])  # fmt: skip
    out = play(database, adv, "benchmarking", "micro", unit_id=d1, agent_id=agent)
    assert out["agent_id"] == str(agent)
    for code, skill, lens, unit in (
        ("outside_agent_lens", "benchmarking", "micro", d2),
        ("outside_agent_lens", "benchmarking", "macro", None),
        ("skill_not_in_team", "value_chain", "micro", d1),
    ):
        with pytest.raises(AdvisorRejected) as info:
            play(database, adv, skill, lens, unit_id=unit, agent_id=agent)
        assert info.value.code == code
    with pytest.raises(LookupError):
        play(database, adv, "benchmarking", agent_id=uuid.uuid4())
    # سجل أداء الوكيل (T-208): المكتمل وما رفضته الحدود، ولو تراجعت معاملته
    with database.app_scope(adv.org.id) as conn:
        runs = conn.execute("SELECT agent_id, outcome, violations, cardinality(proposal_ids)"
                            " FROM advisor.skill_runs ORDER BY seq").fetchall()  # fmt: skip
    assert runs == [
        (agent, "completed", [], len(out["proposals"])),
        (agent, "refused", ["outside_agent_lens"], 0),
        (agent, "refused", ["outside_agent_lens"], 0),
        (agent, "refused", ["skill_not_in_team"], 0),
    ]


def test_a_run_of_an_agent_records_the_new_proposals_once(database, adv, proposed_advisor):
    detect(database, adv.world)
    agent = deployed(database, adv, code="ADV-002", lens="macro",
                     skills=["excellence.institutional_innovation"])  # fmt: skip
    for _ in range(2):
        out = play(database, adv, "institutional_innovation", agent_id=agent)
    play(database, adv, "institutional_innovation")  # بلا وكيل: لا سجل له
    ids = [uuid.UUID(p["id"]) for p in out["proposals"]]
    with database.app_scope(adv.org.id) as conn:
        rows = conn.execute("SELECT proposal_ids FROM advisor.skill_runs ORDER BY seq").fetchall()
        runs, raised = agent_history(conn, agent, T0.date(), T0.date())
    assert ids and rows == [(ids,), ([],)]  # المقترح نفسه لا يُعد مرتين
    assert len(runs) == 2 and [(p.id, p.status) for p in raised] == [(i, "open") for i in ids]


def test_a_skill_needs_its_capability_and_must_be_one_of_the_five(
    database, adv, proposed_advisor, monkeypatch
):
    with pytest.raises(AdvisorRejected) as info:
        play(database, adv, "gap_detection")
    assert info.value.code == "unknown_skill"
    adv.service.ports = replace(adv.service.ports, capabilities=Gate(allowed=False))
    with pytest.raises(AdvisorRejected) as info:
        play(database, adv, "benchmarking")
    assert info.value.kind == "forbidden" and info.value.extra["upgrade_tier"] == "gov"

    def race(*a, **k):
        raise psycopg.errors.UniqueViolation("x")

    monkeypatch.setattr(advisor_service.AdvisorService, "_run", race)
    with pytest.raises(AdvisorRejected) as info:
        play(database, adv, "benchmarking")
    assert info.value.code == "concurrent_run"


# --- الواجهة: المصفوفة والعزل والحجب ---


@pytest.fixture
def http(database, adv):
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = Licensing()
    app.state.advisor = adv.service
    return TestClient(app, base_url="https://testserver")


def _as(http, subject):
    http.app.dependency_overrides[routes.current_subject] = lambda: subject


def call(http, adv, operation, pid=None, unit=None):
    where = {"framework_id": str(adv.framework_id)}
    lens = {"lens": "micro", "unit_id": unit} if unit else {"lens": "macro"}
    match operation:
        case "list":
            return http.get("/advisor/proposals", params=where)
        case "get":
            return http.get(f"/advisor/proposals/{pid}")
        case "decide":
            body = {"decision": "deferred", "reason": "للمراجعة"}
            return http.post(f"/advisor/proposals/{pid}/decision", json=body)
        case "lens":
            return http.get("/advisor/lens", params=where | lens)
        case "skills":
            return http.get("/advisor/skills", params={"unit_id": unit} if unit else {})
    return http.post("/advisor/skills/excellence.value_chain/run", json=where | lens)


def permitted(role, scope, operation):
    """المقترح على المعيار ``KEY`` بوحدة S1.D1، والتشغيل على الوحدة نفسها."""
    if operation in ("list", "get"):
        return role in READERS and (scope != "other_criterion" or operation == "list")
    if operation == "decide":
        return role in DECIDERS and scope != "other_criterion"
    return role in DECIDERS and scope in ("tenant", "department")


@pytest.mark.parametrize(
    ("role", "scope"),
    list(itertools.product(ROLES, ["tenant", "criterion", "other_criterion", "department"])),
)
def test_permission_matrix(database, adv, http, proposed_advisor, role, scope):
    unit = adv.units["S1.D1"]
    falling = series(database, adv, FALLING, code="1.1.1", target="80", unit="S1.D1")
    detect(database, adv.world)
    deliver(database, adv)
    [p] = box(database, adv, kind="early_warning")
    assert p["criterion_key"] == KEY and falling["evidence_id"] in p["evidence_item_ids"]
    scopes = {"tenant": "tenant", "criterion": KEY, "other_criterion": OTHER_KEY,
              "department": f"unit:{unit}"}  # fmt: skip
    _as(http, person(adv.org, role, scopes[scope], user=adv.user))
    for operation in ("list", "get", "decide", "lens", "skills", "run"):
        response = call(http, adv, operation, p["id"], unit)
        expected = 200 if permitted(role, scope, operation) else 403
        assert response.status_code == expected, (operation, response.json())
    if role in READERS and scope != "tenant":
        rows = call(http, adv, "list").json()["items"]
        keys = {(r["criterion_key"], r["unit_id"]) for r in rows}
        if scope == "department":
            assert {u for _, u in keys} == {unit}
        else:
            assert {k for k, _ in keys} == {scopes[scope]}


def test_another_tenant_sees_nothing_and_rls_holds(database, adv, http, proposed_advisor):
    detect(database, adv.world)
    deliver(database, adv)
    pid = box(database, adv)[0]["id"]
    _as(http, person(adv.other, Role.CRITERION_OWNER))
    assert call(http, adv, "list").json()["total"] == 0
    for operation in ("get", "decide", "lens", "run"):
        assert call(http, adv, operation, pid).status_code == 404, operation
    with database.app_scope(adv.other.id) as conn:
        for table in ("proposals", "proposal_decisions", "radar_state"):
            assert conn.execute(f"SELECT count(*) FROM advisor.{table}").fetchone()[0] == 0  # noqa: S608
    with (
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        database.app_scope(adv.other.id) as conn,
    ):
        conn.execute("INSERT INTO advisor.radar_state VALUES (%s, %s, %s, true, %s, %s, now())",
                     (adv.org.id, pid, adv.framework_id, pid, pid))  # fmt: skip


def test_nothing_is_raised_or_shown_before_the_contract(
    database, adv, http, without_advisor_contracts
):
    detect(database, adv.world)
    deliver(database, adv)
    with database.app_scope(adv.org.id) as conn:
        assert conn.execute("SELECT count(*) FROM advisor.proposals").fetchone()[0] == 0
    _as(http, adv.owner)
    for operation in ("list", "get", "decide", "run"):
        response = call(http, adv, operation, uuid.uuid4())
        assert response.status_code == 409, operation
        assert response.json()["detail"]["code"] == "contract_pending"
    _as(http, person(adv.org, None))
    assert call(http, adv, "list").status_code == 403  # الصلاحية قبل العقد


def test_api_refuses_a_typed_benchmark_figure_and_unknown_places(
    database, adv, http, proposed_advisor
):
    _as(http, adv.owner)
    where = {"framework_id": str(adv.framework_id), "lens": "macro"}
    figure = [{"series_id": str(uuid.uuid4()), "kind": "leading", "value": "97"}]
    path = "/advisor/skills/excellence.benchmarking/run"
    assert http.post(path, json=where | {"references": figure}).status_code == 422
    assert http.post(path, json=where | {"framework_id": str(uuid.uuid4())}).status_code == 404
    unknown = {"lens": "micro", "unit_id": str(uuid.uuid4())}
    assert http.post(path, json=where | unknown).status_code == 404
    agent = deployed(database, adv, code="OFF-001", skills=["excellence.benchmarking"])
    with database.app_scope(adv.org.id) as conn:
        conn.execute(
            "UPDATE agents.agent_definitions SET status = 'suspended' WHERE id = %s", (agent,)
        )
    assert http.post(path, json=where | {"agent_id": str(agent)}).status_code == 409
    adv.svc.settings = replace(adv.svc.settings, index=replace(adv.svc.settings.index, max_items=0))
    approved(database, adv.world)
    assert http.post(path, json=where).json()["detail"]["code"] == "snapshot_too_large"
    http.app.state.advisor = None
    assert call(http, adv, "list").status_code == 503


# --- صندوق الاعتماد (T-211) ---


@pytest.mark.parametrize("role", ROLES)
@pytest.mark.parametrize("scope", ["tenant", KEY])
def test_the_inbox_offers_open_proposals_to_their_deciders(
    database, adv, proposed_advisor, role, scope
):
    detect(database, adv.world)
    deliver(database, adv)
    opened = box(database, adv)
    assert opened
    who = person(adv.org, role, scope)
    groups = run(database, CockpitService(CockpitPorts(advisor=adv.service)).inbox, who)["groups"]
    found = next(g for g in groups if g["kind"] == "proposal")
    keys = [p for p in opened if scope == "tenant" or p["criterion_key"] == scope]
    assert found["total"] == (len(keys) if role in DECIDERS else 0)
    assert {i["id"] for i in found["items"]} <= {p["id"] for p in keys}
