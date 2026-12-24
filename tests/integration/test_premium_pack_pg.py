# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-207-cont على PostgreSQL حقيقي: حزمة أدلة التميز (DS-07.R004، A1): قبل وبعد عبر الأشهر، وسجل أثر
ببصماته، وتوزيع على الخدمات والإدارات، ومتطلبات الإطار وأوزانه من نسخته المنشورة بمرجعها وحده."""

from __future__ import annotations

import itertools
import uuid
from datetime import UTC, datetime

import pytest

from app.framework.api import published
from app.measurement.api import LedgerService
from app.reports.export import texts
from app.reports.premium import pack
from app.reports.premium.story import plain
from tests import framework_samples as f
from tests.evidence_helpers import person as licensed
from tests.integration.test_evidence_pg import run
from tests.integration.test_framework_pg import service as framework_service
from tests.integration.test_measurement_pg import (  # noqa: F401
    FEB,
    MAR,
    OWNER,
    REVIEWER,
    http,
    org_http,
    orgs,
    world,
    zb_http,
)
from tests.integration.test_premium_reports_pg import (  # noqa: F401
    ask,
    avoided,
    by_key,
    codes,
    desk,
    drawer_holds,
    lines,
    proof,
    report,
)
from tests.integration.test_zb_baseline_pg import ROLES, SCOPES, audits, person
from tests.integration.test_zb_triage_pg import ok, refused
from tests.proposed_contracts import (  # noqa: F401
    cost_contracts,
    roi_contracts,
    zb_contracts,
)

PACK = "excellence-evidence-pack"
YEAR = {"from_month": "2026-01", "to_month": "2026-06", "audience_level": "top_leadership"}


@pytest.fixture
def filed(desk):
    """قيدان في شهرين على إجراء واحد، وإطار ``desk`` المنشور."""
    fid = next(iter(desk.nodes.values())).framework_id
    desk.period = {**YEAR, "framework_id": str(fid)}
    body = desk.ready()
    desk.entries = [ok(desk.decide(ok(desk.record({**body, "period": p})))) for p in (FEB, MAR)]
    return desk


def about(shown, code):
    return [m["about_ar"] for m in shown["missing"] if m["code"] == code]


def test_before_and_after_come_from_the_record_of_each_month(filed):
    shown = proof(filed, PACK, **filed.period)
    rows = {
        k: [x for x in shown["figures"] if x["key"] == k] for k in ("before", "after", "volume")
    }
    assert {k: [x["value"] for x in v] for k, v in rows.items()} == {
        "before": ["3", "3"], "after": ["2.5", "2.5"], "volume": ["10", "10"]}  # fmt: skip
    for key, path in (("before", "output.baseline_hours"), ("after", "output.actual_hours"),
                      ("volume", "inputs.volume.value")):  # fmt: skip
        assert [x["decision_records"][0] for x in rows[key]] == [
            {"id": e["decision_record_id"], "path": path} for e in filed.entries]  # fmt: skip
        assert all(x["evidence_item_ids"] for x in rows[key])
    assert rows["before"][0]["evidence_item_ids"] != rows["after"][0]["evidence_item_ids"]
    text = lines(report(filed, PACK, **filed.period).content)
    drawer_holds(shown, text)
    assert "3 ساعة [F-3]" in text and "2.5 ساعة [F-4]" in text


def test_the_register_ties_each_entry_to_its_record_and_hashes(filed):
    text = lines(report(filed, PACK, **filed.period).content)
    for e in filed.entries:
        assert {e["id"], e["decision_record_id"], e["proof"]["input_hash"],
                e["proof"]["output_hash"]} <= set(text)  # fmt: skip
        events = [a for name in ("roi.entry_recorded", "roi.entry_approved")
                  for a in audits(filed.db, filed.org, name)]  # fmt: skip
        assert [a["resource"]["id"] for a in events].count(e["id"]) == 2
    event = audits(filed.db, filed.org, "export.generated")[-1]
    assert event["resource"] == {"type": "report", "id": filed.period["framework_id"]}
    assert event["details"]["kind"] == PACK and "201" not in str(event["details"]["counts"])


def test_an_entry_that_does_not_recompute_stops_the_pack(filed, monkeypatch):
    monkeypatch.setattr(LedgerService, "verification", lambda *_: {"reproduced": False})
    assert refused(ask(filed, PACK, **filed.period)) == "not_reproduced"


def test_the_effect_is_split_by_service_and_department_without_mixing_kinds(filed):
    avoided(filed)  # يومه يوم اعتماد مخرجه، خارج المدة
    shown = proof(filed, PACK, **filed.period)
    direct = {x["claim_ar"].split(":")[0]: x["value"] for x in shown["figures"]
              if x["key"] == "direct"}  # fmt: skip
    names = list(direct)
    assert names[0] == "مجموع قيود المدة" and len(names) == 3
    assert names[1].startswith("خدمة PR-9") and names[2].startswith("إدارة ")
    assert set(direct.values()) == {"201.00"} and "avoidance" not in by_key(shown)
    assert shown["summary_figures"][0] == by_key({"figures": shown["figures"][:2]})["direct"]["ref"]
    assert about(shown, "no_transaction_numbers")


def test_an_avoidance_stays_in_its_total_and_is_named_as_not_distributed(filed):
    entry = avoided(filed)
    month = entry["from"][:7]
    filed.http.app.state.reports._clock = lambda: datetime(2027, 2, 1, tzinfo=UTC)
    shown = proof(filed, PACK, **{**filed.period, "from_month": month, "to_month": month})
    assert by_key(shown)["avoidance"]["value"] == entry["amount"]
    assert about(shown, "not_distributed") and about(shown, "no_measured_change")


def test_the_card_of_the_change_comes_with_the_pack(filed):
    [card] = proof(filed, PACK, **filed.period)["cards"]
    assert card["embedded"] and card["kind"] == "zb-decision"
    assert card["sha256"] in lines(report(filed, PACK, **filed.period).content)


# --- الإطار من مصدره ---


def test_requirements_and_evidence_are_those_of_the_published_framework(filed):
    text = lines(report(filed, PACK, **filed.period).content)
    leaves = [n for n in filed.nodes.values() if n.requirements]
    assert leaves and all(r.description_ar in text for n in leaves for r in n.requirements)
    shown = proof(filed, PACK, **filed.period)
    bare = [n for n in filed.nodes.values() if not n.requirements and n.code in "".join(
        about(shown, "no_evidence_rule"))]  # fmt: skip
    assert bare and about(shown, "no_counted_evidence")
    assert not any(n.code == "1.1.1" for n in bare)


def test_a_weight_without_its_reference_is_named_and_never_shown(filed):
    shown = proof(filed, PACK, **filed.period)
    unsourced = all(n.published_weight is None for n in filed.nodes.values())
    assert unsourced and len(about(shown, "weight_without_source")) == 1
    text = lines(report(filed, PACK, **filed.period).content)
    assert pack.LACKS["weight_without_source"] in text
    assert not any("الطبعة" in x and "الصفحة" in x and "PUB" in x for x in text)


def test_an_internal_award_shows_its_own_weights_as_the_tenants(filed, tmp_path):
    svc = framework_service(tmp_path)
    rows = f.minimal_rows("X-OWN", "جائزة داخلية")
    fid = run(filed.db, svc.import_xlsx, filed.org.admin(), f.xlsx(rows), "x.xlsx")["framework_id"]
    run(filed.db, svc.publish, f.publisher(filed.org), uuid.UUID(fid), 1)
    with filed.db.app_scope(filed.org.id) as conn:
        assert published(conn, uuid.UUID(fid))[0].published_weight is not None
    body = {**filed.period, "framework_id": fid}
    text = lines(report(filed, PACK, **body).content)
    assert f"60، {pack.OWN_WEIGHT}" in text
    assert not about(proof(filed, PACK, **body), "weight_without_source")


def of_pack(filed, tmp_path, pack_id):
    """أول إطار من حزمة المنصة، منشوراً لجهة الاختبار، وبنوده."""
    svc = framework_service(tmp_path)
    made = run(filed.db, svc.instantiate_pack, filed.org.admin(), pack_id)
    fid = uuid.UUID(made["frameworks"][0]["framework_id"])
    run(filed.db, svc.publish, f.publisher(filed.org), fid, 1)
    with filed.db.app_scope(filed.org.id) as conn:
        return fid, published(conn, fid)


def test_a_published_weight_shows_with_its_reference_edition_and_page(filed, tmp_path):
    fid, nodes = of_pack(filed, tmp_path, "adaep-collaborative-initiatives-2026")
    text = lines(report(filed, PACK, **{**filed.period, "framework_id": str(fid)}).content)
    sourced = [n for n in nodes if n.weight_source is not None]
    assert sourced
    for n in sourced:
        source = n.weight_source
        start = f"{plain(n.weight)}، {source.reference_id}، الطبعة {source.edition}"
        assert any(x.startswith(start) and f"الصفحة {source.page}" in x for x in text), n.code
    assert texts.REFERENCES in text


def test_an_iso_standard_has_no_weight_in_the_pack(filed, tmp_path):
    fid, _ = of_pack(filed, tmp_path, "iso-9001-2026")
    body = {**filed.period, "framework_id": str(fid)}
    assert len(about(proof(filed, PACK, **body), "weight_without_source")) == 1
    report(filed, PACK, **body)


# --- المدة والصلاحيات والعزل ---


def test_the_period_is_whole_closed_months(filed):
    def asked(**fields):
        return ask(filed, PACK, **{**filed.period, **fields})

    for wrong in ({"from_month": "2026-Q1"}, {"from_month": "2026-07"}, {"from_month": "2025-06"},
                  {"from_month": "0000-01"}):  # fmt: skip
        assert refused(asked(**wrong), 422) == "invalid_period"
    assert refused(asked(from_month="2026-12", to_month="2026-12")) == "period_open"
    assert asked(framework_id=str(uuid.uuid4())).status_code == 404
    assert refused(asked(audience_level="executive_staff"), 422) == "audience_conflict"


@pytest.mark.parametrize(("role", "scope"), list(itertools.product(ROLES, SCOPES)))
def test_permission_matrix(filed, role, scope):
    who = person(filed.org, role, scope, filed.units)
    allowed = role in (OWNER, REVIEWER) and scope == "tenant"
    for tail in ("", "/proof"):
        response = ask(filed, PACK, who, tail, **filed.period)
        assert response.status_code == (200 if allowed else 403), response.content[:200]


def test_another_tenant_gets_nothing(filed, orgs):
    assert ask(filed, PACK, licensed(orgs[1], OWNER), **filed.period).status_code == 404
