"""T-205-link على PostgreSQL حقيقي: سعر النموذج غير المحلي مرجع بمصدر ودليل واعتماد شخص آخر، ولا
صافي بسعر بلا دليل ساري (C31؛ DS-07.R003، Q-337)."""

from __future__ import annotations

import itertools
import uuid
from decimal import Decimal

import psycopg
import pytest

from tests.integration.test_measurement_pg import (  # noqa: F401
    OWNER,
    REVIEWER,
    http,
    org_http,
    two_roles,
    world,
    zb_http,
)
from tests.integration.test_net_saving_pg import (  # noqa: F401
    LOCAL,
    RATE,
    compute,
    desk,
    hosted,
    lacking,
    linked,
    shown,
    verified,
)
from tests.integration.test_organization_api_pg import _as
from tests.integration.test_zb_baseline_pg import ROLES, SCOPES, audits, orgs, person  # noqa: F401
from tests.integration.test_zb_triage_pg import ok, refused
from tests.proposed_contracts import cost_contracts, roi_contracts, zb_contracts  # noqa: F401

MODEL = "p-test"
PRICE = {"kind": "model_price", "adapter": "pub", "model": MODEL, "value": "1000",
         "output_value": "4000", "name_ar": "سعر نموذج اختبار"}  # fmt: skip


def paid(desk, **fields):  # noqa: F811
    return hosted(desk, model=MODEL, **fields)  # 1000 مدخلة و 2000 مخرجة


def test_the_net_uses_the_approved_price_and_not_the_configured_one(desk):  # noqa: F811
    entry = desk.counted_saving()
    paid(desk, cost=Decimal("77"))
    assert "price_unapproved" in lacking(desk, entry)
    waiting = desk.reference(**PRICE, approve=False)
    assert "price_unapproved" in lacking(desk, entry)  # المعلق لا يكفي
    _as(desk.http, person(desk.org, REVIEWER))
    made = ok(desk.http.post(f"/measurement/references/{waiting['id']}/approve", json={}))
    assert (made["adapter"], made["model"], made["value"], made["output_value"]) == (
        "pub", MODEL, "1000", "4000")  # fmt: skip
    assert lacking(desk, entry) == ["not_computed"]
    done = ok(compute(desk, entry))["net"]  # (1000×1000 + 2000×4000) ÷ مليون = 9
    assert (done["model_cost"], done["amount"]) == ("9.00", "91.50")
    assert made["evidence_item_id"] in done["proof"]["output"]["evidence_item_ids"]
    checked = verified(desk, entry)["net"]
    assert checked["engine_id"] == "roi.net_priced" and checked["reproduced"] is True
    assert ok(compute(desk, entry))["net"] == done


def test_local_and_hosted_calls_add_up_each_at_its_reference(desk):  # noqa: F811
    entry = desk.counted_saving()
    linked(desk), paid(desk)
    desk.reference(**LOCAL)
    first = "price_unapproved"
    assert first in lacking(desk, entry)
    desk.reference(**{**PRICE, "currency": "USD", "value": "1", "output_value": "2"})
    assert lacking(desk, entry) == ["exchange_rate_unset"]
    desk.reference(**RATE)
    done = ok(compute(desk, entry))["net"]  # 15 + (0.001 + 0.004) × 3.6725 = 15.0183625
    assert done["model_cost"] == "15.02"


def test_a_price_is_for_its_own_model_and_from_its_own_day(desk):  # noqa: F811
    entry = desk.counted_saving()
    call = paid(desk, cost=Decimal("2"))
    desk.reference(**{**PRICE, "model": "other"})
    desk.reference(**{**PRICE, "adapter": "sov"})
    desk.reference(**PRICE, effective_from="2026-02-02")  # بعد بدء الفترة
    [missing] = [m for m in shown(desk, entry)["net"]["missing"] if m["code"] == "price_unapproved"]
    assert missing["items"] == [f"invocation:{call}"]
    assert refused(compute(desk, entry)) == "net_incomplete"


def test_unknown_usage_or_lapsed_evidence_still_stops_the_net(desk):  # noqa: F811
    entry = desk.counted_saving()
    paid(desk)
    made = desk.reference(**PRICE)
    ok(compute(desk, entry))
    desk.reject_evidence(made["evidence_item_id"])
    assert lacking(desk, entry) == ["reference_lapsed"]
    desk.reference(**PRICE)
    assert lacking(desk, entry) == ["not_computed"]
    paid(desk, output_tokens=None)
    assert lacking(desk, entry) == ["usage_unknown"]


@pytest.mark.parametrize(
    ("fields", "field"),
    [({"output_value": None}, "output_value"), ({"output_value": "0"}, "output_value"),
     ({"value": "0"}, "value"), ({"value": "0.0000001"}, "value"), ({"model": None}, "model"),
     ({"model": "a b"}, "model"), ({"adapter": "Pub"}, "model"), ({"adapter": "a/b"}, "model"),
     ({"source_ar": " "}, "source_ar"), ({"key": "x"}, "key"),
     ({"base_currency": "USD"}, "base_currency"), ({"kind": "local_model_cost"}, "adapter")],
)  # fmt: skip
def test_an_incomplete_price_is_refused(desk, fields, field):  # noqa: F811
    assert desk.reference(**{**PRICE, **fields}, status=422)["detail"]["field"] == field


def test_who_records_a_price_does_not_approve_it_and_it_needs_counted_evidence(desk):  # noqa: F811
    refusal = desk.reference(**PRICE, evidence_item_id=desk.evidence(approve=False), status=409)
    assert refusal["detail"]["code"] == "evidence_not_approved"
    both, item = two_roles(desk.org), desk.evidence()
    body = {**PRICE, "currency": "XTS", "source_ar": "سند", "effective_from": "2026-01-01",
            "evidence_item_id": item}  # fmt: skip
    _as(desk.http, both)
    made = ok(desk.http.post("/measurement/references", json=body))
    path = f"/measurement/references/{made['id']}/approve"
    assert desk.http.post(path, json={}).status_code == 403
    _as(desk.http, person(desk.org, REVIEWER))
    assert ok(desk.http.post(path, json={}))["status"] == "approved"
    for event in ("roi.reference_saved", "roi.reference_approved"):
        [found] = audits(desk.db, desk.org, event)[-1:]
        assert found["details"] == {"kind": "model_price", "key": f"pub/{MODEL}"}
    assert audits(desk.db, desk.org, "roi.write_rejected")


@pytest.mark.parametrize(("role", "scope"), list(itertools.product(ROLES, SCOPES)))
def test_permission_matrix(desk, role, scope):  # noqa: F811
    item, waiting = desk.evidence(), desk.reference(**PRICE, approve=False)
    _as(desk.http, person(desk.org, role, scope, desk.units))
    body = {**PRICE, "currency": "XTS", "source_ar": "سند", "effective_from": "2026-01-01",
            "evidence_item_id": item}  # fmt: skip
    saved = desk.http.post("/measurement/references", json=body)
    assert saved.status_code == (200 if (role, scope) == (OWNER, "tenant") else 403)
    decided = desk.http.post(f"/measurement/references/{waiting['id']}/approve", json={})
    assert decided.status_code == (200 if (role, scope) == (REVIEWER, "tenant") else 403)


def test_a_price_of_another_tenant_does_not_count(desk, orgs):  # noqa: F811
    made = desk.reference(**PRICE)
    _as(desk.http, person(orgs[1], REVIEWER))
    assert ok(desk.http.get("/measurement/references"))["items"] == []
    path = f"/measurement/references/{made['id']}/approve"
    assert desk.http.post(path, json={}).status_code == 404


def test_the_database_holds_the_shape_of_a_price(desk):  # noqa: F811
    made = desk.reference(**PRICE)
    copy = ("INSERT INTO measurement.reference_values (tenant_id, id, kind, key, name_ar, value,"
            " currency, source_ar, evidence_item_id, effective_from, created_by, created_at,"
            " output_value) SELECT tenant_id, %s, %s, %s, name_ar, value, currency, source_ar,"
            " evidence_item_id, effective_from, created_by, created_at, %s"
            " FROM measurement.reference_values WHERE id = %s")  # fmt: skip
    for kind, key, output in (
        ("model_price", "pub/x", None), ("model_price", "pub/x", 0), ("model_price", "pub", 1),
        ("local_model_cost", "local_model_cost", 1), ("exchange_rate", "usd/xts", None),
    ):  # fmt: skip
        with desk.db.owner_conn() as conn, pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(copy, (uuid.uuid4(), kind, key, output, made["id"]))
    with desk.db.owner_conn() as conn, pytest.raises(psycopg.errors.CheckViolation):
        conn.execute("UPDATE measurement.reference_values SET output_value = 9 WHERE id = %s",
                     (made["id"],))  # fmt: skip
