# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""تقدير الإعداد على PostgreSQL حقيقي (T-105-cont3، Q-311): مصفوفة الصلاحيات (دور × نطاق)، والعزل،
وأنه لا يصل إلى وزن ولا إلى ترتيب الفجوات ولا إلى إطار آخر (C3؛ DS-06.R002، DS-06.R004)."""

from __future__ import annotations

import itertools
import json
from uuid import UUID

import pytest

from app.framework.api import published
from app.framework.service import FrameworkInvalid
from app.gap_engine.service import GapService, GapSettings
from app.policy.api import Role
from tests import framework_samples as f
from tests.evidence_helpers import ledger, person
from tests.integration.test_auth_pg import _org
from tests.integration.test_framework_api_pg import ROLES, SCOPES, _as, http, subject  # noqa: F401
from tests.integration.test_framework_pg import T0, run, service

LABEL = "تقدير للإعداد، ليس وزناً رسمياً"


@pytest.fixture
def orgs(database):
    return _org(database, "prep-a"), _org(database, "prep-b")


def made(http, org, pack="global-star-rating-2022"):
    _as(http, org.admin())
    done = http.post(f"/framework-packs/{pack}/instantiate")
    assert done.status_code == 201, done.json()
    return done.json()["frameworks"][0]["framework_id"]


def ask(http, fid, channel="website", version=1):
    return http.get(f"/frameworks/{fid}/versions/{version}/preparation-estimate",
                    params={"channel_type": channel})  # fmt: skip


def test_permission_matrix_and_isolation(http, orgs):
    a, b = orgs
    fid = made(http, a)
    for role, scope in itertools.product(ROLES, SCOPES):
        _as(http, subject(a, role, scope))
        reads = role is not None and scope == "tenant"
        assert ask(http, fid).status_code == (200 if reads else 403), (role, scope)
        # الرفض واحد لنسخة غير موجودة، فلا يُستدل به
        assert ask(http, fid, version=9).status_code == (404 if reads else 403), (role, scope)
    _as(http, b.admin())
    assert ask(http, fid).status_code == 404


def test_the_answer_carries_its_label_channel_and_basis(http, orgs):
    fid = made(http, orgs[0])
    offered = http.get(f"/frameworks/{fid}/versions/1").json()["preparation_estimate"]
    assert offered["label_ar"] == LABEL and offered["unavailable_ar"] is None
    assert len(offered["channel_types"]) == 7
    seen = set()
    for channel in offered["channel_types"]:
        found = ask(http, fid, channel["id"]).json()
        assert found["label_ar"] == LABEL and found["channel_type"] == channel
        assert found["reference"]["reference_id"] == "gsr-2022-ed2"
        assert len(found["basis"]["pack_sha256"]) == 64
        seen.add(tuple(x["estimated_share_percent"] for x in found["axes"]))
    assert len(seen) == 7
    refused = ask(http, fid, "kiosk")
    assert refused.status_code == 422
    assert "السبعة" in refused.json()["detail"]["errors"][0]["message"]


def test_no_other_framework_gets_an_estimate(http, orgs):
    for pack in ("star-rating-template", "adaep-model-2026-v2"):
        fid = made(http, orgs[0], pack)
        assert http.get(f"/frameworks/{fid}/versions/1").json()["preparation_estimate"] is None
        refused = ask(http, fid)
        assert refused.status_code == 409
        assert refused.json()["detail"]["code"] == "estimate_not_applicable"


def test_changed_axes_drop_the_estimate_with_a_reason(http, orgs):
    fid = made(http, orgs[0])
    node = {"code": "1.1.1", "title_ar": "تفصيل", "kind": "subcriterion", "parent_code": "1.1"}
    assert http.post(f"/frameworks/{fid}/criteria", json=node).status_code == 201
    assert ask(http, fid).status_code == 200
    node |= {"code": "9", "title_ar": "محور جديد", "kind": "dimension", "parent_code": None}
    assert http.post(f"/frameworks/{fid}/criteria", json=node).status_code == 201
    refused = ask(http, fid)
    assert refused.status_code == 409
    assert refused.json()["detail"]["code"] == "estimate_structure_changed"
    offered = http.get(f"/frameworks/{fid}/versions/1").json()["preparation_estimate"]
    assert offered["channel_types"] == [] and "تختلف" in offered["unavailable_ar"]


def test_the_estimate_cannot_become_a_weight(database, http, orgs, tmp_path):
    """لا يكتبه النظام، ولا يقبله من يد أحد: بمصدر الدليل أو بلا مصدر. والفجوات بلا أوزان."""
    a, _ = orgs
    fid = made(http, a)
    node = http.get(f"/frameworks/{fid}/versions/1").json()["nodes"][0]
    cited = {"weight_reference": "gsr-2022-ed2", "weight_edition": "Second edition, 2022",
             "weight_page": 8}  # fmt: skip
    for body in ({"weight": "9.23"}, {"weight": "9.23", **cited}):
        refused = http.patch(f"/criteria/{node['id']}", json=body)
        assert refused.status_code == 422, refused.json()
    rows = {**f.minimal_rows("GSR-2022", "star_rating"), "النجوم": f.STAR_ROWS}
    svc = service(tmp_path)
    with pytest.raises(FrameworkInvalid) as invalid:
        run(database, svc.import_xlsx, a.admin(), f.xlsx(rows), "s.xlsx")
    assert "weight_unpublished" in {e["code"] for e in invalid.value.errors}
    assert ask(http, fid).status_code == 200
    doc = http.get(f"/frameworks/{fid}/versions/1").json()
    assert {n["weight"] for n in doc["nodes"]} == {None}
    run(database, svc.publish, f.publisher(a), UUID(fid), 1)
    with database.app_scope(a.id) as conn:
        assert {n.published_weight for n in published(conn, UUID(fid))} == {None}
    gaps = GapService(ledger(tmp_path), GapSettings.from_defaults(), clock=lambda: T0)
    view = run(database, gaps.run, person(a, Role.CRITERION_OWNER), UUID(fid))
    assert view["gap_order"]["basis"] == "code"
    assert "estimated" not in json.dumps(view, default=str)
