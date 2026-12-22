# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-108 على PostgreSQL حقيقي (C5؛ DS-03.R026، DS-06.R007، DS-07.R007، DS-01.R005): الفجوات من
مصادرها الفعلية بسجلي قرار ووثائق بعقدها، ومصفوفة الصلاحيات (دور × عملية × نطاق)، وعزل المستأجر
وربط الممارسة، والحجب قبل العقد، ومهمة ``engines.run`` ومشترك ``framework.published``.
العقود المقترحة خلف ``proposed_gap``."""

from __future__ import annotations

import hashlib
import itertools
import json
import uuid
from dataclasses import replace
from types import SimpleNamespace

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import subscribers
from app.advisor import radar
from app.audit.events import EventBus, EventRegistry, EventSettings, dispatch_in
from app.audit.jobs import JobWorker, PermanentJobError, Registry
from app.engines import jobs as engine_jobs
from app.engines.api import v1_hub
from app.engines.hub import EngineVersionMismatch
from app.evidence.api import EvidenceIndex
from app.framework.api import PUBLISHED_EVENT, FrameworkPublished, published
from app.gap_engine.api import (
    RUN_COMPLETED_EVENT,
    GapDetect,
    GapNotFound,
    GapRunCompleted,
    GapService,
    GapSettings,
    gap_hub,
)
from app.gap_engine.documents import _criteria
from app.gap_engine.subscriber import SOURCE, framework_coverage
from app.identity import routes
from app.main import create_app
from app.policy.api import PermissionDenied, Role, Subject
from app.shared.contracts import validate
from tests import file_samples as s
from tests import org_samples as o
from tests.evidence_helpers import ACTIVE, KEY, OTHER_KEY, T0, ledger, person, publish_framework
from tests.integration.test_auth_pg import _org
from tests.integration.test_events_pg import JOBS, LICENCE, RETRY, Clock, drain
from tests.integration.test_evidence_cont_pg import publish_next, relay, seed  # noqa: F401
from tests.integration.test_evidence_pg import approved, run, upload
from tests.integration.test_organization_api_pg import Licensing
from tests.integration.test_organization_pg import do_import
from tests.integration.test_organization_pg import service as org_service
from tests.proposed_contracts import proposed_gap, without_gap_contract  # noqa: F401

DEPT = "11111111-1111-1111-1111-111111111111"
SCOPES = {"tenant": "tenant", "criterion": KEY, "other_criterion": OTHER_KEY,
          "department": f"unit:{DEPT}"}  # fmt: skip
ROLES = [None, *Role]
READERS = {Role.CRITERION_OWNER, Role.EVIDENCE_CONTRIBUTOR, Role.REVIEWER}
RUNNERS = {Role.CRITERION_OWNER, Role.REVIEWER}
LINK = {"practice": "sop:SOP-1", "node_code": "1.1.1"}


@pytest.fixture
def world(database, tmp_path):
    org, other = _org(database, "gap-a"), _org(database, "gap-b")
    fw = publish_framework(database, org, tmp_path)
    svc = ledger(tmp_path)
    do_import(database, org_service(tmp_path), org.admin(), o.org_xlsx(o.full_rows()), "org.xlsx")
    gaps = GapService(svc, GapSettings.from_defaults(), clock=lambda: T0)
    return {"org": org, "other": other, "svc": svc, "gaps": gaps, **fw}


def owner(world, scope="tenant"):
    return person(world["org"], Role.CRITERION_OWNER, scope)


def detect(database, world, who=None, **kw):
    return run(database, world["gaps"].run, who or owner(world), world["framework_id"], **kw)


def of(view, type_):
    return [g for g in view["gaps"] if g["type"] == type_]


def audits(database, org, action):
    with database.app_scope(org.id) as conn:
        return conn.execute("SELECT actor->>'type', resource->>'id', details FROM audit.events"
                            " WHERE action = %s ORDER BY seq", (action,)).fetchall()  # fmt: skip


def kpi(database, world, values, code="3.1", baseline=True, methodology=None, target=None,
        **fields):  # fmt: skip
    org, svc = world["org"], world["svc"]
    who = person(org, Role.EVIDENCE_CONTRIBUTOR)
    source = str(approved(database, world, code=code, **fields))
    body = {"subcriterion_id": str(world["nodes"][code].id), "name_ar": "رضا المتعاملين",
            "unit": "percent", "direction": "higher_is_better", **fields}  # fmt: skip
    if baseline:
        body["baseline"] = {"period": "2022", "value": "70", "source_evidence_item_id": source}
    if methodology is not None:
        body["methodology"] = methodology
    if target is not None:
        body["target"] = target
    series = run(database, svc.create_series, who, body)
    run(database, svc.add_values, who, uuid.UUID(series["id"]),
        {"values": [{"period": p, "value": v, "source_evidence_item_id": source}
                    for p, v in values.items()]})  # fmt: skip
    item = uuid.UUID(series["evidence_id"])
    run(database, svc.submit, who, item)
    run(database, svc.approve, person(org, Role.REVIEWER), item)
    return series


# --- من المصادر إلى الوثائق ---


def test_gaps_come_from_the_real_sources_as_contract_documents(database, world, proposed_gap):
    requirement = str(world["nodes"]["1.1.1"].requirements[0].id)
    item = approved(database, world, requirement_id=requirement)
    waiting = upload(database, world, s.jpeg(), "b.jpg", code="1.2.1")
    series = kpi(database, world, {"2023": "70", "2024": "69", "2025": "68"})
    view = detect(database, world, ip="10.0.0.9")
    for gap in view["gaps"]:
        validate("gap", gap)
    validate("coverage-result", view["coverage"])
    assert view["stale"] is False and view["partial"] is False
    types = {g["type"] for g in view["gaps"]}
    assert {"missing_evidence", "undocumented_practice", "kpi_without_methodology",
            "existence_without_effectiveness"} <= types  # fmt: skip
    assert "unsupported_claim" not in types
    [trend] = of(view, "existence_without_effectiveness")
    assert trend["reason"] == "not_improving" and trend["node_code"] == "3.1"
    assert {"kind": "kpi_series", "ref": series["id"]} in trend["sources"]
    # الممارسات: الإجراء والاختصاص الذي لا ينفذه إجراء؛ M1 تمثله خطوات SOP-1
    assert {g["subject"] for g in of(view, "undocumented_practice")} == {
        "sop:SOP-1", "mandate:M2"}  # fmt: skip
    cited = {i for g in view["gaps"] for i in g["evidence_item_ids"]}
    assert waiting["id"] not in cited  # المسودة لا تُحتسب سنداً
    criteria = {c["code"]: c for c in view["coverage"]["criteria"]}
    codes = [c["code"] for c in view["coverage"]["criteria"]]
    assert codes.index("1.2") < codes.index("1.10")
    assert str(item) in str(criteria["1.1"])
    again = detect(database, world)
    assert [g["id"] for g in again["gaps"]] == [g["id"] for g in view["gaps"]]
    assert again["coverage"]["input_hash"] == view["coverage"]["input_hash"]
    assert again["coverage"]["output_hash"] == view["coverage"]["output_hash"]
    actor, resource, details = audits(database, world["org"], "gap.detected")[0]
    assert (actor, resource) == ("user", view["run_id"])
    assert details["gaps"] == len(view["gaps"])


def test_a_kpi_flat_at_its_target_yields_no_gap(database, world, proposed_gap):
    """القبول (Q-297 البند 3)، بالمستهدف كما يحفظه سجل الأدلة؛ والقراءة دفعة بلا قراءة شخصية."""
    flat = {"2023": "90", "2024": "90", "2025": "90"}
    kpi(database, world, flat, target="90")
    view = detect(database, world, ip="10.0.0.9")
    assert of(view, "existence_without_effectiveness") == []
    assert {g["severity"] for g in of(view, "undocumented_practice")} == {"high"}
    assert audits(database, world["org"], "evidence.personal_read") == []
    kpi(database, world, flat, target="91", code="1.2.1")
    [gap] = of(detect(database, world), "existence_without_effectiveness")
    assert gap["node_code"] == "1.2.1"


def test_a_run_of_the_first_engine_version_stays_readable(database, world, proposed_gap):
    """سجل ``gap.detect`` 1.0.0 يُقرأ كما حُسب ولا يُعاد بإصدار غيره."""

    class First(GapDetect):
        version = "1.0.0"

    old = v1_hub(clock=lambda: T0)
    old.register(First())
    now, world["gaps"].hub = world["gaps"].hub, old
    before = detect(database, world)
    world["gaps"].hub = now
    view = run(database, world["gaps"].latest, owner(world), world["framework_id"])
    assert view == before and view["coverage"]["engine_version"] == "1.0.0"
    system = Subject.for_system(world["org"].id, ACTIVE)
    with database.app_scope(world["org"].id) as conn, pytest.raises(EngineVersionMismatch):
        now.replay(conn, system, uuid.UUID(view["gaps"][0]["decision_record_id"]))
    again = detect(database, world)
    assert again["coverage"]["engine_version"] == "1.4.0"
    assert [g["id"] for g in again["gaps"]] == [g["id"] for g in view["gaps"]]


def test_the_published_hash_is_of_all_criteria_whatever_the_reader_sees(
    database, world, proposed_gap
):
    whole = detect(database, world)["coverage"]
    body = json.dumps(whole["criteria"], ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    assert hashlib.sha256(body.encode()).hexdigest() == whole["output_hash"]
    mine = run(database, world["gaps"].latest, owner(world, KEY), world["framework_id"])
    assert mine["partial"] is True and mine["coverage"]["coverage"] is None
    assert mine["coverage"]["output_hash"] == whole["output_hash"]
    assert [c["code"] for c in mine["coverage"]["criteria"]] == ["1.1"]


def test_a_rerun_of_the_gap_record_reproduces_its_hash(database, world, proposed_gap):
    """A2: إعادة تشغيل سجل القرار نفسه على لقطته."""
    view = detect(database, world)
    system = Subject.for_system(world["org"].id, ACTIVE)
    record_id = uuid.UUID(view["gaps"][0]["decision_record_id"])
    with database.app_scope(world["org"].id) as conn:
        record = gap_hub().get(conn, system, record_id)
        assert gap_hub().replay(conn, system, record_id).reproduced
    assert len(_criteria(record)) == len(view["coverage"]["criteria"])


def test_claims_reach_the_engine_from_the_claim_ledger(database, world, proposed_gap):
    """المصدر سجل الادعاء (T-111، Q-291 البند 4) لا المستدعي؛ والمسودات في test_drafting_pg."""

    class Ledger:
        def claims(self, conn, framework_id, codes):
            assert framework_id == world["framework_id"] and "1.1.1" in codes
            return [{"claim_key": "draft-1", "node_code": "1.1.1", "evidence_item_ids": []}]

    world["gaps"] = GapService(world["svc"], GapSettings.from_defaults(), clock=lambda: T0,
                               claims=Ledger())  # fmt: skip
    [gap] = of(detect(database, world), "unsupported_claim")
    assert gap["subject"] == "claim:draft-1" and gap["criterion_key"] == KEY


def test_a_newer_published_version_marks_the_run_stale(database, world, proposed_gap, monkeypatch):
    detect(database, world)
    with database.app_scope(world["org"].id) as conn:
        nodes = published(conn, world["framework_id"])
    newer = [SimpleNamespace(code=n.code, criterion_key=n.criterion_key, version_id=uuid.uuid4(),
                             framework_code=n.framework_code)
             for n in nodes]  # fmt: skip
    monkeypatch.setattr(world["gaps"], "_nodes", lambda conn, framework_id: newer)
    view = run(database, world["gaps"].latest, owner(world), world["framework_id"])
    assert view["stale"] and [r["code"] for r in view["stale_reasons"]] == ["framework_version"]


# --- ربط الممارسة ---


def test_linking_a_practice_closes_its_gap_and_is_audited(database, world, proposed_gap):
    who, fid, gaps = owner(world, KEY), world["framework_id"], world["gaps"]
    first = run(database, gaps.link, who, fid, "sop:SOP-1", "1.1.1", "10.0.0.9")
    second = run(database, gaps.link, who, fid, "sop:SOP-1", "1.1.1")
    assert (first["created"], second["created"]) == (True, False)
    view = detect(database, world)
    assert {g["subject"] for g in of(view, "undocumented_practice")} == {"mandate:M2"}
    assert view["practice_links"] == [LINK]
    other = run(database, gaps.latest, owner(world, OTHER_KEY), fid)
    assert other["practice_links"] == []
    run(database, gaps.unlink, who, fid, "sop:SOP-1", "1.1.1")
    assert len(of(detect(database, world), "undocumented_practice")) == 2
    for call in (
        lambda: run(database, gaps.unlink, who, fid, "sop:SOP-1", "1.1.1"),
        lambda: run(database, gaps.link, owner(world), fid, "sop:NONE", "1.1.1"),
        lambda: run(database, gaps.link, owner(world), fid, "sop:SOP-1", "77"),
        lambda: run(database, gaps.link, owner(world), uuid.uuid4(), "sop:SOP-1", "1.1.1"),
    ):
        with pytest.raises(GapNotFound):
            call()
    with pytest.raises(PermissionDenied):  # لا يعرف من لا يملك النطاق أن البند غير موجود
        run(database, gaps.link, who, fid, "sop:SOP-1", "77")
    assert len(audits(database, world["org"], "gap.practice_linked")) == 1
    assert len(audits(database, world["org"], "gap.practice_unlinked")) == 1


# --- الواجهة: المصفوفة والعزل والحجب ---


@pytest.fixture
def http(database, world):
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = Licensing()
    app.state.evidence, app.state.gaps = world["svc"], world["gaps"]
    return TestClient(app, base_url="https://testserver")


def _as(http, subject):
    http.app.dependency_overrides[routes.current_subject] = lambda: subject


def call(http, world, operation):
    base = f"/frameworks/{world['framework_id']}"
    match operation:
        case "run":
            return http.post(f"{base}/gaps")
        case "read":
            return http.get(f"{base}/gaps")
        case "link":
            return http.put(f"{base}/practice-links", params=LINK)
    return http.delete(f"{base}/practice-links", params=LINK)


def permitted(role, scope, operation):
    if operation == "read":
        return role in READERS and scope != "department"
    if operation == "run":
        return role in RUNNERS and scope == "tenant"
    return role is Role.CRITERION_OWNER and scope in ("tenant", "criterion")


@pytest.mark.parametrize(("role", "scope"), list(itertools.product(ROLES, SCOPES)))
def test_permission_matrix(database, world, http, proposed_gap, role, scope):
    detect(database, world)
    _as(http, person(world["org"], role, SCOPES[scope]))
    for operation in ("run", "read", "link", "unlink"):
        response = call(http, world, operation)
        if permitted(role, scope, operation):
            assert response.status_code < 300, (operation, response.json())
        else:
            assert response.status_code == 403, (operation, response.status_code)
    if permitted(role, scope, "read") and scope != "tenant":
        view = call(http, world, "read").json()
        assert view["gaps"] and {g["criterion_key"] for g in view["gaps"]} == {SCOPES[scope]}


def test_another_tenant_sees_nothing_and_rls_holds(database, world, http, proposed_gap):
    detect(database, world)
    run(database, world["gaps"].link, owner(world), world["framework_id"], "sop:SOP-1", "1.1.1")
    stranger = person(world["other"], Role.CRITERION_OWNER)
    _as(http, stranger)
    for operation in ("run", "read", "link", "unlink"):
        assert call(http, world, operation).status_code in (403, 404)
    with database.app_scope(world["other"].id) as conn:
        for table in ("runs", "practice_links"):
            assert conn.execute(f"SELECT count(*) FROM gap_engine.{table}").fetchone()[0] == 0  # noqa: S608
    with (
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        database.app_scope(world["other"].id) as conn,
    ):
        conn.execute("INSERT INTO gap_engine.practice_links VALUES (%s, %s, 'sop:X', '1', %s,"
                     " now())", (world["org"].id, world["framework_id"],
                                 uuid.uuid4()))  # fmt: skip
    with (
        pytest.raises(psycopg.errors.InsufficientPrivilege),
        database.app_scope(world["org"].id) as conn,
    ):
        conn.execute("UPDATE gap_engine.runs SET gaps = 0")  # إلحاقي


def test_nothing_runs_before_the_contracts_are_accepted(
    database, world, http, without_gap_contract
):
    _as(http, owner(world))
    for operation in ("run", "read"):
        response = call(http, world, operation)
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "contract_pending"
    _as(http, person(world["org"], None))
    assert call(http, world, "read").status_code == 403  # الصلاحية قبل العقد


def test_errors_before_the_first_run_and_without_the_service(
    database, world, http, proposed_gap, monkeypatch
):
    _as(http, owner(world))
    assert call(http, world, "read").status_code == 404
    bad = http.put(f"/frameworks/{world['framework_id']}/practice-links",
                   params={"practice": "x", "node_code": "1"})  # fmt: skip
    assert bad.status_code == 422
    approved(database, world)
    settings = world["svc"].settings
    world["svc"].settings = replace(settings, index=replace(settings.index, max_items=0))
    too_large = call(http, world, "run")
    assert too_large.status_code == 422
    assert too_large.json()["detail"]["code"] == "snapshot_too_large"
    http.app.state.gaps = None
    assert call(http, world, "read").status_code == 503


# --- engines.run والمشترك (Q-150، Q-206، Q-284 البند 9) ---


@pytest.fixture
def spine(database):
    with database.owner_conn() as conn:
        conn.execute("DELETE FROM audit.event_inbox; DELETE FROM audit.event_cursors;"
                     "DELETE FROM audit.domain_events; DELETE FROM audit.jobs")  # fmt: skip


@pytest.fixture
def runtime():
    subscribers.configure_engines(LICENCE)
    yield
    engine_jobs.configure(None)
    radar.configure(None)


def records(database, org):
    with database.app_scope(org.id) as conn:
        return conn.execute("SELECT engine_id, triggered_by FROM engines.decision_records"
                            " ORDER BY computed_at").fetchall()  # fmt: skip


def test_publishing_a_framework_records_its_coverage_baseline(database, tmp_path, spine, runtime):
    """خط أساس اليوم الأول: نشر ← حدث ← مشترك ← ``engines.run`` ← سجل قرار."""
    org = _org(database, "gap-bus")
    publish_framework(database, org, tmp_path)
    events, jobs = EventRegistry(), Registry()
    events.define(PUBLISHED_EVENT, FrameworkPublished)
    events.define(RUN_COMPLETED_EVENT, GapRunCompleted)
    subscribers.install(events)
    bus = EventBus(events, EventSettings(deliver_batch=100, dispatch_batch=100, **RETRY))
    bus.install(jobs)
    jobs.register(engine_jobs.JOB_TYPE, engine_jobs.RunPayload, engine_jobs.handle)
    worker = JobWorker(database.app_conn, jobs, JOBS, licensing=LICENCE, worker_id="w-gap",
                       clock=Clock(T0), pre_steps=[dispatch_in(bus, jobs, JOBS)])  # fmt: skip
    drain(worker)
    assert records(database, org) == [("coverage.weighted", "event")]


def payload(**fields):
    body = {"engine_id": "coverage.weighted", "source": SOURCE, "ref": uuid.uuid4(),
            "triggered_by": "event"}  # fmt: skip
    return engine_jobs.RunPayload(**{**body, **fields})


def test_engine_job_failures_that_a_retry_cannot_fix_are_permanent(database, world, runtime):
    with database.app_scope(world["org"].id) as conn:
        ctx = SimpleNamespace(conn=conn, tenant_id=world["org"].id, extend_lease=lambda: None)
        fid = world["framework_id"]
        engine_jobs.handle(ctx, payload(ref=fid))
        for broken in (payload(ref=fid, source="none.such"), payload(ref=fid, engine_id="no.such"),
                       payload(ref=fid, engine_id="gap.detect")):  # fmt: skip
            with pytest.raises(PermanentJobError):
                engine_jobs.handle(ctx, broken)
        index = EvidenceIndex.load(conn, world["svc"].settings.index)
        assert framework_coverage(conn, world["org"].id, fid)["framework_code"] == "ADGPEM-SYN"
        assert index.frame.height == 0
    engine_jobs.configure(None)
    with pytest.raises(engine_jobs.EnginesNotConfigured):
        engine_jobs.handle(None, payload())
    with pytest.raises(ValueError, match="مسجل مسبقاً"):
        engine_jobs.register_source(SOURCE, framework_coverage)


# --- منهجية المؤشر من سجل الأدلة (T-106-cont2، Q-291 البند 2) ---


def test_a_kpi_with_documented_methodology_raises_no_methodology_gap(database, world, proposed_gap):
    """القبول: مؤشر بمنهجية لا يظهر فجوة ``kpi_without_methodology``؛ وما وُثق بعد الاعتماد كذلك."""
    method = {"formula_ar": "الراضون ÷ المستجيبون", "source_ar": "نظام الاستبيان"}
    documented = kpi(database, world, {"2024": "70", "2025": "75"}, methodology=method)
    later = kpi(database, world, {"2024": "70", "2025": "75"}, code="1.1.1")
    view = detect(database, world)
    flagged = {s["ref"] for g in of(view, "kpi_without_methodology") for s in g["sources"]
               if s["kind"] == "kpi_series"}  # fmt: skip
    assert documented["id"] not in flagged and later["id"] in flagged
    who = person(world["org"], Role.EVIDENCE_CONTRIBUTOR)
    run(database, world["svc"].set_methodology, who, uuid.UUID(later["id"]),
        {"methodology": method})  # fmt: skip
    again = detect(database, world)
    assert not of(again, "kpi_without_methodology")


def test_review_flags_reach_the_engine_without_a_personal_read(
    database, world, tmp_path, relay, proposed_gap
):
    seed(database, world)
    publish_next(database, world, tmp_path)
    relay()
    detect(database, world)
    assert audits(database, world["org"], "evidence.personal_read") == []


# --- أعلام سجل الأدلة بعد نسخة إطار تالية (T-106-cont، Q-289) ---


def test_evidence_flagged_by_the_next_version_is_named_in_its_gap(
    database, world, tmp_path, relay, proposed_gap
):
    """``removed`` و ``moved``: ممارسة على بند ليس في النسخة بسببها؛ ``changed`` موقوف."""
    items = seed(database, world)
    publish_next(database, world, tmp_path)
    relay()
    view = detect(database, world)
    outside = {g["subject"]: g["reason"] for g in of(view, "undocumented_practice")
               if g["subject"].startswith("evidence:")}  # fmt: skip
    assert outside == {f"evidence:{items['1.2.1']}": "removed",
                       f"evidence:{items['1.4.1']}": "moved"}  # fmt: skip
    cited = {i for g in view["gaps"] for i in g["evidence_item_ids"]}
    criteria = {c["code"]: c for c in view["coverage"]["criteria"]}
    changed = str(items["1.1.2"])
    assert changed not in str(criteria["1.1"]) and changed not in cited  # موقوف (Q-298)
    assert changed in {i["evidence_id"] for i in view["suspension"]["items"]}
    for gap in view["gaps"]:
        validate("gap", gap)
