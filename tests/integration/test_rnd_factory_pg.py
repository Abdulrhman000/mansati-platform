# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-209-cont على PostgreSQL حقيقي: من دراسة مجتازة إلى مسودة مصنع بتشغيل جاف على سجلات سابقة
واعتماد مستقل، وإغلاق دراسة بسبب، وأرقام كل وكيل بسجلاتها (C24، C22؛ DS-09.R004، DS-09.R010،
Q-346)."""

from __future__ import annotations

import uuid
from datetime import timedelta

import psycopg
import pytest

from app.maturity.api import RndFactory
from app.shared.contracts import validate
from app.studio import hooks
from app.studio.api import on_deployed, procedure_of
from tests.inbox_helpers import ids, waiting
from tests.integration.test_agent_spec_pg import edit, step
from tests.integration.test_maturity_pg import _as, plain
from tests.integration.test_rnd_signals_pg import (  # noqa: F401
    ADMIN,
    OWNER,
    REVIEWER,
    ROLES,
    SCANS,
    SCOPES,
    STUDIES,
    Lab,
    audits,
    body,
    desk,
    http,
    lab,
    link_contracts,
    maturity_contracts,
    ok,
    org_http,
    orgs,
    person,
    ready,
    refused,
    rnd_contracts,
    rows,
    spec_contracts,
    studied,
    world,
    zb_contracts,
    zb_http,
)
from tests.proposed_contracts import (  # noqa: F401
    rnd_factory_contracts,
    without_rnd_factory_contracts,
)

CHANGE = {"change_ar": "يتوقف الوكيل عند ما رُفض مثله من قبل"}
FIGURES = "/rnd/agents/{}/figures"


def factory(lab):
    state = lab.desk.http.app.state
    state.rnd = RndFactory(state.rnd.hub, lab.desk.clock)
    state.rnd.studio = state.studio
    return lab


class Passed:
    """دراسة انحراف مجتازة: أدخل أرقامها مالك المعيار، ويطلب البناء شخص آخر."""

    def __init__(self, studied):
        self.lab, self.desk, self.item = factory(studied.lab), studied.lab.desk, studied.item
        self.study = ok(self.lab.assess(studied.study, **body(studied.item)))
        self.maker = self.desk.someone(OWNER)
        self.boss = self.desk.someone(REVIEWER)

    def request(self, who=None, study=None, **over):
        given = {**CHANGE, "supervisor_user_id": str(self.boss.user_id), **over}
        path = f"{STUDIES}/{(study or self.study)['id']}/build"
        return self.desk.post(who or self.maker, path, given)

    def close(self, who=None, reason="لا يمكن قياس أثرها", study=None):
        path = f"{STUDIES}/{(study or self.study)['id']}/closure"
        return self.desk.post(who or self.desk.owner, path, {"reason_ar": reason})

    def figures(self, who=None, agent=None):
        return ok(self.desk.get(who or self.desk.owner, FIGURES.format(agent or self.desk.agent)))

    def step(self, build, name, who=None, status=200, **fields):
        _as(self.desk.http, who or self.maker)
        return step(self.desk.http, build["id"], name, status, **fields)

    def edit(self, build, who=None, **fields):
        _as(self.desk.http, who or self.maker)
        return edit(self.desk.http, build["id"], **fields)

    def submitted(self, choice="stop"):
        build = ok(self.request(), 201)
        view = self.step(build, "dry-run")
        self.edit(build, decisions=dict.fromkeys(view["dry_run"]["unresolved"], choice))
        self.step(build, "dry-run")
        return self.step(build, "submit")

    def deployed(self):
        build = self.submitted()
        self.step(build, "supervisor-decision", self.boss, decision="approved")
        admin = self.lab.org.admin()
        self.step(build, "management-decision", admin, decision="approved", reason="راجعت السجلات")
        return self.step(build, "deploy", admin)


@pytest.fixture
def passed(studied, rnd_factory_contracts):
    return Passed(studied)


# --- اقتراح إيقاف الوكيل القديم بعد نشر بديله (Q-347 البند 2) ---


@pytest.fixture
def replaced(passed):
    on_deployed("maturity", passed.desk.http.app.state.maturity.agent_replaced)
    passed.done = passed.deployed()
    yield passed
    hooks._hooks.pop("maturity", None)


def test_a_deployed_replacement_only_suggests_stopping_the_old_agent(replaced):
    desk, build = replaced.desk, replaced.done
    assert desk.level()[3] == "deployed"  # لم يتغير
    [notice] = desk.card()["notices"]
    assert (notice["cause"], notice["code"], notice["proposal"], notice["cause_ref"]) == (
        "agent_replaced", "replacement_deployed", "suspend", build["id"])  # fmt: skip
    assert "لم يتغير الوكيل" in notice["text_ar"]
    raised = audits(replaced.lab.db, replaced.lab.org, "maturity.notice_raised")[-1]
    assert raised["details"]["cause_ref"] == build["id"]
    service, db = desk.http.app.state.maturity, replaced.lab.db
    assert ids(waiting(db, service, desk.supervisor, "notices")) == ({notice["id"]}, 0)
    assert waiting(db, service, replaced.boss, "notices") == ([], 0)  # مشرف الجديد ليس صاحبه
    ok(desk.notice(notice, who=replaced.boss), 404)
    assert ok(desk.notice(notice))["status"] == "accepted"
    assert desk.level()[3] == "suspended"
    [stopped] = audits(replaced.lab.db, replaced.lab.org, "agent.suspended")
    assert stopped["details"]["notice_id"] == notice["id"]


def test_the_supervisor_may_keep_both(replaced):
    [notice] = replaced.desk.card()["notices"]
    assert ok(replaced.desk.notice(notice, "declined"))["status"] == "declined"
    assert replaced.desk.level()[3] == "deployed"
    service = replaced.desk.http.app.state.maturity
    with replaced.lab.db.app_scope(replaced.lab.org.id) as conn:  # البديل نفسه لا يُقترح مرتين
        service.agent_replaced(conn, replaced.boss, uuid.UUID(replaced.done["id"]))
    assert len(replaced.desk.card()["notices"]) == 1


def test_the_old_agent_is_not_stopped_once_its_replacement_is(replaced):
    new = replaced.done["members"][0]["agent_id"]
    replaced.desk.execute("UPDATE agents.agent_definitions SET status = 'suspended'"
                          " WHERE id = %s", (new,))  # fmt: skip
    [notice] = replaced.desk.card()["notices"]
    assert refused(replaced.desk.notice(notice)) == "replacement_not_deployed"
    assert replaced.desk.level()[3] == "deployed"


def test_no_suggestion_for_a_suspended_agent_or_a_build_without_one(passed):
    service, lab = passed.desk.http.app.state.maturity, passed.lab
    build = passed.deployed()  # بلا خطاف: لا اقتراح
    passed.desk.execute("UPDATE agents.agent_definitions SET status = 'suspended'"
                        " WHERE id = %s", (passed.desk.agent,))  # fmt: skip
    with lab.db.app_scope(lab.org.id) as conn:
        for build_id in (build["id"], str(uuid.uuid4())):
            service.agent_replaced(conn, passed.boss, uuid.UUID(build_id))
        assert conn.execute("SELECT count(*) FROM maturity.notices").fetchone() == (0,)
    with pytest.raises(psycopg.errors.CheckViolation, match="notices_replaced_suspends"):
        passed.desk.execute(
            "INSERT INTO maturity.notices (tenant_id, id, agent_id, cause, cause_ref, detail_code,"
            " proposal, from_level, raised_at) VALUES (%s, gen_random_uuid(), %s, 'agent_replaced',"
            " gen_random_uuid(), 'replacement_deployed', 'demote', 'L1', now())",
            (lab.org.id, passed.desk.agent),
        )


# --- من الدراسة إلى مسودة ---


def test_a_passed_study_becomes_a_draft_copied_from_the_published_plan(passed):
    before = passed.desk.level()
    build = ok(passed.request(), 201)
    validate("agent-team-plan", build)
    assert (build["source"], build["status"], build["revision"]) == ("rnd_study", "draft", 0)
    link = build["study"]
    proof = [passed.study["proof"], passed.study["assessments"][-1]["proof"],
             passed.study["assessments"][-1]["affected"]["proof"]]  # fmt: skip
    assert link["decision_record_ids"] == [p["decision_record_id"] for p in proof]
    assert (link["study_id"], link["from_agent_id"]) == (passed.study["id"], passed.desk.agent)
    assert (link["past"], link["status"]) == ({"accepted": 5, "rejected": 3}, "current")
    assert set(link) == {"study_id", "signal", "change_ar", "from_agent_id", "decision_record_ids",
                         "past", "status"}  # رقم الأثر لا يعبر إلى المسودة  # fmt: skip
    [member] = build["members"]
    [old] = rows(passed.lab, "SELECT body #> '{members,0}' FROM studio.builds"
                             " WHERE source = 'agent_spec'")[0]  # fmt: skip
    assert (member["skills"], member["unit"]) == (old["skills"], old["unit"])
    assert member["invocation_reason"]["code"] == "rnd_study" and member["agent_id"] is None
    assert member["autonomy"]["level"] == "L0"
    assert passed.desk.level() == before  # الوكيل القائم لم يُمس
    assert refused(passed.request()) == "build_exists"
    [event] = audits(passed.lab.db, passed.lab.org, "rnd.build_requested")
    assert event["details"] == {"build_id": build["id"], "signal": "drift"}
    shown = ok(passed.desk.get(passed.desk.owner, f"{STUDIES}/{passed.study['id']}"))
    assert shown["build"] == {"status": "draft", "id": build["id"]}


def test_past_records_are_tested_and_an_unchanged_copy_is_not_submitted(passed):
    build = ok(passed.request(), 201)
    assert ok_code(passed, build, "submit") == "not_tested"
    view = passed.step(build, "dry-run")
    past = {c["id"]: c for c in view["dry_run"]["cases"] if c["source"] == "historical"}
    assert set(past) == {"history_accepted", "history_rejected"}
    assert (past["history_accepted"]["outcome"], past["history_rejected"]["outcome"]) == (
        "review", "escalate")  # fmt: skip
    assert "(3)" in past["history_rejected"]["title_ar"]
    assert all(c["executed"] is False for c in past.values())
    assert ok_code(passed, build, "submit") == "cases_open"
    # «يُعرض على المسؤول» هو ما يجري اليوم، فليس تغييراً
    passed.edit(build, decisions=dict.fromkeys(view["dry_run"]["unresolved"], "review"))
    passed.step(build, "dry-run")
    assert ok_code(passed, build, "submit") == "no_change"
    passed.edit(build, decisions={"history_rejected": "stop"})
    passed.step(build, "dry-run")
    assert passed.step(build, "submit")["status"] == "submitted"


def ok_code(passed, build, name, who=None, **fields):
    return passed.step(build, name, who, 409, **fields)["detail"]["code"]


def test_only_people_outside_the_request_and_the_figures_decide(passed):
    build, lab = passed.submitted(), passed.lab
    # الطالب ومن أدخل الأرقام بدور الإدارة: يرفضهما محرك السياسة
    for person_id in (passed.maker.user_id, passed.desk.owner.user_id):
        who = passed.desk.someone(ADMIN, user_id=person_id)
        passed.step(build, "management-decision", who, 403, decision="approved")
    passed.step(build, "supervisor-decision", passed.boss, decision="approved")
    # والقاعدة ترفضهما ولو تُخطيت الخدمة
    insert = (
        "INSERT INTO studio.approvals (tenant_id, id, build_id, revision, seal, kind,"
        " decision, decided_by, decided_at) SELECT tenant_id, gen_random_uuid(), id,"
        " revision, seal, 'management', 'approved', %s, now() FROM studio.builds WHERE id = %s"
    )
    with pytest.raises(psycopg.errors.CheckViolation, match="separation of duties"):
        passed.desk.execute(insert, (passed.desk.owner.user_id, build["id"]))
    admin = lab.org.admin()
    passed.step(build, "management-decision", admin, decision="approved", reason="راجعت السجلات")
    done = passed.step(build, "deploy", admin)
    assert done["status"] == "deployed"
    new = done["members"][0]["agent_id"]
    assert new != passed.desk.agent and passed.desk.level()[3] == "deployed"  # القائم باقٍ
    with lab.db.app_scope(lab.org.id) as conn:
        first, second = (procedure_of(conn, uuid.UUID(a)) for a in (passed.desk.agent, new))
    assert first is not None and first == second


@pytest.mark.parametrize("who", ["maker", "assessor"])
def test_a_supervisor_who_asked_or_entered_figures_stops_the_submission(passed, who):
    person_id = passed.maker.user_id if who == "maker" else passed.desk.owner.user_id
    build = ok(passed.request(supervisor_user_id=str(person_id)), 201)
    view = passed.step(build, "dry-run")
    passed.edit(build, decisions=dict.fromkeys(view["dry_run"]["unresolved"], "stop"))
    passed.step(build, "dry-run")
    assert ok_code(passed, build, "submit") == "separation_of_duties"


def test_only_a_passed_study_is_built(studied, rnd_factory_contracts):
    factory(studied.lab)
    lab, path = studied.lab, f"{STUDIES}/{studied.study['id']}/build"
    assert refused(lab.desk.post(lab.desk.owner, path, CHANGE)) == "study_not_passed"
    ok(lab.assess(studied.study, **body(studied.item)))
    for bad in ({}, {**CHANGE, "extra": 1}, {**CHANGE, "supervisor_user_id": "x"},
                {**CHANGE, "domain": "excellence"}):  # fmt: skip
        assert lab.desk.post(lab.desk.owner, path, bad).status_code == 422
    lab.desk.http.app.state.rnd.studio = None
    assert refused(lab.desk.post(lab.desk.owner, path, CHANGE)) == "studio_unavailable"
    assert rows(lab, "SELECT count(*) FROM studio.study_links") == [(0,)]


def test_a_unit_study_has_no_plan_to_copy_so_a_person_writes_it(studied, rnd_factory_contracts):
    lab = factory(studied.lab)
    lab.short("S1.D1")
    lab.scan()
    [study] = [s for s in lab.studies() if s["signal"] == "bottleneck"]
    ok(lab.assess(study, **body(studied.item)))
    boss, path = lab.desk.someone(REVIEWER), f"{STUDIES}/{study['id']}/build"
    given = {**CHANGE, "supervisor_user_id": str(boss.user_id)}
    got = ok(lab.desk.post(lab.desk.owner, path, given), 422)
    assert got["detail"]["field"] == "goal_needed"
    given |= {"goal_ar": "متابعة أدلة الوحدة الناقصة", "domain": "excellence"}
    build = ok(lab.desk.post(lab.desk.owner, path, given), 201)
    assert build["members"][0]["unit"]["code"] == "S1.D1"
    assert (build["study"]["past"], build["study"]["from_agent_id"]) == ({"missing": 1}, None)


def test_a_peer_study_draft_says_nothing_about_the_peer(studied, rnd_factory_contracts):
    """قرار الدمج في Q-346: ما لا يقرؤه القارئ مباشرة لا يصله من مسودة."""
    lab = factory(studied.lab)
    mine, better = (plain(lab.desk, lab.units[u]) for u in ("S1.D1", "S1.D2"))
    lab.desk.work("aarr", agent=mine)
    lab.desk.work("aaaaaaa", agent=better)
    lab.scan()
    [study] = [s for s in lab.studies() if s["signal"] == "peer" and s["agent_id"] == mine]
    ok(lab.assess(study, **body(studied.item)))
    boss = lab.desk.someone(REVIEWER)
    build = ok(lab.desk.post(lab.desk.owner, f"{STUDIES}/{study['id']}/build", {
        **CHANGE, "supervisor_user_id": str(boss.user_id), "goal_ar": "مراجعة مقترحات الوحدة",
        "domain": "excellence"}), 201)  # fmt: skip
    assert build["study"]["past"] == {"accepted": 2, "rejected": 2}  # سجلاته وحده
    assert better not in str(build)


# --- الإغلاق ---


def test_a_study_closes_with_a_reason_and_is_neither_dropped_nor_proven(passed):
    build = passed.submitted()
    ok(passed.close(passed.desk.someone(REVIEWER)), 403)
    ok(passed.close(reason=""), 422)
    closed = ok(passed.close())
    assert (closed["status"], closed["closed"]["reason_ar"]) == ("closed", "لا يمكن قياس أثرها")
    assert closed["closed"]["mine"] is True
    assert refused(passed.close()) == "study_closed"
    assert passed.lab.studies() == [] and passed.lab.studies(status="dropped") == []
    assert [s["id"] for s in passed.lab.studies(status="closed")] == [closed["id"]]
    [event] = audits(passed.lab.db, passed.lab.org, "rnd.study_closed")
    assert event["details"] == {"signal": "drift", "from_status": "passed"}
    # مسودتها لا تمضي، في الخدمة ثم في القاعدة
    assert ok_code(passed, build, "supervisor-decision", passed.boss,
                   decision="approved") == "study_closed"  # fmt: skip
    with pytest.raises(psycopg.errors.CheckViolation, match="no longer passed"):
        passed.desk.execute(
            "INSERT INTO studio.approvals (tenant_id, id, build_id, revision, seal, kind, decision,"
            " decided_by, decided_at) SELECT tenant_id, gen_random_uuid(), id, revision, seal,"
            " 'supervisor', 'approved', %s, now() FROM studio.builds WHERE id = %s",
            (passed.boss.user_id, build["id"]))  # fmt: skip
    figures = passed.figures()
    assert figures["by_status"] == {"open": 0, "passed": 0, "dropped": 0, "closed": 1}
    assert figures["proven"]["value"] is None
    # القاعدة القائمة للعودة: القيمة نفسها لا تفتح، والأعلى تفتح
    assert passed.lab.scan()["drift"]["opened"] == 0
    passed.desk.work("rrrrrrrr")
    assert passed.lab.scan()["drift"]["opened"] == 1


def test_the_database_keeps_a_closure_whole_and_final(passed):
    with pytest.raises(psycopg.errors.CheckViolation):
        passed.desk.execute("UPDATE maturity.rnd_studies SET status = 'closed'")
    ok(passed.close())
    for change in ("closed_reason_ar = 'سبب آخر'", "status = 'passed', closed_by = NULL,"
                   " closed_at = NULL, closed_reason_ar = NULL"):  # fmt: skip
        with pytest.raises(psycopg.errors.CheckViolation, match="closed study"):
            passed.desk.execute(f"UPDATE maturity.rnd_studies SET {change}")  # noqa: S608
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        passed.desk.execute("DELETE FROM maturity.rnd_scans")


# --- أرقام الوكيل ---


def test_each_agent_figure_names_its_records_and_the_unknown_is_not_zero(passed):
    desk, sid = passed.desk, passed.study["id"]
    first = passed.figures()
    assert (first["found"]["value"], first["found"]["studies"]) == (1, [sid])
    assert (first["proposed"]["value"], first["implemented"]["value"]) == (0, 0)
    assert (first["proven"]["value"], first["proven"]["reason"]) == (None, "nothing_implemented")
    done = passed.deployed()
    after = passed.figures()
    assert (after["proposed"]["builds"], after["implemented"]["builds"]) == ([done["id"]],) * 2
    # نُشر ولا قيد في الدفتر: غير معلوم لا صفر، ولا يُؤخذ من تقدير الدراسة
    assert (after["proven"]["value"], after["proven"]["reason"]) == (None, "no_counted_entry")
    assert after["proven"]["undetermined"][0]["study_id"] == sid
    new = passed.figures(agent=done["members"][0]["agent_id"])
    assert (new["found"]["value"], new["found"]["reason"]) == (None, "too_few_records")
    desk.work("aaaa", agent=new["agent_id"])
    desk.clock.now += timedelta(days=30)
    desk.work("aaaa", agent=new["agent_id"])
    passed.lab.scan()
    assert passed.figures(agent=new["agent_id"])["found"]["value"] == 0  # قيس ولم يتجاوز


def test_no_scan_yet_means_unknown(lab, rnd_factory_contracts):
    got = ok(factory(lab).desk.get(lab.desk.owner, FIGURES.format(lab.desk.agent)))
    assert {got[k]["reason"] for k in ("found", "proposed", "implemented")} == {"not_scanned"}


def test_a_department_reader_sees_figures_without_build_ids(studied, rnd_factory_contracts):
    """من نطاقه إدارة لا يقرأ مسودات المصنع، فلا يصله معرّفها من دراسة ولا من رقم."""
    passed = Passed(studied)
    passed.deployed()
    near = person(passed.lab.org, OWNER, "department", passed.lab.units)
    got = passed.figures(near)
    assert (got["proposed"]["value"], got["proposed"]["builds"]) == (1, [])
    assert got["builds_hidden"] is True
    [study] = passed.lab.studies(near)
    assert study["build"] == {"status": "deployed", "id": None}


# --- العزل والصلاحيات والعقد ---


def test_links_and_scans_are_isolated_between_tenants(passed, orgs):
    build, other = ok(passed.request(), 201), orgs[1]
    with passed.lab.db.app_scope(other.id) as conn:
        for table in ("studio.study_links", "maturity.rnd_scans"):
            assert conn.execute(f"SELECT count(*) FROM {table}").fetchone() == (0,)  # noqa: S608
        assert conn.execute("SELECT studio.study_people(%s, %s)",
                            (passed.lab.org.id, build["id"])).fetchone() == ([],)  # fmt: skip
    stranger = person(other, OWNER, "tenant", passed.lab.units)
    ok(passed.request(stranger), 404)
    ok(passed.close(stranger), 404)
    ok(passed.desk.get(stranger, FIGURES.format(passed.desk.agent)), 404)
    with (
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        passed.lab.db.app_scope(other.id) as conn,
    ):
        conn.execute("INSERT INTO maturity.rnd_scans (tenant_id, policy_version, triggered_by,"
                     " signals, measured_agents, scanned_at) VALUES (%s,1,'user','{}','{}',now())",
                     (passed.lab.org.id,))  # fmt: skip


@pytest.mark.parametrize("role", ROLES)
def test_permission_matrix(passed, role):
    study = f"{STUDIES}/{passed.study['id']}"
    for scope in SCOPES:
        who = person(passed.lab.org, role, scope, passed.lab.units)
        whole, near = scope == "tenant", scope in ("tenant", "department")
        for method, path, allowed in (
            ("get", FIGURES.format(passed.desk.agent), near and role in (OWNER, REVIEWER)),
            ("post", f"{study}/closure", near and role is OWNER),
            ("post", f"{study}/build", whole and role is OWNER),
        ):
            got = getattr(passed.desk, method)(who, path, *([{}] if method == "post" else []))
            assert (got.status_code != 403) is allowed, (role, scope, path, got.text)


def test_before_the_contract_the_rest_works(studied, without_rnd_factory_contracts):
    passed = Passed(studied)
    for got in (passed.request(), passed.close(),
                passed.desk.get(passed.desk.owner, FIGURES.format(passed.desk.agent))):  # fmt: skip
        assert refused(got) == "contract_pending"
    ok(passed.desk.post(passed.desk.owner, SCANS))
