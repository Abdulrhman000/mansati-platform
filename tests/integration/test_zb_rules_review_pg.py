"""T-203-cont على PostgreSQL حقيقي: ما يقرؤه المعتمد، والتنبيه بنسخة منصة أحدث، وأخذها مسودة. ولا
تتغير نسخة جهة دون اعتماد إنسان، من الخدمة ومن القاعدة نفسها (C25، Q-342 البند 4؛ DS-04.R006)."""

from __future__ import annotations

import itertools

import psycopg
import pytest

from app.commercial.api import LicenseState
from app.engines.api import RuleSet
from app.policy.api import Grant, Role, Scope, ScopeKind, Subject
from app.shared.tenancy import tenant_scope
from app.zero_bureaucracy.api import RulesReviewService
from app.zero_bureaucracy.triage import platform_rules
from tests import zb_tool_samples as f
from tests.integration.test_organization_api_pg import _as
from tests.integration.test_organization_api_pg import http as org_http  # noqa: F401
from tests.integration.test_organization_pg import T0
from tests.integration.test_zb_baseline_pg import (  # noqa: F401
    ROLES,
    SCOPES,
    audits,
    orgs,
    person,
    seeded,
)
from tests.integration.test_zb_baseline_pg import http as zb_http  # noqa: F401
from tests.integration.test_zb_tool_import_pg import send, tool  # noqa: F401
from tests.integration.test_zb_triage_pg import http, ok, refused, rules, wired  # noqa: F401
from tests.proposed_contracts import (  # noqa: F401
    link_contracts,
    ruleset_contracts,
    zb_contracts,
)


@pytest.fixture
def web(tool):  # noqa: F811
    tool.app.state.zb_rules = RulesReviewService(50, lambda: T0)
    return tool


def stored(database, org):  # noqa: F811
    with database.app_conn() as conn, tenant_scope(conn, org.id):
        return conn.execute(
            "SELECT version, status, content, platform_version FROM zero_bureaucracy.rulesets"
            " ORDER BY version").fetchall()  # fmt: skip


def legacy(database, org):  # noqa: F811
    """نسخة حُفظت قبل 0068: بلا رقم نسخة المنصة."""
    with database.owner_conn() as conn, conn.transaction():
        conn.execute("ALTER TABLE zero_bureaucracy.rulesets DISABLE TRIGGER ruleset_guard")
        conn.execute("UPDATE zero_bureaucracy.rulesets SET platform_version = NULL"
                     " WHERE tenant_id = %s", (org.id,))  # fmt: skip
        conn.execute("ALTER TABLE zero_bureaucracy.rulesets ENABLE TRIGGER ruleset_guard")


def old_rules():
    """v1 وقد عايرت الجهة عتبتين: إحداهما غيّرتها v2 أيضاً."""
    content = platform_rules(1)
    nine = next(p for p in content["patterns"] if p["code"] == "WP-09")
    nine["threshold"] = {"value": 4, "basis": "calibrated", "source_ar": "محضر معايرة"}
    risk = next(c for c in content["ranking"] if c["key"] == "risk")
    risk.update(weight=10, source_ar="محضر معايرة")
    return content


def choice(seen, **more):
    return {
        "base_sha256": seen["base_sha256"],
        "platform_version": seen["platform_version"],
        **more,
    }


def test_the_approver_reads_the_change_against_the_version_in_force(web, orgs):  # noqa: F811
    a, _ = orgs
    reader = person(a, Role.REVIEWER)
    _as(web, reader)
    assert ok(web.get("/zb/rulesets/review"))["latest"] is None
    first = rules(web, a)
    importer = person(a, Role.SYSTEM_ADMIN)
    _as(web, importer)
    two = ok(send(web, f.edited((f.PATTERNS, "D14", "2")), first["content_sha256"]))
    three = ok(send(web, f.edited((f.PATTERNS, "D14", "3")), two["content_sha256"]))
    assert three["import"]["changes"][0]["before"] == "2"  # عن المسودة السابقة
    seen = ok(web.get("/zb/rulesets/review"))
    assert seen["latest"]["edited_by_reader"] is True
    assert (seen["latest"]["version"], seen["in_force"]["version"]) == (2, 1)
    assert seen["changes"] == seen["from_platform"]
    assert [{k: c[k] for k in ("field", "before", "after")} for c in seen["changes"]] == [
        {"field": "patterns.WP-09.threshold.basis", "before": "sourced", "after": "calibrated"},
        {"field": "patterns.WP-09.threshold.value", "before": "1", "after": "3"}]  # fmt: skip
    assert seen["changes"][0]["before_ar"] == "من مصدر"
    assert seen["changes"][0]["label_ar"].endswith("العتبة، أساس القيمة")
    account = seen["import"]
    for key in ("import_no", "edited_after", "notice_ar", "sheets", "reasons"):
        assert account[key] == three["import"][key]
    names = [i.pop("target_ar") for i in account["items"]]
    assert account["items"] == three["import"]["items"]
    assert [n is None for n in names] == [i["target"] is None for i in account["items"]]
    assert account["counts"] == {"imported": 104, "matched": 26, "not_imported": 416, "sheets": 67}
    assert {i["area"] for i in account["items"]} <= account["areas"].keys()
    assert "أيام تقويمية" in account["notice_ar"]
    _as(web, reader)
    assert ok(web.get("/zb/rulesets/review"))["latest"]["edited_by_reader"] is False
    ok(web.post("/zb/rulesets/approve", json=seen["latest"]))
    after = ok(web.get("/zb/rulesets/review"))
    assert (after["in_force"]["version"], after["changes"]) == (2, [])


def test_an_approval_is_of_the_account_that_was_read(web, orgs, database):  # noqa: F811
    a, _ = orgs
    manager, reader = person(a, Role.SYSTEM_ADMIN), person(a, Role.REVIEWER)
    _as(web, manager)
    ok(send(web))
    seen = ok(web.get("/zb/rulesets/review"))
    body = {**seen["latest"], "import_no": seen["import"]["import_no"]}
    ok(send(web, None, body["content_sha256"]))  # القيم نفسها من ملف رُفع بعد القراءة
    _as(web, reader)
    for stale in (body, {**body, "import_no": None}):
        assert refused(web.post("/zb/rulesets/approve", json=stale)) == "draft_changed"
    assert stored(database, a)[0][1] == "draft"
    again = ok(web.get("/zb/rulesets/review"))
    assert again["latest"]["content_sha256"] == body["content_sha256"]
    ok(web.post("/zb/rulesets/approve",
                json={**body, "import_no": again["import"]["import_no"]}))  # fmt: skip


def test_a_newer_platform_version_is_announced_and_applied_by_nobody(web, orgs, database):  # noqa: F811
    a, _ = orgs
    rules(web, a, old_rules())
    before = stored(database, a)
    manager = person(a, Role.CRITERION_OWNER)
    _as(web, manager)
    seen = ok(web.get("/zb/rulesets/platform"))
    assert (seen["newer"], seen["platform_version"], seen["draft_version"]) == (True, 2, None)
    assert seen["in_force"]["platform_version"] == 1 and seen["in_force"]["inferred"] is True
    rows = {r["field"]: r for r in seen["differences"]}
    assert rows["patterns.WP-09.threshold"]["state"] == "conflict"
    assert rows["ranking.risk"]["state"] == "own"
    assert rows["patterns.WP-11.name_ar"]["state"] == "update"
    assert stored(database, a) == before  # القراءة لا تكتب

    made = ok(web.post("/zb/rulesets/platform", json=choice(seen)))
    assert made["kept"] == ["patterns.WP-09.threshold"] and made["moved"] == []
    assert made["kept_ar"][0].endswith("، العتبة")
    assert rows["ranking.risk"]["label_ar"] == "معيار الترتيب «المخاطر»"
    assert (made["latest"]["version"], made["latest"]["status"]) == (2, "draft")
    kept = {c["field"]: c["after"] for c in made["from_platform"]}
    assert kept == {
        "patterns.WP-09.threshold.basis": "calibrated", "patterns.WP-09.threshold.value": "4",
        "ranking.risk.weight": "10",
    }  # fmt: skip
    now = stored(database, a)
    assert now[0] == before[0] and now[1][1] == "draft" and now[1][3] == 2
    assert ok(web.get("/zb/rulesets/platform"))["newer"] is True  # السارية لم تتغير بعد
    grants = frozenset({Grant(Role.REVIEWER, Scope(ScopeKind.TENANT))})
    _as(web, Subject(manager.user_id, a.id, grants))
    assert web.post("/zb/rulesets/approve", json=made["latest"]).status_code == 403
    _as(web, person(a, Role.REVIEWER))
    ok(web.post("/zb/rulesets/approve", json=made["latest"]))
    _as(web, manager)
    after = ok(web.get("/zb/rulesets/platform"))
    assert (after["newer"], after["in_force"]["inferred"]) == (False, False)
    assert {r["state"] for r in after["differences"]} == {"own"}
    assert refused(web.post("/zb/rulesets/platform", json=choice(after))) == "platform_current"
    saved = audits(database, a, "zb.ruleset_saved")[-1]["details"]
    assert (saved["origin"], saved["platform_version"], saved["kept"]) == (
        "platform_adoption",
        2,
        1,
    )


def test_the_entity_may_take_the_platform_value_by_name_only(web, orgs, database):  # noqa: F811
    a, _ = orgs
    rules(web, a, old_rules())
    _as(web, person(a, Role.SYSTEM_ADMIN))
    seen = ok(web.get("/zb/rulesets/platform"))
    for take in (["ranking.risk"], ["nothing"], "all", [1]):
        body = choice(seen, take=take)
        assert ok(web.post("/zb/rulesets/platform", json=body), 422)["detail"]["total"] == 1
    stale = {**choice(seen), "platform_version": 1}
    assert refused(web.post("/zb/rulesets/platform", json=stale)) == "platform_changed"
    moved = {**choice(seen), "base_sha256": None}
    assert refused(web.post("/zb/rulesets/platform", json=moved)) == "draft_changed"
    assert len(stored(database, a)) == 1
    made = ok(
        web.post("/zb/rulesets/platform", json=choice(seen, take=["patterns.WP-09.threshold"]))
    )
    assert made["kept"] == []
    assert {c["field"] for c in made["from_platform"]} == {"ranking.risk.weight"}
    codes = [e["details"]["code"] for e in audits(database, a, "zb.write_rejected")]
    assert codes == ["invalid_request"] * 4 + ["platform_changed", "draft_changed"]


def test_an_open_draft_is_replaced_only_when_asked(web, orgs, database):  # noqa: F811
    a, _ = orgs
    old = rules(web, a, platform_rules(1))
    _as(web, person(a, Role.SYSTEM_ADMIN))
    ok(send(web, f.edited((f.PATTERNS, "D14", "9")), old["content_sha256"]))
    seen = ok(web.get("/zb/rulesets/platform"))
    assert (seen["newer"], seen["draft_version"]) == (True, 2)
    assert refused(web.post("/zb/rulesets/platform", json=choice(seen))) == "draft_open"
    made = ok(web.post("/zb/rulesets/platform", json=choice(seen, replace_draft=True)))
    assert (made["latest"]["version"], made["from_platform"]) == (2, [])
    assert made["import"]["edited_after"] is True  # حساب الملف لم يعد وصفاً للمسودة
    details = audits(database, a, "zb.ruleset_saved")[-1]["details"]
    assert details["replaced_draft"] == seen["base_sha256"]


def test_rules_saved_before_the_number_was_recorded_are_matched(web, orgs, database):  # noqa: F811
    a, b = orgs
    for org, content, newer in ((a, platform_rules(1), True), (b, None, False)):
        rules(web, org, content)
        legacy(database, org)
        _as(web, person(org, Role.SYSTEM_ADMIN))
        seen = ok(web.get("/zb/rulesets/platform"))
        assert (seen["newer"], seen["in_force"]["inferred"]) == (newer, True)


def test_importing_the_same_file_leaves_nothing_to_announce(web, orgs):  # noqa: F811
    a, _ = orgs
    old = rules(web, a, platform_rules(1))
    _as(web, person(a, Role.SYSTEM_ADMIN))
    made = ok(send(web, None, old["content_sha256"]))
    _as(web, person(a, Role.REVIEWER))
    ok(web.post("/zb/rulesets/approve", json=made))
    _as(web, person(a, Role.SYSTEM_ADMIN))
    assert ok(web.get("/zb/rulesets/platform"))["newer"] is False


@pytest.mark.parametrize(("role", "scope"), list(itertools.product(ROLES, SCOPES)))
def test_permission_matrix(web, orgs, role, scope):  # noqa: F811
    a, _ = orgs
    units = seeded(web, a)
    _as(web, person(a, role, scope, units))
    whole = role is not None and scope == "tenant"
    manages = whole and role in (Role.SYSTEM_ADMIN, Role.CRITERION_OWNER)
    assert web.get("/zb/rulesets/review").status_code == (200 if whole else 403)
    assert web.get("/zb/rulesets/platform").status_code == (200 if manages else 403)
    assert web.post("/zb/rulesets/platform", json={}).status_code == (409 if manages else 403)


def test_tenants_and_licences_are_kept(web, orgs, database):  # noqa: F811
    a, b = orgs
    rules(web, a, platform_rules(1))
    _as(web, person(b, Role.SYSTEM_ADMIN))
    assert ok(web.get("/zb/rulesets/platform"))["in_force"] is None
    assert ok(web.get("/zb/rulesets/review"))["latest"] is None
    _as(web, person(a, Role.SYSTEM_ADMIN))
    seen = ok(web.get("/zb/rulesets/platform"))
    web.app.state.licensing.state = LicenseState.EXPIRED
    assert web.post("/zb/rulesets/platform", json=choice(seen)).status_code == 403
    assert web.get("/zb/rulesets/review").status_code == 200
    assert len(stored(database, a)) == 1


def test_the_database_lets_no_version_take_effect_without_a_human(web, orgs, database):  # noqa: F811
    a, _ = orgs
    _as(web, person(a, Role.SYSTEM_ADMIN))
    ok(send(web))
    table = "zero_bureaucracy.rulesets"
    approve = f"UPDATE {table} SET status = 'approved', approved_at = now(), approved_by = "  # noqa: S608
    born = (f"INSERT INTO {table} (tenant_id, id, version, status, content, content_sha256,"  # noqa: S608
            " editors, updated_at, approved_by, approved_at) SELECT tenant_id, gen_random_uuid(),"
            " 9, 'approved', content, content_sha256, editors, now(), gen_random_uuid(), now()"
            f" FROM {table}")  # fmt: skip
    refusals = [
        born,  # نسخة تولد معتمدة
        approve + "NULL",  # بلا معتمد
        approve + "editors[1]",  # من حررها
        approve + "gen_random_uuid(), content = '{}'",  # محتوى آخر بالبصمة نفسها
        approve + "gen_random_uuid(), platform_version = 1",
    ]
    for connect in (database.app_conn, database.owner_conn):
        with connect() as conn:
            for statement in refusals:
                with pytest.raises(psycopg.errors.CheckViolation), tenant_scope(conn, a.id):
                    conn.execute(statement)
    [row] = stored(database, a)
    assert row[1] == "draft"
    assert row[2] == RuleSet.model_validate(platform_rules()).model_dump(mode="json")
