"""T-010 على PostgreSQL حقيقي: كل استدعاء من أداة G2 يُسجَّل ويُدقَّق لمستأجره بنوع g2_evaluation
ونص public وفاعل الأداة، ورفض الاعتماد السيادي صف وحدث لا نص (DS-05.R007، DS-10.R027)."""

from __future__ import annotations

import uuid

from app.audit.api import check_chain
from app.model_gateway.g2 import __main__ as cli
from app.model_gateway.g2.run import TASK_TYPE
from app.model_gateway.invocations import PgInvocationLog
from tests.integration.test_model_invocations_pg import ensure_tenant
from tests.unit.test_model_gateway import Harness
from tests.unit.test_model_gateway_g2 import args, g2_routing, read_csv


def test_g2_run_persists_one_audited_invocation_per_row(database, tmp_path):
    tenant = uuid.uuid4()
    ensure_tenant(database, tenant)
    h = Harness(g2_routing())
    h.gateway._log = PgInvocationLog(database.app)
    run = args(
        tmp_path, tenant_id=tenant, candidates=["local/m1", "sov/s1"], registers=["customer"]
    )
    assert cli.run_command(h.gateway, run, 50) == 0
    rows = read_csv(tmp_path / "run.csv")
    assert [r["status"] for r in rows] == ["generated"] * 3 + ["no_eligible_adapter"] * 3
    with database.app_scope(tenant) as conn:
        stored = conn.execute(
            "SELECT adapter_name, task_type, data_classification, status, error_code"
            " FROM model_gateway.invocations ORDER BY started_at, adapter_name"
        ).fetchall()
        events = conn.execute(
            "SELECT action, actor FROM audit.events"
            " WHERE resource->>'type' = 'model_invocation' ORDER BY seq"
        ).fetchall()
    assert sorted(stored) == sorted(
        [("local", TASK_TYPE, "public", "success", None)] * 3
        + [("sov", TASK_TYPE, "public", "blocked_by_classification", "sovereign_not_approved")] * 3
    )
    assert (
        sorted(a for a, _ in events)
        == ["model.blocked_by_classification"] * 3 + ["model.invoked"] * 3
    )
    assert {actor["id"] for _, actor in events} == {"model_gateway.g2"}
    assert check_chain(database.app_conn(), tenant).intact
