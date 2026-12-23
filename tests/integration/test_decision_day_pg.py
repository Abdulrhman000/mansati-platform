# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-202-order على PostgreSQL حقيقي: يوم القرار بمنطقة الجهة في دفتر القياس (C31) وربط الوظائف (C2،
C25)، وبلا منطقة UTC؛ ومشغّل القاعدة يحسب اليوم نفسه؛ وقيد مسجل يعيد بصمته بعد تغيير المنطقة
(Q-333 البند 4؛ DS-07.R003، DS-04.R006)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

import psycopg
import pytest

from app.engines.api import v1_hub
from app.identity.api import local_day
from app.organization.holders import HolderService
from app.shared.tenancy import tenant_scope
from app.zero_bureaucracy.api import TriageService
from tests.integration.test_measurement_pg import FEB, NOW, REVIEWER, world  # noqa: F401
from tests.integration.test_measurement_pg import http as ledger_http  # noqa: F401
from tests.integration.test_organization_api_pg import _as
from tests.integration.test_organization_api_pg import http as org_http  # noqa: F401
from tests.integration.test_position_holders_pg import linked
from tests.integration.test_zb_baseline_pg import http as zb_http  # noqa: F401
from tests.integration.test_zb_baseline_pg import orgs, person  # noqa: F401
from tests.integration.test_zb_triage_pg import (
    NOTE,
    accountable,
    decide,
    ok,
    refused,
    reviewer_user,
    sop_run,
)
from tests.proposed_contracts import link_contracts, roi_contracts, zb_contracts  # noqa: F401

RIYADH = "Asia/Riyadh"


@pytest.fixture
def http(ledger_http):
    return ledger_http


def midnight(year, month, day):
    """نصف ساعة بعد منتصف ليل الرياض: في UTC ما زال اليوم السابق."""
    return datetime(year, month, day, 0, 30, tzinfo=UTC) - timedelta(hours=3)


def zone(database, org, name):
    with database.owner_conn() as conn:
        conn.execute("UPDATE identity.tenants SET timezone = %s WHERE id = %s", (name, org.id))


@pytest.fixture(params=[RIYADH, None], ids=["riyadh", "unset"])
def riyadh(request, database, orgs):
    """هل الجهة بتوقيت الرياض؟ وإلا فبلا منطقة: UTC."""
    zone(database, orgs[0], request.param)
    return request.param is not None


def test_the_day_is_the_tenants_and_defaults_to_utc(database, orgs):
    a, b = orgs
    at = midnight(2026, 3, 1)
    for name, day in ((RIYADH, date(2026, 3, 1)), (None, date(2026, 2, 28)),
                      ("America/New_York", date(2026, 2, 28)),
                      ("No/Such_Zone", date(2026, 2, 28))):  # fmt: skip
        zone(database, a, name)
        with database.app_scope(a.id) as conn:
            assert local_day(conn, a.id, at) == day
            assert local_day(conn, b.id, at) == date(2026, 2, 28)  # لا تُقرأ منطقة مستأجر آخر


def test_a_period_closes_at_the_tenants_midnight(world, riyadh):
    body = world.ready()
    world.http.app.state.measurement._clock = lambda: midnight(2026, 3, 1)
    response = world.record(body)
    if riyadh:
        assert ok(response)["amount"] == "100.50"
    else:
        assert refused(response) == "period_open"


def test_an_output_approved_after_local_midnight_belongs_to_the_new_day(world, riyadh):
    """اعتُمد المسار بعد منتصف ليل 1 فبراير بتوقيت الجهة: ليس قبل بدء فبراير."""
    world.reference()
    state = world.http.app.state
    at = midnight(2026, 2, 1)
    state.zb_triage = TriageService(50, v1_hub(clock=lambda: at), lambda: at)
    doc = world.approved_output("PR-8")
    world.link(doc=doc)
    body = {"procedure_id": doc["id"], "period": FEB, **world.measured_period(doc=doc)}
    response = world.record(body)
    if riyadh:
        assert refused(response) == "output_not_approved"
    else:
        ok(response)


def test_a_cost_takes_effect_on_the_tenants_day(world, riyadh):
    world.reference(effective_from="2026-03-01")
    world.http.app.state.measurement._clock = lambda: midnight(2026, 3, 1)
    _as(world.http, person(world.org, REVIEWER))
    assert ok(world.http.get("/measurement/references"))["hour_cost_set"] is riyadh


def avoided(world, at):
    """تجنب تكلفة لمخرج اعتُمد في اللحظة ``at``."""
    world.svc._clock = lambda: at
    output = world.evidence()
    world.svc._clock = lambda: NOW
    return world.record({"reference_key": "study", "output_evidence_id": output}, "cost-avoidance")


def verified(world, entry):
    _as(world.http, person(world.org, REVIEWER))
    return ok(world.http.get(f"/measurement/entries/{entry['id']}/verification"))


def test_avoidance_falls_in_the_year_of_the_tenants_day(world, riyadh):
    world.median()
    response = avoided(world, midnight(2026, 1, 1))
    if riyadh:
        assert ok(response)["from"] == "2026-01-01"
    else:
        assert refused(response) == "median_unset"  # الوسيط يسري من 2026-01-01


def test_a_recorded_entry_reproduces_its_hash_after_the_zone_changes(world, database):
    zone(database, world.org, RIYADH)
    world.median()
    entry = ok(avoided(world, midnight(2026, 1, 1)))
    ok(world.decide(entry))
    before = verified(world, entry)
    zone(database, world.org, None)
    after = verified(world, entry)
    assert after == before and after["reproduced"]
    _as(world.http, person(world.org, REVIEWER))
    assert ok(world.http.get(f"/measurement/entries/{entry['id']}"))["from"] == "2026-01-01"


def test_a_pending_entry_whose_day_moved_is_recorded_anew(world, database):
    """الوسيط نفسه واليوم تغير: القيد يطالب بسنة لم تعد سنته، فلا يُعتمد."""
    zone(database, world.org, RIYADH)
    world.median(effective_from="2025-01-01")
    entry = ok(avoided(world, midnight(2026, 1, 1)))
    zone(database, world.org, None)
    assert refused(world.decide(entry)) == "inputs_changed"


# --- ربط الوظائف ---


@pytest.fixture
def links(world, link_contracts, database):
    """خطوة مقترح حذفها، وصاحب A فيها، والساعة بعد منتصف ليل 2 مارس بتوقيت الرياض."""
    at, state = midnight(2026, 3, 2), world.http.app.state
    state.zb_triage = TriageService(50, v1_hub(clock=lambda: at), lambda: at)
    _, triaged = sop_run(world.http, world.org, pattern="WP-11")
    return at, triaged, accountable(database, world.org, 1), reviewer_user(database, world.org)


def test_the_holder_of_the_local_day_approves(world, links, riyadh, database):
    _, triaged, owner, holder = links
    linked(world.http, world.org, owner, holder.user_id, "2026-03-02")
    _as(world.http, holder)
    body = {"accountable_position_id": owner, "note_ar": NOTE}
    response = decide(world.http, triaged, 1, **body)
    if riyadh:
        ok(response)  # الكود ومشغّل القاعدة يتفقان على 2 مارس
    else:
        assert refused(response) == "accountable_vacant"


def test_the_database_guards_the_same_local_day(world, links, riyadh, database):
    at, triaged, owner, holder = links
    old = linked(world.http, world.org, owner, holder.user_id, "2026-01-01", "2026-03-01")["id"]
    new = linked(world.http, world.org, owner, holder.user_id, "2026-03-02")["id"]
    good, bad = (new, old) if riyadh else (old, new)
    query = (
        "UPDATE zero_bureaucracy.triage_decisions SET status = 'approved', decided_by = %s,"
        " decided_at = %s, accountable_position_id = %s, accountable_link_id = %s,"
        " note_ar = 'مرجع' WHERE id = %s"
    )
    decision = uuid.UUID(triaged["steps"][0]["decision"]["id"])
    with database.owner_conn() as conn:
        with pytest.raises(psycopg.errors.CheckViolation), tenant_scope(conn, world.org.id):
            conn.execute(query, (holder.user_id, at, owner, bad, decision))
        with tenant_scope(conn, world.org.id):
            assert conn.execute(query, (holder.user_id, at, owner, good, decision)).rowcount == 1


def test_todays_holder_is_todays_in_the_tenants_zone(world, links, riyadh, monkeypatch):
    at, _, owner, holder = links
    linked(world.http, world.org, owner, holder.user_id, "2026-03-02")
    monkeypatch.setattr(HolderService.__init__, "__defaults__", (lambda: at,))
    _as(world.http, person(world.org, REVIEWER))
    shown = ok(world.http.get(f"/org/positions/{owner}/holder"))
    assert (shown["on"], shown["state"]) == (
        ("2026-03-02", "held") if riyadh else ("2026-03-01", "vacant"))  # fmt: skip
