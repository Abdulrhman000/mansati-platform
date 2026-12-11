"""T-101c على PostgreSQL حقيقي: حفظ الرسم المؤسسي (migrations/0028) تحت RLS، والفرق وحده يُكتب،
والمفاتيح المركبة تمنع حافة إلى مستأجر آخر، وقيود الهجرة، ولا حذف لدور التطبيق."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import psycopg
import pytest

from app.organization import record
from app.organization.graph import Graph, Link, Person, Position, Unit
from app.shared.contracts import validate
from tests.integration.test_integration_files_pg import ensure_tenant

T0 = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)
T1 = datetime(2026, 12, 11, 10, 0, tzinfo=UTC)
GRAPH = Graph(
    units={"S": Unit("S", "القطاع", "sector", "Sector"),
           "D": Unit("D", "الإدارة", "department", None, "S")},
    positions={"P1": Position("P1", "رئيس القطاع", "S"),
               "P2": Position("P2", "مدير الإدارة", "D", None, "P1")},
    people={"E1": Person("E1", "سارة", None, "P2", "department_head"), "E2": Person("E2", "علي")},
    links=frozenset({Link("D", "depends_on", "S")}),
)  # fmt: skip


@pytest.fixture
def tenants(database):
    a, b = uuid.uuid4(), uuid.uuid4()
    ensure_tenant(database, a)
    ensure_tenant(database, b)
    return a, b


def save(database, tenant, graph, now=T0):
    with database.app_scope(tenant) as conn:
        before = record.load(conn, tenant)
        return record.write(conn, before, graph, uuid.uuid4(), now)[0]


def snapshot(database, tenant):
    with database.app_scope(tenant) as conn:
        return record.load(conn, tenant)


DUTIES = ("mandates", "sops", "steps", "raci")  # T-102: لا اختصاصات في هذا الرسم


def test_round_trip_and_unit_contract(database, tenants):
    a, _ = tenants
    written = save(database, a, GRAPH)
    assert {k: w.as_dict() for k, w in written.items()} == {
        "units": {"created": 2, "updated": 0}, "positions": {"created": 2, "updated": 0},
        "people": {"created": 2, "updated": 0}, "links": {"created": 1, "updated": 0},
        **dict.fromkeys(DUTIES, {"created": 0, "updated": 0})}  # fmt: skip
    snap = snapshot(database, a)
    assert snap.graph() == GRAPH
    for row in snap.units.values():
        validate("organization-unit", snap.unit_doc(row))
    assert snap.unit_doc(snap.units["D"])["parent_id"] == str(snap.units["S"].id)


def test_only_the_difference_is_written_and_ids_are_kept(database, tenants):
    a, _ = tenants
    save(database, a, GRAPH)
    first = snapshot(database, a)
    units = {**GRAPH.units, "D": Unit("D", "الإدارة المحدثة", "department", None, "S")}
    written = save(database, a, Graph(units, GRAPH.positions, GRAPH.people, GRAPH.links), T1)
    assert written["units"].as_dict() == {"created": 0, "updated": 1}
    assert written["positions"].as_dict() == {"created": 0, "updated": 0}
    second = snapshot(database, a)
    assert second.units["D"].id == first.units["D"].id
    assert second.units["D"].fields["name_ar"] == "الإدارة المحدثة"
    assert second.units["D"].created_at == first.units["D"].created_at


def test_other_tenant_sees_nothing_and_cannot_point_across(database, tenants):
    a, b = tenants
    save(database, a, GRAPH)
    assert snapshot(database, b).graph() == Graph()
    s_id = snapshot(database, a).units["S"].id
    with pytest.raises(psycopg.errors.ForeignKeyViolation), database.app_scope(b) as conn:
        conn.execute(
            "INSERT INTO organization.units (tenant_id, id, code, name_ar, level, parent_id,"
            " created_at, updated_at) VALUES (%s, %s, 'X', 'س', 'department', %s, now(), now())",
            (b, uuid.uuid4(), s_id),
        )
    with pytest.raises(psycopg.errors.InsufficientPrivilege), database.app_scope(b) as conn:
        conn.execute(
            "INSERT INTO organization.units (tenant_id, id, code, name_ar, level, created_at,"
            " updated_at) VALUES (%s, %s, 'Y', 'س', 'sector', now(), now())",
            (a, uuid.uuid4()),
        )  # RLS WITH CHECK


def test_app_role_cannot_delete(database, tenants):
    a, _ = tenants
    save(database, a, GRAPH)
    for table in ("units", "positions", "people", "unit_links"):
        with pytest.raises(psycopg.errors.InsufficientPrivilege), database.app_scope(a) as conn:
            conn.execute(f"DELETE FROM organization.{table}")  # noqa: S608


@pytest.mark.parametrize(
    ("level", "parent"),
    [("sector", True), ("department", False)],
)
def test_parent_constraint_matches_contract(database, tenants, level, parent):
    a, _ = tenants
    save(database, a, GRAPH)
    s_id = snapshot(database, a).units["S"].id
    with pytest.raises(psycopg.errors.CheckViolation), database.app_scope(a) as conn:
        conn.execute(
            "INSERT INTO organization.units (tenant_id, id, code, name_ar, level, parent_id,"
            " created_at, updated_at) VALUES (%s, %s, 'Z', 'ز', %s, %s, now(), now())",
            (a, uuid.uuid4(), level, s_id if parent else None),
        )
