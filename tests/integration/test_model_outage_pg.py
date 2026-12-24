# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-214 على PostgreSQL حقيقي وخادم نموذج HTTP حقيقي (A8، DS-11.R014): كل عطل في خدمة النموذج يعلق
الصياغة برسالة عربية ولا يفقد طلباً ولا يكرره، ثم يستأنف العمل حين تعود الخدمة.

الخادم وهمي بقاعدة ثابتة: يثبت سلوك المنصة عند العطل، لا جودة نص."""

from __future__ import annotations

import pytest

from tests.drafting_helpers import drafting, work
from tests.evidence_helpers import audits
from tests.integration.test_drafting_pg import (  # noqa: F401
    body,
    draft_id,
    owner,
    world,
)
from tests.integration.test_evidence_pg import approved, run
from tests.integration.test_export_pg import approved_draft, export
from tests.integration.test_gap_engine_pg import kpi
from tests.model_stub import FAULTS, ModelStub
from tests.proposed_contracts import (  # noqa: F401
    export_contracts,
    proposed_drafting,
)


@pytest.fixture
def stub():
    with ModelStub() as server:
        yield server


def counts(database, world, draft):
    """(المسودات، الادعاءات، المهام الحية، المهام الميتة) لهذه المسودة ومستأجرها."""
    with database.app_scope(world["org"].id) as conn:
        return conn.execute(
            "SELECT (SELECT count(*) FROM drafting.drafts),"
            " (SELECT count(*) FROM drafting.claims WHERE draft_id = %s),"
            " (SELECT count(*) FROM audit.jobs WHERE job_type = 'drafting.generate'"
            "  AND status = 'queued'),"
            " (SELECT count(*) FROM audit.jobs WHERE status = 'dead')",
            (draft,),
        ).fetchone()


@pytest.mark.parametrize("fault", FAULTS)
def test_every_fault_suspends_the_draft_once_and_the_service_return_finishes_it(
    database, world, proposed_drafting, stub, fault
):
    approved(database, world)
    service, _, harness = drafting(database, world, stub=stub)
    who = owner(world)
    draft = draft_id(run(database, service.request, who, body(world)))
    stub.mode = fault
    work(database, world, service)
    waiting = run(database, service.get, who, draft)
    assert waiting["draft"]["status"] == "requested"
    assert "معلقة" in waiting["pending"]["message"] and waiting["pending"]["retry_at"]
    assert "text_ar" not in waiting["draft"] and waiting["claims"] == []
    assert counts(database, world, draft) == (1, 0, 1, 0)
    assert {r.status for r in harness.log.records} != {"success"}

    stub.mode = "ok"
    world["clock"].advance(days=1)
    harness.clock.advance(86_400)
    work(database, world, service)
    view = run(database, service.get, who, draft)
    assert view["draft"]["status"] == "awaiting_review", view["draft"]["gate_findings"]
    assert view["pending"] is None
    assert counts(database, world, draft) == (1, len(view["claims"]), 0, 0)
    assert len(audits(database, world["org"], "draft.generated")) == 1


def test_calculation_and_export_give_the_same_result_with_the_model_stopped(
    database, world, export_contracts, stub
):
    kpi(database, world, {"2024": "82", "2025": "85"}, code="1.1.1")
    approved_draft(database, world)
    who, fid = owner(world), world["framework_id"]
    file, gaps = export(database, world), run(database, world["gaps"].run, who, fid)
    stub.stop()
    assert export(database, world).data == file.data
    assert (
        run(database, world["gaps"].run, who, fid)["coverage"]["criteria"]
        == gaps["coverage"]["criteria"]
    )
    assert export(database, world, "gaps").data
    assert stub.requests == []


def broken(sent):
    """الخادم يغلق الاتصال بلا رد على طلب الناقد وحده."""
    raise ConnectionResetError


def test_an_outage_between_the_draft_and_its_critique_loses_neither(database, world, stub):
    approved(database, world)
    service, _, harness = drafting(database, world, stub=stub)
    who = owner(world)
    draft = draft_id(run(database, service.request, who, body(world)))
    stub.critic = broken
    work(database, world, service)
    view = run(database, service.get, who, draft)
    assert view["draft"]["status"] == "awaiting_review", view["draft"]["gate_findings"]
    assert view["critique"]["status"] == "requested" and view["critique"]["retry_at"]
    stub.critic = lambda sent: {"notes": []}
    world["clock"].advance(days=1)
    harness.clock.advance(86_400)
    work(database, world, service)
    again = run(database, service.get, who, draft)
    assert again["critique"]["status"] == "completed"
    assert again["draft"]["text_ar"] == view["draft"]["text_ar"]
    drafted = [r for r in stub.requests if "<draft_context>" in r["messages"][-1]["content"]]
    assert len(drafted) == 1  # المسودة لم تُصغ ثانية
