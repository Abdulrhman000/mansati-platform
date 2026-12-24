# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-207-cont على PostgreSQL حقيقي: ما يعيده الدفتر الآن يطابق مقترح ``roi-entry`` في كل نوع وحالة،
في القائمة وفي بطاقة القيد (C31)."""

from __future__ import annotations

import pytest

from app.policy.api import Role
from app.shared.contracts import validate
from tests.integration.test_measurement_pg import (  # noqa: F401
    FEB,
    MAR,
    cascade_of,
    http,
    org_http,
    orgs,
    world,
    zb_http,
)
from tests.integration.test_net_saving_pg import LOCAL, compute, linked
from tests.integration.test_organization_api_pg import _as
from tests.integration.test_premium_reports_pg import avoided
from tests.integration.test_zb_baseline_pg import person
from tests.integration.test_zb_triage_pg import ok
from tests.proposed_contracts import (  # noqa: F401
    cost_contracts,
    roi_contracts,
    roi_entry_contract,
    zb_contracts,
)


@pytest.fixture
def desk(world, cost_contracts, roi_entry_contract):
    return world


def checked(desk):
    """كل القيود من القائمة ومن بطاقاتها، بعد فحصها على العقد."""
    _as(desk.http, person(desk.org, Role.REVIEWER))
    listed = ok(desk.http.get("/measurement/entries"))["items"]
    for entry in listed:
        validate("roi-entry", entry)
        whole = ok(desk.http.get(f"/measurement/entries/{entry['id']}"))
        validate("roi-entry", whole)
        assert {k: whole[k] for k in entry} == entry
    return listed


def test_every_kind_and_state_of_the_ledger_fits_the_contract(desk):
    body = desk.ready()
    first, second = (ok(desk.record({**body, "period": p})) for p in (FEB, MAR))
    ok(desk.decide(first))
    ok(desk.decide(second, "reject", note_ar="فترة مكررة"))
    linked(desk)
    desk.reference(**LOCAL)
    ok(compute(desk, first))
    chain = cascade_of(desk, first, desk.procedure("PR-20"), desk.procedure("PR-21"))
    cascade = ok(desk.decide(ok(desk.record(chain, "cascade"))))
    ok(desk.decide(cascade, "withdraw", note_ar="سجل ربط أحدث"))
    avoided(desk)
    states = {(e["kind"], e["status"]) for e in checked(desk)}
    assert states == {("direct_saving", "approved"), ("direct_saving", "rejected"),
                      ("cascade", "withdrawn"), ("cost_avoidance", "approved")}  # fmt: skip
    desk.reject_evidence(first["evidence_item_ids"][0])
    [lapsed] = [e for e in checked(desk) if e["id"] == first["id"]]
    assert lapsed["lapsed"] and lapsed["counts"] is False


def test_hours_without_a_cost_and_shared_savings_fit_the_contract(desk):
    desk.link()
    body = desk.body(**desk.measured_period())
    item = desk.evidence()
    split = {
        "contributors": [{"key": "form", "name_ar": "نموذج موحد"},
                         {"key": "agent", "name_ar": "وكيل"}],
        "coalitions": [{"members": [k], "value": v, "evidence_item_ids": [item]}
                       for k, v in (("agent", "1"), ("form", "2"))],
    }  # fmt: skip
    ok(desk.record({**body, **split}))
    [entry] = checked(desk)
    assert entry["amount"] is None and entry["attribution_record_id"]
