# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-105-cont2 على PostgreSQL حقيقي: إطار بلا أوزان منشورة يُنشر وتُقرأ تغطيته بالعدد ويبقى بنده في
الفجوات، والخلط يُرفض، وحذف الوزن لا يوقف دليلاً، والنسخ المنشورة لا تتغير؛ وحالة تطبيق بنود أيزو
بمصفوفة صلاحياتها (دور × عملية × نطاق) وعزلها (C3، C5؛ DS-06.R002، DS-06.R003، DS-03.R027)."""

from __future__ import annotations

import json
import uuid
from uuid import UUID

import psycopg
import pytest

from app.engines.coverage import CoverageWeighted
from app.framework.service import FrameworkConflict, FrameworkInvalid
from app.policy.api import Role
from app.shared.contracts import validate
from tests import framework_samples as f
from tests.evidence_helpers import person
from tests.integration.test_auth_pg import _org
from tests.integration.test_changed_evidence_pg import (
    BASE,
    detect,
    fetch,
    proven,
    publish,
    relay,  # noqa: F401 - مثبّت
)
from tests.integration.test_evidence_cont_pg import NODES, REQS
from tests.integration.test_framework_api_pg import _as, http  # noqa: F401
from tests.integration.test_framework_pg import audits, run, service
from tests.integration.test_gap_engine_pg import world  # noqa: F401 - مثبّت
from tests.proposed_contracts import sourced_weights, without_sourced_weights  # noqa: F401

ISO_KEY, ISO_OTHER = "ISO-9001-2026:4", "ISO-9001-2026:10"
SCOPES = {"tenant": "tenant", "criterion": ISO_KEY, "other_criterion": ISO_OTHER,
          "department": f"unit:{uuid.uuid4()}"}  # fmt: skip


def blank(rows, *sheets):
    """الملف نفسه وعمود الوزن فارغ في الأوراق المذكورة."""
    column = {NODES: 5, REQS: 2}
    return {name: [r if i == 0 or name not in sheets else
                   [*r[:column[name]], "", *r[column[name] + 1:]] for i, r in enumerate(sheet)]
            for name, sheet in rows.items()}  # fmt: skip


BARE = blank(BASE, NODES, REQS)


@pytest.fixture
def org(database):
    return _org(database, "weights-a")


# --- إطار بلا أوزان منشورة ---


@pytest.mark.parametrize("contracts", ["sourced_weights", "without_sourced_weights"])
def test_removed_weights_keep_evidence_and_coverage_becomes_a_count(
    request, database, world, tmp_path, relay, contracts
):
    request.getfixturevalue(contracts)
    item = proven(database, world)
    before = detect(database, world)
    assert before["coverage_summary"]["basis"] == "weighted"
    publish(database, world, tmp_path, relay, BARE)
    got = fetch(database, world, item)
    assert got["counted"] and not got["suspended"]  # حذف الوزن وحده لا يوقف احتساب الدليل
    view = detect(database, world)
    validate("coverage-result", view["coverage"])
    summary, plain = view["coverage_summary"], view["coverage"]
    assert summary["basis"] == "unweighted" and plain["coverage"] is None
    assert summary["covered_codes"] == ["1.1.1"] and summary["covered_criteria"] == 1
    assert "لا درجة" in summary["message_ar"]
    # كل بند غير مغطى ظاهر في الملخص وفي الفجوات
    missing = {g["node_code"] for g in view["gaps"] if g["type"] == "missing_evidence"}
    assert "1.3.1" in missing and "1.1.1" not in missing
    assert missing <= set(summary["uncovered_codes"])
    leaf = next(n for c in plain["criteria"] for n in c["subcriteria"] if n["code"] == "1.1.1")
    assert leaf["coverage"] == "1.0000"
    assert ("basis" in plain) is (contracts == "sourced_weights")


def test_mixed_siblings_never_reach_a_published_version(database, tmp_path, org):
    svc = service(tmp_path)
    rows = f.minimal_rows("MIX")
    rows[NODES][2][5] = ""
    with pytest.raises(FrameworkInvalid) as caught:
        run(database, svc.import_xlsx, org.admin(), f.xlsx(rows), "m.xlsx")
    [error] = caught.value.errors
    assert error["code"] == "weights_mixed" and "بعضها بلا وزن" in error["message"]
    good = run(database, svc.import_xlsx, org.admin(), f.xlsx(f.minimal_rows("MIX")), "m.xlsx")
    fid = UUID(good["framework_id"])
    leaf = run(database, svc.version, org.admin(), fid, 1)["nodes"][1]
    run(database, svc.update_node, org.admin(), UUID(leaf["id"]), {"weight": None})
    with pytest.raises(FrameworkInvalid) as caught:
        run(database, svc.publish, f.publisher(org), fid, 1)
    assert {e["code"] for e in caught.value.errors} == {"weights_mixed"}


def test_the_weight_source_is_stored_shown_and_dropped_with_a_new_weight(database, tmp_path, org):
    svc = service(tmp_path)
    made = run(database, svc.instantiate_pack, org.admin(), "adaep-collaborative-initiatives-2026")
    fid = UUID(made["frameworks"][0]["framework_id"])
    node = run(database, svc.version, org.admin(), fid, 1)["nodes"][0]
    assert node["weight_source"]["reference_id"] == "adaep-collab-2026"
    assert node["weight_source"]["page"] >= 12
    node_id = UUID(node["id"])
    run(database, svc.update_node, org.admin(), node_id, {"title_ar": "عنوان معدل"})
    kept = run(database, svc.version, org.admin(), fid, 1)["nodes"][0]
    assert kept["weight_source"] == node["weight_source"]
    run(database, svc.update_node, org.admin(), node_id, {"weight": "1"})
    changed = run(database, svc.version, org.admin(), fid, 1)["nodes"][0]
    assert changed["weight_source"] is None  # وزن المستأجر لا يُنسب إلى الدليل


def test_an_iso_version_published_with_weights_stays_and_its_next_draft_has_none(
    database, tmp_path, org
):
    svc = service(tmp_path)
    made = run(database, svc.import_xlsx, org.admin(), f.xlsx(f.minimal_rows("OLD-ISO")), "o.xlsx")
    fid = UUID(made["framework_id"])
    run(database, svc.publish, f.publisher(org), fid, 1)
    with database.owner_conn() as conn:  # قاعدة سابقة لهذه المهمة: أيزو منشور بأوزان
        conn.execute("SELECT set_config('app.tenant_id', %s, true)", (str(org.id),))
        done = conn.execute("UPDATE framework.frameworks SET framework_type = 'iso_standard'"
                            " WHERE id = %s", (fid,))  # fmt: skip
        assert done.rowcount == 1
    old = run(database, svc.version, org.admin(), fid, 1)
    assert [n["weight"] for n in old["nodes"]] == ["100", "60", "40"]
    run(database, svc.new_version, org.admin(), fid)
    assert run(database, svc.version, org.admin(), fid, 1)["nodes"] == old["nodes"]
    draft = run(database, svc.version, org.admin(), fid, 2)
    assert all(n["weight"] is None for n in draft["nodes"]) and draft["publish_issues"] == []
    assert audits(database, org, "framework.version_created")[-1][1]["weights_removed"] == 3
    run(database, svc.update_node, org.admin(), UUID(draft["nodes"][0]["id"]), {"weight": "100"})
    with pytest.raises(FrameworkInvalid) as caught:
        run(database, svc.publish, f.publisher(org), fid, 2)
    assert {e["code"] for e in caught.value.errors} == {"iso_weight"}


# --- حالة تطبيق بنود أيزو ---


def iso(database, svc, org, pack="iso-9001-2026"):
    made = run(database, svc.instantiate_pack, org.admin(), pack)
    fw = made["frameworks"][0]
    fid = UUID(fw["framework_id"])
    run(database, svc.publish, f.publisher(org), fid, fw["version"]["version_no"])
    return fid


def put(http, fid, code="4.1", **body):
    return http.put(f"/frameworks/{fid}/clause-statuses/{code}",
                    json={"version_no": 1, "status": "applied", **body})  # fmt: skip


def listed(http, fid):
    return http.get(f"/frameworks/{fid}/clause-statuses")


def test_a_clause_status_is_stored_audited_and_kept_as_history(
    database, http, org, sourced_weights
):
    fid = iso(database, http.app.state.frameworks, org)
    who = person(org, Role.CRITERION_OWNER)
    _as(http, who)
    first = listed(http, fid).json()
    assert first["counts"] == {"applied": 0, "partial": 0, "not_applied": 0,
                               "not_applicable": 0, "not_assessed": 75}  # fmt: skip
    assert [c["code"] for c in first["clauses"]][:3] == ["4", "4.1", "4.2"]
    assert "لا تحل محلها" in first["note_ar"]
    refused = put(http, fid, status="not_applicable", reason="  ")
    assert refused.status_code == 422
    assert refused.json()["detail"]["errors"][0]["code"] == "reason_required"
    assert put(http, fid, status="done").status_code == 422
    assert put(http, fid, reason="س" * 2001).status_code == 422
    done = put(http, fid, status="not_applicable", reason="لا تصميم في النطاق")
    assert done.status_code == 200, done.json()
    assert done.json()["assessment"]["set_by"] == str(who.user_id)
    assert done.json()["assessment"]["status_ar"] == "لا ينطبق"
    assert put(http, fid, status="partial").json()["assessment"]["reason"] is None
    after = listed(http, fid).json()
    assert after["counts"]["partial"] == 1 and after["counts"]["not_assessed"] == 74
    rows = audits(database, org, "framework.clause_status_set")
    assert [(r[1]["previous"], r[1]["status"]) for r in rows] == [
        (None, "not_applicable"), ("not_applicable", "partial")]  # fmt: skip
    assert "لا تصميم" not in json.dumps([r[1] for r in rows], ensure_ascii=False)
    with database.app_scope(org.id) as conn:
        assert conn.execute("SELECT count(*) FROM framework.clause_statuses").fetchone() == (2,)
    for change in ("UPDATE framework.clause_statuses SET status = 'applied'",
                   "DELETE FROM framework.clause_statuses"):  # fmt: skip
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with database.app_scope(org.id) as conn:
                conn.execute(change)


def test_a_status_names_the_version_it_was_read_from(database, http, org, sourced_weights):
    svc = http.app.state.frameworks
    fid = iso(database, svc, org)
    _as(http, person(org, Role.CRITERION_OWNER))
    assert put(http, fid).status_code == 200
    run(database, svc.new_version, org.admin(), fid)
    run(database, svc.publish, f.publisher(org), fid, 2)
    clause = next(c for c in listed(http, fid).json()["clauses"] if c["code"] == "4.1")
    assert clause["stale"] and clause["assessment"]["version_no"] == 1
    late = put(http, fid)
    assert late.status_code == 409 and late.json()["detail"]["code"] == "version_changed"
    assert put(http, fid, version_no=True).status_code == 409
    assert put(http, fid, version_no=2).json()["stale"] is False
    assert put(http, fid, "99").status_code == 404


def test_statuses_are_for_published_iso_standards_only(database, http, org, sourced_weights):
    svc = http.app.state.frameworks
    star = iso(database, svc, org, "star-rating-template")
    _as(http, person(org, Role.CRITERION_OWNER))
    for response in (put(http, star, "1"), listed(http, star)):
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "not_iso_standard"
    draft = run(database, svc.instantiate_pack, org.admin(), "iso-9001")["frameworks"][0]
    assert listed(http, draft["framework_id"]).status_code == 404
    # المحرك في القاعدة يرفض ما يتجاوز الخدمة
    with database.app_scope(org.id) as conn:
        version, code = conn.execute(
            "SELECT version_id, code FROM framework.nodes n JOIN framework.versions v"
            " ON v.id = n.version_id WHERE v.framework_id = %s LIMIT 1", (star,)
        ).fetchone()  # fmt: skip
    insert = ("INSERT INTO framework.clause_statuses (tenant_id, id, framework_id, version_id,"
              " node_code, status, set_by, set_at)"
              " VALUES (%s, %s, %s, %s, %s, 'applied', %s, now())")  # fmt: skip
    with pytest.raises(psycopg.errors.RestrictViolation):
        with database.app_scope(org.id) as conn:
            conn.execute(insert, (org.id, uuid.uuid4(), star, version, code, uuid.uuid4()))


def test_statuses_wait_for_the_audit_contract(database, http, org, without_sourced_weights):
    fid = iso(database, http.app.state.frameworks, org)
    _as(http, person(org, Role.CRITERION_OWNER))
    held = put(http, fid)
    assert held.status_code == 409 and held.json()["detail"]["code"] == "contract_pending"
    assert listed(http, fid).json()["counts"]["not_assessed"] == 75


def test_clause_status_permission_matrix(database, http, org, sourced_weights):
    """دور × عملية × نطاق: الكتابة لمالك المعيار على بنوده، والقراءة لكل دور ضمن نطاقه."""
    fid = iso(database, http.app.state.frameworks, org)
    for role in [None, *Role]:
        for scope, value in SCOPES.items():
            _as(http, person(org, role, value))
            writes = role is Role.CRITERION_OWNER and scope in ("tenant", "criterion")
            assert put(http, fid).status_code == (200 if writes else 403), (role, scope)
            seen = listed(http, fid)
            reads = role is not None and scope != "department"
            assert seen.status_code == (200 if reads else 403), (role, scope)
            if reads:
                keys = {c["criterion_key"] for c in seen.json()["clauses"]}
                assert seen.json()["partial"] is (scope != "tenant")
                assert len(keys) == 7 if scope == "tenant" else keys == {value}


def test_other_tenants_and_unscoped_readers_learn_nothing(database, http, org, sourced_weights):
    fid = iso(database, http.app.state.frameworks, org)
    _as(http, person(org, Role.CRITERION_OWNER))
    assert put(http, fid).status_code == 200
    _as(http, person(_org(database, "weights-b"), Role.CRITERION_OWNER))
    assert put(http, fid).status_code == 404 and listed(http, fid).status_code == 404
    _as(http, person(org, None))
    for unknown in (fid, uuid.uuid4()):  # الرد نفسه لموجود ولغير موجود
        assert put(http, unknown).status_code == 403 == listed(http, unknown).status_code


def test_a_status_never_changes_coverage():
    """الحكم لا يدخل محرك التغطية: لا حقل له في مدخلاته."""
    fields = CoverageWeighted().inputs_model.model_json_schema()
    assert "applied" not in json.dumps(fields) and "clause" not in json.dumps(fields)


def test_conflicts_are_typed(database, tmp_path, org):
    svc = service(tmp_path)
    fid = iso(database, svc, org, "domain-ontology")
    with pytest.raises(FrameworkConflict) as caught:
        run(database, svc.clause_statuses, person(org, Role.REVIEWER), fid)
    assert caught.value.code == "not_iso_standard"


# --- لا خلط بين الأدلة (T-119) ---


def test_a_weight_from_another_guide_is_refused_when_entered(database, tmp_path, org):
    svc = service(tmp_path)
    made = run(database, svc.instantiate_pack, org.admin(), "adaep-collaborative-initiatives-2026")
    fid = UUID(made["frameworks"][0]["framework_id"])
    read = run(database, svc.version, org.admin(), fid, 1)
    [cited] = read["references"]
    assert cited["reference_id"] == "adaep-collab-2026" and cited["warnings"] == []
    assert cited["applicability"] == "not_determined" and cited["source_url"]
    node = read["nodes"][0]
    gem = {"weight": "40", "weight_reference": "gem-2.1", "weight_edition": "Third edition",
           "weight_page": 1}  # fmt: skip
    with pytest.raises(FrameworkInvalid) as caught:
        run(database, svc.update_node, org.admin(), UUID(node["id"]), gem)
    assert [e["code"] for e in caught.value.errors] == ["reference_mixed"]
    with pytest.raises(FrameworkInvalid) as caught:
        run(database, svc.add_node, org.admin(), fid, {"code": "Z", "title_ar": "بند",
                                                       "kind": "criterion", **gem})  # fmt: skip
    assert [e["code"] for e in caught.value.errors] == ["reference_mixed"]
    assert run(database, svc.version, org.admin(), fid, 1)["nodes"] == read["nodes"]


def test_a_guide_without_published_weights_keeps_them_empty(database, tmp_path, org):
    svc = service(tmp_path)
    made = run(database, svc.instantiate_pack, org.admin(), "adaep-model-2026-v2")
    fid = UUID(made["frameworks"][0]["framework_id"])
    read = run(database, svc.version, org.admin(), fid, 1)
    assert [r["reference_id"] for r in read["references"]] == ["adaep-model-2026-v2"]
    with pytest.raises(FrameworkInvalid) as caught:
        run(database, svc.update_node, org.admin(), UUID(read["nodes"][0]["id"]), {"weight": "50"})
    assert [e["code"] for e in caught.value.errors] == ["weight_unpublished"]
    weighted = f.xlsx(f.minimal_rows("ADAEP-2026-V2", "جائزة"))
    with pytest.raises(FrameworkInvalid) as caught:
        run(database, svc.import_xlsx, org.admin(), weighted, "w.xlsx")
    assert "weight_unpublished" in {e["code"] for e in caught.value.errors}


def test_a_transitional_reference_is_shown_with_its_warning(database, tmp_path, org):
    svc = service(tmp_path)
    fid = iso(database, svc, org, "iso-9001")
    [cited] = run(database, svc.version, org.admin(), fid, 1)["references"]
    assert cited["edition"] == "ISO 9001:2015"
    assert [w["code"] for w in cited["warnings"]] == ["reference_transitional"]
