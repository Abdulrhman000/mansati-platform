# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-204 على PostgreSQL حقيقي: مسار تحويل معتمد ← مسودة وكيل في المصنع بمصدر كل حقل، ونواقصها،
وقِدمها، وطريقها الوحيد إلى النشر عبر فحوص المصنع وموافقاته
(C25 الخطوة 4، C22؛ DS-04.R003، DS-04.R006، DS-03.R001، DS-09.R001)."""

from __future__ import annotations

import itertools
import uuid
from dataclasses import replace

import psycopg
import pytest

from app.policy.api import Grant, Role, Subject
from app.shared.contracts import validate
from app.shared.tenancy import tenant_scope
from tests import zb_samples as z
from tests import zb_triage_samples as t
from tests.integration.test_organization_api_pg import _as
from tests.integration.test_organization_api_pg import http as org_http  # noqa: F401
from tests.integration.test_organization_pg import T0
from tests.integration.test_position_holders_pg import end, linked, positions, user
from tests.integration.test_studio_pg import make
from tests.integration.test_zb_baseline_pg import (  # noqa: F401
    ROLES,
    SCOPES,
    audits,
    frozen,
    orgs,
    person,
    seeded,
)
from tests.integration.test_zb_baseline_pg import http as zb_http  # noqa: F401
from tests.integration.test_zb_triage_pg import (  # noqa: F401
    accountable,
    decide,
    http,
    ok,
    refused,
    rules,
    triage,
)
from tests.proposed_contracts import (  # noqa: F401
    link_contracts,
    spec_contracts,
    without_spec_contracts,
    zb_contracts,
)

HANDOFF = t.BY_PATH["agentic_handoff"]
SKILLS = ["excellence.evidence_coverage", "excellence.gap_detection"]
WRITTEN = {"outputs": ["قائمة طلبات مصنفة"], "success_indicators": ["زمن التصنيف"],
           "skills": SKILLS}  # fmt: skip
COUNTED = {
    "data_fields": [{"name_ar": "رقم الطلب", "source_ar": "النظام"}],
    "approvals": [{"approver_ar": "مدير القسم", "decides": True}],
}  # fmt: skip


def sop_doc(**step):
    fields = {**COUNTED, "title_ar": None, **step}
    return {"code": "SOP-1", "steps": [t.counted(1, **fields)], "annual_volume": z.measured(6000)}


def triaged(http, org, body=None, approve=True, **facts):
    """إجراء مجمّد فُرزت خطوته تحويلاً لوكيل. يعيد الإجراء والفرز ومعرّف القرار."""
    doc = frozen(http, org, body or sop_doc())
    run = triage(http, org, doc, [{"step_no": 1, **HANDOFF, **facts}])
    decision = run["steps"][0]["decision"]
    assert decision["path"] == "agentic_handoff"
    if approve:
        _as(http, person(org, Role.REVIEWER))
        ok(decide(http, run, 1))
    return doc, run, decision["id"]


def create(http, decision, status=201, domain="excellence"):
    body = {"source": "agent_spec", "decision_id": decision, "domain": domain}
    return ok(http.post("/studio/builds", json=body), status)


def edit(http, build, status=200, **body):
    return ok(http.patch(f"/studio/builds/{build}", json=body), status)


def step(http, build, name, status=200, **body):
    return ok(http.post(f"/studio/builds/{build}/{name}", json=body or None), status)


def states(view):
    return {k: f["state"] for k, f in view["spec"]["fields"].items()}


def texts(view, key):
    return [i["text_ar"] for i in view["spec"]["fields"][key]["items"]]


@pytest.fixture
def world(http, orgs, spec_contracts, database, tmp_path):
    """هيكل وقواعد معتمدة، ومصنع، ومصمم؛ ووظيفة A للخطوة والوظيفة التي فوقها."""
    a, _ = orgs
    http.app.state.studio = make(database, a, tmp_path, clock=lambda: T0)
    units = seeded(http, a)
    rules(http, a)
    held = accountable(database, a, 1)
    with database.app_scope(a.id) as conn:
        [above] = conn.execute("SELECT reports_to_id FROM organization.positions WHERE id = %s",
                               (held,)).fetchone()  # fmt: skip
    assert above is not None and held in positions(database, a)
    designer = Subject(user(database, a), a.id, frozenset({Grant(Role.CRITERION_OWNER)}))
    return a, units, held, str(above), designer


def staffed(http, database, world):
    a, _, held, above, _ = world
    who = (user(database, a), user(database, a))
    links = [linked(http, a, p, u) for p, u in zip((held, above), who, strict=True)]
    return who, links


def ready_draft(http, database, world):
    """مسودة مكتملة بشاغلين معتمدين."""
    who, links = staffed(http, database, world)
    doc, _, decision = triaged(http, world[0])
    _as(http, world[4])
    build = create(http, decision)["id"]
    view = edit(http, build, spec=WRITTEN, adopt_recommended=True)
    assert view["spec"]["missing"] == []
    return build, who, links, doc


def checked(http, world, build):
    _as(http, world[4])
    view = step(http, build, "dry-run")
    choices = dict.fromkeys(view["dry_run"]["unresolved"], "review")
    edit(http, build, decisions=choices)
    return step(http, build, "dry-run")


# --- من الفرز إلى النشر، بفحوص المصنع وموافقاته وحدها ---


def test_an_approved_handoff_becomes_a_draft_and_only_the_factory_deploys_it(http, world, database):
    a, _, held, above, designer = world
    (supervisor, _), links = staffed(http, database, world)
    doc, run, decision = triaged(http, a)
    _as(http, designer)
    view = create(http, decision)
    validate("agent-team-plan", view)
    spec, build = view["spec"], view["id"]
    assert (view["source"], view["status"], view["members"]) == ("agent_spec", "draft", [])
    assert (spec["decision_id"], spec["decision_record_id"]) == (
        decision, run["decision_record_id"])  # fmt: skip
    assert (spec["procedure_id"], spec["baseline_version"], spec["step_no"]) == (doc["id"], 1, 1)
    assert view["charter"]["goal_ar"] == "استلام الطلب"  # اسم الخطوة حرفياً
    assert states(view) == {
        "goal": "recorded", "scope": "recorded", "inputs": "recorded", "outputs": "missing",
        "success_indicators": "missing", "skills": "missing", "unit": "recorded",
        "decision_limits": "recorded", "supervisor": "recorded", "escalation": "recorded",
    }  # fmt: skip
    assert spec["missing"] == ["outputs", "success_indicators", "skills"]
    assert texts(view, "inputs") == ["بيان: رقم الطلب"]
    assert texts(view, "decision_limits") == ["القرار في هذه الخطوة لـ: مدير القسم",
                                              "القرار قابل للرجوع"]  # fmt: skip
    fields = spec["fields"]
    assert all(bool(f["sources"]) is (f["state"] == "recorded") for f in fields.values())
    for key, position, link in zip(("supervisor", "escalation"), (held, above), links, strict=True):
        assert fields[key]["position"] == {"id": position, "link_id": link["id"]}
    assert fields["decision_limits"]["sources"][1] == {
        "kind": "decision_record", "ref": run["decision_record_id"]}  # fmt: skip
    refusal = step(http, build, "dry-run", 422)["detail"]
    assert refusal["code"] == "spec_incomplete" and refusal["missing"] == spec["missing"]
    view = edit(http, build, spec=WRITTEN, adopt_recommended=True)
    [member] = view["members"]
    assert member["supervisor_user_id"] == str(supervisor) and member["skills"] == SKILLS
    assert member["invocation_reason"]["code"] == "approved_handoff"
    assert member["references"] == [] and member["unit"]["code"] == "S1.D1.C1"
    written = view["spec"]["fields"]["outputs"]
    assert (written["state"], written["entered_by"]) == ("entered", str(designer.user_id))
    assert written["sources"] == [] and written["items"][0]["basis"] == "entered"
    assert checked(http, world, build)["charter"]["tools"] == []
    step(http, build, "submit")
    _as(http, a.admin())
    assert step(http, build, "deploy", 409)["detail"]["code"] == "not_approved"
    _as(http, Subject(supervisor, a.id, frozenset({Grant(Role.REVIEWER)})))
    step(http, build, "supervisor-decision", decision="approved")
    _as(http, a.admin())
    step(http, build, "management-decision", decision="approved")
    view = step(http, build, "deploy")
    assert (view["status"], view["spec"]["status"]) == ("deployed", "current")
    with database.app_scope(a.id) as conn:
        [row] = conn.execute("SELECT status, autonomy_level, execution_mode"
                             " FROM agents.agent_definitions").fetchall()  # fmt: skip
    assert row == ("deployed", "L0", "dry_run")
    [created] = audits(database, a, "studio.build_created")
    changes = audits(database, a, "studio.build_updated")
    assert created["details"]["decision_id"] == decision
    assert created["details"]["decision_record_id"] == run["decision_record_id"]
    assert created["details"]["missing"] == spec["missing"]
    assert changes[0]["details"]["spec_fields"] == sorted(WRITTEN)
    assert "استلام الطلب" not in str([created, changes]) and "قائمة طلبات" not in str(changes)
    triage(http, a, doc, [{"step_no": 1, **HANDOFF}])  # بعد النشر: يظهر القِدم ولا يُعاد النشر
    _as(http, designer)
    assert ok(http.get(f"/studio/builds/{build}"))["spec"]["status"] == "stale"


# --- من أي مسار ---


def test_only_a_path_that_is_approved_now_makes_a_draft(http, world, database):
    a, _, _, _, designer = world
    doc, run, decision = triaged(http, a, approve=False)
    _as(http, designer)
    assert create(http, decision, 409)["detail"]["code"] == "path_not_approved"
    _as(http, person(a, Role.REVIEWER))
    ok(decide(http, run, 1))
    newer = triage(http, a, doc, [{"step_no": 1, **HANDOFF}])
    _as(http, designer)
    assert create(http, decision, 409)["detail"]["code"] == "path_replaced"
    _as(http, person(a, Role.REVIEWER))
    ok(decide(http, newer, 1, "reject", note_ar="لا حاجة"))
    _as(http, designer)
    gone = newer["steps"][0]["decision"]["id"]
    assert create(http, gone, 409)["detail"]["code"] == "path_not_approved"
    assert create(http, str(uuid.uuid4()), 404)
    simple = frozen(http, a, z.form("PR-5", steps=[t.counted(1)], annual_volume=z.measured(6000)))
    other = triage(http, a, simple, [{"step_no": 1, **t.BY_PATH["simplify"]}])
    _as(http, person(a, Role.REVIEWER))
    ok(decide(http, other, 1))
    _as(http, designer)
    wrong = other["steps"][0]["decision"]["id"]
    assert create(http, wrong, 409)["detail"]["code"] == "not_a_handoff"
    assert ok(http.get("/studio/builds")) == []


def test_an_older_baseline_is_refused_with_its_reason(http, world):
    a, _, _, _, designer = world
    _, _, decision = triaged(http, a)
    frozen(http, a, sop_doc(performer="customer"))
    _as(http, designer)
    detail = create(http, decision, 409)["detail"]
    assert detail["code"] == "baseline_superseded" and "أقدم من آخر خط أساس" in detail["message"]


def test_one_draft_per_decision(http, world):
    _, _, decision = triaged(http, world[0])
    _as(http, world[4])
    create(http, decision)
    assert create(http, decision, 409)["detail"]["code"] == "spec_exists"


# --- لا تخمين ---


def test_a_field_without_a_recorded_source_stays_empty(http, world):
    a, designer = world[0], world[4]
    uncounted = {k: v for k, v in t.counted(1).items() if k != "data_fields"}
    body = z.form("PR-9", steps=[uncounted], annual_volume=z.measured(6000))
    _, _, decision = triaged(http, a, body)
    _as(http, designer)
    view = create(http, decision)
    assert view["spec"]["missing"] == ["inputs", "outputs", "success_indicators", "skills",
                                       "decision_limits", "supervisor", "escalation"]  # fmt: skip
    assert texts(view, "inputs") == []  # البيانات لم تُحصر
    assert texts(view, "decision_limits") == ["القرار قابل للرجوع"]
    assert view["spec"]["fields"]["supervisor"] == {
        "title_ar": "المشرف البشري", "state": "missing", "items": [], "sources": [],
        "position": None, "entered_by": None, "entered_at": None,
    }  # fmt: skip
    build = view["id"]
    view = edit(http, build, spec={"inputs": ["بيان: تاريخ الطلب"]})
    assert states(view)["inputs"] == "entered"
    assert [i["basis"] for i in view["spec"]["fields"]["inputs"]["items"]] == ["entered"]
    assert states(edit(http, build, spec={"inputs": []}))["inputs"] == "missing"


def test_recorded_fields_positions_and_tools_are_not_written_by_hand(http, world, database):
    build, *_ = ready_draft(http, database, world)
    detail = edit(http, build, 422, spec={"decision_limits": ["بلا حد"]})["detail"]
    assert (detail["code"], detail["fields"]) == ("spec_field_recorded", ["decision_limits"])
    for spec in ({"supervisor": ["أنا"]}, {"goal": ["هدف"]}, {"tools": ["library.search"]}):
        edit(http, build, 422, spec=spec)
    member = {"key": "specialist", "skills": SKILLS}
    assert edit(http, build, 422, members=[member])["detail"]["code"] == "spec_member"
    edit(http, build, spec={"skills": ["excellence.unknown_skill"]})
    assert step(http, build, "dry-run", 422)["detail"]["code"] == "unknown_skill"  # فحص المصنع نفسه
    made = ok(http.post(f"/studio/builds/{build}/proposal"), 409)
    assert made["detail"]["code"] == "spec_recorded_only"  # لا نموذج يكتبها
    extra = {"source": "agent_spec", "decision_id": str(uuid.uuid4()), "domain": "excellence"}
    for key in ("goal_ar", "supervisor_user_id", "tools", "allowed_tools"):
        ok(http.post("/studio/builds", json={**extra, key: "x"}), 422)
    goal = {"source": "goal", "goal_ar": "إعداد مسودة المعيار من أدلته المسجلة",
            "domain": "excellence", "supervisor_user_id": str(world[4].user_id)}  # fmt: skip
    plain = ok(http.post("/studio/builds", json=goal), 201)
    assert "spec" not in plain
    assert edit(http, plain["id"], 422, spec=WRITTEN)["detail"]["code"] == "not_a_spec"


def test_a_domain_without_a_team_makes_no_member(http, world, database):
    staffed(http, database, world)
    _, _, decision = triaged(http, world[0])
    _as(http, world[4])
    view = create(http, decision, domain="hr")
    view = edit(http, view["id"], spec=WRITTEN, adopt_recommended=True)
    assert view["members"] == [] and view["charter"]["domain"] == "hr"
    step(http, view["id"], "dry-run", 422)
    moved = edit(http, view["id"], spec={"domain": "excellence"})
    assert moved["charter"]["domain"] == "excellence" and len(moved["members"]) == 1


# --- المشرف ونقطة التصعيد ---


def test_a_vacant_position_is_shown_vacant_and_blocks(http, world, database):
    a, _, held, above, designer = world
    linked(http, a, held, user(database, a))
    _, _, decision = triaged(http, a)
    _as(http, designer)
    view = edit(http, create(http, decision)["id"], spec=WRITTEN, adopt_recommended=True)
    vacant = view["spec"]["fields"]["escalation"]
    assert (vacant["state"], vacant["position"]) == ("vacant", {"id": above, "link_id": None})
    assert vacant["items"] and view["spec"]["missing"] == ["escalation"]
    refusal = step(http, view["id"], "dry-run", 422)["detail"]
    assert refusal["code"] == "spec_incomplete" and "نقطة التصعيد" in refusal["message"]
    linked(http, a, above, user(database, a))
    _as(http, designer)
    shown = ok(http.get(f"/studio/builds/{view['id']}"))["spec"]
    assert shown["status"] == "stale"  # ما حُفظ لا يطابق الشاغل الآن
    assert [r["code"] for r in shown["stale_reasons"]] == ["positions_changed"]
    fresh = edit(http, view["id"])["spec"]
    assert (fresh["status"], fresh["missing"]) == ("current", [])


def test_a_supervisor_who_leaves_makes_the_draft_stale(http, world, database):
    a, _, held, _, designer = world
    build, _, links, _ = ready_draft(http, database, world)
    checked(http, world, build)
    made = ok(end(http, a, links[0]["id"], "2026-01-02"), 201)["endings"][0]["id"]
    _as(http, person(a, Role.SYSTEM_ADMIN))
    ok(http.post(f"/org/position-endings/{made}/decision", json={"decision": "approve"}))
    _as(http, designer)
    assert step(http, build, "submit", 409)["detail"]["code"] == "spec_stale"
    view = edit(http, build)
    assert view["spec"]["fields"]["supervisor"]["state"] == "vacant"
    assert view["members"] == [] and view["spec"]["missing"] == ["supervisor"]


# --- القِدم يوقف كل خطوة، في الخدمة وفي القاعدة ---


def replaced(http, org, doc):
    triage(http, org, doc, [{"step_no": 1, **HANDOFF}])


def newer_baseline(http, org, _doc):
    frozen(http, org, sop_doc(performer="customer"))


@pytest.mark.parametrize(
    ("change", "reason"), [(replaced, "path_replaced"), (newer_baseline, "baseline_superseded")]
)
def test_a_stale_draft_goes_no_further(http, world, database, change, reason):
    a, _, _, _, designer = world
    build, (supervisor, _), _, doc = ready_draft(http, database, world)
    checked(http, world, build)
    change(http, a, doc)
    _as(http, designer)
    shown = ok(http.get(f"/studio/builds/{build}"))["spec"]
    assert shown["status"] == "stale" and shown["stale_reasons"][0]["code"] == reason
    assert shown["stale_reasons"][0]["message_ar"]
    for name in ("submit", "dry-run"):
        detail = step(http, build, name, 409)["detail"]
        assert detail["code"] == "spec_stale" and detail["reasons"][0]["code"] == reason
    assert edit(http, build, 409, spec=WRITTEN)["detail"]["code"] == reason
    with pytest.raises(psycopg.errors.CheckViolation, match="no longer effective"):
        with database.app_scope(a.id) as conn:
            conn.execute(
                "UPDATE studio.builds SET status = 'submitted', revision = revision + 1,"
                " seal = repeat('a', 64), submitted_by = %s, submitted_at = %s WHERE id = %s",
                (designer.user_id, T0, build),
            )


def test_approvals_and_deployment_stop_when_the_path_is_replaced(http, world, database):
    a, _, _, _, designer = world
    build, (supervisor, _), _, doc = ready_draft(http, database, world)
    checked(http, world, build)
    step(http, build, "submit")
    watcher = Subject(supervisor, a.id, frozenset({Grant(Role.REVIEWER)}))
    _as(http, watcher)
    step(http, build, "supervisor-decision", decision="approved")
    replaced(http, a, doc)
    _as(http, a.admin())
    late = step(http, build, "management-decision", 409, decision="approved")
    assert late["detail"]["code"] == "spec_stale"
    with pytest.raises(psycopg.errors.CheckViolation, match="no longer effective"):
        with database.app_scope(a.id) as conn:
            conn.execute(
                "INSERT INTO studio.approvals SELECT * FROM jsonb_populate_record("
                "(SELECT p FROM studio.approvals p WHERE build_id = %s),"
                " jsonb_build_object('id', gen_random_uuid(), 'kind', 'management',"
                " 'decided_by', %s::text))",
                (build, a.admin().user_id),
            )
    view = step(http, build, "management-decision", decision="rejected", reason="استُبدل المسار")
    assert view["status"] == "rejected"  # الرفض مفتوح
    build, *_ = approved_then(http, world, database, doc)
    replaced(http, a, doc)
    _as(http, a.admin())
    assert step(http, build, "deploy", 409)["detail"]["code"] == "spec_stale"
    with database.app_scope(a.id) as conn:
        assert conn.execute("SELECT count(*) FROM agents.agent_definitions").fetchone() == (0,)


def approved_then(http, world, database, doc):
    """قرار جديد على الفرز الأحدث، ومسودته معتمدة إلى ما قبل النشر."""
    a, designer = world[0], world[4]
    _as(http, person(a, Role.REVIEWER))
    run = ok(http.get(f"/zb/procedures/{doc['id']}/triage"))
    ok(decide(http, run, 1))
    _as(http, designer)
    view = create(http, run["steps"][0]["decision"]["id"])
    view = edit(http, view["id"], spec=WRITTEN, adopt_recommended=True)
    build, supervisor = view["id"], uuid.UUID(view["members"][0]["supervisor_user_id"])
    checked(http, world, build)
    step(http, build, "submit")
    _as(http, Subject(supervisor, a.id, frozenset({Grant(Role.REVIEWER)})))
    step(http, build, "supervisor-decision", decision="approved")
    _as(http, a.admin())
    step(http, build, "management-decision", decision="approved")
    return build, supervisor


# --- الصلاحيات والعزل والعقد والقاعدة ---


@pytest.mark.parametrize(("role", "scope"), list(itertools.product(ROLES, SCOPES)))
def test_permission_matrix(http, world, database, role, scope):
    a, units, *_, designer = world
    _, _, decision = triaged(http, a)
    allowed = role in (Role.SYSTEM_ADMIN, Role.CRITERION_OWNER) and scope == "tenant"
    who = replace(person(a, role, scope, units), user_id=user(database, a))
    _as(http, who)
    made = http.post("/studio/builds", json={
        "source": "agent_spec", "decision_id": decision, "domain": "excellence"})  # fmt: skip
    assert made.status_code == (201 if allowed else 403), made.json()
    _as(http, designer)
    build = made.json()["id"] if allowed else create(http, decision)["id"]
    _as(http, who)
    changed = http.patch(f"/studio/builds/{build}", json={"spec": WRITTEN})
    assert changed.status_code == (200 if allowed else 403), changed.json()


def test_another_tenant_sees_nothing(http, world, orgs, database):
    a, b = orgs
    _, _, decision = triaged(http, a)
    _as(http, world[4])
    build = create(http, decision)["id"]
    _as(http, person(b, Role.CRITERION_OWNER))
    create(http, decision, 404)
    assert http.get(f"/studio/builds/{build}").status_code == 404
    assert http.patch(f"/studio/builds/{build}", json={"spec": WRITTEN}).status_code == 404
    with database.app_conn() as conn, tenant_scope(conn, b.id):
        assert conn.execute("SELECT count(*) FROM studio.agent_specs").fetchone() == (0,)


def test_the_database_links_a_draft_to_an_effective_handoff_once(http, world, database):
    a, _, _, _, designer = world
    doc, _, decision = triaged(http, a)
    _as(http, designer)
    build = create(http, decision)["id"]
    for change in ("UPDATE studio.agent_specs SET decision_id = gen_random_uuid()",
                   "DELETE FROM studio.agent_specs"):  # fmt: skip
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with database.app_scope(a.id) as conn:
                conn.execute(change)
    pending = triage(http, a, doc, [{"step_no": 1, **HANDOFF}])["steps"][0]["decision"]["id"]
    for target in (pending, decision):  # معلق، ثم مستبدل
        with pytest.raises(psycopg.errors.CheckViolation, match="effective handoff"):
            with database.app_scope(a.id) as conn:
                conn.execute("INSERT INTO studio.agent_specs (tenant_id, build_id, decision_id)"
                             " VALUES (%s, %s, %s)", (a.id, build, target))  # fmt: skip


def test_before_the_contract_nothing_is_written(http, world, database, without_spec_contracts):
    a, _, _, _, designer = world
    _, _, decision = triaged(http, a)
    _as(http, person(a, Role.REVIEWER))
    ok(http.post("/studio/builds", json={"source": "agent_spec", "decision_id": decision,
                                         "domain": "excellence"}), 403)  # fmt: skip
    _as(http, designer)
    assert create(http, decision, 409)["detail"]["code"] == "contract_pending"
    assert ok(http.get("/studio/builds")) == []
    assert audits(database, a, "studio.build_created") == []
