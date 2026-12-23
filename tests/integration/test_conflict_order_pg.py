# ruff: noqa: F811 - تجهيزات pytest مستوردة
"""T-202-cont على PostgreSQL حقيقي: آخر قرار تعارض هو آخر ما كُتب لا أحدث ساعة (C4، DS-02.R003؛
Q-331)، والقرارات السابقة للهجرة 0058 تحتفظ بترتيبها."""

from __future__ import annotations

import secrets
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from psycopg import sql

from app.evidence.conflict_record import agreed_definitions
from app.shared import migrate
from app.shared.db import DbSettings
from tests.evidence_helpers import T0
from tests.integration.test_conflicts_pg import merge, only, resolve, series, unit
from tests.integration.test_drafting_pg import world  # noqa: F401
from tests.proposed_contracts import proposed_conflicts  # noqa: F401


def redecide(database, world, clocks):
    """يفتح التعارض ويحسمه مرة لكل ساعة، ولصالح السلسلة الأولى نفسها بمصدر تعريف جديد كل مرة."""
    kept = series(database, world, {"2025": "85"})
    owner_unit, decided = unit(database, world), []
    for n, clock in enumerate(clocks):
        series(database, world, {"2025": str(60 + n)}, code="1.2.1")
        found = only(database, world)
        definition = {"formula_ar": "الراضون على المستجيبين", "source_ar": f"استبيان {n}",
                      "frequency": "annual", "owner_unit_id": owner_unit}  # fmt: skip
        world["svc"]._clock = lambda at=clock: at
        resolve(database, world, found, merge(found, kept[0], definition=definition))
        world["svc"]._clock = lambda: T0
        decided.append(found)
    return kept, decided


@pytest.mark.parametrize("step", [timedelta(0), timedelta(hours=-1)])
def test_the_last_decision_wins_whatever_the_clock_says(database, world, proposed_conflicts, step):
    clocks = [T0 + step * n for n in range(6)]  # ساعة ثابتة، ثم ساعة ترجع
    kept, decided = redecide(database, world, clocks)
    assert [c["reopens"] for c in decided] == [None, *(c["id"] for c in decided[:-1])]
    with database.app_scope(world["org"].id) as conn:
        agreed = agreed_definitions(conn)[str(kept[1])]
    assert agreed["source_ar"] == "استبيان 5"


def test_the_order_is_the_databases_own(database, world, proposed_conflicts):
    _, [first] = redecide(database, world, [T0])
    with database.owner_conn() as conn:
        [[old]] = conn.execute(
            "SELECT decided_seq FROM evidence.conflict_decisions WHERE conflict_id = %s",
            (first["id"],),
        ).fetchall()
        conn.execute("SET session_replication_role = replica")
        conn.execute("DELETE FROM evidence.conflict_decisions WHERE conflict_id = %s",
                     (first["id"],))  # fmt: skip
        conn.execute("SET session_replication_role = DEFAULT")
        [new] = conn.execute(
            "INSERT INTO evidence.conflict_decisions (tenant_id, conflict_id, outcome, reason_ar,"
            " decided_by, decided_at, decided_seq) VALUES (%s, %s, 'rename', 'سبب آخر', %s, %s, 1)"
            " RETURNING decided_seq",
            (world["org"].id, first["id"], world["org"].admin_id, T0),
        ).fetchone()
        conn.rollback()
    assert new > old


def test_earlier_decisions_keep_their_order(database):
    """قاعدة على 0057 فيها قرارات بوقت متساوٍ من مستأجرين، ثم 0058."""
    name = f"mansati_t_{secrets.token_hex(6)}"
    o = database.owner
    old = DbSettings(o.host, o.port, name, o.user, o.password, o.connect_timeout)
    ids = sorted(uuid.uuid4() for _ in range(3))
    late, at = uuid.uuid4(), datetime(2026, 1, 1, tzinfo=UTC)
    rows = [(ids[0], at), (ids[1], at), (ids[2], at), (late, at + timedelta(days=1))]
    with o.connect() as conn:
        conn.autocommit = True
        conn.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
    try:
        with old.connect() as conn:
            every = migrate.discover()
            migrate.apply(conn, every[:57])
            conn.execute("SET session_replication_role = replica")
            for conflict, moment in rows:
                conn.execute(
                    "INSERT INTO evidence.conflict_decisions (tenant_id, conflict_id, outcome,"
                    " reason_ar, decided_by, decided_at) VALUES (%s, %s, 'rename', 'سبب', %s, %s)",
                    (uuid.uuid4(), conflict, uuid.uuid4(), moment),
                )
            conn.execute("SET session_replication_role = DEFAULT")
            migrate.apply(conn, every)
            found = [
                r[0]
                for r in conn.execute(
                    "SELECT conflict_id FROM evidence.conflict_decisions ORDER BY decided_seq DESC"
                )
            ]
            [following] = conn.execute(
                "SELECT nextval('evidence.conflict_decision_order')").fetchone()  # fmt: skip
    finally:
        with o.connect() as conn:
            conn.autocommit = True
            conn.execute(sql.SQL("DROP DATABASE {} WITH (FORCE)").format(sql.Identifier(name)))
    assert found == [late, *ids]  # كما كان الاستعلام السابق يرتبها
    assert following == 5
