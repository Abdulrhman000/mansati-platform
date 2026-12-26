"""T-410، الشريحة 1 على PostgreSQL حقيقي: إضافة مصدر بإقراره، وطلب جرده، والصلاحية والعزل."""

from __future__ import annotations

import json
import subprocess
import sys
import uuid

import psycopg
import pytest

from app.audit.jobs import REGISTRY
from app.commercial.licensing.state import LicenseState
from app.integration.sources.scan import JOB_TYPE, QUEUE
from app.integration.sources.service import DECLARATION
from app.policy.api import Role
from tests.integration.test_organization_pg import Gate
from tests.proposed_contracts import source_contracts, without_source_contracts  # noqa: F401
from tests.source_helpers import Bench

pytestmark = pytest.mark.usefixtures("source_contracts")


@pytest.fixture(autouse=True)
def clean(database):
    yield
    with database.owner_conn() as conn:
        conn.execute("DELETE FROM audit.jobs")


@pytest.fixture
def bench(database, tmp_path):
    return Bench(database, tmp_path)


@pytest.fixture
def other(database, tmp_path):
    return Bench(database, tmp_path, "src-b")


def test_a_source_carries_who_declared_what_and_when(bench):
    """معيار القبول 4 (G5)."""
    made = bench.add(folder="تقارير\\2025/")
    assert made.status_code == 201, made.text
    view = made.json()
    assert view["declaration"]["text_ar"] == DECLARATION
    assert view["declaration"]["by"] == str(bench.org.admin_id) and view["declaration"]["at"]
    assert (view["root"], view["folder"]) == ("documents", "تقارير/2025")
    assert view["scan"]["status"] == "never"
    # ثابت: لا يغيره التطبيق بعد حفظه
    with (
        bench.db.app_scope(bench.org.id) as conn,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):
        conn.execute("UPDATE integration.sources SET declaration_ar = 'x'")


@pytest.mark.parametrize("body", [
    {"not_from_previous_projects": False}, {"not_from_previous_projects": None}, {"name": "  "},
    {"path": "/srv/x"}, {"root": ""},
])  # fmt: skip
def test_no_source_without_the_declaration_or_with_an_unknown_field(bench, body):
    assert bench.add(**body).status_code == 422
    assert bench.rows("SELECT 1 FROM integration.sources") == []


@pytest.mark.parametrize(("change", "code"), [
    ({"root": "private"}, "root_not_allowed"), ({"folder": "../x"}, "folder_not_allowed"),
    ({"folder": "/etc"}, "folder_not_allowed"), ({"folder": "C:\\Windows"}, "folder_not_allowed"),
    ({"folder": "\\\\server\\share"}, "folder_not_allowed"),
])  # fmt: skip
def test_a_path_outside_the_allowed_roots_is_refused(bench, change, code):
    """معيار القبول 3، نصفه الأول. والرد لا يكشف مسار الجذر."""
    refused = bench.add(**change)
    assert (refused.status_code, refused.json()["detail"]["code"]) == (422, code)
    assert bench.root.name not in refused.text
    assert bench.rows("SELECT 1 FROM integration.sources") == []


def test_no_answer_and_no_stored_text_shows_the_absolute_path(bench):
    source = bench.source(folder="سري")
    seen = bench.start(source).text + json.dumps(bench.view(source))
    assert bench.root.name not in seen and str(bench.root) not in seen
    [(name, folder)] = bench.rows("SELECT name_enc, folder_enc FROM integration.sources")
    assert "وثائق".encode() not in name and "سري".encode() not in folder


def test_the_same_folder_is_added_once(bench, other):
    bench.source(folder="a")
    again = bench.add(folder="a/")
    assert (again.status_code, again.json()["detail"]["code"]) == (409, "source_exists")
    other.source(folder="a")  # جهة أخرى لا تراه ولا يمنعها
    mine, theirs = (b.rows("SELECT folder_mac FROM integration.sources") for b in (bench, other))
    assert mine != theirs


def test_only_the_system_admin_manages_sources(bench):
    source = bench.source()
    for role in Role:
        if role is Role.SYSTEM_ADMIN:
            continue
        who = bench.subject(role)
        for answer in (bench.add(who, folder="z"), bench.start(source, who),
                       bench.call("GET", f"/{source}/items", who)):  # fmt: skip
            assert answer.status_code == 403, (role, answer.text)
    assert bench.rows("SELECT scan_status FROM integration.sources") == [("never",)]


def test_a_tenant_does_not_see_the_source_of_another(bench, other):
    source = bench.source()
    assert other.call("GET", f"/{source}/items").status_code == 404
    assert other.start(source).status_code == 404
    assert other.rows("SELECT 1 FROM integration.sources") == []
    with bench.db.app_scope(other.org.id) as conn, pytest.raises(psycopg.Error):
        conn.execute(
            "INSERT INTO integration.source_items (tenant_id, id, source_id, path_enc, path_mac,"
            " state, reason, last_seen_scan, updated_at) VALUES (%s, %s, %s, %s, %s, 'refused',"
            " 'link', 1, now())",
            (other.org.id, uuid.uuid4(), source, b"x" * 40, "0" * 64))  # fmt: skip
    assert bench.call("GET", f"/{uuid.uuid4()}/items").status_code == 404


def test_one_scan_at_a_time_and_each_request_is_audited(bench):
    source = bench.source()
    first = bench.start(source)
    assert first.status_code == 202 and first.json()["scan"]["status"] == "queued"
    again = bench.start(source)
    assert (again.status_code, again.json()["detail"]["code"]) == (409, "scan_running")
    assert bench.events("source.created") == [
        {"root": "documents", "kind": "local_folder", "declared": True}]  # fmt: skip
    assert bench.events("source.scan_started") == [{"scan_no": 1}]
    assert bench.rows("SELECT job_type, queue FROM audit.jobs") == [(JOB_TYPE, QUEUE)]


def test_before_the_contract_is_merged_nothing_is_written(bench, request):
    source = bench.source()
    request.getfixturevalue("without_source_contracts")
    for answer in (bench.add(folder="b"), bench.start(source)):
        assert (answer.status_code, answer.json()["detail"]["code"]) == (409, "contract_pending")
    assert bench.view(source)["scan"]["status"] == "never"
    # الصلاحية قبل حال العقد
    assert bench.start(source, bench.subject(Role.REVIEWER)).status_code == 403


def test_a_tier_without_files_is_refused(bench):
    source = bench.source()
    bench.app.state.sources.capabilities = Gate(allowed=False)
    refused = bench.start(source)
    assert refused.status_code == 403 and "upgrade_tier" in refused.json()["detail"]


def test_an_expired_licence_reads_but_does_not_add_or_scan(bench):
    source = bench.source()
    bench.app.state.licensing.state = LicenseState.EXPIRED  # المسار يقرؤها من الخدمة لا من الجلسة
    assert bench.start(source).status_code == 403
    assert bench.add(folder="q").status_code == 403
    assert bench.view(source)["scan"]["status"] == "never"


def test_the_running_worker_neither_takes_nor_loses_a_scan(bench):
    """العامل القائم يستدعي النموذج: لا يحجز الجرد، ولا يدفنه ما دامت محاولاته باقية."""
    source = bench.source()
    bench.start(source)
    worker = bench.worker(queue="main")
    try:
        assert worker.step() is None
    finally:
        worker.close()
    assert bench.rows("SELECT status, attempts FROM audit.jobs") == [("queued", 0)]
    assert bench.view(source)["scan"]["status"] == "queued"


def test_the_scan_loads_no_model_gateway():
    """عامل الاستخراج بلا وصول إلى النموذج (الشريحة 3): المعالج لا يستورده."""
    code = (
        "import sys, app.integration.sources.scan;"
        "sys.exit(any(m.startswith('app.model_gateway') for m in sys.modules))"
    )
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0  # noqa: S603
    assert REGISTRY.get(JOB_TYPE).queue == "sources"
