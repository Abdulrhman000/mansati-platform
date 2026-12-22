"""T-105 على PostgreSQL حقيقي: كل حزمة مرجعية تُنشأ مسودة في مستأجر بلا كود ولا تُنشر إلا بفعل بشري،
والتدقيق، و ``enabled_packs``، ومصفوفة الصلاحيات (دور × عملية × نطاق)، والعزل بين المستأجرين على
``/framework-packs`` (C3، C15؛ DS-06.R002، DS-06.R003، DS-06.R005، DS-06.R006، DS-03.R020)."""

from __future__ import annotations

import itertools
from uuid import UUID

import pytest

from app.framework.record import FrameworkNotFound
from app.framework.service import (
    FrameworkInvalid,
    FrameworkService,
    PackNotEntitled,
    audit_wired,
)
from app.policy.api import Grant, PermissionDenied, Role, Subject
from tests import framework_samples as f
from tests.integration.test_auth_pg import ACTIVE, _org
from tests.integration.test_framework_api_pg import ROLES, SCOPES, _as, http, subject  # noqa: F401
from tests.integration.test_framework_pg import SETTINGS, T0, audits, run, service

PACKS = ("adaep-model-2026-v2", "adaep-collaborative-initiatives-2026", "iso-9001",
         "iso-9001-2026", "internal-award-template", "star-rating-template",
         "global-star-rating-2022", "domain-ontology")  # fmt: skip


@pytest.fixture
def orgs(database):
    return _org(database, "fwpack-a"), _org(database, "fwpack-b")


def with_entitlement(svc: FrameworkService, enabled: frozenset[str]) -> FrameworkService:
    return FrameworkService(svc.files, SETTINGS, clock=lambda: T0,
                            entitlement=lambda conn, tenant: enabled)  # fmt: skip


@pytest.mark.parametrize("pack_id", [p for p in PACKS if p != "internal-award-template"])
def test_every_pack_loads_as_draft_and_publishes_by_human(database, tmp_path, orgs, pack_id):
    """قبول C3: حزمة ← مسودة في المستأجر بلا كود ← نشر بشري صريح لكل إطار فيها."""
    a, _ = orgs
    svc = service(tmp_path)
    made = run(database, svc.instantiate_pack, a.admin(), pack_id, "10.0.0.5")
    assert made["pack_id"] == pack_id and made["frameworks"]
    for fw in made["frameworks"]:
        assert fw["version"]["status"] == "draft" and fw["version"]["origin"] == "pack"
        doc = run(database, svc.version, a.admin(), UUID(fw["framework_id"]), 1)
        assert doc["publish_issues"] == [] and doc["review_pending"] == 0
        published = run(
            database, svc.publish, f.publisher(a), UUID(fw["framework_id"]), 1, "10.0.0.5"
        )
        assert published["status"] == "published"
    assert audit_wired("framework.imported")
    rows = audits(database, a, "framework.imported")
    assert [r[1]["pack_id"] for r in rows] == [pack_id] * len(made["frameworks"])
    assert all(len(r[1]["pack_sha256"]) == 64 and r[0] == "success" for r in rows)


def test_the_internal_award_publishes_only_with_the_tenants_weights(database, tmp_path, orgs):
    """Q-290: القالب بلا أوزان؛ لا يُنشر حتى يُدخل المستأجر أوزاناً مجموعها 100 تحت كل أصل."""
    a, _ = orgs
    svc = service(tmp_path)
    made = run(database, svc.instantiate_pack, a.admin(), "internal-award-template")
    fid = UUID(made["frameworks"][0]["framework_id"])

    def doc():
        return run(database, svc.version, a.admin(), fid, 1)

    def refused():
        with pytest.raises(FrameworkInvalid) as caught:
            run(database, svc.publish, f.publisher(a), fid, 1)
        return {e["code"] for e in caught.value.errors}

    nodes = doc()["nodes"]
    assert all(n["weight"] is None for n in nodes)
    assert {i["code"] for i in doc()["publish_issues"]} == {"weights_required"}
    assert refused() == {"weights_required"}
    groups = {}
    for n in nodes:
        groups.setdefault(n["parent_code"], []).append(n)
    first, *others = groups.values()

    def weigh(group, total):
        for i, n in enumerate(group):
            value = total - (len(group) - 1) if i == 0 else 1
            run(database, svc.update_node, a.admin(), UUID(n["id"]), {"weight": value})

    weigh(first, 100)
    assert "weights_required" in refused()  # المستوى التالي ما زال بلا أوزان
    for group in others:
        weigh(group, 90)
    assert refused() == {"weights_sum"}
    for group in others:
        weigh(group, 100)
    published = run(database, svc.publish, f.publisher(a), fid, 1)
    assert published["status"] == "published"
    assert all(n["weight_source"] is None for n in doc()["nodes"])  # وزن المستأجر لا مرجع له


def test_adaep_draft_keeps_structure_and_rubric(database, tmp_path, orgs):
    a, _ = orgs
    svc = service(tmp_path)
    fid = run(database, svc.instantiate_pack, a.admin(),
              "adaep-model-2026-v2")["frameworks"][0]["framework_id"]  # fmt: skip
    doc = run(database, svc.version, a.admin(), UUID(fid), 1)
    kinds = [n["kind"] for n in doc["nodes"]]
    assert kinds.count("criterion") == 11 and kinds.count("accelerator") == 1
    assert kinds.count("outcome") == 1
    caps = doc["rubric"]["caps"]
    assert {(c["by"], c["capped"]) for c in caps} == {("A", "B"), ("A", "C")} | {
        ("D", x) for x in "EFGHI"}  # fmt: skip


def test_repeat_replaces_draft_then_adds_a_version(database, tmp_path, orgs):
    a, _ = orgs
    svc = service(tmp_path)
    first = run(database, svc.instantiate_pack, a.admin(), "iso-9001")["frameworks"][0]
    again = run(database, svc.instantiate_pack, a.admin(), "iso-9001")["frameworks"][0]
    assert again["framework_id"] == first["framework_id"]
    assert again["version"]["version_no"] == 1
    run(database, svc.publish, f.publisher(a), UUID(first["framework_id"]), 1)
    third = run(database, svc.instantiate_pack, a.admin(), "iso-9001")["frameworks"][0]
    assert third["version"]["version_no"] == 2 and third["version"]["status"] == "draft"


def test_refusals(database, tmp_path, orgs):
    a, _ = orgs
    svc = service(tmp_path)
    with pytest.raises(FrameworkNotFound):
        run(database, svc.instantiate_pack, a.admin(), "no-such-pack")
    with pytest.raises(PackNotEntitled) as refused:
        run(database, with_entitlement(svc, frozenset({"excellence"})).instantiate_pack,
            a.admin(), "iso-9001")  # fmt: skip
    assert refused.value.license_pack == "iso"
    allowed = with_entitlement(svc, frozenset({"excellence", "iso"}))
    assert run(database, allowed.instantiate_pack, a.admin(), "iso-9001")["frameworks"]
    run(database, svc.create, a.admin(), "TPL-STAR-RATING", "custom", "قائم", None)
    with pytest.raises(FrameworkInvalid) as invalid:
        run(database, svc.instantiate_pack, a.admin(), "star-rating-template")
    assert invalid.value.errors[0]["code"] == "type_mismatch"
    reader = Subject(a.admin_id, a.id, frozenset({Grant(Role.REVIEWER)}), ACTIVE)
    with pytest.raises(PermissionDenied):
        run(database, svc.instantiate_pack, reader, "iso-9001")
    assert len(svc.packs(reader)) == len(PACKS)


def test_permission_matrix(http, orgs):  # noqa: F811
    a, _ = orgs
    for role, scope in itertools.product(ROLES, SCOPES):
        _as(http, subject(a, role, scope))
        listed = http.get("/framework-packs")
        made = http.post("/framework-packs/internal-award-template/instantiate")
        reads = role is not None and scope == "tenant"
        assert listed.status_code == (200 if reads else 403), (role, scope)
        admin = role is Role.SYSTEM_ADMIN and scope == "tenant"
        assert made.status_code == (201 if admin else 403), (role, scope, made.json())


def test_api_flow_and_isolation(http, orgs):  # noqa: F811
    a, b = orgs
    _as(http, a.admin())
    listed = {p["pack_id"]: p for p in http.get("/framework-packs").json()}
    assert set(listed) == set(PACKS)
    assert listed["adaep-model-2026-v2"]["owner_confirmation_required"] is True
    made = http.post("/framework-packs/adaep-collaborative-initiatives-2026/instantiate")
    assert made.status_code == 201
    ids = [f["framework_id"] for f in made.json()["frameworks"]]
    assert len(ids) == 3
    assert http.post("/framework-packs/nope/instantiate").status_code == 404
    _as(http, b.admin())
    assert http.get("/frameworks").json() == []
    for fid in ids:
        assert http.get(f"/frameworks/{fid}").status_code == 404
        assert http.post(f"/frameworks/{fid}/publish", json={"version_no": 1}).status_code == 404
    own = http.post("/framework-packs/adaep-collaborative-initiatives-2026/instantiate").json()
    assert {f["framework_id"] for f in own["frameworks"]}.isdisjoint(ids)
    _as(http, a.admin())
    assert {f["code"] for f in http.get("/frameworks").json()} == {
        "ADGCI-2026-SI", "ADGCI-2026-DAI", "ADGCI-2026-CF"}  # fmt: skip
    current = http.app.state.frameworks
    http.app.state.frameworks = with_entitlement(current, frozenset())
    refused = http.post("/framework-packs/iso-9001/instantiate")
    assert refused.status_code == 403
    assert refused.json()["detail"]["code"] == "pack_not_enabled"
