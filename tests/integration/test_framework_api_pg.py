"""T-104 على PostgreSQL حقيقي: واجهة ``/frameworks`` و ``/criteria`` بمصفوفة الصلاحيات كاملة (دور ×
عملية × نطاق، ومنها نطاق المعيار ونطاق الإدارة)، والعزل بين المستأجرين، وترجمة الأخطاء العربية،
والرخصة، وغياب الخدمة (C3؛ DS-03.R027، DS-06.R002)."""

from __future__ import annotations

import itertools
import uuid
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from app.commercial.api import LicenseState
from app.identity import routes
from app.main import create_app
from app.policy.api import Grant, Role, Scope, ScopeKind, Subject
from tests import framework_samples as f
from tests.inbox_helpers import waiting
from tests.integration.test_auth_pg import _org
from tests.integration.test_framework_pg import FakeExtractor, docx, drain, service
from tests.integration.test_organization_api_pg import Licensing

DEPT = "11111111-1111-1111-1111-111111111111"
SCOPES = {"tenant": Scope(ScopeKind.TENANT),
          "criterion": Scope(ScopeKind.CRITERION, "ADGPEM-SYN:1.2"),  # Q-262
          "department": Scope(ScopeKind.DEPARTMENT, DEPT)}  # fmt: skip
ROLES = [None, *Role]
READS = ["list", "get", "version", "criterion", "diff", "changes"]
WRITES = ["create", "new_version", "add", "patch", "delete", "review", "rubric", "import"]
OPERATIONS = READS + WRITES + ["extract", "publish"]


@pytest.fixture
def orgs(database):
    return _org(database, "fwapi-a"), _org(database, "fwapi-b")


@pytest.fixture
def http(database, tmp_path):
    """الخدمة بطابور المهام الفعلي؛ ``seeded`` ينفذ مهمة الاستخراج كما يفعل العامل."""
    app = create_app()
    app.state.db_settings = database.app
    app.state.licensing = Licensing()
    app.state.frameworks = service(tmp_path, FakeExtractor())
    app.state.database = database  # لـ drain في seeded
    return TestClient(app, base_url="https://testserver")


def _as(http, subject):
    http.app.dependency_overrides[routes.current_subject] = lambda: subject


def subject(org, role, scope="tenant"):
    grants = set() if role is None else {Grant(role, SCOPES[scope])}
    return Subject(uuid.uuid4(), org.id, frozenset(grants))


def upload(http, path, data, name, **params):
    headers = {"X-File-Name": quote(name), "Content-Type": "application/octet-stream"}
    return http.post(path, content=data, headers=headers, params=params)


def seeded(http, org, database=None):
    """إطار منشور بنسخة 1 (نشرها غير مستورده، Q-260) ومسودة 2، وإطار فيه بنود مقترحة من نموذج."""
    _as(http, org.admin())
    body = upload(http, "/frameworks/import", f.xlsx(), "منظومة.xlsx").json()
    fid = body["framework_id"]
    _as(http, f.publisher(org))
    assert http.post(f"/frameworks/{fid}/publish", json={"version_no": 1}).status_code == 200
    _as(http, org.admin())
    assert http.post(f"/frameworks/{fid}/versions").status_code == 201
    version = http.get(f"/frameworks/{fid}/versions/2").json()
    leaf = next(n for n in version["nodes"] if n["code"] == "1.11.2")
    mine = next(n for n in version["nodes"] if n["code"] == "1.2.1")
    empty = http.post(
        "/frameworks", json={"code": "EMPTY", "framework_type": "custom", "name_ar": "فارغ"}
    ).json()["framework"]["id"]
    pending = upload(http, f"/frameworks/{empty}/import/document", docx(["x"]), "d.docx")
    assert pending.status_code == 202 and pending.json()["status"] == "queued"
    assert drain(http.app.state.database, org, http.app.state.frameworks) == ["succeeded"]
    draft = http.get(f"/frameworks/{empty}/versions/1").json()
    return {"fid": fid, "leaf": leaf["id"], "mine": mine["id"], "empty": empty,
            "pending": draft["nodes"][0]["id"]}  # fmt: skip


def call(http, operation, ids):
    fid = ids["fid"]
    match operation:
        case "list":
            return http.get("/frameworks")
        case "get":
            return http.get(f"/frameworks/{fid}")
        case "version":
            return http.get(f"/frameworks/{fid}/versions/1")
        case "criterion":
            return http.get(f"/frameworks/{fid}/versions/1/criteria/1.2.1")
        case "diff":
            return http.get(f"/frameworks/{fid}/diff", params={"from": 1, "to": 2})
        case "changes":  # بند معيار النطاق في نسختين منشورتين
            return http.get(f"/criteria/{ids['mine']}/changes", params={"from": 1, "to": 1})
        case "create":
            return http.post("/frameworks", json={"code": f"N{uuid.uuid4().hex[:6]}",
                                                  "framework_type": "zero_bureaucracy",
                                                  "name_ar": "تصفير"})  # fmt: skip
        case "new_version":
            return http.post(f"/frameworks/{ids['empty']}/versions")
        case "add":
            return http.post(f"/frameworks/{fid}/criteria", json={
                "code": "4", "title_ar": "جديد", "kind": "محور", "weight": 0})  # fmt: skip
        case "patch":
            return http.patch(f"/criteria/{ids['leaf']}", json={"title_ar": "معدّل"})
        case "delete":
            return http.delete(f"/criteria/{ids['leaf']}")
        case "review":
            return http.post(f"/criteria/{ids['pending']}/review")
        case "rubric":
            return http.put(f"/frameworks/{fid}/rubric", json={})
        case "import":
            return upload(http, "/frameworks/import", f.xlsx(f.minimal_rows("IMP")), "i.xlsx")
        case "extract":
            return upload(http, f"/frameworks/{fid}/import/document", docx(["x"]), "d.docx")
    return http.post(f"/frameworks/{fid}/publish", json={"version_no": 2})


def allowed(operation, role, scope):
    if operation == "list" and role is not None:
        return True  # أسماء المنشور بأي نطاق (T-117)
    if role is None or scope == "department":
        return False
    if operation in READS:
        return scope == "tenant" or operation in ("criterion", "changes")
    return scope == "tenant" and role is Role.SYSTEM_ADMIN


@pytest.mark.parametrize(("role", "scope"), list(itertools.product(ROLES, SCOPES)))
def test_permission_matrix(http, orgs, role, scope):
    a, _ = orgs
    ids = seeded(http, a)
    _as(http, subject(a, role, scope))
    for operation in OPERATIONS:
        response = call(http, operation, ids)
        if allowed(operation, role, scope):
            assert response.status_code not in (401, 403), (operation, response.json())
        else:
            assert response.status_code == 403, (operation, response.status_code)
            assert response.json()["detail"] == "غير مصرح"


@pytest.mark.parametrize("scope", [s for s in SCOPES if s != "tenant"])
@pytest.mark.parametrize("role", [r for r in ROLES if r is not None])
def test_a_scoped_reader_lists_published_names_only(http, orgs, role, scope):
    """T-117 (Q-318): لا مسودة إطار ولا نسخة غير منشورة، ولا أثر لوجودهما."""
    a, b = orgs
    ids = seeded(http, a)
    _as(http, subject(a, Role.SYSTEM_ADMIN, "tenant"))
    whole = {f["id"]: len(f["versions"]) for f in call(http, "list", ids).json()}
    assert whole == {ids["fid"]: 2, ids["empty"]: 1}
    _as(http, subject(a, role, scope))
    [only] = call(http, "list", ids).json()
    assert only["id"] == ids["fid"]
    [version] = only["versions"]
    assert (version["version_no"], version["status"]) == (1, "published")
    assert set(version) == {"id", "version_no", "status", "name_ar", "name_en", "published_at"}
    _as(http, subject(b, role, scope))
    assert call(http, "list", ids).json() == []


def test_changed_text_by_scope(http, orgs):
    """T-117: من نطاقه معيار يقرأ نص بنود معياره قبل التغيير وبعده، في المنشور وحده."""
    a, b = orgs
    ids = seeded(http, a)
    fid = ids["fid"]

    def nodes(version_no):
        found = http.get(f"/frameworks/{fid}/versions/{version_no}").json()["nodes"]
        return {n["code"]: n["id"] for n in found}

    draft = nodes(2)
    for code in ("1.2.1", "1.11.2"):
        new = {"title_ar": f"نص جديد {code}"}
        assert http.patch(f"/criteria/{draft[code]}", json=new).status_code == 200

    def changes(node_id, old=1, new=2):
        return http.get(f"/criteria/{node_id}/changes", params={"from": old, "to": new})

    assert changes(draft["1.2.1"]).json()["change"]["fields"] == ["title_ar"]  # نطاق الجهة
    reviewer = subject(a, Role.REVIEWER, "criterion")
    _as(http, reviewer)
    unpublished = "لا نسخة بهذا الرقم"
    for node_id in (draft["1.2.1"], nodes_of(http, a, fid)["1.2.1"]):
        _as(http, reviewer)
        response = changes(node_id)
        assert (response.status_code, response.json()["detail"]) == (404, unpublished)
    path = f"/frameworks/{fid}/versions/{{}}/criteria/1.2.1"
    assert http.get(path.format(1)).status_code == 200
    response = http.get(path.format(2))  # المسودة كأنها غير موجودة
    assert (response.status_code, response.json()["detail"]) == (404, unpublished)

    _as(http, f.publisher(a))
    response = http.post(f"/frameworks/{fid}/publish", json={"version_no": 2})
    assert response.status_code == 200, response.json()
    _as(http, reviewer)
    body = changes(draft["1.2.1"]).json()
    assert body["code"] == "1.2.1" and body["change"]["to"] == {"title_ar": "نص جديد 1.2.1"}
    assert set(body["change"]) == {"code", "fields", "from", "to"}
    assert changes(draft["1.2.1"], 2, 2).json()["change"] is None
    assert changes(draft["1.11.2"]).status_code == 403  # معيار آخر
    assert changes(draft["1.2.1"], 1, 9).status_code == 404
    assert changes(uuid.uuid4()).status_code == 404
    _as(http, subject(a, Role.REVIEWER, "department"))
    assert changes(draft["1.2.1"]).status_code == 403
    _as(http, subject(b, Role.REVIEWER, "criterion"))
    assert changes(draft["1.2.1"]).status_code == 404


def nodes_of(http, org, fid):
    _as(http, org.admin())
    return {n["code"]: n["id"] for n in http.get(f"/frameworks/{fid}/versions/1").json()["nodes"]}


def test_a_moved_node_needs_both_criteria(http, orgs):
    """بند نُقل من معيار إلى آخر برمزه: منحة أحد المعيارين لا تكشف نص الآخر."""
    a, _ = orgs
    ids = seeded(http, a)
    fid = ids["fid"]
    _as(http, a.admin())
    leaf = {"parent_code": "1.11", "title_ar": "انتقل"}
    response = http.patch(f"/criteria/{ids['mine']}", json=leaf)
    assert response.status_code == 200, response.json()
    params = {"from": 1, "to": 2}
    assert http.get(f"/criteria/{ids['mine']}/changes", params=params).status_code == 200
    _as(http, subject(a, Role.REVIEWER, "criterion"))
    assert http.get(f"/criteria/{ids['mine']}/changes", params=params).status_code == 403
    assert http.get(f"/frameworks/{fid}/versions/1/criteria/1.2.1").status_code == 200


def test_admin_operations_succeed(http, orgs):
    a, _ = orgs
    ids = seeded(http, a)
    expected = {
        "list": 200,
        "get": 200,
        "version": 200,
        "criterion": 200,
        "diff": 200,
        "changes": 200,
        "create": 201,
        "new_version": 409,
        "add": 201,
        "patch": 200,
        "delete": 204,
        "review": 200,
        "rubric": 200,
        "import": 200,
        "extract": 409,
        "publish": 409,
    }
    for operation in OPERATIONS:
        response = call(http, operation, ids)
        assert response.status_code == expected[operation], (operation, response.json())
    detail = call(http, "publish", ids).json()["detail"]  # فتح النسخة 2 فلا ينشرها (Q-260)
    assert detail["code"] == "separation_of_duties"
    _as(http, f.publisher(a))
    detail = call(http, "publish", ids).json()["detail"]
    assert detail["code"] == "invalid" and detail["message"].startswith("النسخة غير قابلة للنشر")
    _as(http, a.admin())
    assert call(http, "extract", ids).json()["detail"]["code"] == "draft_not_empty"


def test_version_says_who_may_publish_it_and_why_not(http, orgs):
    """الشاشة تعرض فصل الأيدي كما هو في الخادم: من فتح النسخة أو حرّرها لا ينشرها (Q-260)."""
    a, _ = orgs
    fid = seeded(http, a)["fid"]

    def publishing(number=2):
        return http.get(f"/frameworks/{fid}/versions/{number}").json()["publishing"]

    assert publishing() == {"allowed": False, "reason": "editor"}
    assert publishing(1) == {"allowed": False, "reason": "published"}
    _as(http, subject(a, Role.REVIEWER))
    assert publishing() == {"allowed": False, "reason": "no_grant"}
    _as(http, f.publisher(a))
    assert publishing() == {"allowed": True, "reason": None}
    assert http.post(f"/frameworks/{fid}/publish", json={"version_no": 2}).status_code == 200


def test_other_tenant_sees_nothing(http, orgs):
    a, b = orgs
    ids = seeded(http, a)
    _as(http, b.admin())
    assert http.get("/frameworks").json() == []
    for operation in ("get", "version", "criterion", "diff", "changes", "patch", "delete", "review",
                      "new_version", "publish", "add", "rubric"):  # fmt: skip
        response = call(http, operation, ids)
        assert response.status_code == 404, (operation, response.json())


def test_errors_are_arabic(http, orgs):
    a, _ = orgs
    ids = seeded(http, a)
    fid = ids["fid"]
    bad = f.abu_dhabi_rows("ERR")
    bad["البنود"][2][5] = "ثلاثون"
    detail = upload(http, "/frameworks/import", f.xlsx(bad), "e.xlsx").json()["detail"]
    assert detail["errors"][0]["message"].startswith("البنود، السطر 3: الوزن «ثلاثون»")
    detail = upload(http, "/frameworks/import", f.xlsx(), "e.csv").json()["detail"]
    assert detail == {"code": "extension_mismatch",
                      "message": "امتداد اسم الملف لا يطابق نوعه الفعلي من المحتوى"}  # fmt: skip
    response = http.post(f"/frameworks/{fid}/publish", json={})
    assert (
        response.status_code == 422 and response.json()["detail"]["code"] == "version_no_required"
    )
    response = http.post(f"/frameworks/{fid}/publish", json={"version_no": 1})
    assert response.status_code == 409
    assert response.json()["detail"] == {
        "code": "published_immutable",
        "message": "النسخة المنشورة مقفلة؛ التغيير نسخة جديدة",
    }
    missing = uuid.uuid4()
    assert http.get(f"/frameworks/{missing}").json()["detail"] == "لا إطار بهذا المعرّف"
    assert http.get(f"/frameworks/{fid}/versions/9").json()["detail"] == "لا نسخة بهذا الرقم"
    assert http.patch(f"/criteria/{missing}", json={}).json()["detail"] == "لا بند بهذا المعرّف"
    assert http.get("/frameworks/not-a-uuid").status_code == 422
    response = upload(http, f"/frameworks/{ids['empty']}/import/document", docx(["x"]), "d.docx")
    assert response.status_code == 409  # مسودة فيها بنود
    other = http.post(
        "/frameworks", json={"code": "PEND", "framework_type": "custom", "name_ar": "معلق"}
    ).json()["framework"]["id"]
    http.app.state.frameworks = service_without_queue(http)
    response = upload(http, f"/frameworks/{other}/import/document", docx(["x"]), "d.docx")
    assert response.status_code == 503
    assert response.json()["detail"]["code"] == "extraction_unavailable"


def service_without_queue(http):
    current = http.app.state.frameworks
    return type(current)(current.files, current.settings, current.extractor)


def test_capability_refused_and_expired_licence(http, orgs, tmp_path):
    from tests.integration.test_organization_pg import Gate

    a, _ = orgs
    ids = seeded(http, a)
    current = http.app.state.frameworks
    current.files.capabilities = Gate(False)
    response = upload(http, "/frameworks/import", f.xlsx(f.minimal_rows("CAP")), "c.xlsx")
    assert response.status_code == 403 and response.json()["detail"]["upgrade_tier"] == "gov"
    current.files.capabilities = Gate()
    http.app.state.licensing.state = LicenseState.EXPIRED
    for operation in ("create", "publish", "extract", "add"):
        response = call(http, operation, ids)
        assert response.status_code == 403
        assert response.json()["detail"]["code"] == "license_expired"
    assert call(http, "version", ids).status_code == 200  # القراءة متاحة بعد الانتهاء


def test_service_missing_is_503(http, orgs):
    a, _ = orgs
    _as(http, a.admin())
    http.app.state.frameworks = None
    response = http.get("/frameworks")
    assert response.status_code == 503 and response.json()["detail"] == "خدمة الأطر غير مهيأة"


# --- صندوق الاعتماد (T-211-cont) ---


def test_a_draft_waits_for_its_publisher_once_nothing_blocks_it(http, orgs, database):
    a, b = orgs
    made = seeded(http, a)
    service, publisher = http.app.state.frameworks, f.publisher(a)
    assert waiting(database, service, a.admin(), "drafts") == ([], 1)  # من حرره لا ينشره
    [[item], _] = waiting(database, service, publisher, "drafts")
    assert (item["framework_id"], item["version_no"]) == (made["fid"], 2)
    assert waiting(database, service, f.publisher(b), "drafts") == ([], 0)
    assert waiting(database, service, subject(a, Role.REVIEWER), "drafts") == ([], 0)
