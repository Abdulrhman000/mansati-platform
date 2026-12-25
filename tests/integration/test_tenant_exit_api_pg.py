# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""مسارات خروج الجهة (C12، T-213-cont): الأدوار والنطاقات، وفصل المهام، وحالات الرخصة، والتدقيق."""

from __future__ import annotations

import uuid
from dataclasses import replace

import pytest

from app.audit.tenant_exit.awaiting import TenantExitApprovals
from app.commercial.api import LicenseState
from app.identity import web
from app.policy.api import Grant, Role, Scope, ScopeKind, Subject
from tests.proposed_contracts import (  # noqa: F401
    tenant_exit_contracts,
    without_tenant_exit_contracts,
)
from tests.retention_helpers import Bench
from tests.tenant_exit_helpers import decided

SCOPES = (Scope(ScopeKind.TENANT), Scope(ScopeKind.DEPARTMENT, str(uuid.uuid4())),
          Scope(ScopeKind.CRITERION, "ADGPEM-SYN:1.1"))  # fmt: skip
ALLOWED = {"read": {Role.SYSTEM_ADMIN, Role.REVIEWER}, "request": {Role.SYSTEM_ADMIN},
           "approve": {Role.REVIEWER}}  # fmt: skip


@pytest.fixture
def bench(database, tmp_path, tenant_exit_contracts, monkeypatch):
    decided(monkeypatch)
    return Bench(database, tmp_path, "exit")


def call(bench, who, method="GET", path="", **kw):
    bench.app.dependency_overrides[web.current_subject] = lambda: who
    return bench.http.request(method, f"/audit/tenant-exit{path}", **kw)


def ask(bench, kind="export", who=None, **more):
    found = call(bench, who or bench.admin, "POST",
                 json={"kind": kind, "reason_ar": "انتهاء العقد"} | more)  # fmt: skip
    assert found.status_code == 200, found.text
    return found.json()["exits"][0]


def test_every_role_and_scope_gets_exactly_its_operations(bench):
    waiting = ask(bench)
    for role in Role:
        for scope in SCOPES:
            who = Subject(uuid.uuid4(), bench.org.id, frozenset({Grant(role, scope)}),
                          LicenseState.ACTIVE)  # fmt: skip
            whole = scope.kind is ScopeKind.TENANT
            for name, answer in (
                ("read", call(bench, who)),
                ("request", call(bench, who, "POST", f"/{uuid.uuid4()}/withdraw")),
                ("request", call(bench, who, "POST", json={"kind": "export", "reason_ar": "س"})),
                ("approve", call(bench, who, "POST", f"/{uuid.uuid4()}/approve")),
            ):
                allowed = whole and role in ALLOWED[name]
                assert (answer.status_code != 403) == allowed, (role, scope, name, answer.text)
    shown = call(bench, bench.admin).json()["exits"]
    assert [(e["id"], e["status"]) for e in shown] == [(waiting["id"], "requested")]


def test_two_people_and_every_step_is_logged(bench):
    waiting = ask(bench, "deletion", waiver_ar="وثيقة 12")
    both = Subject(bench.admin.user_id, bench.org.id,
                   frozenset({Grant(Role.SYSTEM_ADMIN), Grant(Role.REVIEWER)}),
                   LicenseState.ACTIVE)  # fmt: skip
    path = f"/{waiting['id']}/approve"
    assert call(bench, both, "POST", path).status_code == 403
    done = call(bench, bench.reviewer, "POST", path)
    assert done.status_code == 200 and done.json()["exits"][0]["status"] == "approved"
    again = call(bench, bench.reviewer, "POST", path)
    assert (again.status_code, again.json()["detail"]["code"]) == (409, "not_awaiting")
    busy = call(bench, bench.admin, "POST", json={"kind": "deletion", "reason_ar": "س"})
    assert busy.json()["detail"]["code"] == "exit_open"
    off = call(bench, bench.admin, "POST", f"/{waiting['id']}/withdraw")
    assert off.json()["exits"][0]["status"] == "withdrawn"
    twice = call(bench, bench.admin, "POST", f"/{waiting['id']}/withdraw")
    assert twice.json()["detail"]["code"] == "not_open"
    assert bench.events("tenant.exit_requested") == [{"kind": "deletion", "waiver": True}]
    assert bench.events("tenant.exit_approved") == [{"kind": "deletion"}]
    assert bench.events("tenant.exit_withdrawn") == [{"kind": "deletion"}]
    assert bench.intact()


def test_another_tenant_sees_and_decides_nothing(bench, database, tmp_path):
    waiting = ask(bench)
    other = Bench(database, tmp_path, "exit-other")
    assert call(other, other.admin).json()["exits"] == []
    for who, step in ((other.reviewer, "approve"), (other.admin, "withdraw")):
        found = call(other, who, "POST", f"/{waiting['id']}/{step}")
        assert (found.status_code, found.json()["detail"]["code"]) == (404, "unknown_exit")


def test_an_expired_licence_still_lets_the_tenant_leave(bench):
    late = replace(bench.admin, license_state=LicenseState.EXPIRED)
    waiting = ask(bench, who=late)
    reviewer = replace(bench.reviewer, license_state=LicenseState.EXPIRED)
    assert call(bench, reviewer, "POST", f"/{waiting['id']}/approve").status_code == 200


@pytest.mark.parametrize("body", [
    {"kind": "export", "reason_ar": "س", "waiver_ar": "وثيقة"}, {"kind": "x", "reason_ar": "س"},
    {"kind": "export", "reason_ar": " "}, {"kind": "export", "reason_ar": "س", "tenant_id": "x"},
])  # fmt: skip
def test_bad_requests_are_refused(bench, body):
    assert call(bench, bench.admin, "POST", json=body).status_code == 422


def test_the_inbox_shows_a_waiting_exit_to_who_may_approve_it(bench, database):
    waiting = ask(bench, "deletion", waiver_ar="وثيقة 12")
    with database.app_conn() as conn:
        seen = TenantExitApprovals().awaiting(conn, bench.reviewer)
        other = TenantExitApprovals().awaiting(conn, bench.admin)
    assert [i["id"] for i in seen.items] == [waiting["id"]]
    assert "نهائياً" in seen.items[0]["title_ar"]
    assert other.items == []


def test_the_shipped_settings_and_contract_block_every_request(
    database, tmp_path, without_tenant_exit_contracts, monkeypatch
):
    bench = Bench(database, tmp_path, "exit-shut")
    shown = call(bench, bench.admin).json()
    assert shown["export_blocked_ar"] and shown["deletion_blocked_ar"]
    assert shown["window_days"] is None
    body = {"kind": "export", "reason_ar": "س"}
    found = call(bench, bench.admin, "POST", json=body)
    assert found.json()["detail"]["code"] == "contract_pending"


def test_an_undecided_setting_blocks_even_with_the_contract(database, tmp_path,
                                                            tenant_exit_contracts):  # fmt: skip
    bench = Bench(database, tmp_path, "exit-wait")
    for kind in ("export", "deletion"):
        found = call(bench, bench.admin, "POST", json={"kind": kind, "reason_ar": "س"})
        assert (found.status_code, found.json()["detail"]["code"]) == (409, "decision_pending")


def test_no_route_runs_an_export_or_a_deletion(bench):
    """ولا وحدة تنفيذ تُستورد من التطبيق."""
    import subprocess
    import sys

    paths = [p for p in bench.app.openapi()["paths"] if "tenant-exit" in p]
    assert len(paths) == 3
    code = ("import sys, app.main; sys.exit(sum(f'app.audit.tenant_exit.{m}' in sys.modules"
            " for m in ('deletion', 'export', '__main__')))")  # fmt: skip
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0  # noqa: S603
