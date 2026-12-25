# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-211 على PostgreSQL حقيقي (C30؛ DS-08.R001، DS-08.R004 إلى DS-08.R007): جاهزية كل إطار من آخر
سجل، والخريطة بما يقرؤه القارئ وحده، و«ماذا لو» من المحرك نفسه بلا كتابة، والصلاحيات والعزل."""

from __future__ import annotations

import itertools
import uuid
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from app.agents.api import AgentRegistry, LoaderSettings, SkillCatalog
from app.audit.retention.awaiting import RetentionApprovals
from app.audit.siem.awaiting import SiemApprovals
from app.audit.tenant_exit.awaiting import TenantExitApprovals
from app.cockpit.api import CockpitService, Ports
from app.cockpit.inbox import KINDS
from app.engines.api import v1_hub
from app.main import create_app
from app.maturity.api import PolicyService, RndPolicyService
from app.measurement.api import LedgerService, RoiSettings
from app.organization.api import current_graph
from app.organization.holders import HolderService
from app.organization.knowledge import KnowledgeService, KnowledgeSettings
from app.policy.api import Grant, Role, Subject
from app.register.api import MatrixService
from app.zero_bureaucracy.api import TriageService
from tests.evidence_helpers import KEY, T0, person
from tests.integration.test_evidence_cont_pg import publish_next
from tests.integration.test_evidence_pg import approved, run, upload
from tests.integration.test_gap_engine_pg import (  # noqa: F401
    Licensing,
    _as,
    detect,
    owner,
    world,
)
from tests.integration.test_organization_pg import Gate
from tests.integration.test_organization_pg import service as org_service
from tests.proposed_contracts import proposed_gap  # noqa: F401

READERS = {Role.CRITERION_OWNER, Role.EVIDENCE_CONTRIBUTOR, Role.REVIEWER}
TABLES = ("engines.decision_records", "audit.events", "evidence.items", "gap_engine.runs")
WHAT_IF = "/cockpit/what-if/readiness"


@pytest.fixture
def cockpit(database, world, tmp_path, proposed_gap):
    app = create_app()
    app.state.db_settings, app.state.licensing = database.app, Licensing()
    agents = AgentRegistry(SkillCatalog.load(), Gate(), LoaderSettings.from_defaults())
    app.state.cockpit = CockpitService(
        Ports(gaps=world["gaps"], evidence=world["svc"], agents=agents),
        v1_hub(clock=lambda: T0), clock=lambda: T0)  # fmt: skip
    graph = run(database, org_service(tmp_path).graph, owner(world))
    return SimpleNamespace(
        db=database, world=world, org=world["org"], agents=agents, app=app,
        http=TestClient(app, base_url="https://testserver"), graph=graph,
        units={u["code"]: u["id"] for u in graph["units"]},
    )  # fmt: skip


def get(c, path, who=None, status=200, body=None):
    _as(c.http, who or owner(c.world))
    response = c.http.get(path) if body is None else c.http.post(path, json=body)
    assert response.status_code == status, response.text
    return response.json()


def ready(c, who=None):
    found = get(c, "/cockpit/cards", who)["readiness"]
    [framework] = found["frameworks"]
    return framework, {f["key"]: f for f in framework["figures"]}


def counts(c):
    with c.db.owner_conn() as conn:
        return [conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in TABLES]  # noqa: S608


def requirement(c, code="1.1.1"):
    return str(c.world["nodes"][code].requirements[0].id)


# --- الجاهزية ---


def test_readiness_is_the_last_record_or_nothing_with_its_reason(cockpit):
    _, figures = ready(cockpit)
    assert figures["covered"]["value"] is None and "لم تُحسب" in figures["covered"]["reason_ar"]
    detect(cockpit.db, cockpit.world)
    _, figures = ready(cockpit)
    assert all(f["value"] is None and f["reason_ar"] for f in figures.values())  # لا دليل ← لا صفر
    item = approved(cockpit.db, cockpit.world, requirement_id=requirement(cockpit))
    detect(cockpit.db, cockpit.world)
    framework, figures = ready(cockpit)
    view = run(cockpit.db, cockpit.world["gaps"].latest, owner(cockpit.world),
               cockpit.world["framework_id"])  # fmt: skip
    summary, coverage = view["coverage_summary"], view["coverage"]
    assert figures["covered"]["value"] == str(summary["covered_criteria"])
    assert figures["measured"]["value"] == str(summary["measured_criteria"])
    assert figures["coverage"]["value"] == (
        None if coverage["coverage"] is None else str(coverage["coverage"]))  # fmt: skip
    for f in figures.values():
        assert f["record"]["decision_record_id"] == coverage["decision_record_id"]
        assert str(item) in f["evidence_item_ids"]
    assert framework["computed_at"] == view["computed_at"]


def test_a_criterion_reader_gets_counts_of_the_scope_and_no_ratio_of_the_whole(cockpit):
    approved(cockpit.db, cockpit.world, requirement_id=requirement(cockpit))
    detect(cockpit.db, cockpit.world)
    framework, figures = ready(cockpit, owner(cockpit.world, KEY))
    assert framework["partial"] is True and figures["covered"]["value"] is not None
    assert figures["coverage"]["value"] is None
    assert "النسبة الكلية للإطار كله" in figures["coverage"]["reason_ar"]


def test_a_stale_run_shows_no_figure(cockpit, tmp_path):
    approved(cockpit.db, cockpit.world, requirement_id=requirement(cockpit))
    detect(cockpit.db, cockpit.world)
    publish_next(cockpit.db, cockpit.world, tmp_path)
    _, figures = ready(cockpit)
    assert {f["value"] for f in figures.values()} == {None}
    assert "أعد الحساب" in figures["covered"]["reason_ar"]
    body = {"framework_id": str(cockpit.world["framework_id"]),
            "requirement_ids": [requirement(cockpit)]}  # fmt: skip
    assert get(cockpit, WHAT_IF, status=409, body=body)["detail"]["code"] == "gaps_outdated"


def test_a_missing_service_or_a_bad_period_is_said(cockpit):
    cards = get(cockpit, "/cockpit/cards")
    assert cards["returns"] == {"available": False, "reason_ar": "الخدمة غير مهيأة في هذا التثبيت"}
    assert (cards["period"], cards["from"], cards["to"], cards["open"]) == (
        "2026", "2026-01-01", "2026-12-31", True)  # fmt: skip
    assert get(cockpit, "/cockpit/cards?period=2026-Q1")["to"] == "2026-03-31"
    for period in ("2026-Q9", "2026-13", "0000", "0000-01", "x"):
        bad = get(cockpit, f"/cockpit/cards?period={period}", status=422)
        assert bad["detail"]["code"] == "invalid_period"
    cockpit.app.state.cockpit = None
    assert cockpit.http.get("/cockpit/map").status_code == 503


# --- الخريطة ---


def test_the_map_colours_a_unit_by_the_engine_severity_of_its_own_gaps(cockpit):
    before = get(cockpit, "/cockpit/map")
    assert {u["state"] for u in before["units"]} == {"unknown"}  # لم يُحسب ← لا «بلا فجوة»
    assert before["gaps"]["never_run_ar"] and before["partial"] is False
    view = detect(cockpit.db, cockpit.world)
    found = get(cockpit, "/cockpit/map")
    units = {u["code"]: u for u in found["units"]}
    assert set(units) == set(cockpit.units)
    with cockpit.db.app_scope(cockpit.org.id) as conn:
        home = current_graph(conn, cockpit.org.id).sops["SOP-1"].unit_code
    held = {g["id"]: g for g in units[home]["gaps"]}
    of_sop = [g for g in view["gaps"] if g["subject"] == "sop:SOP-1"]
    assert of_sop and {g["id"] for g in of_sop} <= set(held)
    assert units[home]["state"] == units[home]["gaps"][0]["severity"]
    assert held[of_sop[0]["id"]]["decision_record_id"] == of_sop[0]["decision_record_id"]
    placed = {g["id"] for u in found["units"] for g in u["gaps"]}
    assert found["gaps"]["unplaced"] == len(view["gaps"]) - len(placed) > 0
    empty = [u for u in found["units"] if not u["gaps"]]
    assert empty and {u["state"] for u in empty} == {"none"}
    assert {s["state"] for s in found["states"]} >= {u["state"] for u in found["units"]}


def test_only_an_agent_reader_sees_agents_and_others_are_told(cockpit):
    hidden = get(cockpit, "/cockpit/map")
    assert hidden["agents"]["available"] is False and hidden["agents"]["reason_ar"]
    assert all(u["agents"] is None for u in hidden["units"])
    shown = get(cockpit, "/cockpit/map", cockpit.org.admin())
    assert shown["agents"] == {"available": True, "reason_ar": None, "unplaced": []}
    assert all(u["agents"] == [] for u in shown["units"])
    assert shown["gaps"]["available"] is False and shown["units"][0]["state"] == "unknown"


def test_a_department_reader_sees_only_the_subtree_and_is_told(cockpit):
    child = next(u for u in cockpit.graph["units"] if u["parent_id"] is not None)
    names = {v: k for k, v in cockpit.units.items()}
    who = person(cockpit.org, Role.REVIEWER, f"unit:{child['id']}")
    found = get(cockpit, "/cockpit/map", who)
    seen = {u["code"] for u in found["units"]}
    assert child["code"] in seen and names[child["parent_id"]] not in seen
    assert found["partial"] is True and found["hidden_ar"]
    top = next(u for u in found["units"] if u["code"] == child["code"])
    assert top["parent_id"] is None  # لا يُكشف معرّف ما فوقها
    text = str(found)
    for code in set(cockpit.units) - seen:
        assert cockpit.units[code] not in text
    ripple = get(cockpit, f"/cockpit/what-if/units/{child['id']}", who)
    assert ripple["partial"] is True
    assert {r["code"] for r in ripple["affected"]} <= seen
    outside = child["parent_id"]
    assert get(cockpit, f"/cockpit/what-if/units/{outside}", who, 422)["detail"]["code"] == (
        "unknown_unit")  # fmt: skip


@pytest.mark.parametrize("role", [None, *Role])
def test_permission_matrix(cockpit, role):
    detect(cockpit.db, cockpit.world)
    who = person(cockpit.org, role)
    _as(cockpit.http, who)
    seen = 403 if role is None else 200
    assert cockpit.http.get("/cockpit/map").status_code == seen
    cards = get(cockpit, "/cockpit/cards", who)
    assert cards["readiness"]["available"] is (role in READERS)
    if role not in READERS:
        assert "frameworks" not in cards["readiness"] and cards["readiness"]["reason_ar"]
    body = {"framework_id": str(cockpit.world["framework_id"]),
            "requirement_ids": [requirement(cockpit)]}  # fmt: skip
    get(cockpit, WHAT_IF, who, 200 if role in READERS else 403, body)
    groups = {g["kind"]: g for g in get(cockpit, "/cockpit/inbox", who)["groups"]}
    assert set(groups) == set(KINDS) and groups["roi_entry"]["available"] is False


def test_another_tenant_gets_nothing_of_this_one(cockpit):
    detect(cockpit.db, cockpit.world)
    stranger = person(cockpit.world["other"], Role.CRITERION_OWNER)
    found = get(cockpit, "/cockpit/map", stranger)
    assert found["units"] == []
    assert get(cockpit, "/cockpit/cards", stranger)["readiness"]["frameworks"] == []
    unit = next(iter(cockpit.units.values()))
    get(cockpit, f"/cockpit/what-if/units/{unit}", stranger, 422)
    body = {"framework_id": str(cockpit.world["framework_id"]),
            "requirement_ids": [requirement(cockpit)]}  # fmt: skip
    get(cockpit, WHAT_IF, stranger, 404, body)


# --- ماذا لو ---


def test_a_ripple_names_related_units_without_an_amount_and_writes_nothing(cockpit):
    root = next(u for u in cockpit.graph["units"] if u["parent_id"] is None)
    before = counts(cockpit)
    found = get(cockpit, f"/cockpit/what-if/units/{root['id']}")
    assert counts(cockpit) == before
    assert found["affected"] and found["amount"] is None and found["amount_reason_ar"]
    assert "محاكاة" in found["simulation"]["label_ar"]
    assert found["simulation"]["engine_id"] == "graph.dependency"
    assert all(r["distance"] == len(r["path"]) - 1 for r in found["affected"] + found["records"])


def test_a_change_reaches_who_depends_on_the_unit_not_what_it_depends_on(cockpit):
    first, second = (u for u in cockpit.graph["units"] if u["level"] == "department")
    with cockpit.db.owner_conn() as conn:
        conn.execute("DELETE FROM organization.unit_links WHERE tenant_id = %s", (cockpit.org.id,))
        conn.execute("INSERT INTO organization.unit_links (tenant_id, from_unit_id, kind,"
                     " to_unit_id, created_at) VALUES (%s, %s, 'depends_on', %s, now())",
                     (cockpit.org.id, first["id"], second["id"]))  # fmt: skip
    found = get(cockpit, f"/cockpit/what-if/units/{second['id']}")
    way = {r["code"]: r["direction"] for r in found["affected"]}
    assert way[first["code"]] == "downstream"
    back = get(cockpit, f"/cockpit/what-if/units/{first['id']}")
    assert {r["code"]: r["direction"] for r in back["affected"]}[second["code"]] == "upstream"


def test_supposing_evidence_recomputes_the_saved_input_and_writes_nothing(cockpit):
    detect(cockpit.db, cockpit.world)
    wanted = [str(r.id) for n in cockpit.world["nodes"].values() for r in n.requirements]
    body = {"framework_id": str(cockpit.world["framework_id"]), "requirement_ids": wanted}
    before = counts(cockpit)
    found = get(cockpit, WHAT_IF, body=body)
    assert counts(cockpit) == before
    assert found["covered_criteria"]["after"] == found["measured_criteria"]
    assert found["covered_criteria"]["before"] == 0 and found["nodes"]
    assert "محاكاة" in found["simulation"]["label_ar"] and found["already_satisfied"] == 0
    assert get(cockpit, WHAT_IF, body=body) == found  # حتمي
    assert "evidence" not in str(found)  # الدليل الفرضي لا يخرج
    one = get(cockpit, WHAT_IF, body={**body, "requirement_ids": [requirement(cockpit)]})
    assert [n["code"] for n in one["nodes"] if n["code"] == "1.1.1"] == ["1.1.1"]


def test_a_satisfied_requirement_changes_nothing_and_an_unknown_one_is_refused(cockpit):
    approved(cockpit.db, cockpit.world, requirement_id=requirement(cockpit))
    fw = str(cockpit.world["framework_id"])
    body = {"framework_id": fw, "requirement_ids": [requirement(cockpit)]}
    assert get(cockpit, WHAT_IF, status=409, body=body)["detail"]["code"] == "gaps_not_computed"
    detect(cockpit.db, cockpit.world)
    same = get(cockpit, WHAT_IF, body=body)
    assert same["already_satisfied"] == 1 and same["nodes"] == []
    assert same["coverage"]["before"] == same["coverage"]["after"]
    unknown = {**body, "requirement_ids": [str(uuid.uuid4())]}
    refused = get(cockpit, WHAT_IF, status=422, body=unknown)
    assert refused["detail"]["code"] == "unknown_requirement"
    partial = get(cockpit, WHAT_IF, owner(cockpit.world, KEY), 409, body)
    assert partial["detail"]["code"] == "partial_reader"
    get(cockpit, WHAT_IF, status=422, body={**body, "requirement_ids": []})


# --- صندوق الاعتماد: الأدلة ---


@pytest.mark.parametrize(("role", "scope"), list(itertools.product([None, *Role], ["tenant", KEY])))
def test_submitted_evidence_waits_for_its_reviewer_alone(cockpit, role, scope):
    contributor = person(cockpit.org, Role.EVIDENCE_CONTRIBUTOR)
    ids = {}
    for code in ("1.1.1", "1.2.1"):
        item = upload(cockpit.db, cockpit.world, f"البند,القيمة\n{code},1\n".encode(),
                      f"{code}.csv", code=code)["id"]  # fmt: skip
        run(cockpit.db, cockpit.world["svc"].submit, contributor, uuid.UUID(item))
        ids[code] = item
    who = person(cockpit.org, role, scope)
    group = get(cockpit, "/cockpit/inbox", who)["groups"][0]
    assert group["kind"] == "evidence"
    expected = set(ids.values()) if scope == "tenant" else {ids["1.1.1"]}
    if role is not Role.REVIEWER:
        expected = set()
    assert {i["id"] for i in group["items"]} == expected


def test_the_submitter_is_told_someone_else_decides(cockpit):
    both = frozenset(Grant(r) for r in (Role.EVIDENCE_CONTRIBUTOR, Role.REVIEWER))
    who = Subject(uuid.uuid4(), cockpit.org.id, both, owner(cockpit.world).license_state)
    item = upload(cockpit.db, cockpit.world, "البند,القيمة\nأ,1\n".encode(), "x.csv",
                  who=who)["id"]  # fmt: skip
    run(cockpit.db, cockpit.world["svc"].submit, who, uuid.UUID(item))
    group = get(cockpit, "/cockpit/inbox", who)["groups"][0]
    assert (group["items"], group["own"]) == ([], 1)
    reviewer = person(cockpit.org, Role.REVIEWER)
    assert get(cockpit, "/cockpit/inbox", reviewer)["groups"][0]["total"] == 1


COVERED = {"no_model_statement", "series_link", "zb_decision", "zb_ruleset", "maturity_policy",
           "rnd_policy", "register_matrix", "lexicon", "lesson", "persona", "position_link",
           "position_ending", "siem_destination", "roi_entry", "roi_reference",
           "retention_policy", "retention_run", "tenant_exit"}  # fmt: skip


@pytest.mark.parametrize("role", list(Role))
def test_every_added_kind_answers_every_role_with_nothing_when_nothing_waits(cockpit, role):
    knowledge = KnowledgeSettings.from_defaults()
    cockpit.app.state.cockpit = CockpitService(
        Ports(
            ledger=LedgerService(RoiSettings.from_defaults()),
            triage=TriageService(50),
            maturity_policy=PolicyService(),
            rnd_policy=RndPolicyService(),
            register=MatrixService(None),
            knowledge=KnowledgeService(cockpit.world["svc"], knowledge),
            holders=HolderService(knowledge),
            siem=SiemApprovals(),
            retention=RetentionApprovals(),
            tenant_exit=TenantExitApprovals(),
        )
    )  # type: ignore[arg-type]
    found = get(cockpit, "/cockpit/inbox", person(cockpit.org, role))
    groups = {g["kind"]: g for g in found["groups"]}
    for kind in COVERED:
        shown = groups[kind]
        assert (shown["available"], shown["total"], shown["own"]) == (True, 0, 0), shown
    assert found["not_covered_ar"]
