"""حفظ الرسم المؤسسي تحت RLS (C2، T-101c؛ migrations/0028؛ organization-unit، DS-02.R008).

على اتصال المستدعي داخل ``tenant_scope`` لمستأجره: RLS يخفي رسم غيره، والمفاتيح الأجنبية المركبة
تمنع حافة إلى عقدة مستأجر آخر. ``load`` يقرأ الرسم كله بأربعة استعلامات (500 وحدة وما يتبعها أقل
بكثير من مهلة الواجهة)، و ``write`` يكتب الفرق فقط: الجديد إدراجاً والمتغير تحديثاً، دفعةً واحدة
بمفاتيح مؤجلة إلى نهاية المعاملة. لا حذف لعقدة.

**T-102d (migrations/0030؛ DS-02.R001):** الاختصاصات والإجراءات وخطواتها بالفرق نفسه، و RACI لكل
خطوة أعيدت مصفوفتها تُستبدل (الصفوف القديمة تُحذف ثم تُدرج الجديدة)، ثم علامات المراجعة على الباقي.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Mapping
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

from app.organization.graph import (
    Assignment,
    Graph,
    Link,
    Mandate,
    Person,
    Position,
    Sop,
    Step,
    Unit,
    changed,
)
from app.shared.contracts import load_schema, validate
from app.shared.tenancy import Connection

LOCK = "SELECT pg_advisory_xact_lock(hashtextextended('organization.import:' || %s, 0))"
_UNITS = ("SELECT id, code, name_ar, name_en, level, parent_id, status, created_at, updated_at"
          " FROM organization.units")  # fmt: skip
_POSITIONS = ("SELECT id, code, title_ar, title_en, unit_id, reports_to_id, created_at, updated_at"
              " FROM organization.positions")  # fmt: skip
_PEOPLE = ("SELECT id, code, name_ar, name_en, position_id, leadership_level, created_at,"
           " updated_at FROM organization.people")  # fmt: skip
_LINKS = "SELECT from_unit_id, kind, to_unit_id FROM organization.unit_links"
_MANDATES = ("SELECT id, code, unit_id, text_ar, created_at, updated_at"
             " FROM organization.mandates")  # fmt: skip
_SOPS = ("SELECT id, code, title_ar, unit_id, owner_position_id, created_at, updated_at"
         " FROM organization.sops")  # fmt: skip
_STEPS = ("SELECT st.id, s.code, st.step_no, st.sop_id, st.title_ar, st.mandate_id, st.task_class,"
          " st.created_at, st.updated_at FROM organization.sop_steps st JOIN organization.sops s"
          " ON s.tenant_id = st.tenant_id AND s.id = st.sop_id")  # fmt: skip
_RACI = ("SELECT step_id, role, position_id, needs_review, review_reason, review_since"
         " FROM organization.raci_assignments")  # fmt: skip
_INSERT = {
    "units": "INSERT INTO organization.units (tenant_id, id, code, name_ar, name_en, level,"
    " parent_id, status, source_file_id, created_at, updated_at)"
    " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
    "positions": "INSERT INTO organization.positions (tenant_id, id, code, title_ar, title_en,"
    " unit_id, reports_to_id, source_file_id, created_at, updated_at)"
    " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
    "people": "INSERT INTO organization.people (tenant_id, id, code, name_ar, name_en, position_id,"
    " leadership_level, source_file_id, created_at, updated_at)"
    " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
    "mandates": "INSERT INTO organization.mandates (tenant_id, id, code, unit_id, text_ar,"
    " source_file_id, created_at, updated_at) VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
    "sops": "INSERT INTO organization.sops (tenant_id, id, code, title_ar, unit_id,"
    " owner_position_id, source_file_id, created_at, updated_at)"
    " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
    "steps": "INSERT INTO organization.sop_steps (tenant_id, id, sop_id, step_no, title_ar,"
    " mandate_id, task_class, source_file_id, created_at, updated_at)"
    " VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
}
_UPDATE = {
    "units": "UPDATE organization.units SET name_ar = %s, name_en = %s, level = %s,"
    " parent_id = %s, status = %s, source_file_id = %s, updated_at = %s WHERE id = %s",
    "positions": "UPDATE organization.positions SET title_ar = %s, title_en = %s, unit_id = %s,"
    " reports_to_id = %s, source_file_id = %s, updated_at = %s WHERE id = %s",
    "people": "UPDATE organization.people SET name_ar = %s, name_en = %s, position_id = %s,"
    " leadership_level = %s, source_file_id = %s, updated_at = %s WHERE id = %s",
    "mandates": "UPDATE organization.mandates SET unit_id = %s, text_ar = %s, source_file_id = %s,"
    " updated_at = %s WHERE id = %s",
    "sops": "UPDATE organization.sops SET title_ar = %s, unit_id = %s, owner_position_id = %s,"
    " source_file_id = %s, updated_at = %s WHERE id = %s",
    "steps": "UPDATE organization.sop_steps SET title_ar = %s, mandate_id = %s, task_class = %s,"
    " source_file_id = %s, updated_at = %s WHERE id = %s",
}
_DELETE_RACI = (
    "DELETE FROM organization.raci_assignments WHERE step_id = %s AND role = %s"
    " AND position_id = %s"
)
_DELETE_STEP_RACI = "DELETE FROM organization.raci_assignments WHERE step_id = %s"
_DELETE_STEP = "DELETE FROM organization.sop_steps WHERE id = %s"
_CLEAR_RACI = (
    "UPDATE organization.raci_assignments SET needs_review = false, review_reason = NULL,"
    " review_since = NULL WHERE step_id = %s AND role = %s AND position_id = %s"
)
_INSERT_RACI = (
    "INSERT INTO organization.raci_assignments (tenant_id, step_id, role, position_id,"
    " source_file_id, created_at) VALUES (%s,%s,%s,%s,%s,%s)"
)
_MARK_RACI = (
    "UPDATE organization.raci_assignments SET needs_review = true, review_reason = %s,"
    " review_since = %s WHERE step_id = %s AND role = %s AND position_id = %s AND NOT needs_review"
)
_INSERT_LINK = (
    "INSERT INTO organization.unit_links (tenant_id, from_unit_id, kind, to_unit_id,"
    " source_file_id, created_at) VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING"
)


class OrgNotFound(LookupError):  # noqa: N818 - اسم الحالة
    """لا عقدة بهذا المعرّف للمستأجر (أو هي لمستأجر آخر؛ RLS لا يفرّق بينهما)."""


def format_timestamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


@dataclass(frozen=True)
class Review:
    """علامة المراجعة على صف RACI (DS-02.R001 البند 4)."""

    needs_review: bool
    reason: str | None
    since: datetime | None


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
    mandates: dict[str, Row] = field(default_factory=dict)
    sops: dict[str, Row] = field(default_factory=dict)
    steps: dict[tuple[str, int], Row] = field(default_factory=dict)
    raci: dict[tuple[UUID, str, UUID], Review] = field(default_factory=dict)
    """(الخطوة، الدور، الوظيفة) ← حالة المراجعة."""

    def step_keys(self) -> dict[UUID, tuple[str, int]]:
        return {row.id: key for key, row in self.steps.items()}

    def codes(self, entity: str) -> dict[UUID, str]:
        rows: dict[str, Row] = getattr(self, entity)
        return {row.id: code for code, row in rows.items()}

    def graph(self) -> Graph:
        unit, position = self.codes("units"), self.codes("positions")
        mandate, steps = self.codes("mandates"), self.step_keys()

        def f(row: Row, name: str, ids: Mapping[UUID, str]) -> str | None:
            return None if row.fields[name] is None else ids[row.fields[name]]

        return Graph(
            units={c: Unit(c, r.fields["name_ar"], r.fields["level"], r.fields["name_en"],
                           f(r, "parent_id", unit), r.fields["status"])
                   for c, r in self.units.items()},
            positions={c: Position(c, r.fields["title_ar"], unit[r.fields["unit_id"]],
                                   r.fields["title_en"], f(r, "reports_to_id", position))
                       for c, r in self.positions.items()},
            people={c: Person(c, r.fields["name_ar"], r.fields["name_en"],
                              f(r, "position_id", position), r.fields["leadership_level"])
                    for c, r in self.people.items()},
            links=frozenset(Link(unit[a], k, unit[b]) for a, k, b in self.links),
            mandates={c: Mandate(c, unit[r.fields["unit_id"]], r.fields["text_ar"])
                      for c, r in self.mandates.items()},
            sops={c: Sop(c, r.fields["title_ar"], unit[r.fields["unit_id"]],
                         f(r, "owner_position_id", position)) for c, r in self.sops.items()},
            steps={k: Step(k[0], k[1], r.fields["title_ar"], mandate[r.fields["mandate_id"]],
                           r.fields["task_class"]) for k, r in self.steps.items()},
            raci=frozenset(Assignment(*steps[s], role, position[p]) for s, role, p in self.raci),
        )  # fmt: skip

    def unit_doc(
        self, row: Row, mandates: list[dict[str, str]] | None = None,
        sop_refs: list[str] | None = None, *, checked: bool = True,
    ) -> dict[str, Any]:  # fmt: skip
        """وثيقة ``organization-unit`` متحقق منها، وبالاختصاصات وأرقام الإجراءات إن مُرِّرت
        (T-102e). ``checked=False`` لقراءة الرسم كله: الصف تُحقق منه عند كتابته (Q-273)."""
        doc: dict[str, Any] = {
            "id": str(row.id), "tenant_id": str(self.tenant_id), "code": row.code,
            "name_ar": row.fields["name_ar"], "name_en": row.fields["name_en"],
            "level": row.fields["level"], "created_at": format_timestamp(row.created_at),
            "parent_id": _str(row.fields["parent_id"])}  # fmt: skip
        if contract_has("organization-unit", "status"):  # Q-237: الحقل مقترح في 1.3.0
            doc["status"] = row.fields["status"]
        if mandates is not None:
            doc["mandates"] = mandates
        if sop_refs is not None:
            doc["sop_refs"] = sop_refs
        if checked:
            validate("organization-unit", doc)
        return doc

    def doc(self, row: Row, contract: str | None = None) -> dict[str, Any]:
        """وثيقة عقدة بمعرّفها ورمزها وحقولها (المعرّفات نصاً)، ومستأجرها ووقت إنشائها؛ ومتحقق منها
        بـ ``contract`` إن مُرِّر (``organization-position`` و ``person-profile``)."""
        fields = {k: str(v) if isinstance(v, UUID) else v for k, v in row.fields.items()}
        out = {"id": str(row.id), "tenant_id": str(self.tenant_id), "code": row.code, **fields,
               "created_at": format_timestamp(row.created_at)}  # fmt: skip
        if contract is not None:
            validate(contract, out)
        return out


def contract_has(contract: str, field_name: str) -> bool:
    """هل يضم العقد الحقل؟ لا يُكتب في وثيقة حقل خارج عقدها (``additionalProperties: false``)."""
    return field_name in load_schema(contract)["properties"]


def _str(value: UUID | None) -> str | None:
    return None if value is None else str(value)


def _rows(conn: Connection, query: str, names: tuple[str, ...]) -> dict[str, Row]:
    found = {}
    for values in conn.execute(query).fetchall():
        found[values[1]] = Row(values[0], values[1], dict(zip(names, values[2:-2], strict=True)),
                               values[-2])  # fmt: skip
    return found


def unit_exists(conn: Connection, unit_id: UUID) -> bool:
    """هل الوحدة موجودة للمستأجر الحالي؟ على اتصال المستدعي داخل ``tenant_scope``: وحدة مستأجر آخر
    لا يراها RLS فهي غير موجودة (Q-250)."""
    found = conn.execute("SELECT 1 FROM organization.units WHERE id = %s", (unit_id,)).fetchone()
    return found is not None


def unit_status(conn: Connection, unit_id: UUID) -> str | None:
    """حالة الوحدة (``active`` أو ``inactive``) للمستأجر الحالي، أو ``None`` إن لم تكن موجودة؛
    على اتصال المستدعي داخل ``tenant_scope`` كـ ``unit_exists``. لفحص منحة نطاق الإدارة (Q-250،
    Q-257)."""
    row = conn.execute("SELECT status FROM organization.units WHERE id = %s", (unit_id,)).fetchone()
    return None if row is None else str(row[0])


_PATH = """
WITH RECURSIVE chain(id, parent_id, depth) AS (
    SELECT id, parent_id, 0 FROM organization.units WHERE id = %s
    UNION ALL
    SELECT u.id, u.parent_id, c.depth + 1 FROM organization.units u JOIN chain c ON u.id =
    c.parent_id
    WHERE c.depth < 64
)
SELECT id FROM chain ORDER BY depth
"""


def unit_path(conn: Connection, unit_id: UUID) -> tuple[str, ...] | None:
    """الوحدة ثم آباؤها حتى القطاع (معرّفات)، لقرار نطاق الإدارة في سياق آخر (الأدلة T-106)؛
    ``None`` إن لم تكن الوحدة في المستأجر الحالي."""
    rows = conn.execute(_PATH, (unit_id,)).fetchall()
    return tuple(str(r[0]) for r in rows) or None


_UNDER = """
WITH RECURSIVE tree(id) AS (
    SELECT id FROM organization.units WHERE id = ANY(%s)
    UNION
    SELECT u.id FROM organization.units u JOIN tree t ON u.parent_id = t.id
)
SELECT id FROM tree
"""


def units_under(conn: Connection, roots: Collection[UUID]) -> list[UUID]:
    """``roots`` وكل ما تحتها في المستأجر الحالي (``UNION`` يقطع أي دورة)."""
    return [r[0] for r in conn.execute(_UNDER, (list(roots),)).fetchall()]


def unit_names(conn: Connection, only: Collection[str] | None = None) -> list[dict[str, str]]:
    """معرّف كل وحدة نشطة واسمها بترتيب رموزها، كلها أو ``only``؛ بلا أصل ولا مستوى."""
    rows = conn.execute(
        "SELECT id, name_ar FROM organization.units WHERE status = 'active'"
        " AND (%s::uuid[] IS NULL OR id = ANY(%s::uuid[])) ORDER BY code",
        (None if only is None else list(only),) * 2,
    )
    return [{"id": str(r[0]), "name_ar": r[1]} for r in rows.fetchall()]


def unit_ids(conn: Connection) -> dict[str, UUID]:
    """رمز الوحدة ← معرّفها للمستأجر الحالي، داخل ``tenant_scope`` (نطاق الفجوات، T-108-cont2)."""
    rows = conn.execute("SELECT code, id FROM organization.units").fetchall()
    return {str(r[0]): r[1] for r in rows}


@dataclass(frozen=True)
class SopStep:
    step_no: int
    title_ar: str
    task_class: str
    mandate_id: UUID


@dataclass(frozen=True)
class SopOutline:
    """دليل إجراء لسياق آخر: رأسه وخطواته، بلا RACI ولا أشخاص."""

    id: UUID
    code: str
    title_ar: str
    unit_id: UUID
    steps: tuple[SopStep, ...] = ()


def sop_outlines(
    conn: Connection, codes: Collection[str], with_steps: bool = True
) -> dict[str, SopOutline]:
    """أدلة الإجراءات بأرقامها ``codes`` للمستأجر الحالي (محرك التصفير، T-201)؛ السياق المالك يصرّح
    للمستخدم. ``conn`` داخل ``tenant_scope``."""
    wanted = (list(codes),)
    steps: dict[UUID, list[SopStep]] = {}
    if with_steps:
        rows = conn.execute(
            "SELECT st.sop_id, st.step_no, st.title_ar, st.task_class, st.mandate_id"
            " FROM organization.sop_steps st JOIN organization.sops s"
            " ON s.tenant_id = st.tenant_id AND s.id = st.sop_id"
            " WHERE s.code = ANY(%s) ORDER BY st.step_no",
            wanted,
        )
        for row in rows.fetchall():
            steps.setdefault(row[0], []).append(SopStep(*row[1:]))
    heads = conn.execute(
        "SELECT id, code, title_ar, unit_id FROM organization.sops WHERE code = ANY(%s)", wanted
    )
    return {
        r[1]: SopOutline(r[0], r[1], r[2], r[3], tuple(steps.get(r[0], ())))
        for r in heads.fetchall()
    }


def step_accountable(
    conn: Connection, sop_id: UUID, step_no: int, title_ar: str | None
) -> UUID | None:
    """وظيفة A لخطوة دليل ما زالت بالاسم ``title_ar`` (حذف خطوة أو دمجها في محرك التصفير، T-202)، أو
    ``None``: لا خطوة بهذا الاسم، أو لا A، أو صفها ينتظر المراجعة. السياق المالك يصرّح للمستخدم."""
    row = conn.execute(
        "SELECT r.position_id FROM organization.sop_steps st"
        " JOIN organization.raci_assignments r"
        " ON r.tenant_id = st.tenant_id AND r.step_id = st.id AND r.role = 'A'"
        " WHERE st.sop_id = %s AND st.step_no = %s AND st.title_ar = %s AND NOT r.needs_review",
        (sop_id, step_no, title_ar),
    ).fetchone()
    return None if row is None else row[0]


def step_accountables(
    conn: Connection, sop_ids: Collection[UUID]
) -> dict[tuple[UUID, int, str], UUID]:
    """مثل ``step_accountable`` لأدلة كثيرة بقراءة واحدة (صندوق الاعتماد، T-211-studio): الدليل ورقم
    الخطوة واسمها ← وظيفة A التي لا تنتظر المراجعة."""
    rows = conn.execute(
        "SELECT st.sop_id, st.step_no, st.title_ar, r.position_id FROM organization.sop_steps st"
        " JOIN organization.raci_assignments r"
        " ON r.tenant_id = st.tenant_id AND r.step_id = st.id AND r.role = 'A'"
        " WHERE st.sop_id = ANY(%s) AND NOT r.needs_review",
        (list(sop_ids),),
    ).fetchall()
    return {(r[0], r[1], r[2]): r[3] for r in rows}


def position_exists(conn: Connection, position_id: UUID) -> bool:
    """هل الوظيفة في هيكل المستأجر الحالي؟ (مالك المؤشر في قرار التعارض، T-116-cont)."""
    sql = "SELECT 1 FROM organization.positions WHERE id = %s"
    return conn.execute(sql, (position_id,)).fetchone() is not None


@dataclass(frozen=True)
class Place:
    """وظيفة أو وحدة باسمها لسياق آخر، و ``above`` الوظيفة التي ترفع إليها. بلا أشخاص."""

    id: UUID
    code: str
    name_ar: str
    above: UUID | None = None


def position_place(conn: Connection, position_id: UUID) -> Place | None:
    """وظيفة وخط رفعها المسجل (مشرف الوكيل ونقطة تصعيده، T-204)؛ السياق المستدعي يصرّح للمستخدم."""
    row = conn.execute(
        "SELECT id, code, title_ar, reports_to_id FROM organization.positions WHERE id = %s",
        (position_id,),
    ).fetchone()
    return None if row is None else Place(*row)


def unit_place(conn: Connection, unit_id: UUID) -> Place | None:
    row = conn.execute(
        "SELECT id, code, name_ar FROM organization.units WHERE id = %s", (unit_id,)
    ).fetchone()
    return None if row is None else Place(*row)


def current_graph(conn: Connection, tenant_id: UUID) -> Graph:
    """الرسم المحفوظ بالرموز لسياق آخر، قراءةً (محرك الفجوات، T-108)؛ السياق المالك يصرّح للمستخدم.
    ``conn`` داخل ``tenant_scope``."""
    return load(conn, tenant_id).graph()


def load(conn: Connection, tenant_id: UUID) -> Snapshot:
    steps = {(v[1], v[2]): Row(v[0], f"{v[1]}#{v[2]}", dict(zip(
        ("sop_id", "title_ar", "mandate_id", "task_class"), v[3:7], strict=True)), v[7])
        for v in conn.execute(_STEPS).fetchall()}  # fmt: skip
    return Snapshot(
        tenant_id,
        _rows(conn, _UNITS, ("name_ar", "name_en", "level", "parent_id", "status")),
        _rows(conn, _POSITIONS, ("title_ar", "title_en", "unit_id", "reports_to_id")),
        _rows(conn, _PEOPLE, ("name_ar", "name_en", "position_id", "leadership_level")),
        {(a, k, b) for a, k, b in conn.execute(_LINKS).fetchall()},
        _rows(conn, _MANDATES, ("unit_id", "text_ar")),
        _rows(conn, _SOPS, ("title_ar", "unit_id", "owner_position_id")),
        steps,
        {(s, r, p): Review(n, why, since)
         for s, r, p, n, why, since in conn.execute(_RACI).fetchall()},
    )  # fmt: skip


@dataclass(frozen=True)
class Written:
    created: int
    updated: int
    removed: int = 0
    """الخطوات المحذوفة باستبدال خطوات الإجراء (POST /org/sops)؛ لا يُذكر إن كان صفراً."""

    def as_dict(self) -> dict[str, int]:
        removed = {"removed": self.removed} if self.removed else {}
        return {"created": self.created, "updated": self.updated, **removed}


def _ids[K](before: Mapping[K, Row], after: Mapping[K, object]) -> dict[K, UUID]:
    return {code: before[code].id if code in before else uuid4() for code in after}


def write(
    conn: Connection,
    before: Snapshot,
    after: Graph,
    file_id: UUID | None,
    now: datetime,
    resupplied: frozenset[tuple[str, int]] = frozenset(),
    marks: Mapping[Assignment, str] | None = None,
    removed: frozenset[tuple[str, int]] = frozenset(),
) -> tuple[dict[str, Written], int]:
    """يكتب فرق ``after`` عن ``before`` ويعيد عدد المُنشأ والمُحدَّث لكل كيان، وعدد صفوف RACI
    المعلَّمة الآن للمراجعة. مصفوفات خطوات ``resupplied`` تُستبدل، و ``marks`` تُعلَّم، وخطوات
    ``removed`` تُحذف بمصفوفاتها (``file_id`` ``None`` للكتابة عبر الواجهة، Q-248)."""
    unit_ids, position_ids = (
        _ids(before.units, after.units),
        _ids(before.positions, after.positions),
    )
    person_ids = _ids(before.people, after.people)
    mandate_ids, sop_ids = _ids(before.mandates, after.mandates), _ids(before.sops, after.sops)
    step_ids = _ids(before.steps, after.steps)

    def ref(ids: Mapping[str, UUID], code: str | None) -> UUID | None:
        return None if code is None else ids[code]

    values: dict[str, Callable[[Any], tuple[Any, ...]]] = {
        "units": lambda u: (u.name_ar, u.name_en, u.level, ref(unit_ids, u.parent_code),
                            u.status or "active"),
        "positions": lambda p: (p.title_ar, p.title_en, unit_ids[p.unit_code],
                                ref(position_ids, p.reports_to_code)),
        "people": lambda p: (p.name_ar, p.name_en, ref(position_ids, p.position_code),
                             p.leadership_level),
        "mandates": lambda m: (unit_ids[m.unit_code], m.text_ar),
        "sops": lambda s: (s.title_ar, unit_ids[s.unit_code],
                           ref(position_ids, s.owner_position_code)),
        "steps": lambda s: (s.title_ar, mandate_ids[s.mandate_code], s.task_class),
    }  # fmt: skip
    keys: dict[str, Callable[[Any], tuple[Any, ...]]] = {
        "steps": lambda k: (sop_ids[k[0]], k[1]),  # المفتاح (الإجراء، الرقم) لا رمز
    }
    ids: dict[str, Mapping[Any, UUID]] = {
        "units": unit_ids, "positions": position_ids, "people": person_ids,
        "mandates": mandate_ids, "sops": sop_ids, "steps": step_ids,
    }  # fmt: skip
    old = before.graph()
    result = {}
    with conn.cursor() as cur:
        for entity in ("units", "positions", "people", "mandates", "sops", "steps"):
            created, updated = changed(getattr(old, entity), getattr(after, entity))
            items = getattr(after, entity)
            tenant, id_of = before.tenant_id, ids[entity]
            key = keys.get(entity, lambda c: (c,))
            cur.executemany(_INSERT[entity], [
                (tenant, id_of[c], *key(c), *values[entity](items[c]), file_id, now, now)
                for c in created])  # fmt: skip
            cur.executemany(_UPDATE[entity], [
                (*values[entity](items[c]), file_id, now, id_of[c]) for c in updated])  # fmt: skip
            result[entity] = Written(len(created), len(updated))
        gone = sorted(before.steps[k].id for k in removed if k in before.steps)
        cur.executemany(_DELETE_STEP_RACI, [(i,) for i in gone])
        cur.executemany(_DELETE_STEP, [(i,) for i in gone])
        result["steps"] = replace(result["steps"], removed=len(gone))
        new_links = sorted(after.links - old.links, key=lambda x: (x.from_code, x.kind, x.to_code))
        cur.executemany(_INSERT_LINK, [
            (before.tenant_id, unit_ids[x.from_code], x.kind, unit_ids[x.to_code], file_id, now)
            for x in new_links])  # fmt: skip
        result["links"] = Written(len(new_links), 0)
        result["raci"], marked = _write_raci(cur, before, after, file_id, now, resupplied,
                                             marks or {}, (step_ids, position_ids))  # fmt: skip
    return result, marked


def _write_raci(
    cur: Any, before: Snapshot, after: Graph, file_id: UUID | None, now: datetime,
    resupplied: frozenset[tuple[str, int]], marks: Mapping[Assignment, str],
    ids: tuple[Mapping[tuple[str, int], UUID], Mapping[str, UUID]],
) -> tuple[Written, int]:  # fmt: skip
    """مصفوفات ``resupplied`` بالفرق: الزائل يُحذف، والجديد يُدرج، والباقي تُمسح علامته (أعيدت
    مراجعته). ثم ``marks``. يعيد (المُدرج، المحذوف + الممسوحة علامته) وعدد ما عُلِّم الآن."""
    step_ids, position_ids = ids
    mine = {step_ids[k] for k in resupplied}
    new = {(step_ids[a.step], a.role, position_ids[a.position_code])
           for a in after.raci if a.step in resupplied}  # fmt: skip
    old = {k: r for k, r in before.raci.items() if k[0] in mine}
    gone, added = sorted(set(old) - new, key=str), sorted(new - set(old), key=str)
    cleared = sorted((k for k in new & set(old) if old[k].needs_review), key=str)
    cur.executemany(_DELETE_RACI, gone)
    cur.executemany(_INSERT_RACI, [(before.tenant_id, *k, file_id, now) for k in added])
    cur.executemany(_CLEAR_RACI, cleared)
    marked = 0
    for a, reason in sorted(marks.items(), key=lambda m: (m[0].step, m[0].role)):
        cur.execute(_MARK_RACI, (reason, now, step_ids[a.step], a.role,
                                 position_ids[a.position_code]))  # fmt: skip
        marked += cur.rowcount
    return Written(len(added), len(gone) + len(cleared)), marked
