"""T-027c على PostgreSQL حقيقي: أداة المشغّل ``python -m app.audit.events`` (C18، Q-120، Q-122،
DS-10.R003، DS-10.R010): الصلاحية والرخصة، والتجربة الافتراضية، والتدقيق مرة واحدة في معاملة
التغيير، وحدود التخطي والنقل، والإعادة idempotent بصندوق الوارد، وعزل المستأجرين."""

from __future__ import annotations

import uuid

import pytest

from app.audit.events import __main__ as cli
from app.audit.events import dispatch, streams
from app.commercial.api import LicenseState
from app.identity import users
from app.policy.api import Grant, Role
from tests.integration.test_auth_pg import _org
from tests.integration.test_events_cont_pg import poisoned, until_dead
from tests.integration.test_events_pg import (  # noqa: F401 - تجهيزات الجدول والتفريغ
    PRIVATE_NOTE,
    T0,
    Clock,
    drain,
    effects_table,
    emit,
    empty_spine,
    make_bus,
    worker,
)
from tests.licensing_helpers import StaticLicence

SUB = "test.recorder"


@pytest.fixture
def orgs(database):
    """مستأجران جديدان لكل اختبار: سجل التدقيق إلحاقي لا يُفرَّغ."""
    return _org(database, "ev-op-a"), _org(database, "ev-op-b")


def call(database, bus, org, *argv, user=None, state=LicenseState.ACTIVE):
    user = user or org.admin_id
    args = cli.parse_args(["--tenant-id", str(org.id), "--user-id", str(user), *argv])
    with database.app_conn() as conn:
        return cli.run(args, conn, StaticLicence(state), bus=bus, now=T0)


def cursor(database, org):
    with database.owner_conn() as conn:
        row = conn.execute(
            "SELECT position FROM audit.event_cursors WHERE tenant_id = %s AND subscriber = %s",
            (org.id, SUB),
        ).fetchone()
    return None if row is None else row[0]


def audited(database, org, action) -> list[tuple]:
    with database.owner_conn() as conn:
        return conn.execute(
            "SELECT actor, resource, details FROM audit.events WHERE tenant_id = %s"
            " AND action = %s ORDER BY seq",
            (org.id, action),
        ).fetchall()


def values(database, org) -> list[int]:
    with database.owner_conn() as conn:
        rows = conn.execute(
            "SELECT value FROM audit.test_event_effects WHERE tenant_id = %s ORDER BY n", (org.id,)
        ).fetchall()
    return [r[0] for r in rows]


def blocked_at_seq_3(database, org, broken):
    """خمسة أحداث (0..4 = seq 1..5) والقيمة 2 تفشل؛ دفعة 1 فيقف التيار عند seq 3."""
    events, bus, jobs = make_bus(poisoned(broken), deliver_batch=1)
    for i in range(5):
        emit(database, events, org.id, i, note=PRIVATE_NOTE)
    clock = Clock()
    job_worker = worker(database, bus, jobs, clock)
    until_dead(job_worker, clock)
    assert cursor(database, org) == 2
    return bus, jobs, job_worker


def member(database, org, *grants, status="active") -> uuid.UUID:
    with database.app_scope(org.id) as conn:
        user, _ = users.create_user(conn, org.admin(), email=f"m-{uuid.uuid4().hex[:8]}@x.test",
                                    display_name="عضو")  # fmt: skip
        for grant in grants:
            users.assign_role(conn, org.admin(), user.id, grant)
    if status != "active":
        with database.owner_conn() as conn:
            conn.execute("UPDATE identity.users SET status = %s WHERE id = %s", (status, user.id))
    return user.id


# --- العرض ---


def test_blocked_and_head_show_the_envelope_only_never_the_payload(database, orgs, capsys):
    org = orgs[0]
    bus, _, _ = blocked_at_seq_3(database, org, {"on": True})
    assert call(database, bus, org, "blocked") == 0
    out = capsys.readouterr().out
    assert f"{SUB}: الموضع 2، آخر حدث 5، جولات فاشلة 1" in out and "RuntimeError" in out
    assert call(database, bus, org, "head", SUB) == 0
    out = capsys.readouterr().out
    assert "الرأس: seq 3" in out and "النوع: test.changed" in out and "متوقف: نعم" in out
    assert PRIVATE_NOTE not in out and "value" not in out
    assert cursor(database, org) == 2  # العرض لا يغيّر شيئاً


def test_an_empty_tenant_has_no_blocked_streams_and_no_head(database, orgs, capsys):
    bus = make_bus()[1]
    assert call(database, bus, orgs[1], "blocked") == 0
    assert "لا تيارات متوقفة" in capsys.readouterr().out
    assert call(database, bus, orgs[1], "head", SUB) == 0
    assert "لا حدث معلق" in capsys.readouterr().out


# --- الصلاحية والرخصة ---


def test_only_an_active_system_admin_of_the_tenant_may_operate(database, orgs, capsys):
    org, other = orgs
    bus, _, _ = blocked_at_seq_3(database, org, {"on": True})
    reviewer = member(database, org, Grant(Role.REVIEWER))
    disabled = member(database, org, Grant(Role.SYSTEM_ADMIN), status="disabled")
    for user in (reviewer,):
        for argv in (["blocked"], ["head", SUB], ["skip", SUB, "--seq", "3", "--apply"],
                     ["reset", SUB, "--to", "5", "--apply"]):  # fmt: skip
            assert call(database, bus, org, *argv, user=user) == 1
            assert "مرفوض" in capsys.readouterr().err
    for user in (disabled, other.admin_id, uuid.uuid4()):  # معطّل، ومدير مستأجر آخر، ومجهول
        assert call(database, bus, org, "skip", SUB, "--seq", "3", "--apply", user=user) == 1
        assert "غير موجود" in capsys.readouterr().err
    assert cursor(database, org) == 2
    assert audited(database, org, "event.delivery_dead_lettered") == []


@pytest.mark.parametrize("state", [LicenseState.EXPIRED, LicenseState.CLOCK_ROLLBACK])
def test_an_expired_licence_allows_reading_but_not_changing(database, orgs, capsys, state):
    org = orgs[0]
    bus, _, _ = blocked_at_seq_3(database, org, {"on": True})
    assert call(database, bus, org, "head", SUB, state=state) == 0
    capsys.readouterr()
    assert call(database, bus, org, "skip", SUB, "--seq", "3", "--apply", state=state) == 1
    assert call(database, bus, org, "reset", SUB, "--to", "5", "--apply", state=state) == 1
    assert "license" not in capsys.readouterr().err  # السبب بالعربية
    assert cursor(database, org) == 2


def test_an_invalid_licence_denies_even_reading(database, orgs, capsys):
    bus = make_bus()[1]
    assert call(database, bus, orgs[0], "blocked", state=LicenseState.INVALID) == 1
    assert "مرفوض" in capsys.readouterr().err


# --- التخطي ---


def test_skip_is_a_dry_run_by_default_and_changes_nothing(database, orgs, capsys):
    org = orgs[0]
    bus, _, _ = blocked_at_seq_3(database, org, {"on": True})
    assert call(database, bus, org, "skip", SUB, "--seq", "3") == 0
    assert "تجربة" in capsys.readouterr().out
    assert cursor(database, org) == 2
    assert audited(database, org, "event.delivery_dead_lettered") == []


def test_skip_apply_dead_letters_the_head_once_and_the_stream_resumes_in_order(database, orgs):
    org = orgs[0]
    broken = {"on": True}
    bus, _, job_worker = blocked_at_seq_3(database, org, broken)
    assert call(database, bus, org, "skip", SUB, "--seq", "3", "--apply") == 0
    assert cursor(database, org) == 3
    rows = audited(database, org, "event.delivery_dead_lettered")
    assert len(rows) == 1
    actor, resource, details = rows[0]
    assert actor == {"type": "user", "id": str(org.admin_id)}
    assert resource == {"type": "event_stream", "id": SUB}
    assert details["reason"] == "operator_skip" and details["seq"] == 3
    assert details["from_position"] == 2 and details["event_type"] == "test.changed"
    assert PRIVATE_NOTE not in str(details)
    drain(job_worker)  # الموزع يرى موضعاً جديداً فيستأنف
    assert values(database, org) == [0, 1, 3, 4]


def test_skip_refuses_a_stale_head_an_empty_stream_and_an_unknown_subscriber(database, orgs):
    org = orgs[0]
    bus, _, _ = blocked_at_seq_3(database, org, {"on": True})
    assert call(database, bus, org, "skip", SUB, "--seq", "4", "--apply") == 1
    assert call(database, bus, org, "skip", "test.unknown", "--seq", "3", "--apply") == 1
    assert call(database, bus, org, "reset", "test.unknown", "--to", "3", "--apply") == 1
    assert call(database, bus, org, "head", "test.unknown") == 1
    assert call(database, bus, orgs[1], "skip", SUB, "--seq", "3", "--apply") == 1  # فارغ
    assert cursor(database, org) == 2
    assert audited(database, org, "event.delivery_dead_lettered") == []


def test_skip_audit_and_cursor_move_commit_together(database, orgs, monkeypatch):
    org = orgs[0]
    bus, _, _ = blocked_at_seq_3(database, org, {"on": True})

    def failing(*args, **kwargs):
        raise RuntimeError("كاتب التدقيق متعذّر")

    monkeypatch.setattr(dispatch, "append", failing)
    with pytest.raises(RuntimeError):
        call(database, bus, org, "skip", SUB, "--seq", "3", "--apply")
    assert cursor(database, org) == 2


# --- نقل المؤشر ---


def test_reset_bounds(database, orgs, capsys):
    org = orgs[0]
    bus, _, _ = blocked_at_seq_3(database, org, {"on": True})
    for to in ("6", "-1", "2"):  # غير موجود، وسالب، والموضع الحالي
        assert call(database, bus, org, "reset", SUB, "--to", to, "--apply") == 1
    assert call(database, bus, org, "reset", SUB, "--to", "1", "--apply") == 1  # رجوع بلا إذن
    assert "--allow-replay" in capsys.readouterr().err
    assert cursor(database, org) == 2
    assert audited(database, org, "event.cursor_reset") == []
    assert call(database, bus, org, "reset", SUB, "--to", "4") == 0  # تجربة
    assert cursor(database, org) == 2 and audited(database, org, "event.cursor_reset") == []
    assert call(database, bus, org, "reset", SUB, "--to", "4", "--apply") == 0
    assert cursor(database, org) == 4
    rows = audited(database, org, "event.cursor_reset")
    assert [r[2] for r in rows] == [
        {"subscriber": SUB, "from_position": 2, "to_position": 4, "replay": False}
    ]
    assert rows[0][0] == {"type": "user", "id": str(org.admin_id)}


def test_reset_audit_and_cursor_move_commit_together(database, orgs, monkeypatch):
    org = orgs[0]
    bus, _, _ = blocked_at_seq_3(database, org, {"on": True})
    monkeypatch.setattr(streams, "append", lambda *a, **k: (_ for _ in ()).throw(RuntimeError()))
    with pytest.raises(RuntimeError):
        call(database, bus, org, "reset", SUB, "--to", "4", "--apply")
    assert cursor(database, org) == 2


def test_replay_is_idempotent_through_the_inbox_and_redelivers_only_skipped_events(database, orgs):
    org = orgs[0]
    broken = {"on": True}
    bus, _, job_worker = blocked_at_seq_3(database, org, broken)
    assert call(database, bus, org, "skip", SUB, "--seq", "3", "--apply") == 0
    drain(job_worker)
    assert values(database, org) == [0, 1, 3, 4] and cursor(database, org) == 5

    broken["on"] = False  # أُصلح المشترك؛ المشغّل يعيد التيار من أوله
    assert call(database, bus, org, "reset", SUB, "--to", "0", "--allow-replay", "--apply") == 0
    drain(job_worker)
    assert values(database, org) == [0, 1, 3, 4, 2]  # المتخطى وحده يُسلَّم، ومرة واحدة
    assert cursor(database, org) == 5
    assert call(database, bus, org, "reset", SUB, "--to", "0", "--allow-replay", "--apply") == 0
    drain(job_worker)
    assert values(database, org) == [0, 1, 3, 4, 2]  # إعادة ثانية: لا أثر
    replays = [r[2] for r in audited(database, org, "event.cursor_reset")]
    assert (
        replays == [{"subscriber": SUB, "from_position": 5, "to_position": 0, "replay": True}] * 2
    )


def test_operations_never_cross_tenants(database, orgs, capsys):
    org, other = orgs
    bus, _, _ = blocked_at_seq_3(database, org, {"on": True})
    # مدير B على مستأجره: لا يرى تيار A ولا يستطيع نقله إلى seq من أحداث A
    assert call(database, bus, other, "blocked") == 0
    assert "لا تيارات متوقفة" in capsys.readouterr().out
    assert call(database, bus, other, "reset", SUB, "--to", "3", "--apply") == 1
    assert cursor(database, org) == 2


def test_decisions_are_flushed_to_the_decision_log(database, orgs, decision_log):
    bus = make_bus()[1]
    call(database, bus, orgs[1], "blocked")
    assert len(decision_log) >= 1
    with database.app_conn() as conn:
        cli.flush_decisions(conn)
    assert len(decision_log) == 0
