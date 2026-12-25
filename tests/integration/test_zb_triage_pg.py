"""T-202 على PostgreSQL حقيقي: الفرز على خط أساس مجمّد بقواعد معتمدة، والمسارات الثمانية من طرف إلى
طرف، وقرار الإنسان الذي به وحده يسري المسار، وصاحب A للحذف والدمج، والترتيب، وسجل القرار، والعزل
(C25؛ DS-04.R003 إلى DS-04.R006)."""

from __future__ import annotations

import itertools
import json
import uuid
from datetime import timedelta

import psycopg
import pytest

from app.commercial.api import LicenseState
from app.engines.api import PATHS, EngineLimits, EngineSettings, v1_hub
from app.policy.api import Grant, Role, Scope, ScopeKind, Subject
from app.shared.tenancy import tenant_scope
from app.zero_bureaucracy.api import TriageService, effective_paths
from tests import org_samples as o
from tests import zb_samples as z
from tests import zb_triage_samples as t
from tests.inbox_helpers import ids, waiting
from tests.integration.test_organization_api_pg import _as, post
from tests.integration.test_organization_api_pg import http as org_http  # noqa: F401
from tests.integration.test_organization_pg import T0
from tests.integration.test_position_holders_pg import linked, positions, propose, user, verdict
from tests.integration.test_zb_baseline_pg import (  # noqa: F401
    ROLES,
    SCOPES,
    WRITERS,
    audits,
    frozen,
    orgs,
    person,
    save,
    seeded,
)
from tests.integration.test_zb_baseline_pg import http as zb_http  # noqa: F401
from tests.proposed_contracts import (  # noqa: F401
    link_contracts,
    without_link_contracts,
    without_triage_contracts,
    zb_contracts,
)

NOTE = "موافقة مكتوبة رقم 7 لسنة 2025"


@pytest.fixture
def wired(link_contracts):  # noqa: F811
    return link_contracts


@pytest.fixture
def http(zb_http):  # noqa: F811
    zb_http.app.state.zb_triage = TriageService(50, v1_hub(clock=lambda: T0), lambda: T0)
    return zb_http


def ok(response, status=200):
    assert response.status_code == status, response.json()
    return response.json()


def refused(response, status=409):
    detail = ok(response, status)["detail"]
    return detail["code"]


def rules(http, org, content=None):
    """يحفظ القواعد بمحرر ويعتمدها مراجع."""
    _as(http, person(org, Role.SYSTEM_ADMIN))
    now = http.get("/zb/rulesets")
    base = now.json()["content_sha256"] if now.status_code == 200 else None
    draft = ok(http.post("/zb/rulesets", json={"content": content, "base_sha256": base}))
    _as(http, person(org, Role.REVIEWER))
    return ok(http.post("/zb/rulesets/approve", json=draft))


def triage(http, org, doc, steps=None, status=200):
    body = t.assessment(doc["version"]) if steps is None else {
        "version": doc["version"], "steps": steps}  # fmt: skip
    _as(http, person(org, Role.EVIDENCE_CONTRIBUTOR))
    return ok(http.post(f"/zb/procedures/{doc['id']}/triage", json=body), status)


@pytest.fixture
def ready(http, orgs, wired):  # noqa: F811
    """هيكل، وقواعد معتمدة، وإجراء بثماني خطوات مجمّد."""
    a, _ = orgs
    units = seeded(http, a)
    rules(http, a)
    return a, units, frozen(http, a, t.eight_paths())


def sop_run(http, org, **facts):
    """دليل SOP-1 بخطوتين، الأولى بحقائق ``facts``."""
    doc = frozen(http, org, {"code": "SOP-1", "steps": [t.counted(1, title_ar=None)]})
    return doc, triage(http, org, doc, [{"step_no": 1, **t.facts(**facts)}])


def decide(http, run, no, verdict="approve", **body):
    decision = next(s["decision"] for s in run["steps"] if s["step_no"] == no)
    return http.post(f"/zb/decisions/{decision['id']}/{verdict}",
                     json={"path": decision["path"], **body})  # fmt: skip


def effective(database, org, doc):
    with database.app_conn() as conn, tenant_scope(conn, org.id):
        return {p["step_no"]: p["path"] for p in effective_paths(conn, uuid.UUID(doc["id"]))}


def accountable(database, org, step_no):
    with database.owner_conn() as conn:
        [found] = conn.execute(
            "SELECT r.position_id FROM organization.raci_assignments r"
            " JOIN organization.sop_steps s ON s.id = r.step_id"
            " WHERE r.tenant_id = %s AND r.role = 'A' AND s.step_no = %s", (org.id, step_no)
        ).fetchone()  # fmt: skip
    return str(found)


def reviewer_user(database, org):
    """مستخدم حقيقي في الجهة بدور المراجع."""
    return Subject(user(database, org), org.id, frozenset({Grant(Role.REVIEWER)}))


# --- المسارات الثمانية من طرف إلى طرف ---


def test_a_procedure_covers_the_eight_paths_and_replays(http, ready, database):
    a, _, doc = ready
    run = triage(http, a, doc)
    assert [s["path"] for s in run["steps"]] == list(PATHS)
    assert {s["decision"]["status"] for s in run["steps"]} == {"pending"}
    assert ok(http.get(f"/zb/procedures/{doc['id']}/triage")) == run
    assert (run["baseline_version"], run["ruleset_version"], run["run_no"]) == (1, 1, 1)
    assert effective(database, a, doc) == {}  # المقترح لا يسري
    hub = http.app.state.zb_triage.hub
    system = Subject.for_system(a.id, LicenseState.ACTIVE)
    with database.app_conn() as conn, tenant_scope(conn, a.id):
        replay = hub.replay(conn, system, uuid.UUID(run["decision_record_id"]))
    assert replay.reproduced and replay.output_hash == run["output_hash"]
    again = triage(http, a, doc)
    assert (again["input_hash"], again["output_hash"]) == (run["input_hash"], run["output_hash"])


def test_only_a_human_approved_path_takes_effect(http, ready, database):
    a, _, doc = ready
    run = triage(http, a, doc)
    _as(http, person(a, Role.REVIEWER))
    shown = ok(decide(http, run, 3))
    assert shown["steps"][2]["decision"]["status"] == "approved"
    assert refused(decide(http, run, 4, "reject"), 422) == "invalid_request"
    ok(decide(http, run, 4, "reject", note_ar="لا بديل كافياً"))
    assert refused(decide(http, run, 5, path="replace")) == "not_the_proposal"
    assert refused(decide(http, run, 5, note_ar=" "), 422) == "invalid_request"
    assert refused(decide(http, run, 3, "reject", note_ar="رجوع")) == "already_decided"
    assert effective(database, a, doc) == {3: "simplify"}
    for no in range(5, 9):
        ok(decide(http, run, no))
    assert sorted(effective(database, a, doc)) == [3, 5, 6, 7, 8]
    second = triage(http, a, doc)  # الفرز الجديد يحل محل ما قبله
    assert effective(database, a, doc) == {}
    _as(http, person(a, Role.REVIEWER))
    assert refused(decide(http, run, 1)) == "superseded"
    ok(decide(http, second, 3))


def test_whoever_ran_the_triage_does_not_decide_it(http, ready):
    a, _, doc = ready
    grants = frozenset(Grant(r, Scope(ScopeKind.TENANT))
                       for r in (Role.CRITERION_OWNER, Role.REVIEWER))  # fmt: skip
    both = Subject(uuid.uuid4(), a.id, grants)
    _as(http, both)
    run = ok(http.post(f"/zb/procedures/{doc['id']}/triage", json=t.assessment()))
    assert decide(http, run, 3).status_code == 403
    _as(http, person(a, Role.REVIEWER))
    ok(decide(http, run, 3))


# --- الحذف والدمج وصاحب A ---


@pytest.mark.parametrize(
    ("path", "facts"), [("eliminate", {"pattern": "WP-11"}), ("merge", {"touchpoints": 2})]
)
def test_eliminate_and_merge_need_the_accountable(http, ready, database, path, facts):
    a, _, _ = ready
    doc, run = sop_run(http, a, **facts)
    assert run["steps"][0]["path"] == path
    owner, holder = accountable(database, a, 1), reviewer_user(database, a)
    link = linked(http, a, owner, holder.user_id)["id"]
    _as(http, holder)
    assert refused(decide(http, run, 1, note_ar=NOTE)) == "not_the_accountable"
    wrong = {"accountable_position_id": str(uuid.uuid4()), "note_ar": NOTE}
    assert refused(decide(http, run, 1, **wrong)) == "not_the_accountable"
    for note in ({}, {"note_ar": "موافق"}):
        response = decide(http, run, 1, accountable_position_id=owner, **note)
        assert refused(response) == "reference_missing"
    assert effective(database, a, doc) == {}
    shown = ok(decide(http, run, 1, accountable_position_id=owner, note_ar=NOTE))
    decision = shown["steps"][0]["decision"]
    assert (decision["accountable_position_id"], decision["accountable_link_id"]) == (owner, link)
    assert effective(database, a, doc) == {1: path}
    [event] = audits(database, a, "zb.decision_approved")
    assert event["details"]["accountable_link_id"] == link


def test_nobody_approves_in_the_name_of_the_accountable(http, ready, database):
    """بلا ربط يثبت أنه صاحب A يوم القرار لا اعتماد: لا لمراجع آخر، ولا لربط معلق أو منتهٍ أو لاحق
    أو على وظيفة أخرى. والرفض مفتوح لأي مراجع."""
    a, _, _ = ready
    doc, run = sop_run(http, a, pattern="WP-11")
    owner, holder = accountable(database, a, 1), reviewer_user(database, a)
    body = {"accountable_position_id": owner, "note_ar": NOTE}

    def attempt(who):
        _as(http, who)
        response = decide(http, run, 1, **body)
        return refused(response), response.json()["detail"]["message"]

    code, message = attempt(holder)
    assert code == "accountable_vacant" and "شاغرة" in message
    today, day = T0.date(), timedelta(days=1)
    other = next(p for p in positions(database, a) if p != owner)
    linked(http, a, other, holder.user_id)
    linked(http, a, owner, holder.user_id, ends=str(today - day))
    linked(http, a, owner, holder.user_id, starts=str(today + day))
    waiting = ok(propose(http, a, owner, holder.user_id, str(today), str(today)), 201)
    assert attempt(holder)[0] == "accountable_vacant"
    ok(verdict(http, a, waiting["id"]))
    code, message = attempt(person(a, Role.REVIEWER))
    assert code == "not_the_holder" and "لصاحب A نفسه" in message
    assert effective(database, a, doc) == {}
    _as(http, holder)
    ok(decide(http, run, 1, **body))  # ربط يوم القرار وحده
    assert effective(database, a, doc) == {1: "eliminate"}
    failed = {e["details"]["code"] for e in audits(database, a, "zb.write_rejected")}
    assert failed == {"accountable_vacant", "not_the_holder"}


def test_the_holder_still_needs_the_role_and_another_person_to_triage(http, ready, database):
    a, _, _ = ready
    doc, run = sop_run(http, a, pattern="WP-11")
    owner, holder = accountable(database, a, 1), reviewer_user(database, a)
    linked(http, a, owner, holder.user_id)
    body = {"accountable_position_id": owner, "note_ar": NOTE}
    for role in (None, Role.SYSTEM_ADMIN, Role.CRITERION_OWNER, Role.EVIDENCE_CONTRIBUTOR):
        grants = frozenset() if role is None else frozenset({Grant(role)})
        _as(http, Subject(holder.user_id, a.id, grants))
        assert decide(http, run, 1, **body).status_code == 403
    _as(http, Subject(holder.user_id, a.id, frozenset({Grant(Role.EVIDENCE_CONTRIBUTOR)})))
    steps = {"version": doc["version"], "steps": [{"step_no": 1, **t.facts(pattern="WP-11")}]}
    mine = ok(http.post(f"/zb/procedures/{doc['id']}/triage", json=steps))
    _as(http, holder)
    assert decide(http, mine, 1, **body).status_code == 403  # فرز نفسه


def test_the_database_refuses_an_approval_by_anyone_else(http, ready, database):
    a, _, _ = ready
    _, run = sop_run(http, a, pattern="WP-11")
    owner, holder = accountable(database, a, 1), reviewer_user(database, a)
    link = linked(http, a, owner, holder.user_id)["id"]
    decision = run["steps"][0]["decision"]["id"]
    other = next(p for p in positions(database, a) if p != owner)
    good = {"by": holder.user_id, "at": T0, "position": owner, "link": link, "id": decision}
    sql = (
        "UPDATE zero_bureaucracy.triage_decisions SET status = 'approved', decided_by = %(by)s,"
        " decided_at = %(at)s, accountable_position_id = %(position)s,"
        " accountable_link_id = %(link)s, note_ar = 'مرجع' WHERE id = %(id)s"
    )
    with database.owner_conn() as conn:
        for change in ({"by": uuid.uuid4()}, {"link": None}, {"position": other},
                       {"at": T0.replace(year=2025)}):  # fmt: skip
            with pytest.raises(psycopg.errors.CheckViolation), tenant_scope(conn, a.id):
                conn.execute(sql, {**good, **change})
        with tenant_scope(conn, a.id):
            assert conn.execute(sql, good).rowcount == 1


def test_without_a_current_accountable_nothing_is_eliminated(http, ready, database):
    a, _, doc = ready
    run = triage(http, a, doc)  # إجراء بلا دليل
    _as(http, person(a, Role.REVIEWER))
    for no in (1, 2):
        assert refused(decide(http, run, no, note_ar=NOTE)) == "accountable_missing"
    ok(decide(http, run, 1, "reject", note_ar="لا صاحب A"))
    _, run = sop_run(http, a, pattern="WP-11")
    owner, holder = accountable(database, a, 1), reviewer_user(database, a)
    linked(http, a, owner, holder.user_id)
    body = {"accountable_position_id": owner, "note_ar": NOTE}
    rows = [list(r) for r in o.duty_rows()["خطوات الإجراءات"]]
    rows[1][2] = "اسم آخر للخطوة"
    _as(http, a.admin())
    assert post(http, o.org_xlsx({**o.full_rows(), "خطوات الإجراءات": rows})).status_code == 200
    _as(http, holder)
    assert refused(decide(http, run, 1, **body)) == "accountable_missing"


# --- ما لا يُفرز ---


def test_only_the_latest_frozen_baseline_is_triaged(http, ready):
    a, _, doc = ready
    _as(http, person(a, Role.CRITERION_OWNER))
    draft = save(http, z.form("PR-1"))
    assert triage(http, a, draft, [], 409)["detail"]["code"] == "not_the_baseline"
    _as(http, person(a, Role.CRITERION_OWNER))
    save(http, t.eight_paths())  # مسودة نسخة ثانية لا تمنع فرز المجمّدة
    run = triage(http, a, doc)
    assert run["baseline_version"] == 1
    assert triage(http, a, {**doc, "version": 2}, [], 409)["detail"]["code"] == "not_the_baseline"
    newer = frozen(http, a, t.eight_paths())
    _as(http, person(a, Role.REVIEWER))
    assert refused(decide(http, run, 3)) == "superseded"
    assert triage(http, a, newer)["baseline_version"] == 2


def test_missing_inputs_are_shown_and_make_no_decision(http, ready):
    a, _, _ = ready
    doc = frozen(http, a, z.form("PR-1"))
    run = triage(http, a, doc, [])
    first, second = run["steps"]
    assert (first["outcome"], first["path"], first["decision"]) == ("missing", None, None)
    assert first["blocked_at"] == "eliminate" and first["ladder"][0]["missing"]
    assert second["path"] == "eliminate"  # موافقة بلا قرار محصورة في خط الأساس تكفي وحدها
    assert run["measures"]["fired_patterns"]["value"] is None
    assert run["effort"]["staff_professionalism"] == {"value": None, "missing_steps": [1, 2]}
    found = {p["code"]: p["state"] for p in first["patterns"]}
    assert (found["WP-01"], found["WP-02"]) == ("fired", "clear")


@pytest.mark.parametrize(
    ("steps", "field"),
    [
        ("x", "steps"),
        ([5], "steps[0].step_no"),
        ([{"step_no": 99}], "steps[0].step_no"),
        ([{"step_no": 1}, {"step_no": 1}], "steps[1].step_no"),
        ([{"step_no": 1, "score": 5}], "steps[0].score"),
        ([{"step_no": 1, "exception_rate": 2}], "steps[0].exception_rate"),
    ],
)
def test_a_bad_assessment_is_refused_with_its_place(http, ready, steps, field):
    a, _, doc = ready
    [error] = triage(http, a, doc, steps, 422)["detail"]["errors"]
    assert error["field"] == field


def test_a_run_above_the_engine_limit_is_refused(http, ready):
    a, _, doc = ready
    hub = v1_hub(EngineSettings(EngineLimits(max_input_bytes=10, max_seconds=5)))
    http.app.state.zb_triage = TriageService(50, hub)
    assert triage(http, a, doc, None, 409)["detail"]["code"] == "too_large"


# --- القواعد ---


def test_rules_are_versioned_and_approved_by_another_person(http, orgs, wired, database):  # noqa: F811
    a, _ = orgs
    seeded(http, a)
    doc = frozen(http, a, t.eight_paths())
    assert triage(http, a, doc, None, 409)["detail"]["code"] == "no_ruleset"
    editor = person(a, Role.SYSTEM_ADMIN)
    _as(http, editor)
    assert http.get("/zb/rulesets").status_code == 404
    draft = ok(http.post("/zb/rulesets", json={}))
    assert (draft["version"], draft["status"]) == (1, "draft")
    assert draft["content"]["path_order"] == list(PATHS)
    assert triage(http, a, doc, None, 409)["detail"]["code"] == "no_ruleset"  # مسودة لا تكفي
    _as(http, editor)
    bad = {**t.rules(), "path_order": list(PATHS[::-1])}
    body = {"content": bad, "base_sha256": draft["content_sha256"]}
    assert ok(http.post("/zb/rulesets", json=body), 422)["detail"]["errors"][0]["field"]
    assert refused(http.post("/zb/rulesets", json={})) == "draft_changed"
    changed = t.rules()
    changed["thresholds"]["agent_volume"] = {
        "value": 7000, "basis": "calibrated", "source_ar": "محضر معايرة"}  # fmt: skip
    body = {"content": changed, "base_sha256": draft["content_sha256"]}
    second = ok(http.post("/zb/rulesets", json=body))
    assert second["version"] == 1
    grants = frozenset({Grant(Role.REVIEWER, Scope(ScopeKind.TENANT))})
    _as(http, Subject(editor.user_id, a.id, grants))
    assert http.post("/zb/rulesets/approve", json=second).status_code == 403
    _as(http, person(a, Role.REVIEWER))
    assert refused(http.post("/zb/rulesets/approve", json=draft)) == "draft_changed"
    assert ok(http.post("/zb/rulesets/approve", json=second))["status"] == "approved"
    assert refused(http.post("/zb/rulesets/approve", json=second)) == "draft_changed"
    assert triage(http, a, doc)["steps"][7]["path"] is None  # 6000 دون الحد المعاير
    assert rules(http, a)["version"] == 2
    assert ok(http.get("/zb/rulesets", params={"version": 1}))["content"] == second["content"]
    assert http.get("/zb/rulesets", params={"version": 9}).status_code == 404


# --- الترتيب ---


def test_the_portfolio_ranks_current_triages_only(http, ready):
    a, _, doc = ready
    _as(http, a.admin())
    assert http.get("/zb/portfolio").status_code == 404
    triage(http, a, doc)
    for code, volume in (("PR-2", 100), ("PR-3", 200)):
        body = z.form(code, steps=[t.counted(1)], annual_volume=z.measured(volume))
        triage(http, a, frozen(http, a, body), [{"step_no": 1, **t.facts()}])
    frozen(http, a, t.eight_paths("PR-9"))  # لم يُفرز
    _as(http, a.admin())
    ranked = ok(http.post("/zb/portfolio"))
    assert [r["id"] for r in ranked["ranking"]] == ["PR-8", "PR-3", "PR-2"]
    assert [u["id"] for u in ranked["unranked"]] == ["PR-9"]
    assert ranked["unset_criteria"] == ["digital_readiness", "regulatory_dependency", "risk"]
    assert not ranked["few_alternatives"]
    assert ok(http.get("/zb/portfolio")) == ranked
    frozen(http, a, z.form("PR-2", steps=[t.counted(1)], annual_volume=z.measured(9)))
    _as(http, a.admin())
    second = ok(http.post("/zb/portfolio"))  # فرز PR-2 على خط أساس أقدم
    assert (second["ranking_no"], second["few_alternatives"]) == (2, True)
    assert [u["id"] for u in second["unranked"]] == ["PR-2", "PR-9"]
    rules(http, a)
    _as(http, a.admin())
    assert ok(http.post("/zb/portfolio"))["ranking"] == []  # قواعد أحدث من كل فرز


# --- الصلاحيات والعزل والرخصة ---


@pytest.mark.parametrize(("role", "scope"), list(itertools.product(ROLES, SCOPES)))
def test_permission_matrix(http, ready, role, scope):
    a, units, doc = ready
    run = triage(http, a, doc)
    _as(http, person(a, role, scope, units))
    path = f"/zb/procedures/{doc['id']}/triage"
    covers = role is not None and scope in ("tenant", "department")
    whole = role is not None and scope == "tenant"
    reviewer = role is Role.REVIEWER

    def expect(response, allowed, status=200):
        assert response.status_code == (status if allowed else 403)

    expect(http.get(path), covers)
    expect(decide(http, run, 3), covers and reviewer)
    expect(decide(http, run, 4, "reject", note_ar="سبب"), covers and reviewer)
    expect(http.post(path, json=t.assessment()), covers and role in WRITERS)
    expect(http.get("/zb/rulesets"), whole)
    expect(http.post("/zb/rulesets", json={}),
           whole and role in (Role.SYSTEM_ADMIN, Role.CRITERION_OWNER), 409)  # fmt: skip
    expect(http.post("/zb/rulesets/approve", json={}), whole and reviewer, 409)
    expect(http.post("/zb/portfolio"), whole and role in WRITERS)
    expect(http.get("/zb/portfolio"), whole, 200 if role in WRITERS else 404)
    expect(http.post(f"/zb/decisions/{uuid.uuid4()}/approve", json={}), whole and reviewer, 404)


def test_another_tenant_sees_no_triage(http, ready, orgs, database):  # noqa: F811
    a, _, doc = ready
    b = orgs[1]
    run = triage(http, a, doc)
    _as(http, b.admin())
    assert http.get(f"/zb/procedures/{doc['id']}/triage").status_code == 404
    assert http.get("/zb/rulesets").status_code == 404
    assert http.post(f"/zb/procedures/{doc['id']}/triage", json=t.assessment()).status_code == 404
    _as(http, person(b, Role.REVIEWER))
    assert decide(http, run, 3).status_code == 404
    assert effective(database, b, doc) == {}
    with database.app_conn() as conn, tenant_scope(conn, b.id):
        for table in ("rulesets", "triage_runs", "triage_decisions", "portfolio_rankings"):
            [count] = conn.execute(f"SELECT count(*) FROM zero_bureaucracy.{table}").fetchone()  # noqa: S608
            assert count == 0


def test_an_expired_licence_reads_only(http, ready):
    a, _, doc = ready
    run = triage(http, a, doc)
    http.app.state.licensing.state = LicenseState.EXPIRED
    assert http.get(f"/zb/procedures/{doc['id']}/triage").status_code == 200
    body = t.assessment()
    assert http.post(f"/zb/procedures/{doc['id']}/triage", json=body).status_code == 403
    _as(http, person(a, Role.REVIEWER))
    assert decide(http, run, 3).status_code == 403


# --- القاعدة نفسها ---


def test_the_database_keeps_the_decisions(http, ready, database):
    a, _, doc = ready
    run = triage(http, a, doc)
    _as(http, person(a, Role.REVIEWER))
    ok(decide(http, run, 3))
    _as(http, a.admin())
    ok(http.post("/zb/portfolio"))
    free = ", decided_by = gen_random_uuid(), decided_at = now()"
    taken = "UPDATE zero_bureaucracy.triage_decisions SET "
    refusals = [
        taken + "status = 'rejected', note_ar = 'س' WHERE step_no = 3",
        taken + "path = 'merge' WHERE step_no = 4",
        taken + "status = 'approved'" + free + " WHERE step_no = 1",  # حذف بلا صاحب A
        taken + "status = 'rejected'" + free + " WHERE step_no = 4",  # رفض بلا سبب
        taken + "status = 'approved', decided_at = now(), decided_by = (SELECT run_by"  # noqa: S608
        " FROM zero_bureaucracy.triage_runs LIMIT 1) WHERE step_no = 4",
        "DELETE FROM zero_bureaucracy.triage_decisions",
        "UPDATE zero_bureaucracy.triage_runs SET run_no = 9",
        "DELETE FROM zero_bureaucracy.portfolio_rankings",
        "UPDATE zero_bureaucracy.rulesets SET content = '{}'",
        "DELETE FROM zero_bureaucracy.rulesets",
        "INSERT INTO zero_bureaucracy.triage_decisions (tenant_id, id, run_id, step_no, path,"
        " status, decided_by, decided_at) SELECT tenant_id, gen_random_uuid(), id, 50, 'simplify',"
        " 'approved', gen_random_uuid(), now() FROM zero_bureaucracy.triage_runs",
        "INSERT INTO zero_bureaucracy.triage_runs SELECT tenant_id, gen_random_uuid(),"
        " procedure_id, version_id, gen_random_uuid(), decision_record_id, measures, 2, run_by,"
        " run_at FROM zero_bureaucracy.triage_runs",
        "TRUNCATE zero_bureaucracy.portfolio_rankings",
    ]
    with database.owner_conn() as conn:
        for statement in refusals:
            with pytest.raises(psycopg.errors.CheckViolation), tenant_scope(conn, a.id):
                conn.execute(statement)


def test_a_draft_ruleset_keeps_its_editors_and_its_approver_apart(
    http, orgs, wired, database  # noqa: F811
):  # fmt: skip
    a, _ = orgs
    _as(http, a.admin())
    ok(http.post("/zb/rulesets", json={}))
    rows = "UPDATE zero_bureaucracy.rulesets SET "
    with database.owner_conn() as conn:
        for change in (
            "editors = ARRAY[gen_random_uuid()]",
            "version = 5",
            "status = 'approved', approved_by = editors[1], approved_at = now()",
            "status = 'approved', approved_by = gen_random_uuid(), approved_at = now(),"
            " content_sha256 = repeat('0', 64)",
        ):
            with pytest.raises(psycopg.errors.CheckViolation), tenant_scope(conn, a.id):
                conn.execute(rows + change)


# --- التدقيق والعقد والخدمة ---


def test_every_decision_and_refusal_is_audited_without_text(http, ready, database):
    a, _, doc = ready
    run = triage(http, a, doc)
    _as(http, person(a, Role.REVIEWER))
    ok(decide(http, run, 3, note_ar=NOTE))
    ok(decide(http, run, 4, "reject", note_ar="سبب سري"))
    refused(decide(http, run, 1, note_ar=NOTE))
    _as(http, a.admin())
    ok(http.post("/zb/portfolio"))
    [triaged] = audits(database, a, "zb.triaged")
    assert triaged["details"] == {
        "version": 1, "ruleset_version": 1, "decision_record_id": run["decision_record_id"],
        "steps": 8, "proposed": 8, "missing": 0}  # fmt: skip
    [approved] = audits(database, a, "zb.decision_approved")
    assert (approved["details"]["path"], approved["details"]["step_no"]) == ("simplify", 3)
    [rejected] = audits(database, a, "zb.decision_rejected")
    [ranked] = audits(database, a, "zb.portfolio_ranked")
    assert ranked["details"]["ranked"] == 1
    assert len(audits(database, a, "zb.ruleset_saved")) == 1
    assert len(audits(database, a, "zb.ruleset_approved")) == 1
    failed = [e["details"] for e in audits(database, a, "zb.write_rejected")]
    assert {"operation": "decision_approve", "code": "accountable_missing", "errors": 0} in failed
    text = json.dumps([triaged, approved, rejected, ranked, failed], ensure_ascii=False)
    assert NOTE not in text and "سبب سري" not in text and t.REFERENCE not in text


def test_before_the_link_contract_nothing_is_eliminated(
    http, orgs, without_link_contracts, database  # noqa: F811
):  # fmt: skip
    """قبل ضم 1.41.0: لا ربط، فالحذف مرفوض، وبقية المسارات كما هي."""
    a, _ = orgs
    seeded(http, a)
    rules(http, a)
    doc = frozen(http, a, t.eight_paths())
    other = triage(http, a, doc)
    _, run = sop_run(http, a, pattern="WP-11")
    body = {"accountable_position_id": accountable(database, a, 1), "note_ar": NOTE}
    _as(http, person(a, Role.REVIEWER))
    assert refused(decide(http, run, 1, **body)) == "accountable_vacant"
    ok(decide(http, other, 3))


def test_nothing_is_triaged_before_the_contract_and_the_baseline_works(
    http, orgs, without_triage_contracts, database  # noqa: F811
):  # fmt: skip
    a, _ = orgs
    seeded(http, a)
    doc = frozen(http, a, z.form())
    assert "performer" not in doc["steps"][0]
    named = z.form("PR-2", steps=[z.step(1, performer="customer")])
    assert save(http, named, 403)  # المراجع لا يحصر
    _as(http, a.admin())
    assert save(http, named, 409)["detail"]["code"] == "contract_pending"
    path = f"/zb/procedures/{doc['id']}/triage"
    for response in (http.post(path, json={}), http.get(path), http.get("/zb/rulesets"),
                     http.post("/zb/rulesets", json={}), http.post("/zb/portfolio"),
                     http.get("/zb/portfolio")):  # fmt: skip
        assert refused(response) == "contract_pending"
    _as(http, person(a, Role.REVIEWER))
    assert refused(http.post("/zb/rulesets/approve", json={})) == "contract_pending"
    decision = http.post(f"/zb/decisions/{uuid.uuid4()}/approve", json={})
    assert refused(decision) == "contract_pending"
    with database.app_scope(a.id) as conn:
        [count] = conn.execute("SELECT count(*) FROM zero_bureaucracy.rulesets").fetchone()
    assert count == 0


def test_without_a_service_the_answer_is_503(http, orgs):  # noqa: F811
    http.app.state.zb_triage = None
    _as(http, orgs[0].admin())
    assert http.get("/zb/portfolio").status_code == 503


# --- صندوق الاعتماد (T-211-cont) ---


def test_pending_paths_wait_with_what_stops_their_approval(http, ready, database, orgs):  # noqa: F811
    a, _, doc = ready
    service = http.app.state.zb_triage
    runner = Subject(uuid.uuid4(), a.id, frozenset(
        {Grant(Role.EVIDENCE_CONTRIBUTOR), Grant(Role.REVIEWER)}))  # fmt: skip
    _as(http, runner)
    run = ok(http.post(f"/zb/procedures/{doc['id']}/triage", json=t.assessment(doc["version"])))
    pending = {s["decision"]["id"]: s for s in run["steps"] if s["decision"]}
    assert ids(waiting(database, service, runner, "decisions")) == (set(), len(pending))
    assert waiting(database, service, person(orgs[1], Role.REVIEWER), "decisions") == ([], 0)
    assert waiting(database, service, person(a, Role.EVIDENCE_CONTRIBUTOR), "decisions") == ([], 0)
    reviewer = person(a, Role.REVIEWER)
    [items, _] = waiting(database, service, reviewer, "decisions")
    assert {i["id"]: i["path"] for i in items} == {
        k: s["decision"]["path"] for k, s in pending.items()}  # fmt: skip
    for item in items:  # بلا دليل إجراء لا صاحب A، فالحذف والدمج ممنوعان الآن
        removes = item["path"] in ("eliminate", "merge")
        assert (
            (item["approval_blocked_ar"] is not None)
            == removes
            == (item["reference_chars"] is not None)
        )
    done = next(i for i in items if i["reference_chars"] is None)
    _as(http, reviewer)
    ok(http.post(f"/zb/decisions/{done['id']}/approve", json={"path": done["path"]}))
    found, _ = ids(waiting(database, service, reviewer, "decisions"))
    assert found == set(pending) - {done["id"]}


def test_the_holder_gets_the_position_to_send(http, ready, database):
    a, *_ = ready
    service, holder = http.app.state.zb_triage, reviewer_user(database, a)
    sop_run(http, a, pattern="WP-11")
    [items, _] = waiting(database, service, holder, "decisions")
    [item] = [i for i in items if i["reference_chars"]]
    owner = accountable(database, a, 1)
    assert item["accountable_position_id"] == owner and "شاغرة" in item["approval_blocked_ar"]
    linked(http, a, owner, holder.user_id)
    [items, _] = waiting(database, service, holder, "decisions")
    [item] = [i for i in items if i["reference_chars"]]
    assert item["approval_blocked_ar"] is None
    [items, _] = waiting(database, service, person(a, Role.REVIEWER), "decisions")
    assert next(i for i in items if i["reference_chars"])["approval_blocked_ar"]
    _as(http, holder)
    body = {"path": item["path"], "note_ar": NOTE, "accountable_position_id": owner}
    ok(http.post(f"/zb/decisions/{item['id']}/approve", json=body))


def test_a_newer_baseline_or_draft_rules_change_what_waits(http, ready, database):
    a, _, doc = ready
    service, reviewer = http.app.state.zb_triage, person(a, Role.REVIEWER)
    triage(http, a, doc)
    assert waiting(database, service, reviewer, "decisions")[0]
    frozen(http, a, t.eight_paths())
    assert waiting(database, service, reviewer, "decisions") == ([], 0)  # فُرز على خط أساس أقدم
    both = Subject(uuid.uuid4(), a.id, frozenset(
        {Grant(Role.SYSTEM_ADMIN), Grant(Role.REVIEWER)}))  # fmt: skip
    _as(http, both)
    now = http.get("/zb/rulesets").json()
    draft = ok(http.post("/zb/rulesets", json={"content": now["content"],
                                              "base_sha256": now["content_sha256"]}))  # fmt: skip
    assert ids(waiting(database, service, both, "rulesets")) == (set(), 1)
    [[item], _] = waiting(database, service, reviewer, "rulesets")
    assert item["title_ar"].endswith(str(draft["version"]))


def test_the_inbox_reads_do_not_grow_with_the_procedures(http, ready, database, monkeypatch):
    """قراءة إجراء إجراء جعلت الصندوق يطول بعدد الإجراءات (Q-351 البند 6)."""
    a, _, doc = ready
    service, reviewer = http.app.state.zb_triage, person(a, Role.REVIEWER)
    triage(http, a, doc)
    real, asked = psycopg.Connection.execute, []

    def counted():
        asked.clear()
        with monkeypatch.context() as m:
            m.setattr(
                psycopg.Connection,
                "execute",
                lambda self, *x, **k: (asked.append(x[0]), real(self, *x, **k))[1],
            )
            _, total = waiting(database, service, reviewer, "decisions")
        return total, len(asked)

    one, before = counted()
    for n in range(3):
        more = frozen(http, a, t.eight_paths(f"PR-MORE-{n}"))
        triage(http, a, more)
    many, after = counted()
    assert (many, after) == (one * 4, before)
