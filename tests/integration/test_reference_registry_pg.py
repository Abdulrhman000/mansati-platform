# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-119 على PostgreSQL حقيقي: مراجعة المراجع كل ستة أشهر بيد إنسان، والطبعة الجديدة باعتماد غيره،
وعزل المستأجرين، ومصفوفة الصلاحيات (دور × عملية × نطاق)، ولا مسار يعيد نص دليل (C3؛ DS-06.R002،
DS-06.R004؛ قرار المالك 2026-12-22)."""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, datetime
from uuid import UUID

import psycopg
import pytest

from app.framework.registry import default_registry
from app.identity import users
from app.policy.api import Role, Subject
from tests.evidence_helpers import person
from tests.inbox_helpers import ids, waiting
from tests.integration.test_auth_pg import _org
from tests.integration.test_framework_api_pg import _as, http  # noqa: F401
from tests.integration.test_framework_pg import audits, run, service
from tests.integration.test_sourced_weights_pg import SCOPES
from tests.proposed_contracts import (  # noqa: F401
    reference_contracts,
    without_reference_contracts,
)

LINK = "https://example.org/racer-2027.pdf"
NEW = {"outcome": "new_edition", "base_edition": "2025", "edition": "2027", "source_url": LINK}
SAME = {"outcome": "unchanged", "base_edition": "2025"}


@pytest.fixture
def org(database):
    return _org(database, "refs-a")


def second_admin(database, org) -> Subject:
    email = f"b-{uuid.uuid4().hex[:8]}@{org.slug}.test"
    with database.app_scope(org.id) as conn:
        user, _ = users.create_user(conn, org.admin(), email=email, display_name="مدير ثانٍ")
    return replace(org.admin(), user_id=user.id)


def post(http, body, reference_id="kpi-racer"):
    return http.post(f"/references/{reference_id}/reviews", json=body)


def settle(http, review_id, reference_id="kpi-racer", **body):
    path = f"/references/{reference_id}/reviews/{review_id}/decision"
    return http.post(path, json={"decision": "approved", **body})


def racer(http):
    return http.get("/references/kpi-racer").json()


def code(response):
    return response.json()["detail"]["code"]


def test_the_registry_is_read_with_links_and_due_reviews_and_no_guide_text(database, http, org):
    _as(http, person(org, Role.REVIEWER))
    got = http.get("/references").json()
    rows = {r["reference_id"]: r for r in got["references"]}
    assert set(rows) == set(default_registry().rows)
    assert set(got["review_due"]) == {i for i, r in rows.items() if r["review_due"]}
    assert "mbr-2026" in got["review_due"]
    assert rows["kpi-racer"]["next_review_on"] == "2027-06-22"
    assert rows["iso-9001-2015"]["warnings"][0]["code"] == "reference_transitional"
    allowed = {"reference_id", "title_ar", "edition", "publisher_ar", "source_url", "source_kind",
               "last_verified_on", "next_review_on", "review_due", "status", "superseded_by",
               "superseded_editions", "scope", "domains", "jurisdiction", "strength",
               "publishability", "purposes", "used_for_ar", "not_for_ar", "provides",
               "frameworks", "framework_types", "warnings", "pending_review"}  # fmt: skip
    assert all(set(r) == allowed for r in rows.values())  # لا حقل لملف الدليل ولا نصه
    assert http.get("/references/nope").status_code == 404


def test_a_new_edition_enters_only_after_another_human_approves_it(
    database, http, org, reference_contracts
):
    first, second = org.admin(), second_admin(database, org)
    _as(http, first)
    made = post(http, NEW)
    assert made.status_code == 201 and made.json()["decision"] is None
    review_id = made.json()["id"]
    assert racer(http)["edition"] == "2025"  # الوكلاء على السارية حتى الاعتماد
    listed = {r["reference_id"]: r for r in http.get("/references").json()["references"]}
    assert listed["kpi-racer"]["pending_review"]["edition"] == "2027"
    assert code(post(http, NEW)) == "review_pending" == code(post(http, SAME))
    assert code(settle(http, review_id)) == "separation_of_duties"
    assert racer(http)["edition"] == "2025"
    _as(http, second)
    assert settle(http, review_id, "kpi-fabric").status_code == 404
    assert settle(http, uuid.uuid4()).status_code == 404
    done = settle(http, review_id)
    assert done.status_code == 200 and done.json()["decision"]["decision"] == "approved"
    now = racer(http)
    assert (now["edition"], now["source_url"]) == ("2027", LINK)
    assert now["superseded_editions"] == ["2017", "2025"] and now["review_due"] is False
    assert code(settle(http, review_id)) == "already_decided"
    assert code(post(http, NEW)) == "edition_changed"
    again = NEW | {"base_edition": "2027", "edition": "2025"}
    assert code(post(http, again)) == "edition_known"
    [(_, reviewed)] = audits(database, org, "framework.reference_reviewed")
    [(_, decided)] = audits(database, org, "framework.reference_decided")
    assert reviewed["edition"] == decided["edition"] == "2027"
    assert LINK not in str((reviewed, decided))


def test_an_unchanged_result_renews_the_date_and_a_rejection_keeps_the_edition(
    database, http, org, reference_contracts
):
    _as(http, org.admin())
    http.app.state.frameworks._clock = lambda: datetime(2027, 7, 1, tzinfo=UTC)
    assert "kpi-racer" in http.get("/references").json()["review_due"]
    assert post(http, SAME).status_code == 201
    row = racer(http)
    assert (row["last_verified_on"], row["next_review_on"]) == ("2027-07-01", "2028-01-01")
    assert row["review_due"] is False and [r["outcome"] for r in row["reviews"]] == ["unchanged"]
    assert settle(http, row["reviews"][0]["id"]).status_code == 404  # لا قرار على «لا تغيير»
    made = post(http, NEW).json()
    _as(http, second_admin(database, org))
    assert code(settle(http, made["id"], decision="rejected")) == "reason_required"
    assert code(settle(http, made["id"], decision="x")) == "invalid_decision"
    assert settle(http, made["id"], decision="rejected", reason="رابط غير رسمي").status_code == 200
    assert racer(http)["edition"] == "2025"


@pytest.mark.parametrize(
    ("body", "want"),
    [
        ({"outcome": "x"}, "invalid_outcome"),
        (SAME | {"edition": "2027"}, "invalid_outcome"),
        (NEW | {"source_url": "http://example.org"}, "invalid_edition"),
        (NEW | {"source_url": None}, "invalid_edition"),
        (NEW | {"edition": " "}, "invalid_edition"),
        (NEW | {"edition": "2017"}, "edition_known"),
        (NEW | {"base_edition": "2017"}, "edition_changed"),
        ({"outcome": "unchanged"}, "edition_changed"),
    ],
)
def test_bad_results_are_refused(http, org, reference_contracts, body, want):
    _as(http, org.admin())
    assert code(post(http, body)) == want


def test_nothing_is_recorded_before_the_contract(database, http, org, without_reference_contracts):
    _as(http, org.admin())
    assert code(post(http, NEW)) == "contract_pending"
    assert racer(http)["reviews"] == []


def test_permission_matrix(database, http, org, reference_contracts):
    """دور × عملية × نطاق: القراءة لكل دور بنطاق المستأجر، والكتابتان لمدير النظام وحده."""
    _as(http, org.admin())
    review_id = post(http, NEW).json()["id"]
    for role in [None, *Role]:
        for scope, value in SCOPES.items():
            _as(http, person(org, role, value))
            reads = role is not None and scope == "tenant"
            writes = role is Role.SYSTEM_ADMIN and scope == "tenant"
            for path in ("/references", "/references/kpi-racer"):
                assert http.get(path).status_code == (200 if reads else 403), (role, scope)
            wrote = post(http, {"outcome": "x"})  # يصل الفحص من له الصلاحية وحده
            decided = settle(http, review_id, decision="x")
            assert wrote.status_code == decided.status_code == (422 if writes else 403), role


def test_one_tenants_edition_stays_its_own(database, tmp_path, http, org, reference_contracts):
    _as(http, org.admin())
    review_id = post(http, NEW).json()["id"]
    other = _org(database, "refs-b")
    _as(http, other.admin())
    assert settle(http, review_id).status_code == 404
    approver = second_admin(database, org)
    _as(http, approver)
    assert settle(http, review_id).status_code == 200
    _as(http, other.admin())
    assert racer(http)["edition"] == "2025" and racer(http)["reviews"] == []
    with database.app_scope(other.id) as conn:
        for table in ("reference_reviews", "reference_decisions"):
            assert conn.execute(f"SELECT count(*) FROM framework.{table}").fetchone()[0] == 0  # noqa: S608


def test_the_database_itself_requires_a_second_human_and_keeps_history(
    database, http, org, reference_contracts
):
    _as(http, org.admin())
    review_id = post(http, NEW).json()["id"]
    decide = ("INSERT INTO framework.reference_decisions (tenant_id, review_id, decision,"
              " decided_by, decided_at) VALUES (%s, %s, 'approved', %s, now())")  # fmt: skip
    for user, error in ((org.admin().user_id, psycopg.errors.CheckViolation),
                        (uuid.uuid4(), psycopg.errors.ForeignKeyViolation)):  # fmt: skip
        with pytest.raises(error), database.app_scope(org.id) as conn:
            conn.execute(decide, (org.id, review_id, user))
    for change in ("UPDATE framework.reference_reviews SET edition = 'x'",
                   "DELETE FROM framework.reference_reviews"):  # fmt: skip
        with (
            pytest.raises(psycopg.errors.InsufficientPrivilege),
            database.app_scope(org.id) as conn,
        ):
            conn.execute(change)


def test_a_superseded_edition_warns_where_it_was_cited(
    database, tmp_path, http, org, reference_contracts
):
    svc = service(tmp_path)
    made = run(database, svc.instantiate_pack, org.admin(), "adaep-model-2026-v2")
    assert made["references"][0]["warnings"] == []
    _as(http, org.admin())
    body = {"outcome": "new_edition", "base_edition": "Second edition, 2022",
            "edition": "Third edition, 2028", "source_url": LINK}  # fmt: skip
    review_id = post(http, body, "gsr-2022-ed2").json()["id"]
    _as(http, second_admin(database, org))
    assert settle(http, review_id, "gsr-2022-ed2").status_code == 200
    stars = run(database, svc.instantiate_pack, org.admin(), "star-rating-template")
    [cited] = stars["references"]
    assert cited["edition"] == "Second edition, 2022"  # الطبعة المذكورة لا تُبدَّل بصمت
    assert [w["code"] for w in cited["warnings"]] == ["edition_superseded"]
    assert UUID(stars["frameworks"][0]["framework_id"])


def test_a_review_falls_on_the_day_of_the_tenant(database, http, org, reference_contracts):
    """Q-334 البند 1: يوم التحقق وموعد المراجعة القادمة بتوقيت الجهة."""
    _as(http, org.admin())
    http.app.state.frameworks._clock = lambda: datetime(2027, 6, 30, 21, 30, tzinfo=UTC)
    assert post(http, SAME).status_code == 201
    assert racer(http)["last_verified_on"] == "2027-06-30"
    with database.owner_conn() as conn:
        conn.execute("UPDATE identity.tenants SET timezone = 'Asia/Riyadh' WHERE id = %s",
                     (org.id,))  # fmt: skip
    row = racer(http)
    assert (row["last_verified_on"], row["next_review_on"]) == ("2027-07-01", "2028-01-01")
    http.app.state.frameworks._clock = lambda: datetime(2027, 12, 31, 21, 30, tzinfo=UTC)
    assert racer(http)["review_due"] is True
    assert "kpi-racer" in http.get("/references").json()["review_due"]


# --- صندوق الاعتماد (T-211-cont) ---


def test_a_new_edition_waits_for_another_admin(database, http, org, reference_contracts):
    service, admin, other = http.app.state.frameworks, org.admin(), second_admin(database, org)
    _as(http, admin)
    assert post(http, SAME).status_code == 201  # لا تغيير: لا قرار بعده
    assert waiting(database, service, other, "reviews") == ([], 0)
    made = post(http, NEW).json()
    assert ids(waiting(database, service, admin, "reviews")) == (set(), 1)
    assert waiting(database, service, person(org, Role.REVIEWER), "reviews") == ([], 0)
    [[item], _] = waiting(database, service, other, "reviews")
    assert item["source_url"] == LINK and item["reference_id"] == "kpi-racer"
    assert "2025" in item["text_ar"] and "2027" in item["text_ar"]
    assert item["approval_blocked_ar"] is None and made
    _as(http, other)
    assert settle(http, item["id"]).status_code == 200
    assert waiting(database, service, other, "reviews") == ([], 0)
