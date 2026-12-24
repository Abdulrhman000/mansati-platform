"""T-203 على PostgreSQL حقيقي: ``/zb/import-tool`` ينتج مسودة قواعد وحساب الملف ولا يفعّل شيئاً، ويرفض
الملف كله بمواضع أخطائه، بصلاحياته وعزله وتدقيقه، ونسخة المنصة الأولى تُعاد سجلاتها كما هي
(C25؛ DS-04.R003، DS-04.R006)."""

from __future__ import annotations

import itertools
import json
import uuid
from urllib.parse import quote

import psycopg
import pytest

from app.commercial.api import LicenseState
from app.integration.api import FileImport, FileStore, ImportLimits
from app.policy.api import Grant, Role, Scope, ScopeKind, Subject
from app.shared.contracts import validate
from app.shared.tenancy import tenant_scope
from app.zero_bureaucracy.api import ToolImportService
from app.zero_bureaucracy.triage import PLATFORM_RULES, platform_rules
from tests import zb_tool_samples as f
from tests import zb_triage_samples as t
from tests.file_samples import package, xlsx
from tests.integration.test_organization_api_pg import _as
from tests.integration.test_organization_api_pg import http as org_http  # noqa: F401
from tests.integration.test_organization_pg import T0, Gate
from tests.integration.test_zb_baseline_pg import (  # noqa: F401
    ROLES,
    SCOPES,
    audits,
    frozen,
    orgs,
    person,
    seeded,
)
from tests.integration.test_zb_baseline_pg import http as zb_http  # noqa: F401
from tests.integration.test_zb_triage_pg import (  # noqa: F401
    http,
    ok,
    refused,
    rules,
    triage,
    wired,
)
from tests.proposed_contracts import (  # noqa: F401
    link_contracts,
    ruleset_contracts,
    without_ruleset_contracts,
    zb_contracts,
)

V1 = json.loads((PLATFORM_RULES.parent / "ruleset-v1.json").read_text(encoding="utf-8"))
P = f.PATTERNS


def tool_service(folder, gate=None):
    files = FileImport(ImportLimits.from_defaults(), FileStore(folder / "tool"), gate or Gate(),
                       clock=lambda: T0)  # fmt: skip
    return ToolImportService(files, 50, clock=lambda: T0)


@pytest.fixture
def tool(http, wired, ruleset_contracts, tmp_path):  # noqa: F811
    http.app.state.zb_tool = tool_service(tmp_path)
    return http


def send(http, data=None, base=None, name=f.NAME):  # noqa: F811
    headers = {"X-File-Name": quote(name), "Content-Type": "application/octet-stream"}
    params = {} if base is None else {"base_sha256": base}
    body = f.source() if data is None else data
    return http.post("/zb/import-tool", content=body, headers=headers, params=params)


def stored(database, org):  # noqa: F811
    """نسخ القواعد، والاستيرادات، والملفات المحفوظة للمستأجر."""
    with database.app_conn() as conn, tenant_scope(conn, org.id):
        tables = ("zero_bureaucracy.rulesets", "zero_bureaucracy.ruleset_imports",
                  "integration.imported_files")  # fmt: skip
        return tuple(conn.execute(f"SELECT count(*) FROM {name}").fetchone()[0]  # noqa: S608
                     for name in tables)  # fmt: skip


def test_the_owner_file_becomes_a_draft_that_another_person_approves(tool, orgs, database):  # noqa: F811
    a, _ = orgs
    seeded(tool, a)
    doc = frozen(tool, a, t.eight_paths())
    importer = person(a, Role.SYSTEM_ADMIN)
    _as(tool, importer)
    assert tool.get("/zb/import-tool").status_code == 404
    made = ok(send(tool))
    validate("zb-ruleset", made)
    assert (made["version"], made["status"], made["content"]) == (1, "draft", platform_rules())
    report = made["import"]
    assert (report["import_no"], report["changes"], report["edited_after"]) == (1, [], False)
    assert (report["compared_to"], report["tool_version"]) == ("platform", "2.0")
    assert (len(report["items"]), len(report["sheets"])) == (546, 67)
    assert triage(tool, a, doc, None, 409)["detail"]["code"] == "no_ruleset"  # لم يُفعَّل شيء
    grants = frozenset({Grant(Role.REVIEWER, Scope(ScopeKind.TENANT))})
    _as(tool, Subject(importer.user_id, a.id, grants))
    assert tool.post("/zb/rulesets/approve", json=made).status_code == 403
    _as(tool, person(a, Role.REVIEWER))
    assert ok(tool.get("/zb/import-tool")) == made  # ما يقرؤه المعتمِد
    assert ok(tool.post("/zb/rulesets/approve", json=made))["status"] == "approved"
    paths = [s["path"] for s in triage(tool, a, doc)["steps"]]
    assert len(paths) == 8 and None not in paths
    [saved] = audits(database, a, "zb.ruleset_saved")
    assert saved["details"] == {
        "version": 1, "content_sha256": made["content_sha256"], "origin": "tool_import",
        "file_id": report["file_id"], "items": 546, "imported": 104,
    }  # fmt: skip


def test_a_second_import_opens_a_new_version_and_shows_its_changes(tool, orgs, wired):  # noqa: F811
    a, _ = orgs
    before = rules(tool, a)
    _as(tool, person(a, Role.CRITERION_OWNER))
    data = f.edited((P, "D14", "2"))
    assert refused(send(tool, data)) == "draft_changed"
    made = ok(send(tool, data, before["content_sha256"]))
    validate("zb-ruleset", made)
    assert (made["version"], made["import"]["compared_to"]) == (2, "latest")
    assert made["import"]["changes"] == [
        {"field": "patterns.WP-09.threshold.basis", "before": "sourced", "after": "calibrated"},
        {"field": "patterns.WP-09.threshold.value", "before": "1", "after": "2"}]  # fmt: skip
    assert ok(tool.get("/zb/rulesets", params={"version": 1}))["status"] == "approved"
    again = ok(send(tool, f.edited((P, "D14", "3")), made["content_sha256"]))
    assert (again["version"], again["import"]["import_no"]) == (2, 2)  # المسودة نفسها
    edit = {"content": platform_rules(), "base_sha256": again["content_sha256"]}
    ok(tool.post("/zb/rulesets", json=edit))
    assert ok(tool.get("/zb/import-tool"))["import"]["edited_after"] is True
    assert tool.get("/zb/import-tool", params={"version": 1}).status_code == 404


def test_a_v1_record_replays_after_the_platform_moved_to_v2(tool, orgs, database):  # noqa: F811
    """من اعتمد v1 يبقى عليها: سجله يُعاد كما كان، ونسخة المنصة الجديدة لا تصله وحدها."""
    a, _ = orgs
    seeded(tool, a)
    doc = frozen(tool, a, t.eight_paths())
    old = rules(tool, a, V1)
    run = triage(tool, a, doc)
    _as(tool, person(a, Role.SYSTEM_ADMIN))
    made = ok(send(tool, None, old["content_sha256"]))
    _as(tool, person(a, Role.REVIEWER))
    ok(tool.post("/zb/rulesets/approve", json=made))
    first = ok(tool.get("/zb/rulesets", params={"version": 1}))
    assert first["content_sha256"] == old["content_sha256"]
    hub = tool.app.state.zb_triage.hub
    system = Subject.for_system(a.id, a.admin().license_state)
    with database.app_conn() as conn, tenant_scope(conn, a.id):
        replay = hub.replay(conn, system, uuid.UUID(run["decision_record_id"]))
    assert replay.reproduced


@pytest.mark.parametrize(
    ("data", "name", "code"),
    [
        (b"", f.NAME, "empty"),
        (xlsx(), "tool.pdf", "extension_mismatch"),
        (b"A,B\n1,2\n", "tool.csv", "unsupported_type"),
        (b"PK\x03\x04broken", f.NAME, None),
        (package({"[Content_Types].xml": "<Types/>", "xl/vbaProject.bin": b"x",
                  "xl/workbook.xml": "<workbook/>"}), f.NAME, None),
    ],
)  # fmt: skip
def test_an_unsafe_file_is_refused_whole(tool, orgs, database, data, name, code):  # noqa: F811
    a, _ = orgs
    _as(tool, person(a, Role.SYSTEM_ADMIN))
    detail = ok(send(tool, data, None, name), 422)["detail"]
    detail = detail if isinstance(detail, dict) else {"code": "empty"}
    assert code in (None, detail["code"])
    assert stored(database, a) == (0, 0, 0)


def test_a_malformed_tool_is_refused_with_its_cells(tool, orgs, database):  # noqa: F811
    a, _ = orgs
    _as(tool, person(a, Role.SYSTEM_ADMIN))
    data = f.edited((P, "D14", "=1"), (f.SETTINGS, "B89", None))
    detail = ok(send(tool, data), 422)["detail"]
    assert detail["code"] == "invalid_request" and detail["total"] == 2
    assert {(e["sheet"], e["cell"]) for e in detail["errors"]} == {(P, "D14"), (f.SETTINGS, "B89")}
    other = ok(send(tool, xlsx()), 422)["detail"]
    assert {e["code"] for e in other["errors"]} == {"missing_sheet"}
    huge = ok(send(tool, f.edited((f.SETTINGS, "B102", "0"))), 422)["detail"]  # وزن صفر لعدسة
    assert huge["errors"][0]["field"].startswith("content.ranking")
    assert stored(database, a) == (0, 0, 0)
    events = audits(database, a, "zb.write_rejected")
    assert [(e["details"]["operation"], e["outcome"]) for e in events] == [
        ("tool_import", "failure")] * 3  # fmt: skip


def test_the_package_and_the_contract_gate_the_import(  # noqa: F811
    http, wired, without_ruleset_contracts, orgs, database, tmp_path  # noqa: F811
):  # fmt: skip
    a, _ = orgs
    http.app.state.zb_tool = tool_service(tmp_path)
    _as(http, person(a, Role.SYSTEM_ADMIN))
    assert refused(send(http)) == refused(http.get("/zb/import-tool")) == "contract_pending"
    http.app.state.zb_tool = None
    assert send(http).status_code == 503
    assert stored(database, a) == (0, 0, 0)


def test_a_package_without_files_refuses_the_import(tool, orgs, database, tmp_path):  # noqa: F811
    a, _ = orgs
    tool.app.state.zb_tool = tool_service(tmp_path / "x", Gate(False))
    _as(tool, person(a, Role.SYSTEM_ADMIN))
    assert ok(send(tool), 403)["detail"]["upgrade_tier"] == "gov"
    assert stored(database, a) == (0, 0, 0)


@pytest.mark.parametrize(("role", "scope"), list(itertools.product(ROLES, SCOPES)))
def test_permission_matrix(tool, orgs, role, scope):  # noqa: F811
    a, _ = orgs
    units = seeded(tool, a)
    _as(tool, person(a, role, scope, units))
    whole = role is not None and scope == "tenant"
    writes = whole and role in (Role.SYSTEM_ADMIN, Role.CRITERION_OWNER)
    assert send(tool, b"x").status_code == (422 if writes else 403)  # الصلاحية قبل قراءة الملف
    assert tool.get("/zb/import-tool").status_code == (404 if whole else 403)


def test_another_tenant_sees_no_import_and_an_expired_licence_writes_none(tool, orgs, database):  # noqa: F811
    a, b = orgs
    _as(tool, person(a, Role.SYSTEM_ADMIN))
    ok(send(tool))
    _as(tool, person(b, Role.REVIEWER))
    assert tool.get("/zb/import-tool").status_code == 404
    assert (stored(database, a), stored(database, b)) == ((1, 1, 1), (0, 0, 0))
    _as(tool, person(a, Role.SYSTEM_ADMIN))
    tool.app.state.licensing.state = LicenseState.EXPIRED
    assert send(tool).status_code == 403
    assert tool.get("/zb/import-tool").status_code == 200


def test_the_database_keeps_the_imports(tool, orgs, database):  # noqa: F811
    a, _ = orgs
    _as(tool, person(a, Role.SYSTEM_ADMIN))
    made = ok(send(tool))
    copy = ("INSERT INTO zero_bureaucracy.ruleset_imports SELECT tenant_id, 2, ruleset_id, {},"
            " file_id, file_sha256, report, {}, imported_at"
            " FROM zero_bureaucracy.ruleset_imports")  # fmt: skip
    refusals = [
        "UPDATE zero_bureaucracy.ruleset_imports SET report = '{}'",
        "DELETE FROM zero_bureaucracy.ruleset_imports",
        "TRUNCATE zero_bureaucracy.ruleset_imports",
        copy.format("repeat('a', 64)", "imported_by"),  # محتوى ليس محتوى المسودة
        copy.format("content_sha256", "gen_random_uuid()"),  # ليس من محرريها
    ]
    with database.owner_conn() as conn:
        for statement in refusals:
            with pytest.raises(psycopg.errors.CheckViolation), tenant_scope(conn, a.id):
                conn.execute(statement)
    _as(tool, person(a, Role.REVIEWER))
    ok(tool.post("/zb/rulesets/approve", json=made))
    late = copy.format("content_sha256", "imported_by")  # بعد الاعتماد
    with database.owner_conn() as conn:
        with pytest.raises(psycopg.errors.CheckViolation), tenant_scope(conn, a.id):
            conn.execute(late)
