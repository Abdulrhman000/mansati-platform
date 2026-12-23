"""T-205-cost على PostgreSQL حقيقي: لا صافي إلا بوفر محتسب واستدعاءات مربوطة ومراجع معتمدة، وما لا
صلة له يُعدّ ولا يُوزَّع، والبصمة نفسها عند الإعادة (C31، C9؛ DS-07.R003، Q-331، Q-332)."""

from __future__ import annotations

import itertools
import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

import psycopg
import pytest

from app.audit.api import Actor
from app.measurement.view import GROSS_AR
from app.model_gateway.invocations import PgInvocationLog
from app.model_gateway.routing import AdapterClass
from app.policy.api import Role
from tests.integration.test_measurement_pg import (  # noqa: F401
    CONTRIBUTOR,
    OWNER,
    REVIEWER,
    http,
    org_http,
    two_roles,
    world,
    zb_http,
)
from tests.integration.test_organization_api_pg import _as
from tests.integration.test_zb_baseline_pg import audits, orgs, person  # noqa: F401
from tests.integration.test_zb_triage_pg import ok, refused
from tests.proposed_contracts import (  # noqa: F401
    cost_contracts,
    roi_contracts,
    without_cost_contracts,
    zb_contracts,
)
from tests.unit.test_model_gateway_invocations import invocation

GATEWAY = Actor(type="system", id="model_gateway")
IN_FEB = datetime(2026, 2, 10, 9, 0, tzinfo=UTC)
LOCAL = {"kind": "local_model_cost", "value": "5000", "name_ar": "تشغيل النموذج المحلي"}
RATE = {"kind": "exchange_rate", "value": "3.6725", "base_currency": "USD",
        "name_ar": "سعر صرف"}  # fmt: skip


@pytest.fixture
def desk(world, cost_contracts):  # noqa: F811
    return world


def call(world, **fields):  # noqa: F811
    """استدعاء محلي بـ 3000 توكن في فبراير، بلا صلة ما لم تُذكر."""
    made = invocation(**{"tenant_id": world.org.id, "started_at": IN_FEB, "input_tokens": 1000,
                         "output_tokens": 2000, "cost": Decimal(0), **fields})  # fmt: skip
    PgInvocationLog(world.db.app).record(made, GATEWAY)
    return str(made.id)


def linked(world, **fields):  # noqa: F811
    return call(world, procedure_id=uuid.UUID(world.doc["id"]), **fields)


def hosted(world, **fields):  # noqa: F811
    return linked(world, adapter_name="pub", adapter_class=AdapterClass.HOSTED_PUBLIC,
                  **{"cost": Decimal("2"), **fields})  # fmt: skip


def shown(world, entry):  # noqa: F811
    _as(world.http, person(world.org, REVIEWER))
    return ok(world.http.get(f"/measurement/entries/{entry['id']}"))


def lacking(world, entry):  # noqa: F811
    net = shown(world, entry)["net"]
    assert net["amount"] is net["model_cost"] is net["label_ar"] is None
    assert all(m["message_ar"] for m in net["missing"])
    return [m["code"] for m in net["missing"]]


def compute(world, entry, who=None):  # noqa: F811
    _as(world.http, who or person(world.org, CONTRIBUTOR))
    return world.http.post(f"/measurement/entries/{entry['id']}/net-saving")


def verified(world, entry):  # noqa: F811
    _as(world.http, person(world.org, REVIEWER))
    return ok(world.http.get(f"/measurement/entries/{entry['id']}/verification"))


# --- المدخلات الثلاثة ---


def test_a_net_saving_appears_only_when_the_three_inputs_exist(desk):
    entry = ok(desk.record(desk.ready()))
    linked(desk)
    assert lacking(desk, entry) == ["entry_not_counted"]  # 1: وفر لم يُعتمد
    ok(desk.decide(entry))
    assert lacking(desk, entry) == ["local_cost_unset"]  # 3: لا مرجع معتمد
    assert refused(compute(desk, entry)) == "net_incomplete"
    desk.reference(**LOCAL, approve=False)
    assert lacking(desk, entry) == ["local_cost_unset"]
    desk.reference(**LOCAL)
    assert lacking(desk, entry) == ["not_computed"]
    done = ok(compute(desk, entry))
    assert (done["net"]["model_cost"], done["net"]["amount"], done["net"]["currency"]) == (
        "15.00", "85.50", "XTS")  # fmt: skip  # 3000 × 5000 ÷ مليون؛ 100.50 − 15
    assert done["net"]["missing"] == [] and "بعد خصم" in done["net"]["label_ar"]
    assert (done["amount"], done["gross_ar"]) == ("100.50", GROSS_AR)  # المعتمد لا يتغير
    [total] = desk.summary()["currencies"]
    assert (total["net"]["amount"], total["net"]["model_cost"]) == ("85.50", "15.00")
    assert total["direct_saving"]["amount"] == "100.50"


def test_without_linked_calls_the_saving_stays_gross_and_the_rest_is_only_counted(desk):
    """ما لا صلة له يُعدّ، وما له وكيل بلا إجراء كذلك؛ لا يُنسب أي منهما إلى الإجراء."""
    entry = desk.counted_saving()
    desk.reference(**LOCAL)
    call(desk), call(desk, department_id=uuid.uuid4()), call(desk, agent_id=uuid.uuid4())
    call(desk, procedure_id=uuid.uuid4())
    linked(desk, status="blocked_by_cap", input_tokens=None, output_tokens=None)
    assert lacking(desk, entry) == ["no_linked_calls"]
    assert refused(compute(desk, entry)) == "net_incomplete"
    assert shown(desk, entry)["model_calls"] == {"unlinked": 2, "agent_only": 1}
    summary = desk.summary()
    assert summary["model_calls"] == {"unlinked": 2, "agent_only": 1}
    [total] = summary["currencies"]
    assert total["net"] == {"amount": None, "model_cost": None, "label_ar": None, "missing": [
        {"entry_id": entry["id"], "codes": ["no_linked_calls"]}]}  # fmt: skip
    assert summary["gross_ar"] == GROSS_AR
    linked(desk)  # يُخصم المربوط وحده
    assert ok(compute(desk, entry))["net"]["model_cost"] == "15.00"


def test_a_cost_in_another_currency_needs_its_exchange_rate(desk):
    entry = desk.counted_saving()
    linked(desk)
    desk.reference(**{**LOCAL, "currency": "USD", "value": "1000"})
    assert lacking(desk, entry) == ["exchange_rate_unset"]
    desk.reference(**{**RATE, "currency": "EUR"})  # زوج آخر
    desk.reference(**{**RATE, "base_currency": "XTS", "currency": "USD"})  # العكس لا يُستنتج
    desk.reference(**RATE, effective_from="2026-02-02")  # بعد بدء الفترة
    missing = shown(desk, entry)["net"]["missing"]
    assert [m["items"] for m in missing] == [["usd_xts"]]
    made = desk.reference(**RATE)
    assert (made["key"], made["base_currency"], made["value"]) == ("usd_xts", "USD", "3.6725")
    done = ok(compute(desk, entry))  # 3000 × 1000 ÷ مليون × 3.6725 = 11.0175
    assert (done["net"]["model_cost"], done["net"]["amount"]) == ("11.02", "89.48")
    assert verified(desk, entry)["reproduced"] is True


def test_a_configured_hosted_price_is_not_an_approved_figure(desk):
    entry = desk.counted_saving()
    desk.reference(**RATE)
    paid = hosted(desk)
    [missing] = shown(desk, entry)["net"]["missing"]
    assert (missing["code"], missing["items"]) == ("price_unapproved", [f"invocation:{paid}"])
    assert refused(compute(desk, entry)) == "net_incomplete"


@pytest.mark.parametrize(
    ("fields", "code"),
    [({"input_tokens": None}, "usage_unknown"),
     ({"status": "timeout", "input_tokens": None, "output_tokens": None}, "usage_unknown"),
     ({"cost": Decimal(0)}, "price_unknown"), ({"cost": None, "currency": None}, "price_unknown")],
)  # fmt: skip
def test_an_unknown_cost_is_never_taken_as_zero(desk, fields, code):
    entry = desk.counted_saving()
    desk.reference(**RATE)
    bad = hosted(desk, **fields)
    assert code in lacking(desk, entry)
    [missing] = [m for m in shown(desk, entry)["net"]["missing"] if m["code"] == code]
    assert (missing["items"], missing["count"]) == ([f"invocation:{bad}"], 1)


def test_a_cost_above_the_saving_is_shown_as_a_loss(desk):
    entry = desk.counted_saving()
    linked(desk)
    desk.reference(**{**LOCAL, "value": "50000"})
    assert ok(compute(desk, entry))["net"]["amount"] == "-49.50"


# --- المراجع ---


@pytest.mark.parametrize("body", [LOCAL, RATE])
def test_the_new_references_follow_the_hour_cost_rules(desk, body):
    assert desk.reference(**{**body, "value": "0"}, status=422)["detail"]["field"] == "value"
    for fields, field in (({"value": "0.0000001"}, "value"), ({"source_ar": " "}, "source_ar"),
                          ({"key": "x"}, "key"), ({"tolerance": "0.1"}, "key")):  # fmt: skip
        assert desk.reference(**{**body, **fields}, status=422)["detail"]["field"] == field
    waiting = desk.evidence(approve=False)
    refusal = desk.reference(**body, evidence_item_id=waiting, status=409)
    assert refusal["detail"]["code"] == "evidence_not_approved"
    both, item = two_roles(desk.org), desk.evidence()
    _as(desk.http, both)
    made = ok(desk.http.post("/measurement/references", json={
        "currency": "XTS", "source_ar": "سند", "effective_from": "2026-01-01",
        "evidence_item_id": item, **body}))  # fmt: skip
    path = f"/measurement/references/{made['id']}/approve"
    assert desk.http.post(path, json={}).status_code == 403  # من سجله لا يعتمده
    _as(desk.http, person(desk.org, REVIEWER))
    assert ok(desk.http.post(path, json={}))["status"] == "approved"


@pytest.mark.parametrize(
    "fields",
    [{"base_currency": None}, {"base_currency": "XTS"}, {"base_currency": "usd"},
     {"kind": "hour_cost"}, {"kind": "local_model_cost"}],
)  # fmt: skip
def test_a_currency_pair_belongs_to_the_exchange_rate_alone(desk, fields):
    body = {**RATE, "value": "3", **fields}
    assert desk.reference(**body, status=422)["detail"]["field"] == "base_currency"


def test_the_last_approved_reference_wins_and_an_old_net_is_not_shown_for_it(desk):
    entry = desk.counted_saving()
    linked(desk)
    desk.reference(**LOCAL)
    first = ok(compute(desk, entry))["net"]
    assert ok(compute(desk, entry))["net"] == first  # بالمدخلات نفسها لا سجل جديد
    for value, cost in (("7000", "21.00"), ("4000", "12.00"), ("6000", "18.00")):
        desk.reference(**{**LOCAL, "value": value})  # الساعة ثابتة: رقم القاعدة يرتب
        assert lacking(desk, entry) == ["not_computed"]
        assert ok(compute(desk, entry))["net"]["model_cost"] == cost
    linked(desk)
    assert lacking(desk, entry) == ["not_computed"]
    with desk.db.app_scope(desk.org.id) as conn:
        [count] = conn.execute("SELECT count(*) FROM measurement.net_savings").fetchone()
    assert count == 4


def test_a_reference_whose_evidence_lapsed_stops_the_net(desk):
    entry = desk.counted_saving()
    linked(desk)
    made = desk.reference(**LOCAL)
    ok(compute(desk, entry))
    desk.reject_evidence(made["evidence_item_id"])
    assert lacking(desk, entry) == ["reference_lapsed"]
    assert desk.summary()["currencies"][0]["net"]["amount"] is None


# --- الحساب والزمن ---


def test_days_follow_the_tenant_timezone(desk):
    with desk.db.owner_conn() as conn:
        conn.execute("UPDATE identity.tenants SET timezone = 'Asia/Riyadh' WHERE id = %s",
                     (desk.org.id,))  # fmt: skip
    entry = desk.counted_saving()
    desk.reference(**LOCAL)
    inside = linked(desk, started_at=datetime(2026, 1, 31, 21, 30, tzinfo=UTC))
    linked(desk, started_at=datetime(2026, 2, 28, 21, 30, tzinfo=UTC))
    call(desk, started_at=datetime(2026, 2, 28, 20, 59, tzinfo=UTC))
    done = ok(compute(desk, entry))
    assert done["net"]["model_cost"] == "15.00" and done["model_calls"]["unlinked"] == 1
    assert [c["id"] for c in done["net"]["proof"]["inputs"]["calls"]] == [inside]


def test_the_record_recomputes_to_the_same_hash(desk):
    entry = desk.counted_saving()
    for minutes in range(3):
        linked(desk, started_at=IN_FEB + timedelta(minutes=minutes))
    desk.reference(**LOCAL)
    assert verified(desk, entry)["net"] is None
    done = ok(compute(desk, entry))
    checked = verified(desk, entry)
    assert checked["reproduced"] is checked["net"]["reproduced"] is True
    assert checked["net"]["engine_id"] == "roi.net_saving"
    assert checked["net"]["output_hash"] == checked["net"]["saved_output_hash"]
    assert checked["net"]["decision_record_id"] == done["net"]["decision_record_id"]


def test_one_entry_without_a_net_leaves_the_total_without_one(desk):
    """مجموع صافي بعض القيود بجوار وفرها كلها يضلل، والأصناف الثلاثة لا تُجمع."""
    body = desk.ready()
    entry = ok(desk.record(body))
    ok(desk.decide(entry))
    march = ok(desk.record({**body, "period": "2026-03"}))
    ok(desk.decide(march))
    linked(desk)
    desk.reference(**LOCAL)
    ok(compute(desk, entry))
    [total] = desk.summary()["currencies"]
    assert total["net"]["amount"] is None
    assert total["net"]["missing"] == [{"entry_id": march["id"], "codes": ["no_linked_calls"]}]
    [february] = desk.summary(to="2026-02-28")["currencies"]
    assert february["net"]["amount"] == "85.50" and "total" not in february
    assert february["cost_avoidance"]["amount"] == february["cascade"]["amount"] == "0.00"


def test_the_net_is_for_a_measured_amount_alone(desk):
    desk.link()
    hours = ok(desk.record(desk.body(**desk.measured_period())))
    ok(desk.decide(hours))
    assert lacking(desk, hours) == ["no_amount"]
    desk.median()
    avoided = ok(desk.record({"reference_key": "study", "output_evidence_id": desk.evidence()},
                             "cost-avoidance"))  # fmt: skip
    ok(desk.decide(avoided))
    assert shown(desk, avoided)["net"] is None
    assert refused(compute(desk, avoided)) == "not_measured"


# --- الصلاحيات والعزل والتدقيق والقاعدة ---


@pytest.mark.parametrize(
    ("role", "scope"),
    list(itertools.product([None, *Role], ["tenant", "department", "other_department"])),
)
def test_permission_matrix(desk, role, scope):
    entry = desk.counted_saving()
    linked(desk)
    held = desk.evidence(unit_id=str(desk.units["S1.D1"]))
    desk.reference(**LOCAL, evidence_item_id=held)
    who = person(desk.org, role, scope, desk.units)
    allowed = role in (OWNER, CONTRIBUTOR) and scope != "other_department"
    assert compute(desk, entry, who).status_code == (200 if allowed else 403)
    if not allowed:
        assert audits(desk.db, desk.org, "roi.net_saving_recorded") == []


def test_a_department_does_not_cite_reference_evidence_it_cannot_read(desk):
    """كقاعدة تسجيل القيد: دليل على مستوى الجهة لا يستند إليه من لا يقرؤه."""
    entry = desk.counted_saving()
    linked(desk)
    desk.reference(**LOCAL)
    who = person(desk.org, CONTRIBUTOR, "department", desk.units)
    assert compute(desk, entry, who).status_code == 403
    assert ok(compute(desk, entry))["net"]["amount"] == "85.50"


def test_another_tenant_neither_computes_nor_pays_for_it(desk, orgs):  # noqa: F811
    entry = desk.counted_saving()
    linked(desk)
    desk.reference(**LOCAL)
    assert compute(desk, entry, person(orgs[1], CONTRIBUTOR)).status_code == 404
    linked(desk, tenant_id=orgs[1].id)
    assert ok(compute(desk, entry))["net"]["model_cost"] == "15.00"
    with desk.db.app_scope(orgs[1].id) as conn:
        [count] = conn.execute("SELECT count(*) FROM measurement.net_savings").fetchone()
    assert count == 0


def test_the_write_is_audited_without_an_amount(desk):
    entry = desk.counted_saving()
    compute(desk, entry)
    linked(desk)
    desk.reference(**LOCAL)
    done = ok(compute(desk, entry))
    ok(compute(desk, entry))
    [event] = audits(desk.db, desk.org, "roi.net_saving_recorded")
    assert event["details"] == {"decision_record_id": done["net"]["decision_record_id"],
                                "calls": 1, "evidence": 7}  # fmt: skip
    [refusal] = audits(desk.db, desk.org, "roi.write_rejected")
    assert refusal["details"] == {"operation": "net_saving_record", "code": "net_incomplete"}


def test_the_database_guards_the_net_and_the_references(desk):
    entry = desk.counted_saving()
    linked(desk)
    made = desk.reference(**LOCAL)
    ok(compute(desk, entry))
    insert = ("INSERT INTO measurement.net_savings (tenant_id, entry_id, model_cost, amount,"
              " currency, decision_record_id, created_by, created_at) SELECT tenant_id, entry_id,"
              " model_cost, amount + %s, %s, decision_record_id, created_by, created_at"
              " FROM measurement.net_savings")  # fmt: skip
    copy = ("INSERT INTO measurement.reference_values (tenant_id, id, kind, key, name_ar, value,"
            " currency, source_ar, evidence_item_id, effective_from, created_by, created_at)"
            " SELECT tenant_id, gen_random_uuid(), %s, %s, name_ar, %s, currency, source_ar,"
            " evidence_item_id, effective_from, created_by, created_at"
            " FROM measurement.reference_values WHERE id = %s")  # fmt: skip
    statements = [
        (insert, (1, "XTS")), (insert, (0, "USD")),
        ("UPDATE measurement.net_savings SET amount = 1", ()),
        ("DELETE FROM measurement.net_savings", ()), ("TRUNCATE measurement.net_savings", ()),
        (copy, ("exchange_rate", "usd_eur", 3, made["id"])),
        (copy, ("exchange_rate", "xts_xts", 1, made["id"])),
        (copy, ("local_model_cost", "other", 3, made["id"])),
        (copy, ("hour_cost", "hour_cost", Decimal("1.234"), made["id"])),
    ]  # fmt: skip
    for sql, args in statements:
        with desk.db.owner_conn() as conn, pytest.raises(psycopg.errors.CheckViolation):
            conn.execute(sql, args)
    with (
        desk.db.app_scope(desk.org.id) as conn,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        conn.execute("UPDATE model_gateway.invocations SET procedure_id = NULL")


def test_before_the_contract_the_ledger_works_and_the_net_waits(world, without_cost_contracts):  # noqa: F811
    entry = world.counted_saving()
    linked(world)  # الصلة تُحفظ من الآن
    world.reference(**LOCAL)
    assert lacking(world, entry) == ["not_computed"]
    assert refused(compute(world, entry)) == "contract_pending"
    assert world.summary()["currencies"][0]["direct_saving"]["amount"] == "100.50"
    assert verified(world, entry)["reproduced"] is True
