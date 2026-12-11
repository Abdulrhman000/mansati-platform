"""حفظ الرسم المؤسسي تحت RLS (C2، T-101c؛ migrations/0028؛ organization-unit، DS-02.R008).

على اتصال المستدعي داخل ``tenant_scope`` لمستأجره: RLS يخفي رسم غيره، والمفاتيح الأجنبية المركبة
تمنع حافة إلى عقدة مستأجر آخر. ``load`` يقرأ الرسم كله بأربعة استعلامات (500 وحدة وما يتبعها أقل
بكثير من مهلة الواجهة)، و ``write`` يكتب الفرق فقط: الجديد إدراجاً والمتغير تحديثاً، دفعةً واحدة
بمفاتيح مؤجلة إلى نهاية المعاملة. لا حذف.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from app.organization.graph import Graph, Link, Person, Position, Unit, changed
from app.shared.contracts import validate
from app.shared.tenancy import Connection

LOCK = "SELECT pg_advisory_xact_lock(hashtextextended('organization.import:' || %s, 0))"
_UNITS = ("SELECT id, code, name_ar, name_en, level, parent_id, created_at, updated_at"
          " FROM organization.units")  # fmt: skip
_POSITIONS = ("SELECT id, code, title_ar, title_en, unit_id, reports_to_id, created_at, updated_at"
              " FROM organization.positions")  # fmt: skip
_PEOPLE = ("SELECT id, code, name_ar, name_en, position_id, leadership_level, created_at,"
           " updated_at FROM organization.people")  # fmt: skip
_LINKS = "SELECT from_unit_id, kind, to_unit_id FROM organization.unit_links"
_INSERT = {
    "units": "INSERT INTO organization.units (tenant_id, id, code, name_ar, name_en, level,"
    " parent_id, source_file_id, created_at, updated_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
    "positions": "INSERT INTO organization.positions (tenant_id, id, code, title_ar, title_en,"
    " unit_id, reports_to_id, source_file_id, created_at, updated_at)"
    " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
    "people": "INSERT INTO organization.people (tenant_id, id, code, name_ar, name_en, position_id,"
    " leadership_level, source_file_id, created_at, updated_at)"
    " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
}
_UPDATE = {
    "units": "UPDATE organization.units SET name_ar = %s, name_en = %s, level = %s,"
    " parent_id = %s, source_file_id = %s, updated_at = %s WHERE id = %s",
    "positions": "UPDATE organization.positions SET title_ar = %s, title_en = %s, unit_id = %s,"
    " reports_to_id = %s, source_file_id = %s, updated_at = %s WHERE id = %s",
    "people": "UPDATE organization.people SET name_ar = %s, name_en = %s, position_id = %s,"
    " leadership_level = %s, source_file_id = %s, updated_at = %s WHERE id = %s",
}
_INSERT_LINK = (
    "INSERT INTO organization.unit_links (tenant_id, from_unit_id, kind, to_unit_id,"
    " source_file_id, created_at) VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING"
)


class OrgNotFound(LookupError):  # noqa: N818 - اسم الحالة
    """لا عقدة بهذا المعرّف للمستأجر (أو هي لمستأجر آخر؛ RLS لا يفرّق بينهما)."""


def format_timestamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


@dataclass(frozen=True)
class Row:
    """عقدة محفوظة: معرّفها ورمزها وحقولها، ومرجعها (الأب أو الوحدة أو الوظيفة) بالمعرّف."""

    id: UUID
    code: str
    fields: Mapping[str, Any]
    created_at: datetime


@dataclass
class Snapshot:
    """الرسم المحفوظ للمستأجر: الصفوف بالرمز، والعلاقات بالمعرّفات."""

    tenant_id: UUID
    units: dict[str, Row] = field(default_factory=dict)
    positions: dict[str, Row] = field(default_factory=dict)
    people: dict[str, Row] = field(default_factory=dict)
    links: set[tuple[UUID, str, UUID]] = field(default_factory=set)

    def codes(self, entity: str) -> dict[UUID, str]:
        rows: dict[str, Row] = getattr(self, entity)
        return {row.id: code for code, row in rows.items()}

    def graph(self) -> Graph:
        unit, position = self.codes("units"), self.codes("positions")

        def f(row: Row, name: str, ids: Mapping[UUID, str]) -> str | None:
            return None if row.fields[name] is None else ids[row.fields[name]]

        return Graph(
            units={c: Unit(c, r.fields["name_ar"], r.fields["level"], r.fields["name_en"],
                           f(r, "parent_id", unit)) for c, r in self.units.items()},
            positions={c: Position(c, r.fields["title_ar"], unit[r.fields["unit_id"]],
                                   r.fields["title_en"], f(r, "reports_to_id", position))
                       for c, r in self.positions.items()},
            people={c: Person(c, r.fields["name_ar"], r.fields["name_en"],
                              f(r, "position_id", position), r.fields["leadership_level"])
                    for c, r in self.people.items()},
            links=frozenset(Link(unit[a], k, unit[b]) for a, k, b in self.links),
        )  # fmt: skip

    def unit_doc(self, row: Row) -> dict[str, Any]:
        """وثيقة ``organization-unit`` متحقق منها."""
        doc = {"id": str(row.id), "tenant_id": str(self.tenant_id), "code": row.code,
               "name_ar": row.fields["name_ar"], "name_en": row.fields["name_en"],
               "level": row.fields["level"], "created_at": format_timestamp(row.created_at),
               "parent_id": _str(row.fields["parent_id"])}  # fmt: skip
        validate("organization-unit", doc)
        return doc


def _str(value: UUID | None) -> str | None:
    return None if value is None else str(value)


def _rows(conn: Connection, query: str, names: tuple[str, ...]) -> dict[str, Row]:
    found = {}
    for values in conn.execute(query).fetchall():
        found[values[1]] = Row(values[0], values[1], dict(zip(names, values[2:-2], strict=True)),
                               values[-2])  # fmt: skip
    return found


def load(conn: Connection, tenant_id: UUID) -> Snapshot:
    return Snapshot(
        tenant_id,
        _rows(conn, _UNITS, ("name_ar", "name_en", "level", "parent_id")),
        _rows(conn, _POSITIONS, ("title_ar", "title_en", "unit_id", "reports_to_id")),
        _rows(conn, _PEOPLE, ("name_ar", "name_en", "position_id", "leadership_level")),
        {(a, k, b) for a, k, b in conn.execute(_LINKS).fetchall()},
    )


@dataclass(frozen=True)
class Written:
    created: int
    updated: int

    def as_dict(self) -> dict[str, int]:
        return {"created": self.created, "updated": self.updated}


def _ids(before: Mapping[str, Row], after: Mapping[str, object]) -> dict[str, UUID]:
    return {code: before[code].id if code in before else uuid4() for code in after}


def write(
    conn: Connection, before: Snapshot, after: Graph, file_id: UUID, now: datetime
) -> dict[str, Written]:
    """يكتب فرق ``after`` عن ``before`` ويعيد عدد المُنشأ والمُحدَّث لكل كيان."""
    unit_ids, position_ids = (
        _ids(before.units, after.units),
        _ids(before.positions, after.positions),
    )
    person_ids = _ids(before.people, after.people)

    def ref(ids: Mapping[str, UUID], code: str | None) -> UUID | None:
        return None if code is None else ids[code]

    values: dict[str, Callable[[Any], tuple[Any, ...]]] = {
        "units": lambda u: (u.name_ar, u.name_en, u.level, ref(unit_ids, u.parent_code)),
        "positions": lambda p: (p.title_ar, p.title_en, unit_ids[p.unit_code],
                                ref(position_ids, p.reports_to_code)),
        "people": lambda p: (p.name_ar, p.name_en, ref(position_ids, p.position_code),
                             p.leadership_level),
    }  # fmt: skip
    ids = {"units": unit_ids, "positions": position_ids, "people": person_ids}
    old = before.graph()
    result = {}
    with conn.cursor() as cur:
        for entity in ("units", "positions", "people"):
            created, updated = changed(getattr(old, entity), getattr(after, entity))
            items = getattr(after, entity)
            tenant, id_of = before.tenant_id, ids[entity]
            cur.executemany(_INSERT[entity], [
                (tenant, id_of[c], c, *values[entity](items[c]), file_id, now, now)
                for c in created])  # fmt: skip
            cur.executemany(_UPDATE[entity], [
                (*values[entity](items[c]), file_id, now, id_of[c]) for c in updated])  # fmt: skip
            result[entity] = Written(len(created), len(updated))
        new_links = sorted(after.links - old.links, key=lambda x: (x.from_code, x.kind, x.to_code))
        cur.executemany(_INSERT_LINK, [
            (before.tenant_id, unit_ids[x.from_code], x.kind, unit_ids[x.to_code], file_id, now)
            for x in new_links])  # fmt: skip
    result["links"] = Written(len(new_links), 0)
    return result
