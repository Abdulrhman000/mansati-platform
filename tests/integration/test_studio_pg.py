# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-114 على PostgreSQL حقيقي (C22، C16؛ DS-03.R001، DS-03.R008، DS-03.R009، DS-03.R028، DS-09.R001،
DS-09.R003): فرقة مولَّدة ومعتمدة بشرياً من البداية إلى النشر، بلا أثر من التشغيل الجاف، وبلا مسار
حول السجل ولا حول الإنسان."""

from __future__ import annotations

import os
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.agents.api import AgentRegistry, AgentRejected, LoaderSettings, SkillCatalog
from app.audit.jobs import REGISTRY
from app.cockpit.api import CockpitService, Ports
from app.gap_engine.api import GapConflict
from app.identity import routes
from app.main import create_app
from app.model_gateway.api import ModelGateway
from app.policy.api import (
    CapabilityService,
    Grant,
    PermissionDenied,
    Role,
    Scope,
    ScopeKind,
    Subject,
)
from app.policy.capability.catalog import load_catalog
from app.shared.contracts import validate
from app.studio import jobs, record
from app.studio.api import (
    BuildNotFound,
    StudioRejected,
    StudioService,
    StudioSettings,
    StudyRequest,
    agent_scopes,
    enqueue,
)
from tests import org_samples as o
from tests.capability_helpers import licence_status, tier_entitlement
from tests.evidence_helpers import ACTIVE, person
from tests.integration.test_agents_pg import BootableLicensing, bulk_deployed
from tests.integration.test_auth_pg import _member, _org
from tests.integration.test_evidence_cont_pg import publish_next, relay  # noqa: F401
from tests.integration.test_evidence_pg import approved, run
from tests.integration.test_gap_engine_pg import audits, detect, world  # noqa: F401
from tests.integration.test_organization_pg import do_import
from tests.integration.test_organization_pg import service as org_service
from tests.proposed_contracts import (  # noqa: F401
    link_contracts,
    maturity_contracts,
    proposed_studio,
    rnd_contracts,
    rnd_factory_contracts,
    spec_contracts,
    waiting_contracts,
    without_studio_contracts,
    without_waiting_contracts,
    zb_contracts,
)
from tests.studio_helpers import GOAL, FakeProposer, charter_json


def make(database, org, tmp_path, tier="core", **kw):
    licence = licence_status(tier_entitlement(load_catalog(os.environ), tier), org.id)
    caps = CapabilityService(load_catalog(os.environ), BootableLicensing(licence), database.app)
    registry = AgentRegistry(SkillCatalog.load(), caps, LoaderSettings.from_defaults())
    options = {"org": org_service(tmp_path), "queue": enqueue, "gate": lambda t, x: None} | kw
    return StudioService(registry, StudioSettings.from_defaults(), **options)


def subject(org, user_id, role, scope=None):
    return Subject(
        user_id, org.id, frozenset({Grant(role, scope) if scope else Grant(role)}), ACTIVE
    )


@pytest.fixture
def cast(database, tmp_path):
    """مستأجر بمصمم ومشرف حقيقيين، ومدير يعتمد وينشر."""
    org = _org(database, "studio")
    designer, _ = _member(database, org, Grant(Role.CRITERION_OWNER))
    supervisor, _ = _member(database, org, Grant(Role.REVIEWER))
    return SimpleNamespace(
        org=org, designer=subject(org, designer, Role.CRITERION_OWNER),
        supervisor=subject(org, supervisor, Role.REVIEWER), admin=org.admin(),
        studio=make(database, org, tmp_path),
    )  # fmt: skip


def drafted(database, c, goal=GOAL, **kw):
    view = run(database, c.studio.create_from_goal, c.designer, goal, c.supervisor.user_id, **kw)
    return uuid.UUID(view["id"])


def dry_tested(database, c, build=None):
    build = build or drafted(database, c)
    run(database, c.studio.update, c.designer, build, adopt_recommended=True)
    view = run(database, c.studio.test, c.designer, build)
    choices = dict.fromkeys(view["dry_run"]["unresolved"], "review")
    run(database, c.studio.update, c.designer, build, decisions=choices)
    run(database, c.studio.test, c.designer, build)
    return build


def submitted(database, c, build=None):
    build = dry_tested(database, c, build)
    run(database, c.studio.submit, c.designer, build)
    return build


def accepted(database, c, build=None):
    build = submitted(database, c, build)
    run(database, c.studio.supervise, c.supervisor, build, "approved")
    run(database, c.studio.approve, c.admin, build, "approved")
    return build


def rejected(call, *args, **kw):
    with pytest.raises(StudioRejected) as info:
        run(*args, **kw) if call is None else call()
    return info.value


def agents(database, org):
    with database.app_scope(org.id) as conn:
        return conn.execute("SELECT code, status, maturity_level, autonomy_level, execution_mode"
                            " FROM agents.agent_definitions ORDER BY code").fetchall()  # fmt: skip


def state(view, stage):
    return next(s["state"] for s in view["stages"] if s["id"] == stage)


# --- القبول: فرقة مولَّدة ومعتمدة بشرياً ---


def test_goal_becomes_a_human_approved_deployed_agent(database, cast, proposed_studio):
    c = cast
    view = run(database, c.studio.create_from_goal, c.designer, GOAL, c.supervisor.user_id,
               ip="10.0.0.9")  # fmt: skip
    validate("agent-team-plan", view)
    build = uuid.UUID(view["id"])
    assert view["charter"]["domain"] == "excellence" and state(view, "discovery") == "current"
    assert view["members"][0]["invocation_reason"]["code"] == "goal_request"
    err = rejected(None, database, c.studio.test, c.designer, build)
    assert err.code == "questions_open" and len(err.extra["questions"]) == 3
    run(database, c.studio.update, c.designer, build, adopt_recommended=True)
    view = run(database, c.studio.test, c.designer, build)
    assert view["dry_run"]["shares_percent"] == {"auto": "80.0", "review": "15.0",
                                                 "escalate": "5.0"}  # fmt: skip
    assert view["status"] == "tested" and view["dry_run"]["within_targets"] is True
    assert rejected(None, database, c.studio.submit, c.designer, build).code == "cases_open"
    run(database, c.studio.update, c.designer, build, decisions={"shared_evidence": "review"})
    assert rejected(None, database, c.studio.submit, c.designer, build).code == "not_tested"
    view = run(database, c.studio.test, c.designer, build)
    assert view["dry_run"]["unresolved"] == [] and state(view, "signature") == "current"
    view = run(database, c.studio.submit, c.designer, build)
    assert view["seal"] and view["revision"] == 1 and agents(database, c.org) == []
    for early in (lambda: run(database, c.studio.deploy, c.admin, build),
                  lambda: run(database, c.studio.approve, c.admin, build, "approved")):  # fmt: skip
        assert rejected(early).code in ("not_approved", "supervisors_pending")
    run(database, c.studio.supervise, c.supervisor, build, "approved")
    assert rejected(None, database, c.studio.deploy, c.admin, build).code == "not_approved"
    view = run(database, c.studio.approve, c.admin, build, "approved")
    assert state(view, "deployment") == "current" and agents(database, c.org) == []
    view = run(database, c.studio.deploy, c.admin, build)
    assert view["status"] == "deployed" and {s["state"] for s in view["stages"]} == {"done"}
    assert agents(database, c.org) == [("EXC-001", "deployed", "L0", "L0", "dry_run")]
    agent = c.studio.registry
    with database.app_conn() as conn:
        loaded = agent.load_skills(conn, c.admin, uuid.UUID(view["members"][0]["agent_id"]))
    assert len(loaded.skills) == 3
    for action in ("studio.build_created", "studio.dry_run_completed", "studio.submitted",
                   "studio.approved", "studio.deployed", "agent.registered",
                   "agent.deployed"):  # fmt: skip
        found = audits(database, c.org, action)
        assert found and {a[0] for a in found} == {"user"}, action
        assert GOAL not in str(found)
    assert rejected(None, database, c.studio.update, c.designer, build).code == "sealed"
    assert rejected(None, database, c.studio.deploy, c.admin, build).code == "not_approved"


def test_institutional_advisor_from_gaps_and_the_org_graph(
    database, world, tmp_path, proposed_studio
):
    org = world["org"]
    approved(database, world, requirement_id=str(world["nodes"]["1.1.1"].requirements[0].id))
    owner_id, _ = _member(database, org, Grant(Role.CRITERION_OWNER))
    owner = subject(org, owner_id, Role.CRITERION_OWNER)
    supervisor_id, _ = _member(database, org, Grant(Role.CRITERION_OWNER))
    supervisor = subject(org, supervisor_id, Role.CRITERION_OWNER)
    studio = make(database, org, tmp_path, "sovereign", gaps=world["gaps"])
    fid = world["framework_id"]
    make_team = lambda who=owner: run(database, studio.create_advisor, who, fid, supervisor_id)  # noqa: E731
    assert rejected(make_team).code == "no_gap_run"
    run(database, world["gaps"].link, owner, fid, "sop:SOP-1", "1.2.1")
    gaps = detect(database, world, owner)
    with pytest.raises(PermissionDenied):
        make_team(org.admin())  # لا gap.read لمدير النظام
    view = make_team()
    validate("agent-team-plan", view)
    advisor, *specialists = view["members"]
    assert advisor["lens"] == "macro" and view["framework"]["gap_run_id"] == gaps["run_id"]
    assert all(m["lens"] == "micro" and m["autonomy"]["label_ar"] == "محاكاة"
               for m in specialists)  # fmt: skip
    placed = [m for m in specialists if m["unit"]]
    assert [m["unit"]["code"] for m in placed] == ["S1.D1.C1"]
    assert placed[0]["criterion_codes"] == ["1.2"]
    ids = {g["id"] for g in gaps["gaps"]}
    assert all(set(m["invocation_reason"]["gap_ids"]) <= ids for m in view["members"])
    named = {c for m in view["members"] for c in m["criterion_codes"]}
    named |= {c for d in view["deferred"] for c in d["criterion_codes"]}
    assert named == {g["criterion_key"].split(":")[1] for g in gaps["gaps"] if g["criterion_key"]}
    build = uuid.UUID(view["id"])
    c = SimpleNamespace(studio=studio, designer=owner, supervisor=supervisor, admin=org.admin())
    submitted(database, c, build)
    run(database, studio.supervise, supervisor, build, "approved")
    plan_view = run(database, studio.get, owner, build)
    assert {x["source"] for x in plan_view["dry_run"]["cases"]} == {"synthetic", "historical"}
    if not plan_view["dry_run"]["within_targets"]:
        err = rejected(None, database, studio.approve, org.admin(), build, "approved")
        assert err.code == "reason_required"
    run(database, studio.approve, org.admin(), build, "approved", "بيانات أول تشغيل ناقصة")
    done = run(database, studio.deploy, org.admin(), build)
    rows = agents(database, org)
    assert len(rows) == len(done["members"]) and {r[1:] for r in rows} == {
        ("deployed", "L0", "L0", "dry_run")}  # fmt: skip
    with database.app_scope(org.id) as conn:
        unit = conn.execute("SELECT id FROM organization.units WHERE code = 'S1.D1.C1'").fetchone()
        stored = studio.registry.list_agents(conn, org.admin())
    assert str(unit[0]) in {a.to_contract()["placement"]["organization_unit_id"]
                            for a in stored if a.to_contract()["placement"]}  # fmt: skip
    with database.app_scope(org.id) as conn:  # نطاق كل وكيل لفروق الأطر (T-209)
        scopes = agent_scopes(conn)
    keys = {m["key"]: m["criterion_codes"] for m in done["members"]}
    assert {(s.build_id, s.framework_id) for s in scopes.values()} == {(build, fid)}
    assert sorted(map(list, (s.criteria for s in scopes.values()))) == sorted(keys.values())


def test_a_partial_reader_cannot_build_the_advisor(database, world, tmp_path, proposed_studio):
    detect(database, world)
    studio = make(database, world["org"], tmp_path, gaps=world["gaps"])
    with pytest.raises(PermissionDenied):  # نطاق معيار: لا studio.design أصلاً
        run(database, studio.create_advisor, person(world["org"], Role.CRITERION_OWNER, "FW:1.1"),
            world["framework_id"], uuid.uuid4())  # fmt: skip
    bare = make(database, world["org"], tmp_path)
    err = rejected(None, database, bare.create_advisor, person(world["org"], Role.CRITERION_OWNER),
                   world["framework_id"], uuid.uuid4())  # fmt: skip
    assert (err.code, err.kind) == ("unavailable", "unavailable")


@pytest.mark.parametrize("answer,code", [
    ({"partial": True, "stale": False}, "partial_view"),
    ({"partial": False, "stale": True, "stale_reasons": [{"message_ar": "تغيّر"}]}, "gaps_stale"),
    (GapConflict("contract_pending", "معلّق"), "contract_pending"),
])  # fmt: skip
def test_advisor_needs_a_current_and_complete_gap_run(
    database, cast, tmp_path, proposed_studio, answer, code
):
    class Gaps:
        def latest(self, *args):
            if isinstance(answer, Exception):
                raise answer
            return answer

    studio = make(database, cast.org, tmp_path, gaps=Gaps())
    err = rejected(None, database, studio.create_advisor, cast.designer, uuid.uuid4(),
                   cast.supervisor.user_id)  # fmt: skip
    assert err.code == code


def test_a_concurrent_edit_stops_the_dry_run(database, cast, proposed_studio, monkeypatch):
    c = cast
    build = drafted(database, c)
    run(database, c.studio.update, c.designer, build, adopt_recommended=True)
    check = c.studio.registry.check_template

    def edit_then_check(*args, **kw):
        run(database, c.studio.update, c.designer, build, answers={"authority": "stop"})
        return check(*args, **kw)

    monkeypatch.setattr(c.studio.registry, "check_template", edit_then_check)
    assert rejected(None, database, c.studio.test, c.designer, build).code == "changed"
    with pytest.raises(BuildNotFound):
        run(database, c.studio.supervise, c.supervisor, uuid.uuid4(), "approved")
    assert rejected(None, database, c.studio.supervise, c.supervisor, build, "approved").code == (
        "not_submitted")  # fmt: skip


# --- التشغيل الجاف بلا أثر ---


def census(database):
    """عدد صفوف كل جدول في القاعدة، ومحتوى أحدث صف في التدقيق مستثنى باسمه."""
    with database.owner_conn() as conn:
        tables = conn.execute("SELECT schemaname, tablename FROM pg_tables WHERE schemaname NOT IN"
                              " ('pg_catalog', 'information_schema')").fetchall()  # fmt: skip
        return {f"{s}.{t}": conn.execute(f'SELECT count(*) FROM "{s}"."{t}"').fetchone()[0]  # noqa: S608
                for s, t in tables}  # fmt: skip


def test_dry_run_has_no_side_effects(database, cast, proposed_studio, monkeypatch):
    c = cast
    build = drafted(database, c)
    run(database, c.studio.update, c.designer, build, adopt_recommended=True)

    def explode(*a, **k):
        raise AssertionError("أثر من التشغيل الجاف")

    monkeypatch.setattr(ModelGateway, "generate", explode)
    monkeypatch.setattr("app.engines.hub.EngineHub.run", explode)
    monkeypatch.setattr("app.agents.record.insert", explode)
    before = census(database)
    view = run(database, c.studio.test, c.designer, build)
    after = census(database)
    changed = {t: after[t] - before[t] for t in after if after[t] != before[t]}
    assert changed == {"audit.events": 1}  # تسجيل حدوث الاختبار وحده
    assert view["dry_run"]["executed"] is False
    assert not any(x["executed"] for x in view["dry_run"]["cases"])


# --- لا مسار حول السجل ---


def test_an_orphan_draft_is_refused_by_the_loader_rules(database, cast, proposed_studio):
    c = cast
    build = drafted(database, c)
    skills = ["excellence.gap_detection", "excellence.draft_subcriterion"]
    run(database, c.studio.update, c.designer, build, adopt_recommended=True,
        members=[{"key": "specialist", "skills": skills}])  # fmt: skip
    err = rejected(None, database, c.studio.test, c.designer, build)
    assert (err.code, err.extra["rule"], err.kind) == ("disconnected", "R1", "invalid")
    assert audits(database, c.org, "agent.load_rejected")[-1][2]["rule"] == "R1"
    assert run(database, c.studio.get, c.designer, build)["status"] == "draft"
    run(database, c.studio.update, c.designer, build,
        members=[{"key": "specialist", "skills": ["excellence.ghost"]}])  # fmt: skip
    assert rejected(None, database, c.studio.test, c.designer, build).code == "unknown_skill"


def test_supervisor_must_be_active_in_the_same_tenant(database, cast, proposed_studio):
    c = cast
    other = _org(database, "studio-x")
    for who in (other.admin_id, uuid.uuid4()):
        view = run(database, c.studio.create_from_goal, c.designer, GOAL, who)
        build = uuid.UUID(view["id"])
        run(database, c.studio.update, c.designer, build, adopt_recommended=True)
        assert rejected(None, database, c.studio.test, c.designer, build).code == (
            "supervisor_unknown")  # fmt: skip
    build = accepted(database, c)
    with database.app_scope(c.org.id) as conn:
        conn.execute("UPDATE identity.users SET status = 'disabled' WHERE id = %s",
                     (c.supervisor.user_id,))  # fmt: skip
    with pytest.raises(AgentRejected) as info:
        run(database, c.studio.deploy, c.admin, build)
    assert info.value.code == "supervisor_inactive" and agents(database, c.org) == []


def test_quota_refusal_rolls_the_whole_team_back(database, cast, proposed_studio):
    c = cast
    build = accepted(database, c)
    bulk_deployed(database, c.org, 15)
    with pytest.raises(AgentRejected) as info:
        run(database, c.studio.deploy, c.admin, build)
    assert info.value.rule == "quota" and info.value.kind == "forbidden"
    assert not [a for a in agents(database, c.org) if a[0].startswith("EXC-")]
    assert run(database, c.studio.get, c.admin, build)["status"] == "submitted"
    [(_, resource, details)] = audits(database, c.org, "studio.deploy_rejected")
    assert resource == str(build) and details["rule"] == "quota"


def test_unlicensed_and_unstaffed_domains_are_refused(database, cast, proposed_studio):
    c = cast
    build = drafted(database, c, "تصنيف شكاوى المتعاملين")
    run(database, c.studio.update, c.designer, build, adopt_recommended=True)
    assert rejected(None, database, c.studio.test, c.designer, build).code == "no_approved_skills"
    err = rejected(None, database, c.studio.create_from_goal, c.designer, "ساعدني في عملي",
                   c.supervisor.user_id)  # fmt: skip
    assert err.code == "domain_unclear" and "hr" in err.extra["candidates"]
    chosen = drafted(database, c, "ساعدني في عملي", domain="excellence", subtasks=["gaps"])
    view = run(database, c.studio.get, c.designer, chosen)
    assert [t["id"] for t in view["charter"]["subtasks"]] == ["gaps"]
    for kw, code in (({"domain": "ghost"}, "unknown_domain"),
                     ({"subtasks": ["ghost"]}, "unknown_subtask")):  # fmt: skip
        assert rejected(None, database, c.studio.create_from_goal, c.designer, GOAL,
                        c.supervisor.user_id, **kw).code == code  # fmt: skip


@pytest.mark.parametrize("edit,code", [
    ({"answers": {"ghost": "x"}}, "unknown_answer"),
    ({"answers": {"authority": "ghost"}}, "unknown_answer"),
    ({"decisions": {"external_send": "review"}}, "unknown_case"),
    ({"members": [{"key": "ghost"}]}, "unknown_member"),
    ({"members": [{"key": "specialist", "autonomy": "L4"}]}, "unknown_member"),
    ({"subtasks": ["ghost"]}, "unknown_subtask"),
])  # fmt: skip
def test_edits_outside_the_closed_lists_are_refused(database, cast, proposed_studio, edit, code):
    build = drafted(database, cast)
    err = rejected(None, database, cast.studio.update, cast.designer, build, **edit)
    assert (err.code, err.kind) == (code, "invalid")


# --- الاعتماد بشري ---


def test_no_system_actor_can_take_any_step(database, cast, proposed_studio):
    c = cast
    build = accepted(database, c)
    system = Subject.for_system(c.org.id, ACTIVE)
    steps = [
        (c.studio.create_from_goal, (GOAL, c.supervisor.user_id)),
        (c.studio.update, (build,)), (c.studio.test, (build,)),
        (c.studio.request_proposal, (build,)), (c.studio.decide_proposal, (build, True)),
        (c.studio.submit, (build,)), (c.studio.supervise, (build, "approved")),
        (c.studio.approve, (build, "approved")), (c.studio.deploy, (build,)),
    ]  # fmt: skip
    for step, args in steps:
        err = rejected(None, database, step, system, *args)
        assert (err.code, err.kind) == ("human_only", "forbidden")
    assert agents(database, c.org) == []


def test_management_approval_is_a_separate_hand(database, cast, proposed_studio):
    c = cast
    view = run(database, c.studio.create_from_goal, c.admin, GOAL, c.supervisor.user_id)
    build = uuid.UUID(view["id"])
    submitted(database, c, build)
    run(database, c.studio.supervise, c.supervisor, build, "approved")
    assert rejected(None, database, c.studio.approve, c.admin, build, "approved").code == (
        "separation_of_duties")  # fmt: skip
    mine = run(database, c.studio.create_from_goal, c.designer, GOAL, c.admin.user_id)
    build = uuid.UUID(mine["id"])
    submitted(database, c, build)
    run(database, c.studio.supervise, c.admin, build, "approved")
    assert rejected(None, database, c.studio.approve, c.admin, build, "approved").code == (
        "separation_of_duties")  # fmt: skip
    second = subject(c.org, _member(database, c.org, Grant(Role.SYSTEM_ADMIN))[0],
                     Role.SYSTEM_ADMIN)  # fmt: skip
    run(database, c.studio.approve, second, build, "approved")
    assert run(database, c.studio.deploy, c.admin, build)["status"] == "deployed"


def test_only_the_named_supervisor_decides_and_within_scope(database, cast, proposed_studio):
    c = cast
    build = submitted(database, c)
    err = rejected(None, database, c.studio.supervise, c.designer, build, "approved")
    assert (err.code, err.kind) == ("not_supervisor", "forbidden")
    narrow = subject(c.org, c.supervisor.user_id, Role.REVIEWER,
                     Scope(ScopeKind.CRITERION, "FW:1.1"))  # fmt: skip
    with pytest.raises(PermissionDenied):
        run(database, c.studio.supervise, narrow, build, "approved")
    assert rejected(None, database, c.studio.supervise, c.supervisor, build, "rejected").code == (
        "reason_required")  # fmt: skip
    run(database, c.studio.supervise, c.supervisor, build, "approved")
    assert rejected(None, database, c.studio.supervise, c.supervisor, build, "approved").code == (
        "already_decided")  # fmt: skip


def test_rejection_reopens_the_draft_and_old_decisions_do_not_carry(
    database, cast, proposed_studio
):
    c = cast
    build = submitted(database, c)
    run(database, c.studio.supervise, c.supervisor, build, "approved")
    view = run(database, c.studio.approve, c.admin, build, "rejected", "النطاق واسع")
    assert view["status"] == "rejected" and state(view, "management_approval") == "rejected"
    assert rejected(None, database, c.studio.deploy, c.admin, build).code == "not_approved"
    view = run(database, c.studio.test, c.designer, build)
    assert view["status"] == "tested" and view["seal"] is None
    view = run(database, c.studio.submit, c.designer, build)
    assert view["revision"] == 2 and view["approvals"] == []
    err = rejected(None, database, c.studio.approve, c.admin, build, "approved")
    assert err.code == "supervisors_pending"


def test_blueprint_change_forces_a_new_dry_run(database, cast, proposed_studio, monkeypatch):
    from dataclasses import replace

    c = cast
    build = dry_tested(database, c)
    newer = replace(c.studio.blueprints["excellence"], version="9.9.9")
    monkeypatch.setitem(c.studio.blueprints, "excellence", newer)
    assert rejected(None, database, c.studio.submit, c.designer, build).code == "blueprint_changed"
    domain = newer.domain  # إصدار حذف حالة قُررت وغيّر خيارات سؤال: يُسأل عنه من جديد
    first = domain.questions[0]
    options = tuple(o.model_copy(update={"id": f"{o.id}_new"}) for o in first.options)
    asked = first.model_copy(update={"options": options, "recommended": options[0].id})
    changed = domain.model_copy(update={"questions": (asked, *domain.questions[1:])})
    cases = tuple(x for x in newer.cases if x.id != "shared_evidence")
    monkeypatch.setitem(c.studio.blueprints, "excellence",
                        replace(newer, domain=changed, cases=cases))  # fmt: skip
    err = rejected(None, database, c.studio.test, c.designer, build)
    assert err.code == "questions_open" and err.extra["questions"] == [first.id]
    run(database, c.studio.update, c.designer, build, answers={first.id: options[0].id})
    view = run(database, c.studio.test, c.designer, build)
    assert view["dry_run"]["unresolved"] == []
    assert "shared_evidence" not in {d["id"] for d in view["charter"]["dimensions"]}


# --- قواعد القاعدة نفسها ---


def test_database_guards_hold_without_the_service(database, cast, proposed_studio):
    c = cast
    build = submitted(database, c)
    refused = (psycopg.errors.CheckViolation, psycopg.errors.ForeignKeyViolation)
    now = datetime.now(UTC)
    deploy = ("UPDATE studio.builds SET status = 'deployed', deployed_by = %s, deployed_at = now(),"
              " agent_ids = '{}' WHERE id = %s")  # fmt: skip
    for sql, args in (
        (deploy, (c.admin.user_id, build)),
        ("UPDATE studio.builds SET body = body || '{\"x\": 1}' WHERE id = %s", (build,)),
        ("UPDATE studio.builds SET status = 'draft' WHERE id = %s", (build,)),
        ("UPDATE studio.builds SET status = 'rejected' WHERE id = %s", (build,)),
    ):
        with pytest.raises(refused), database.app_scope(c.org.id) as conn:
            conn.execute(sql, args)
    with database.app_scope(c.org.id) as conn:
        b = record.load(conn, build)
    for kind, by in (
        ("supervisor", c.designer.user_id),
        ("management", c.designer.user_id),
        ("management", c.supervisor.user_id),
        ("management", uuid.uuid4()),
    ):
        with pytest.raises(refused), database.app_scope(c.org.id) as conn:
            record.approve(conn, c.org.id, b, kind, "approved", None, by, now)
    with database.app_scope(c.org.id) as conn:  # موافقة الإدارة وحدها لا تكفي
        record.approve(conn, c.org.id, b, "management", "approved", None, c.admin.user_id, now)
    with pytest.raises(refused), database.app_scope(c.org.id) as conn:
        conn.execute(deploy, (c.admin.user_id, build))
    for sql in ("UPDATE studio.approvals SET decision = 'approved'", "DELETE FROM studio.approvals",
                "DELETE FROM studio.builds"):  # fmt: skip
        with (pytest.raises(psycopg.errors.InsufficientPrivilege),
              database.app_scope(c.org.id) as conn):  # fmt: skip
            conn.execute(sql)
    draft = drafted(database, c)
    with pytest.raises(refused), database.app_scope(c.org.id) as conn:
        conn.execute("UPDATE studio.builds SET editors = ARRAY[%s]::uuid[] WHERE id = %s",
                     (c.admin.user_id, draft))  # fmt: skip


def test_builds_are_isolated_between_tenants(database, cast, tmp_path, proposed_studio):
    c = cast
    build = drafted(database, c)
    other = _org(database, "studio-b")
    studio = make(database, other, tmp_path)
    with pytest.raises(BuildNotFound):
        run(database, studio.get, other.admin(), build)
    assert run(database, studio.list_builds, other.admin()) == []
    with pytest.raises(PermissionDenied):
        run(database, studio.get, person(other, Role.EVIDENCE_CONTRIBUTOR), build)
    with pytest.raises(PermissionDenied):
        run(database, studio.supervise, person(other, None), build, "approved")
    with pytest.raises(psycopg.errors.InsufficientPrivilege), database.app_scope(other.id) as conn:
        with database.app_scope(c.org.id) as mine:
            b = record.load(mine, build)
        record.insert(conn, c.org.id, b)


# --- الصلاحيات (دور × عملية) ---

ROLES = [None, *Role]
DESIGNERS = {Role.SYSTEM_ADMIN, Role.CRITERION_OWNER}


@pytest.mark.parametrize("role", ROLES)
def test_permission_matrix(database, cast, proposed_studio, role):
    c = cast
    build = submitted(database, c)
    who = person(c.org, role)
    allowed = {
        "get": DESIGNERS | {Role.REVIEWER}, "update": DESIGNERS, "approve": {Role.SYSTEM_ADMIN},
        "deploy": {Role.SYSTEM_ADMIN},
    }  # fmt: skip
    calls = {
        "get": (build,),
        "update": (build,),
        "approve": (build, "approved"),
        "deploy": (build,),
    }
    for name, args in calls.items():
        call = getattr(c.studio, name)
        if role in allowed[name]:
            if name == "get":
                run(database, call, who, *args)
            else:
                assert rejected(None, database, call, who, *args).kind == "conflict"
        else:
            with pytest.raises((PermissionDenied, StudioRejected)) as info:
                run(database, call, who, *args)
            assert getattr(info.value, "kind", "forbidden") == "forbidden"
    if role in DESIGNERS | {Role.REVIEWER}:
        assert c.studio.reference(who)["autonomy"][0]["label_ar"] == "محاكاة"
    else:
        with pytest.raises(PermissionDenied):
            c.studio.reference(who)


def test_contributor_supervisor_reads_only_the_team_they_supervise(database, cast, proposed_studio):
    c = cast
    member, _ = _member(database, c.org, Grant(Role.EVIDENCE_CONTRIBUTOR))
    helper = subject(c.org, member, Role.EVIDENCE_CONTRIBUTOR)
    view = run(database, c.studio.create_from_goal, c.designer, GOAL, member)
    assert run(database, c.studio.get, helper, uuid.UUID(view["id"]))["id"] == view["id"]
    assert rejected(None, database, c.studio.get, helper, drafted(database, c)).kind == "forbidden"


# --- العقد ---


def test_everything_is_closed_before_the_contracts(database, cast, without_studio_contracts):
    c = cast
    assert rejected(None, database, c.studio.create_from_goal, c.designer, GOAL,
                    c.supervisor.user_id).code == "contract_pending"  # fmt: skip
    assert rejected(None, database, c.studio.list_builds, c.admin).code == "contract_pending"
    assert rejected(None, database, c.studio.deploy, c.admin, uuid.uuid4()).code == (
        "contract_pending")  # fmt: skip


# --- مقترح النموذج عبر الطابور ---


def claim(database, org):
    """حمولة آخر مهمة مقترح كما يقرؤها العامل (مشفرة في القاعدة)."""
    from app.shared.keyring import JOB_PAYLOAD_COLUMN, decrypt_json

    with database.app_scope(org.id) as conn:
        job, blob = conn.execute(
            "SELECT id, payload_enc FROM audit.jobs WHERE job_type = %s"
            " ORDER BY created_at DESC LIMIT 1",
            (jobs.JOB_TYPE,),
        ).fetchone()
        data = decrypt_json(conn, org.id, JOB_PAYLOAD_COLUMN, job, blob)
    return REGISTRY.get(jobs.JOB_TYPE).validate(data)


def work(database, c, payload, proposer, gate=None):
    c.studio.proposer = proposer
    if gate is not None:
        c.studio.gate = gate
    with database.app_conn() as conn:
        return c.studio.run_proposal(conn, c.org.id, payload)


def test_model_text_waits_for_a_human_and_changes_only_text(database, cast, proposed_studio):
    c = cast
    build = dry_tested(database, c)
    view = run(database, c.studio.request_proposal, c.designer, build)
    assert view["proposal"]["status"] == "queued" and view["status"] == "tested"
    payload, fake = claim(database, c.org), FakeProposer()
    assert work(database, c, payload, fake) == "pending_review" and fake.goals == [GOAL]
    before = run(database, c.studio.get, c.designer, build)
    assert before["charter"]["llm_assisted"] is False and before["proposal"]["llm_assisted"] is True
    assert work(database, c, payload, fake) == "discarded" and len(fake.goals) == 1
    [(actor, _, details)] = audits(database, c.org, "studio.proposal_ready")
    assert actor == "system" and details["requested_by"] == str(c.designer.user_id)
    after = run(database, c.studio.decide_proposal, c.designer, build, True)
    assert after["status"] == "draft" and after["dry_run"] is None  # يلزم تشغيل جاف جديد
    assert after["charter"]["llm_assisted"] is True
    assert after["charter"]["persona_ar"] != before["charter"]["persona_ar"]
    assert after["members"] == before["members"]
    assert after["charter"]["dimensions"] == before["charter"]["dimensions"]
    assert rejected(None, database, c.studio.decide_proposal, c.designer, build, True).code == (
        "no_proposal")  # fmt: skip


@pytest.mark.parametrize("proposer,gate,code", [
    (FakeProposer("ليس JSON"), None, "invalid_proposal"),
    (FakeProposer(charter_json(autonomy_level="L4")), None, "invalid_proposal"),
    (FakeProposer(status="refused", code="no_eligible_adapter"), None, "no_eligible_adapter"),
    (FakeProposer(), lambda t, x: "text_gate_blocked", "text_gate_blocked"),
])  # fmt: skip
def test_a_failed_proposal_is_closed_and_the_factory_still_works(
    database, cast, proposed_studio, proposer, gate, code
):
    c = cast
    build = drafted(database, c)
    run(database, c.studio.request_proposal, c.designer, build)
    assert work(database, c, claim(database, c.org), proposer, gate) == code
    view = run(database, c.studio.get, c.designer, build)
    assert view["proposal"]["status"] == "failed" and view["proposal"]["text"] is None
    assert audits(database, c.org, "studio.proposal_failed")[-1][2]["code"] == code
    accepted(database, c, build)


def test_a_dead_proposal_job_closes_the_proposal_and_a_new_request_works(
    database, cast, proposed_studio
):
    """T-118: تعذّر بناء الخدمة لا يبقي المقترح ``queued``. ومهمة قديمة ماتت لا تمس طلباً أحدث."""
    from app.audit.api import DeadJob
    from app.audit.jobs import REGISTRY

    c = cast
    build = drafted(database, c)
    run(database, c.studio.request_proposal, c.designer, build)
    first = claim(database, c.org)
    run(database, c.studio.request_proposal, c.designer, build)
    second = claim(database, c.org)

    def die(payload):
        with database.app_scope(c.org.id) as conn:
            REGISTRY.get(jobs.JOB_TYPE).on_dead(DeadJob(
                conn, c.org.id, uuid.uuid4(), payload.model_dump(mode="json"),
                c.studio._clock()))  # fmt: skip
        return run(database, c.studio.get, c.designer, build)["proposal"]

    assert die(first)["status"] == "queued"
    closed = die(second)
    assert (closed["status"], closed["code"], closed["text"]) == ("failed", "job_failed", None)
    assert audits(database, c.org, "studio.proposal_failed")[-1][2]["code"] == "job_failed"
    view = run(database, c.studio.request_proposal, c.designer, build)
    assert view["proposal"]["status"] == "queued"


def test_proposal_pending_superseded_and_unconfigured(database, cast, proposed_studio):
    c = cast
    build = submitted(database, c)
    run(database, c.studio.supervise, c.supervisor, build, "rejected", "غير واضح")
    run(database, c.studio.request_proposal, c.designer, build)  # على مرفوضة
    first = claim(database, c.org)
    waiting = FakeProposer(status="drafting_pending")
    for _ in range(7):  # أكثر من حد المحاولات: لا تموت، ومهمة واحدة لاحقة لكل انتظار
        assert work(database, c, first, waiting) == "waiting"
        assert claim(database, c.org) == first
    shown = run(database, c.studio.get, c.designer, build)["proposal"]
    assert (shown["status"], shown["code"]) == ("queued", "drafting_pending")
    assert len(audits(database, c.org, "studio.proposal_queued")) == 1
    assert audits(database, c.org, "studio.proposal_failed") == []
    run(database, c.studio.request_proposal, c.designer, build)
    second, fake = claim(database, c.org), FakeProposer()
    assert work(database, c, first, fake) == "discarded" and fake.goals == []
    ctx = SimpleNamespace(tenant_id=c.org.id, extend_lease=lambda: None)
    with pytest.raises(jobs.StudioNotConfigured):
        jobs.handle(ctx, second)
    jobs.configure(lambda: c.studio)
    c.studio.proposer = fake
    try:
        with database.app_conn() as ctx.conn:
            jobs.handle(ctx, second)
    finally:
        jobs.configure(None)
    view = run(database, c.studio.decide_proposal, c.designer, build, False)
    assert view["proposal"]["status"] == "rejected" and view["charter"]["llm_assisted"] is False
    c.studio.proposer = c.studio.queue = None
    for call in (lambda: run(database, c.studio.request_proposal, c.designer, build),
                 lambda: run(database, c.studio.run_proposal, c.org.id, second)):  # fmt: skip
        assert rejected(call).kind == "unavailable"


@pytest.mark.parametrize("merged", [True, False])
def test_a_waiting_proposal_shows_its_state_and_finishes_when_the_model_is_back(
    database, cast, proposed_studio, request, merged
):
    """T-214-cont (A8): الرسالة والموعد بعد ضم العقد، والرمز وحده قبله، ونتيجة واحدة."""
    request.getfixturevalue("waiting_contracts" if merged else "without_waiting_contracts")
    c = cast
    build = submitted(database, c)
    run(database, c.studio.supervise, c.supervisor, build, "rejected", "غير واضح")
    run(database, c.studio.request_proposal, c.designer, build)
    payload, before = claim(database, c.org), datetime.now(UTC)
    for _ in range(3):
        assert work(database, c, payload, FakeProposer(status="drafting_pending")) == "waiting"
    shown = run(database, c.studio.get, c.designer, build)["proposal"]
    assert (shown["status"], shown["code"]) == ("queued", "drafting_pending")
    if merged:
        assert "ينتظر النموذج" in shown["message_ar"]
        assert datetime.fromisoformat(shown["retry_at"]) > before
    else:
        assert not {"message_ar", "retry_at"} & set(shown)
    with database.app_scope(c.org.id) as conn:
        runs = conn.execute("SELECT run_at - created_at FROM audit.jobs WHERE job_type = %s"
                            " ORDER BY created_at DESC, run_at DESC LIMIT 1",
                            (jobs.JOB_TYPE,)).fetchone()  # fmt: skip
    assert runs[0] >= timedelta(seconds=290)
    fake = FakeProposer()
    assert work(database, c, claim(database, c.org), fake) == "pending_review"
    assert len(fake.goals) == 1 and len(audits(database, c.org, "studio.proposal_ready")) == 1
    done = run(database, c.studio.get, c.designer, build)["proposal"]
    assert done["code"] is None and not {"message_ar", "retry_at"} & set(done)
    assert work(database, c, payload, fake) == "discarded" and len(fake.goals) == 1


# --- الواجهة ---


@pytest.fixture
def http(database, cast):
    app = create_app()
    app.state.db_settings = database.app
    app.state.studio = cast.studio
    app.state.licensing = cast.studio.registry._caps._licensing
    client = TestClient(app, base_url="https://testserver")

    def call(who, method, path, body=None):
        app.dependency_overrides[routes.current_subject] = lambda: who
        return client.request(method, f"/studio{path}", json=body)

    call.app = app
    return call


def test_http_flow_and_error_shapes(database, cast, proposed_studio, http):
    c = cast
    ref = http(c.designer, "GET", "/reference")
    assert ref.status_code == 200, ref.text
    ref = ref.json()
    assert [s["id"] for s in ref["stages"]][0] == "goal" and len(ref["stages"]) == 9
    body = {"source": "goal", "goal_ar": GOAL, "supervisor_user_id": str(c.supervisor.user_id)}
    made = http(c.designer, "POST", "/builds", body)
    assert made.status_code == 201
    path = f"/builds/{made.json()['id']}"
    assert http(c.designer, "POST", f"{path}/dry-run").status_code == 422
    assert http(c.designer, "PATCH", path, {"adopt_recommended": True}).status_code == 200
    assert http(c.designer, "PATCH", path, {"maturity_level": "L4"}).status_code == 422
    member = {"key": "specialist", "name_ar": "متخصص الجائزة"}
    assert http(c.designer, "PATCH", path, {"members": [member]}).json()["members"][0][
        "name_ar"] == "متخصص الجائزة"  # fmt: skip
    assert http(c.designer, "POST", f"{path}/dry-run").json()["status"] == "tested"
    assert http(c.designer, "PATCH", path, {"decisions": {"shared_evidence": "stop"}}).is_success
    assert http(c.designer, "POST", f"{path}/dry-run").is_success
    assert http(c.designer, "POST", f"{path}/proposal").status_code == 202
    assert http(c.designer, "POST", f"{path}/proposal/decision", {"accept": True}).json()[
        "detail"]["code"] == "no_proposal"  # fmt: skip
    assert http(c.designer, "POST", f"{path}/submit").status_code == 200
    yes = {"decision": "approved"}
    assert http(c.designer, "POST", f"{path}/management-decision", yes).status_code == 403
    assert http(c.supervisor, "POST", f"{path}/supervisor-decision", yes).status_code == 200
    assert http(c.admin, "POST", f"{path}/management-decision", yes).status_code == 200
    bulk_deployed(database, c.org, 15)
    full = http(c.admin, "POST", f"{path}/deploy")
    assert full.status_code == 403 and full.json()["detail"]["limit"] == 15
    assert http(c.admin, "GET", path).json()["status"] == "submitted"
    assert [b["id"] for b in http(c.admin, "GET", "/builds").json()] == [made.json()["id"]]
    assert http(c.admin, "GET", f"/builds/{uuid.uuid4()}").status_code == 404
    advisor = {"source": "institutional_advisor", "framework_id": str(uuid.uuid4()),
               "supervisor_user_id": str(c.supervisor.user_id)}  # fmt: skip
    assert http(c.designer, "POST", "/builds", advisor).status_code == 503
    http.app.state.studio = None
    assert http(c.admin, "GET", "/builds").status_code == 503


# --- مسودة من دراسة على إطار (T-209-cont) ---


def test_a_framework_change_is_the_one_signal_with_a_deterministic_change(
    database, world, tmp_path, rnd_factory_contracts, relay
):
    """الوكيل على 1.0 من الإطار، والنسخة التالية حذفت بنوداً: المسودة على النسخة الجديدة ومعاييرها،
    وحقائقها من تشغيل فجوات عليها، ولا تعديل للقائم. وبلا تشغيل حديث لا مسودة."""
    org, fid = world["org"], world["framework_id"]
    owner_id, _ = _member(database, org, Grant(Role.CRITERION_OWNER))
    owner = subject(org, owner_id, Role.CRITERION_OWNER)
    boss_id, _ = _member(database, org, Grant(Role.CRITERION_OWNER))
    boss = subject(org, boss_id, Role.CRITERION_OWNER)
    studio = make(database, org, tmp_path, "sovereign", gaps=world["gaps"])
    run(database, world["gaps"].link, owner, fid, "sop:SOP-1", "1.1.1")
    detect(database, world, owner)
    view = run(database, studio.create_advisor, owner, fid, boss_id)
    c = SimpleNamespace(studio=studio, designer=owner, supervisor=boss, admin=org.admin())
    build = submitted(database, c, uuid.UUID(view["id"]))
    run(database, studio.supervise, boss, build, "approved")
    run(database, studio.approve, org.admin(), build, "approved", "بيانات أول تشغيل ناقصة")
    done = run(database, studio.deploy, org.admin(), build)
    member = next(m for m in done["members"] if m["criterion_codes"])
    study = uuid.uuid4()
    with database.owner_conn() as conn:
        conn.execute("SET session_replication_role = replica")
        conn.execute(
            "INSERT INTO maturity.rnd_studies (tenant_id, id, signal, subject_key, agent_id,"
            " policy_version, decision_record_id, value, status, opened_at)"
            " VALUES (%s,%s,'framework_change','agent:x',%s,1,%s,1,'passed',now())",
            (org.id, study, member["agent_id"], uuid.uuid4()))  # fmt: skip
    asked = StudyRequest(study, "framework_change", "النسخة الجديدة من الإطار",
                         uuid.UUID(member["agent_id"]), None, {"changed": 1},
                         [uuid.uuid4(), uuid.uuid4()])  # fmt: skip
    nodes = publish_next(database, world, tmp_path)
    relay()
    before = agents(database, org)
    err = rejected(None, database, studio.create_from_study, owner, asked)
    assert err.code == "gaps_stale"
    ran = detect(database, world, owner)
    draft = run(database, studio.create_from_study, owner, asked)
    validate("agent-team-plan", draft)
    version = str(next(iter(nodes.values())).version_id)
    assert (draft["framework"]["version_id"], draft["framework"]["gap_run_id"]) == (
        version, ran["run_id"])  # fmt: skip
    assert version != done["framework"]["version_id"]
    [copy] = draft["members"]
    assert (copy["key"], copy["skills"]) == (member["key"], member["skills"])
    assert set(copy["criterion_codes"]) <= set(member["criterion_codes"])
    assert copy["supervisor_user_id"] == str(boss_id)  # مشرفه الحالي
    assert agents(database, org) == before
    tested = run(database, studio.test, owner, uuid.UUID(draft["id"]))
    past = {c["id"] for c in tested["dry_run"]["cases"] if c["source"] == "historical"}
    assert past == {"history_changed", *(f"criterion_{x}" for x in copy["criterion_codes"])}


# --- صندوق الاعتماد (T-211) ---


def waiting(database, c, who):
    groups = run(database, CockpitService(Ports(studio=c.studio)).inbox, who)["groups"]
    return next(g for g in groups if g["kind"] == "agent_build")


def test_the_inbox_offers_a_build_to_the_supervisor_then_to_management(
    database, cast, proposed_studio
):
    build = dry_tested(database, cast)
    assert waiting(database, cast, cast.supervisor)["total"] == 0  # لم يُقدَّم بعد
    run(database, cast.studio.submit, cast.designer, build)
    [item] = waiting(database, cast, cast.supervisor)["items"]
    assert (item["id"], item["role"]) == (str(build), "supervisor")
    assert waiting(database, cast, cast.admin)["total"] == 0  # بعد المشرف
    run(database, cast.studio.supervise, cast.supervisor, build, "approved")
    assert waiting(database, cast, cast.supervisor)["total"] == 0
    [item] = waiting(database, cast, cast.admin)["items"]
    assert (item["id"], item["role"]) == (str(build), "management")
    editor = subject(cast.org, cast.designer.user_id, Role.SYSTEM_ADMIN)
    assert (waiting(database, cast, editor)["items"], waiting(database, cast, editor)["own"]) == (
        [], 1)  # fmt: skip
    run(database, cast.studio.approve, cast.admin, build, "approved")
    assert waiting(database, cast, cast.admin)["total"] == 0  # ينتظر النشر لا الاعتماد


# --- قبول نص النموذج بعد تعديله، واختيار المشرف بالاسم (T-211-studio) ---


def proposed(database, c):
    build = drafted(database, c)
    run(database, c.studio.request_proposal, c.designer, build)
    assert work(database, c, claim(database, c.org), FakeProposer()) == "pending_review"
    view = run(database, c.studio.get, c.designer, build)
    return build, view["proposal"]


def test_an_edited_proposal_enters_the_plan_as_edited(database, cast, proposed_studio):
    c = cast
    build, proposal = proposed(database, c)
    mine = proposal["text"] | {"persona_ar": "  متابع يعرض الناقص على مالكه  "}
    after = run(database, c.studio.decide_proposal, c.designer, build, True, text=mine,
                proposal_id=uuid.UUID(proposal["id"]))  # fmt: skip
    assert after["charter"]["persona_ar"] == "متابع يعرض الناقص على مالكه"
    assert after["charter"]["llm_assisted"] is True  # التعديل لا يمحو أن أصله نموذج
    assert after["proposal"]["text"] == proposal["text"]  # نص النموذج يبقى كما كتبه
    [(actor, _, details)] = audits(database, c.org, "studio.proposal_decided")
    assert actor == "user" and details["edited"] is True
    assert "متابع" not in str(details)


@pytest.mark.parametrize("edit,code", [
    ({"persona_ar": "يعالج 15 طلباً في اليوم"}, "number_in_text"),
    ({"subtasks": ["not_listed"]}, "unknown_subtask"),
    ({"steps_ar": ["خطوة"]}, "invalid_proposal"),
    ({"autonomy_level": "L4"}, "invalid_proposal"),
])  # fmt: skip
def test_edited_text_obeys_the_rules_of_model_text(database, cast, proposed_studio, edit, code):
    c = cast
    build, proposal = proposed(database, c)
    found = rejected(None, database, c.studio.decide_proposal, c.designer, build, True,
                     text=proposal["text"] | edit)  # fmt: skip
    assert (found.code, found.kind) == (code, "invalid")
    assert run(database, c.studio.get, c.designer, build)["proposal"]["status"] == "pending_review"


def test_edited_text_passes_the_text_gate_or_waits(database, cast, proposed_studio):
    c = cast
    build, proposal = proposed(database, c)
    decide = (None, database, c.studio.decide_proposal, c.designer, build, True)
    for gate, code in ((lambda t, x: "text_gate_blocked", "text_gate_blocked"),
                       (None, "unavailable")):  # fmt: skip
        c.studio.gate = gate
        assert rejected(*decide, text=proposal["text"]).code == code
    assert rejected(*decide, proposal_id=uuid.uuid4()).code == "proposal_changed"


def named(found):
    return {i["id"] for i in found["items"]}


def test_supervisors_are_who_the_approval_would_accept(database, cast, tmp_path, proposed_studio):
    c = cast
    org = org_service(tmp_path)
    do_import(database, org, c.admin, o.org_xlsx(o.org_rows(1, 2, 0)))
    units = {u["code"]: u for u in run(database, org.graph, c.admin)["units"]}
    mine, other = (uuid.UUID(units[k]["id"]) for k in ("S1.D1", "S1.D2"))
    here = Scope(ScopeKind.DEPARTMENT, str(mine))
    local, _ = _member(database, c.org, Grant(Role.REVIEWER, here))
    gone, _ = _member(database, c.org, Grant(Role.REVIEWER))
    outsider, _ = _member(database, _org(database, "elsewhere"), Grant(Role.REVIEWER))
    with database.app_scope(c.org.id) as conn:
        conn.execute("UPDATE identity.users SET status = 'disabled' WHERE id = %s", (gone,))
    wide = run(database, c.studio.supervisors, c.designer)
    assert {str(c.supervisor.user_id), str(c.designer.user_id)} <= named(wide)
    assert not {str(local), str(gone), str(outsider)} & named(wide)
    assert all(set(i) == {"id", "name_ar"} for i in wide["items"])  # لا بريد ولا دور
    assert str(local) in named(run(database, c.studio.supervisors, c.designer, mine))
    assert str(local) not in named(run(database, c.studio.supervisors, c.designer, other))
    unknown = rejected(None, database, c.studio.supervisors, c.designer, uuid.uuid4())
    assert (unknown.code, unknown.kind) == ("unknown_unit", "invalid")
    shown = [a for a in audits(database, c.org, "org.personal_read") if "purpose" in a[2]]
    assert len(shown) == 3 and {actor for actor, _, _ in shown} == {"user"}
    assert shown[0][2] == {"count": len(wide["items"]), "purpose": "supervisor_choice"}


@pytest.mark.parametrize("role", ROLES)
def test_only_a_designer_reads_the_supervisors(database, cast, proposed_studio, role, http):
    found = http(person(cast.org, role), "GET", "/supervisors")
    assert found.status_code == (200 if role in DESIGNERS else 403), found.text
    if role not in DESIGNERS:
        assert audits(database, cast.org, "org.personal_read") == []


def test_http_edited_decision_shapes(database, cast, proposed_studio, http):
    c = cast
    build, proposal = proposed(database, c)
    path = f"/builds/{build}/proposal/decision"
    refusal = {"accept": False, "text": proposal["text"]}
    assert http(c.designer, "POST", path, refusal).status_code == 422
    seen = {"accept": True, "proposal_id": proposal["id"], "text": proposal["text"]}
    done = http(c.designer, "POST", path, seen)
    assert done.status_code == 200 and done.json()["proposal"]["status"] == "accepted", done.text
    assert audits(database, c.org, "studio.proposal_decided")[0][2]["edited"] is False
