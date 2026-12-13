# ruff: noqa: F811 - تجهيزات pytest مستوردة من test_evidence_pg
"""T-107 على PostgreSQL حقيقي: محركات V1.0 الثمانية بمدخلات من سياقاتها (إطار منشور، وأدلة معتمدة
عبر الدورة، ورسم تنظيمي)، و A2 لكل محرك: 50 تشغيلاً بسجلات قرار، و ``replay`` يعيد البصمتين، والعزل
بين المستأجرين (C17؛ DS-10.R004، DS-10.R032)."""

from __future__ import annotations

import uuid

import pytest

from app.commercial.api import LicenseState
from app.engines.api import (
    DecisionRecordNotFound,
    analytics_rows,
    coverage_inputs,
    org_graph,
    rubric_inputs,
    v1_hub,
)
from app.evidence.api import EvidenceIndex, IndexSettings
from app.framework.api import Rubric
from app.organization import record as org_record
from app.organization.api import OrgService, OrgSettings
from app.policy.api import Role, Subject
from tests import file_samples as s
from tests.engine_helpers import A2_RERUNS, T0, ids
from tests.evidence_helpers import files, person
from tests.integration.test_evidence_pg import approved, run, upload, world  # noqa: F401
from tests.org_samples import full_rows, org_xlsx


def system(tenant_id: uuid.UUID) -> Subject:
    return Subject.for_system(tenant_id, LicenseState.ACTIVE)


@pytest.fixture
def snapshots(database, world, tmp_path):
    """لقطات مدخلات المحركات الثمانية من القاعدة، قراءةً فقط بعد التجهيز."""
    org, nodes = world["org"], world["nodes"]
    req = str(nodes["1.1.1"].requirements[0].id)
    good = approved(database, world, code="1.1.1", requirement_id=req)
    approved(database, world, s.jpeg(), "b.jpg", code="1.2.1", evidence_date="2024-06-01")
    upload(database, world, s.png(), "p.png", code="1.3.1",
           requirement_id=str(nodes["1.3.1"].requirements[0].id))  # fmt: skip
    org_service = OrgService(files(tmp_path), OrgSettings.from_defaults())
    run(database, org_service.import_file, org.admin(), org_xlsx(full_rows()), "org.xlsx")
    with database.app_scope(org.id) as conn:
        index = EvidenceIndex.load(conn, IndexSettings.from_defaults())
        graph = org_record.load(conn, org.id).graph()
    refs = sorted(nodes.values(), key=lambda n: n.code)
    cov = coverage_inputs(index, refs)
    rubric = Rubric.from_dict({"attributes": [{"code": c, "label_ar": f"الخاصية {c}"}
                                              for c in "AB"],
                               "bands": [{"code": "low", "label_ar": "منخفض", "low": "0",
                                          "high": "49"},
                                         {"code": "high", "label_ar": "مرتفع", "low": "50",
                                          "high": "100"}],
                               "caps": [{"by": "A", "capped": "B"}]})  # fmt: skip
    ev = [str(good)]
    org_data = org_graph(graph)
    others = ids(3, seed=41)
    return {
        "coverage.weighted": cov,
        "maturity.rubric": rubric_inputs(
            "ADGPEM-SYN:1.1", rubric,
            [{"attribute": "A", "score": "40", "evidence_item_ids": ev},
             {"attribute": "B", "score": "70", "evidence_item_ids": ev}],
            owner_confirmation_required=True),  # fmt: skip
        "benchmark.gap": {
            "metric_key": "kpi.satisfaction", "direction": "higher_is_better",
            "actual": {"value": "72", "evidence_item_ids": ev},
            "benchmarks": [{"benchmark_id": "lead", "kind": "leading", "value": "90",
                            "evidence_item_ids": [others[0]]}]},  # fmt: skip
        "graph.dependency": {"graph": org_data, "focus": "mandate:M1"},
        "graph.cascade": {
            "graph": {"nodes": [{"id": "proc", "kind": "unit"}, {"id": "fin", "kind": "unit"}],
                      "edges": [{"source": "proc", "target": "fin", "kind": "feeds",
                                 "coefficient": "0.5", "confidence": "medium",
                                 "evidence_item_ids": ev}]},
            "source": "proc", "impact": {"value": "10", "evidence_item_ids": [others[1]]}},
        "graph.value_chain": {"graph": org_data, "entries": ["unit:S1"],
                              "exits": ["mandate:M1"]},
        "graph.capability_gap": {
            "required": [{"capability": "plan"}, {"capability": "report", "requires": ["plan"]}],
            "covered": [{"capability": "plan", "evidence_item_ids": ev}]},
        "analytics.query": {"rows": analytics_rows(index),
                            "query": {"group_by": ["criterion_key"],
                                      "metrics": ["count", "size_bytes_sum"]}},
        "_approved": good,
    }  # fmt: skip


def test_coverage_from_the_ledger_counts_approved_evidence_only(database, world, snapshots):
    hub = v1_hub(clock=lambda: T0)
    with database.app_conn() as conn:
        record = hub.run(conn, system(world["org"].id), "coverage.weighted",
                         snapshots["coverage.weighted"], triggered_by="user")  # fmt: skip
    out = record.output
    by_code = {n["code"]: n for n in out["nodes"]}
    assert by_code["1.1.1"]["coverage"] == "1.0000"
    assert by_code["1.1.1"]["evidence_item_ids"] == [str(snapshots["_approved"])]
    assert by_code["1.3.1"]["shortfalls"][0]["type"] == "unapproved_evidence"
    assert by_code["1.2.1"]["shortfalls"][0]["type"] == "missing_evidence"  # بلا متطلب محدد
    assert out["evidence_item_ids"] == [str(snapshots["_approved"])]
    assert record.rationale_keys and out["coverage"] is not None


ENGINE_IDS = ["coverage.weighted", "maturity.rubric", "benchmark.gap", "graph.dependency",
              "graph.cascade", "graph.value_chain", "graph.capability_gap",
              "analytics.query"]  # fmt: skip


@pytest.mark.parametrize("engine_id", ENGINE_IDS)
def test_a2_fifty_reruns_per_engine_on_a_fixed_snapshot(database, world, snapshots, engine_id):
    hub = v1_hub(clock=lambda: T0)
    tenant = world["org"].id
    with database.app_conn() as conn:
        records = [hub.run(conn, system(tenant), engine_id, snapshots[engine_id],
                           triggered_by="pipeline") for _ in range(A2_RERUNS)]  # fmt: skip
    assert len({r.output_hash for r in records}) == 1
    assert len({r.input_hash for r in records}) == 1
    with database.app_conn() as conn:
        assert all(hub.replay(conn, system(tenant), r.id).reproduced for r in records)
        with pytest.raises(DecisionRecordNotFound):  # مستأجر آخر لا يرى السجل
            hub.get(conn, system(world["other"].id), records[0].id)


def test_graph_dependency_reaches_the_units_that_own_a_mandate(database, world, snapshots):
    hub = v1_hub(clock=lambda: T0)
    with database.app_conn() as conn:
        record = hub.run(conn, system(world["org"].id), "graph.dependency",
                         snapshots["graph.dependency"], triggered_by="user")  # fmt: skip
    upstream = [r["node"] for r in record.output["upstream"]]
    assert "unit:S1.D1" in upstream and "sop:SOP-1" in upstream and "unit:S1" in upstream


def test_a_reviewer_role_cannot_run_an_engine_directly(database, world, snapshots):
    """السياق المالك يخوّل المستخدم ثم يشغّل بفاعل النظام (Q-80)؛ لا دور بشري يملك ``engine.run``."""
    from app.policy.api import PermissionDenied

    hub = v1_hub(clock=lambda: T0)
    with database.app_conn() as conn, pytest.raises(PermissionDenied):
        hub.run(conn, person(world["org"], Role.REVIEWER), "benchmark.gap",
                snapshots["benchmark.gap"], triggered_by="user")  # fmt: skip
