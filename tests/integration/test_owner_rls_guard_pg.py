"""T-026a، Q-186 (نمط Q-19؛ DS-11.R010): حارس افتراض أن مالك الهجرات يتجاوز RLS.

دوال المالك (``SECURITY DEFINER``) تعمل عبر كل المستأجرين: ``policy.tenant_ids`` و
``policy.decision_log_purge`` و ``audit.jobs_claim``. جداولها ``FORCE ROW LEVEL SECURITY``، فلا تعمل
إلا إن كان مالكها superuser أو ``BYPASSRLS``. إن انكسر الافتراض (مالك عادي) يفشل هذا الاختبار بصوت
عالٍ بدل أن تعيد الدوال صفوف مستأجر واحد صامتة. كل ما يكتبه يُتراجع عنه.
"""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from app.audit.jobs import REGISTRY, JobSettings, enqueue
from app.audit.jobs import verify as verify_job
from tests.integration.test_auth_pg import _org

OWNER_FUNCTIONS = (
    "policy.tenant_ids()",
    "policy.decision_log_purge(integer)",
    "audit.jobs_claim(text,timestamptz,integer)",
)
LONG_AGO = datetime(2000, 1, 1, tzinfo=UTC)


class Rollback(Exception):
    pass


@pytest.fixture(scope="module")
def orgs(database):
    return _org(database, "owner-a"), _org(database, "owner-b")


def _as_tenant(conn, tenant_id):
    conn.execute("SELECT set_config('app.tenant_id', %s, true)", (str(tenant_id),))


@pytest.mark.parametrize("function", OWNER_FUNCTIONS)
def test_owner_functions_are_security_definer_owned_by_an_rls_bypassing_role(database, function):
    with database.app_conn() as conn:
        row = conn.execute(
            "SELECT p.prosecdef, r.rolname, r.rolsuper OR r.rolbypassrls FROM pg_proc p"
            " JOIN pg_roles r ON r.oid = p.proowner WHERE p.oid = %s::regprocedure",
            (function,),
        ).fetchone()
    definer, owner, bypasses = row
    assert definer, f"{function} لم تعد SECURITY DEFINER"
    assert bypasses, (
        f"Q-186/Q-19 انكسر: مالك {function} ({owner}) لا يتجاوز RLS؛ امنح دوراً مخصصاً BYPASSRLS"
    )


def test_tenant_ids_sees_every_tenant_from_inside_one_tenant(database, orgs):
    a, b = orgs
    with database.app_conn() as conn, conn.transaction():
        _as_tenant(conn, b.id)
        seen = {r[0] for r in conn.execute("SELECT policy.tenant_ids()")}
    assert {a.id, b.id} <= seen


def test_decision_log_purge_reaches_every_tenant(database, orgs):
    a, b = orgs
    insert = (
        "INSERT INTO policy.decision_log (tenant_id, decided_at, subject_type, subject_id, action,"
        " resource_type, allowed, reason_code, input_hash)"
        " VALUES (%s, %s, 'system', 'guard', 'guard.check', 'guard', true, 'granted', %s)"
    )
    with pytest.raises(Rollback), database.app_conn() as conn, conn.transaction():
        for org in (a, b):
            _as_tenant(conn, org.id)
            conn.execute(insert, (org.id, LONG_AGO, "0" * 64))
        _as_tenant(conn, b.id)  # RLS يحجب المستأجر a عن دور التطبيق هنا
        visible = conn.execute(
            "SELECT count(*) FROM policy.decision_log WHERE decided_at = %s", (LONG_AGO,)
        ).fetchone()[0]
        assert visible == 1
        removed = conn.execute("SELECT policy.decision_log_purge(365)").fetchone()[0]
        assert removed >= 2, "دالة الحذف لم تصل إلى المستأجر الآخر: المالك لا يتجاوز RLS"
        raise Rollback


def test_jobs_claim_reaches_every_tenant(database, orgs):
    a, b = orgs
    settings = JobSettings.from_defaults()
    payload = verify_job.VerifyPayload(from_seq=1, to_seq=None, requested_by=a.admin_id, ip=None)
    with pytest.raises(Rollback), database.app_conn() as conn, conn.transaction():
        mine = {
            enqueue(
                conn,
                REGISTRY,
                settings,
                org.id,
                verify_job.JOB_TYPE,
                payload,
                now=LONG_AGO,
                run_at=LONG_AGO,
            ).job_id  # fmt: skip
            for org in (a, b)
        }
        _as_tenant(conn, b.id)
        claimed = set()
        for _ in range(2):
            row = conn.execute(
                "SELECT tenant_id, id FROM audit.jobs_claim('guard', now(), 60)"
            ).fetchone()
            assert row is not None
            claimed.add(row)
        assert {job for _, job in claimed} == mine, "الحجز لم يصل إلى مهمة المستأجر الآخر"
        assert {tenant for tenant, _ in claimed} == {a.id, b.id}
        raise Rollback
