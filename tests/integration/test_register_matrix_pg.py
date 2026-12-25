# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-206 على PostgreSQL حقيقي: مصفوفة السجل للجهة بيد شخصين، والصلاحيات والعزل والتدقيق، وأثرها على
الصياغة وحدها حين تُعتمد (C26؛ DS-05.R006؛ Q-288 البند 4)."""

from __future__ import annotations

import copy
import itertools
import json
import uuid

import psycopg
import pytest
from psycopg.types.json import Jsonb

from app.commercial.api import LicenseState
from app.identity.api import TenantMarkets
from app.policy.api import Grant, Role, Subject
from app.register.api import MatrixService, choose, tenant_matrix
from app.reports.premium.templates import templates
from tests.evidence_helpers import person as licensed
from tests.inbox_helpers import ids, waiting
from tests.integration.test_drafting_pg import approved, body, drafting, owner, work, world  # noqa: F401
from tests.integration.test_evidence_pg import run
from tests.integration.test_organization_api_pg import _as
from tests.integration.test_organization_api_pg import http as org_http  # noqa: F401
from tests.integration.test_position_holders_pg import user
from tests.integration.test_zb_baseline_pg import (  # noqa: F401
    ROLES,
    SCOPES,
    audits,
    orgs,
    person,
    seeded,
)
from tests.integration.test_zb_triage_pg import ok, refused
from tests.proposed_contracts import (  # noqa: F401
    premium_contracts,
    register_contracts,
    without_premium_contracts,
    without_register_contracts,
)

ADMIN, REVIEWER, OWNER = Role.SYSTEM_ADMIN, Role.REVIEWER, Role.CRITERION_OWNER
PATH = "/register/matrix"


@pytest.fixture
def http(org_http, database):
    org_http.app.state.register = MatrixService(TenantMarkets(database.app))
    return org_http


@pytest.fixture
def staff(database, orgs):
    """مدير نظام ومراجع حقيقيان في الجهة الأولى."""
    return tuple(someone(database, orgs[0], role) for role in (ADMIN, REVIEWER))


def someone(database, org, *roles):
    return Subject(user(database, org), org.id, frozenset(Grant(r) for r in roles))


def read(http):
    return ok(http.get(PATH))


def save(http, content=None, status=200, **fields):
    current = http.get(PATH).json()
    sent = {"content": content, "base_sha256": current.get("content_sha256"), **fields}
    return ok(http.post(PATH, json=sent), status)


def approve(http, view):
    return http.post(f"{PATH}/approve",
                     json={k: view[k] for k in ("version", "content_sha256")})  # fmt: skip


def edited(view, text="ابدأ بالقرار المطلوب من الإدارة العليا"):
    content = copy.deepcopy(view["content"])
    content["audiences"]["top_leadership"]["opening_ar"] = text
    return content


def in_force(database, org):
    with database.app_scope(org.id) as conn:
        return tenant_matrix(conn)


def rows(database, org):
    with database.app_scope(org.id) as conn:
        [count] = conn.execute("SELECT count(*) FROM register.matrices").fetchone()
    return count


# --- بيد شخصين ---


def test_a_matrix_takes_effect_only_after_another_person_approves_it(
    http, orgs, staff, register_contracts, database
):
    a, admin = orgs[0], staff[0]
    _as(http, admin)
    first = read(http)
    assert first["version"] is None and first["in_force"]["source"] == "platform"
    draft = save(http, edited(first))
    assert (draft["version"], draft["status"]) == (1, "draft")
    assert draft["in_force"] == first["in_force"]
    assert in_force(database, a).source == "platform"  # المسودة لا تسري
    _as(http, staff[1])
    done = ok(approve(http, draft))
    assert done["status"] == "approved" and done["in_force"] == {"source": "tenant", "version": 1}
    now = in_force(database, a)
    assert now.audiences["top_leadership"].opening_ar.startswith("ابدأ بالقرار المطلوب")
    assert refused(approve(http, draft)) == "draft_changed"  # لا تُعتمد مرتين

    _as(http, admin)
    second = save(http, edited(done, "ابدأ بالنتيجة ثم القرار"))
    assert second["version"] == 2 and in_force(database, a) == now  # المعتمدة تبقى سارية


def test_no_editor_approves_even_after_a_later_edit(http, orgs, register_contracts, database):
    a = orgs[0]
    both, other = someone(database, a, ADMIN, REVIEWER), someone(database, a, ADMIN)
    _as(http, both)
    save(http)
    assert approve(http, read(http)).status_code == 403
    _as(http, other)
    draft = save(http, edited(read(http)))
    _as(http, both)
    assert approve(http, draft).status_code == 403
    _as(http, someone(database, a, REVIEWER))
    ok(approve(http, draft))


def test_an_edit_or_approval_of_something_unread_is_refused(
    http, staff, register_contracts, database
):
    _as(http, staff[0])
    draft = save(http)
    assert refused(http.post(PATH, json={"content": draft["content"]})) == "draft_changed"
    newer = save(http, edited(draft))
    _as(http, staff[1])
    assert refused(approve(http, draft)) == "draft_changed"
    ok(approve(http, newer))


def _drop(part, key):
    return lambda c: c[part].pop(key)


@pytest.mark.parametrize(
    "change",
    [
        lambda c: c.update(version=9),
        lambda c: c["cells"][3].update(note="x"),
        lambda c: c["audiences"]["customer"].update(guidance_ar="نص"),
        _drop("audiences", "customer"),
        _drop("situations", "request"),
        lambda c: c["cells"].pop(),
        lambda c: c["document_types"]["justification_card"].update(internal=False),
        lambda c: c["document_types"].update({"Bad Code": c["document_types"]["award_submission"]}),
        lambda c: c["audiences"]["customer"].update(opening_ar="سطر\nثان"),
        lambda c: c["audiences"]["customer"].update(opening_ar="يسعدني مساعدتك في الطلب"),
    ],
)
def test_a_matrix_that_breaks_the_rules_is_not_saved(
    http, orgs, staff, register_contracts, database, change
):
    _as(http, staff[0])
    content = read(http)["content"]
    change(content)
    assert save(http, content, 422)["detail"]["code"] == "invalid_request"
    assert ok(http.post(PATH, json={"content": [], "base_sha256": None}), 422)
    assert ok(http.post(PATH, json={"other": 1}), 422)
    assert rows(database, orgs[0]) == 0


def test_a_tenant_can_add_its_own_document_type(http, orgs, staff, register_contracts, database):
    _as(http, staff[0])
    content = read(http)["content"]
    content["document_types"]["council_memo"] = {
        "label_ar": "مذكرة للمجلس", "audience": "top_leadership", "situation": "request",
        "internal": True}  # fmt: skip
    draft = save(http, content)
    _as(http, staff[1])
    ok(approve(http, draft))
    assert "council_memo" in in_force(database, orgs[0]).document_types


def test_an_older_tenant_matrix_still_serves_the_new_report_types(
    http, orgs, staff, register_contracts, database
):
    """مصفوفة جهة اعتُمدت قبل قوالب التقارير لا تذكر أنواعها: الأنواع من المنصة، والنصوص للجهة."""
    new = {t.document_type for t in templates().values()}
    _as(http, staff[0])
    content = edited(read(http))
    for code in new:
        del content["document_types"][code]
    draft = save(http, content)
    _as(http, staff[1])
    ok(approve(http, draft))
    now = in_force(database, orgs[0])
    assert now.source == "tenant" and new <= set(now.document_types)
    for code in new:
        fixed = now.document_types[code].situation
        chosen = choose(code, audience_level="top_leadership", situation=fixed or "achievement",
                        matrix=now)  # fmt: skip
        assert chosen.matrix_source == "tenant", code
        assert chosen.opening_ar.startswith("ابدأ بالقرار المطلوب"), code


def test_without_a_market_no_text_is_accepted(http, orgs, staff, register_contracts, database):
    with database.owner_conn() as conn:
        conn.execute("UPDATE identity.tenants SET market = NULL WHERE id = %s", (orgs[0].id,))
    _as(http, staff[0])
    assert save(http, status=409)["detail"]["code"] == "market_not_set"


# --- الصلاحيات والعزل والتدقيق ---


@pytest.mark.parametrize(("role", "scope"), list(itertools.product(ROLES, SCOPES)))
def test_permission_matrix(http, orgs, staff, register_contracts, database, role, scope):
    a = orgs[0]
    units = seeded(http, a)
    _as(http, staff[0])
    draft = save(http)
    grants = person(a, role, scope, units).grants
    _as(http, Subject(user(database, a), a.id, grants))
    whole = scope == "tenant"
    can_read = whole and role in (ADMIN, OWNER, REVIEWER)
    assert http.get(PATH).status_code == (200 if can_read else 403)
    written = http.post(PATH, json={"base_sha256": draft["content_sha256"]})
    assert written.status_code == (200 if whole and role is ADMIN else 403)
    assert approve(http, draft).status_code == (200 if whole and role is REVIEWER else 403)


def test_another_tenant_sees_nothing_and_rls_holds(http, orgs, staff, register_contracts, database):
    a, b = orgs
    _as(http, staff[0])
    draft = save(http, edited(read(http)))
    _as(http, staff[1])
    ok(approve(http, draft))
    _as(http, someone(database, b, REVIEWER))
    assert read(http)["version"] is None
    assert refused(approve(http, draft)) == "draft_changed"
    assert rows(database, b) == 0 and in_force(database, b).source == "platform"
    with pytest.raises(psycopg.errors.InsufficientPrivilege), database.app_scope(b.id) as conn:
        conn.execute(
            "INSERT INTO register.matrices (tenant_id, version, content, content_sha256, editors,"
            " updated_at) SELECT %s, 5, '{}', repeat('a', 64), ARRAY[%s]::uuid[], now()",
            (a.id, a.admin().user_id),
        )


def test_the_database_keeps_an_approved_matrix_and_its_two_people(
    http, orgs, staff, register_contracts, database
):
    a, admin = orgs[0], staff[0]
    _as(http, admin)
    draft = save(http)

    def attempt(sql, *args):
        with pytest.raises(psycopg.errors.CheckViolation), database.owner_conn() as conn:
            conn.execute(f"{sql} WHERE tenant_id = %s", (*args, a.id))

    sign = "UPDATE register.matrices SET status = 'approved', approved_by = %s, approved_at = now()"
    attempt(sign, admin.user_id)
    attempt(f"{sign}, content = %s", staff[1].user_id, Jsonb({}))
    attempt(f"{sign}, editors = ARRAY[%s]::uuid[]", admin.user_id, staff[1].user_id)
    attempt("UPDATE register.matrices SET editors = ARRAY[%s]::uuid[]", uuid.uuid4())
    _as(http, staff[1])
    ok(approve(http, draft))
    attempt("UPDATE register.matrices SET updated_at = now()")
    with database.app_scope(a.id) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute("DELETE FROM register.matrices")


def test_every_write_and_refusal_is_audited_without_text(
    http, orgs, staff, register_contracts, database
):
    a = orgs[0]
    _as(http, staff[0])
    draft = save(http, edited(read(http)))
    refused(http.post(PATH, json={}))
    save(http, {}, 422)
    assert approve(http, draft).status_code == 403
    _as(http, staff[1])
    ok(approve(http, draft))
    expected = {"version": 1, "content_sha256": draft["content_sha256"]}
    for action in ("register.matrix_saved", "register.matrix_approved"):
        [event] = audits(database, a, action)
        assert (event["outcome"], event["details"]) == ("success", expected)
    rejected = audits(database, a, "register.write_rejected")
    assert [(e["outcome"], e["details"]) for e in rejected] == [
        ("failure", {"operation": "matrix_save", "code": "draft_changed"}),
        ("failure", {"operation": "matrix_save", "code": "invalid_request"}),
        ("failure", {"operation": "matrix_approve", "code": "forbidden"}),
    ]  # fmt: skip


def test_an_expired_licence_reads_and_does_not_write(http, staff, register_contracts):
    _as(http, staff[0])
    draft = save(http)
    http.app.state.licensing.state = LicenseState.EXPIRED
    assert read(http)["version"] == 1
    assert save(http, status=403)["detail"]["code"] == "license_expired"
    _as(http, staff[1])
    assert approve(http, draft).status_code == 403


def test_nothing_is_written_before_the_contract(
    http, orgs, staff, without_register_contracts, database
):
    _as(http, staff[0])
    assert refused(http.get(PATH)) == "contract_pending"
    assert refused(http.post(PATH, json={})) == "contract_pending"
    _as(http, staff[1])
    assert refused(http.post(f"{PATH}/approve", json={})) == "contract_pending"
    _as(http, person(orgs[0], None))
    assert http.get(PATH).status_code == 403  # التصريح يسبق الحجب
    assert rows(database, orgs[0]) == 0 and in_force(database, orgs[0]).source == "platform"


def test_without_a_service_the_answer_is_503(http, staff):
    http.app.state.register = None
    _as(http, staff[0])
    assert http.get(PATH).status_code == 503


# --- الصياغة تقرأ السارية ---


def test_a_draft_is_written_with_the_matrix_in_force(
    database, world, register_contracts, premium_contracts
):
    approved(database, world)
    org = world["org"]
    service, model, _ = drafting(database, world)
    before = run(database, service.request, owner(world), body(world))["draft"]
    work(database, world, service)  # كل طلب بمهمته: مهمتان بساعة واحدة لا ترتيب بينهما
    matrices = MatrixService(TenantMarkets(database.app))
    admin, reviewer = (licensed(org, role, user=user(database, org)) for role in (ADMIN, REVIEWER))
    view = run(database, matrices.matrix, admin)
    sent = {"content": edited(view), "base_sha256": None}
    draft = run(database, matrices.save, admin, sent)
    keys = ("version", "content_sha256")
    run(database, matrices.approve, reviewer, {k: draft[k] for k in keys})
    after = run(database, service.request, owner(world), body(world))["draft"]
    assert before["register"] == after["register"]
    # رقم الإصدار وحده لا يميز المنصة عن الجهة (Q-338 البند 2)
    sources = [d["register_matrix_source"] for d in (before, after)]
    assert sources == ["platform", "tenant"]
    asked = [e["details"] for e in audits(database, org, "draft.requested")]
    assert [d["register_matrix_source"] for d in asked] == ["platform", "tenant"]
    assert asked[1]["register_matrix_version"] == after["register_matrix_version"] == 1
    work(database, world, service)
    told = [json.dumps(call, ensure_ascii=False) for call in model.calls]
    assert ["ابدأ بالقرار المطلوب من الإدارة العليا" in text for text in told] == [False, True]
    done = run(database, service.get, owner(world), uuid.UUID(after["id"]))["draft"]
    assert (done["kind"], done["status"]) == ("llm_assisted", "awaiting_review")  # يبقى لإنسان


def test_before_the_contract_a_draft_does_not_name_the_source(
    database, world, without_premium_contracts
):
    approved(database, world)
    service, _, _ = drafting(database, world)
    doc = run(database, service.request, owner(world), body(world))["draft"]
    assert doc["register_matrix_version"] and "register_matrix_source" not in doc


# --- صندوق الاعتماد (T-211-cont) ---


def test_a_draft_matrix_waits_for_another_person_with_what_it_changes(
    http, orgs, staff, register_contracts, database
):
    a, service = orgs[0], http.app.state.register
    both = someone(database, a, ADMIN, REVIEWER)
    _as(http, both)
    draft = save(http, edited(read(http)))
    assert ids(waiting(database, service, both)) == (set(), 1)
    assert waiting(database, service, staff[0]) == ([], 0)  # لا يعتمد
    assert waiting(database, service, person(orgs[1], REVIEWER)) == ([], 0)
    [[item], own] = waiting(database, service, staff[1])
    shown = item["draft"]
    assert (own, shown["against_ar"]) == (0, "نسخة المنصة")
    assert {k: shown[k] for k in ("version", "content_sha256")} == {
        k: draft[k] for k in ("version", "content_sha256")}  # fmt: skip
    [change] = shown["changes"]
    assert change["path"] == "audiences.top_leadership.opening_ar"
    assert change["after"].startswith("ابدأ بالقرار المطلوب") and change["before"]
    _as(http, staff[1])
    done = ok(approve(http, shown))
    assert waiting(database, service, staff[1]) == ([], 0)
    _as(http, staff[0])
    save(http, edited(done, "ابدأ بالنتيجة ثم القرار"))
    [[item], _] = waiting(database, service, staff[1])
    assert item["draft"]["against_ar"] == "النسخة المعتمدة 1"


def test_a_removed_cell_is_named_by_its_audience_and_situation(
    http, orgs, staff, register_contracts, database
):
    _as(http, staff[0])
    content = copy.deepcopy(read(http)["content"])
    moved = content["cells"][0]
    moved["stance_ar"] = "موقف آخر"
    r = http.post(PATH, json={"content": content, "base_sha256": None})
    assert r.status_code == 200, r.json()
    [[item], _] = waiting(database, http.app.state.register, staff[1])
    name = f"cells.{moved['audience']}.{moved['situation']}.stance_ar"
    assert [c["path"] for c in item["draft"]["changes"]] == [name]
