"""قراءة ملف الهيكل وفحصه (C2، T-101b؛ DS-02.R008، DS-02.R001): صافٍ بلا قاعدة ولا شبكة.

**المدخل** جداول ``read_tables`` من منفذ الموصلات (T-016): أوراق XLSX بأسمائها، أو جدول CSV واحد
يُسمّى كيانه في الطلب. السطر الأول رؤوس الأعمدة، بالعربية أو بالإنجليزية (``COLUMNS``)، والأسطر
الفارغة تُتخطى. الأوراق غير المعروفة (تعليمات مثلاً) تُذكر في النتيجة ولا تُقرأ.

**الفحص** على مرحلتين، وكل خطأ برقم سطره في الملف ورسالة عربية:
1. **السطر وحده:** الحقول الإلزامية، وصيغة الرمز (``organization-unit``)، والأطوال، والقيم المعروفة،
   والرمز المكرر داخل الكيان في الملف. إن وُجد خطأ هنا يتوقف الفحص، فلا تتولد أخطاء مرجعية
   زائفة من سطر مرفوض.
2. **الرسم المدمج** (الموجود في القاعدة + الملف، والملف يحدّث بالرمز): المراجع موجودة، والقطاع بلا
   وحدة أم وغيره بوحدة أم، والوحدة لا تعلو وحدتها الأم مستوىً (قطاع ← إدارة ← قسم)، ولا دورة في
   تسلسل الوحدات ولا في خطوط الرفع.

الملف كله أو لا شيء (02 C2): أي خطأ ← لا كتابة. الحتمية: الملف نفسه مع الرسم نفسه ← النتيجة نفسها.

**الاختصاصات و SOP و RACI (T-102b؛ DS-02.R001):** أوراق الاختصاصات والإجراءات وخطواتها ومصفوفة RACI
تُقرأ هنا بالمرحلة الأولى نفسها، وفحصها المرجعي واكتمال RACI في ``duties.py`` على الرسم المدمج.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

from app.integration.api import Table
from app.organization.labels import LEVEL_AR, accepted, hint

Entity = Literal["units", "positions", "people", "links", "mandates", "sops", "steps", "raci"]
ENTITIES: tuple[Entity, ...] = ("units", "positions", "people", "links", "mandates", "sops",
                                "steps", "raci")  # fmt: skip
SHEETS: Mapping[str, Entity] = {
    "units": "units", "الوحدات": "units", "positions": "positions", "الوظائف": "positions",
    "people": "people", "الأشخاص": "people", "links": "links", "العلاقات": "links",
    "mandates": "mandates", "الاختصاصات": "mandates", "sops": "sops", "الإجراءات": "sops",
    "steps": "steps", "خطوات الإجراءات": "steps", "raci": "raci", "مصفوفة raci": "raci",
}  # fmt: skip
ENTITY_AR: Mapping[Entity, str] = {
    "units": "الوحدات", "positions": "الوظائف", "people": "الأشخاص", "links": "العلاقات",
    "mandates": "الاختصاصات", "sops": "الإجراءات", "steps": "خطوات الإجراءات",
    "raci": "مصفوفة RACI",
}  # fmt: skip
# العمود ← (الحقل، الاسم العربي للرسائل). الإلزامي في REQUIRED.
COLUMNS: Mapping[Entity, Mapping[str, str]] = {
    "units": {"code": "code", "الرمز": "code", "name_ar": "name_ar", "الاسم": "name_ar",
              "name_en": "name_en", "الاسم بالإنجليزية": "name_en", "level": "level",
              "المستوى": "level", "parent_code": "parent_code", "رمز الوحدة الأم": "parent_code",
              "status": "status", "الحالة": "status"},
    "positions": {"code": "code", "الرمز": "code", "title_ar": "title_ar", "المسمى": "title_ar",
                  "title_en": "title_en", "المسمى بالإنجليزية": "title_en",
                  "unit_code": "unit_code", "رمز الوحدة": "unit_code",
                  "reports_to_code": "reports_to_code", "يرفع إلى": "reports_to_code"},
    "people": {"code": "code", "الرقم الوظيفي": "code", "name_ar": "name_ar", "الاسم": "name_ar",
               "name_en": "name_en", "الاسم بالإنجليزية": "name_en",
               "position_code": "position_code", "رمز الوظيفة": "position_code",
               "leadership_level": "leadership_level", "المستوى القيادي": "leadership_level"},
    "links": {"from_code": "from_code", "من": "from_code", "kind": "kind", "العلاقة": "kind",
              "to_code": "to_code", "إلى": "to_code"},
    "mandates": {"code": "code", "الرمز": "code", "unit_code": "unit_code",
                 "رمز الوحدة": "unit_code", "text_ar": "text_ar", "النص": "text_ar"},
    "sops": {"code": "code", "رقم الإجراء": "code", "title_ar": "title_ar", "العنوان": "title_ar",
             "unit_code": "unit_code", "رمز الوحدة": "unit_code",
             "owner_position_code": "owner_position_code",
             "الوظيفة المالكة": "owner_position_code"},
    "steps": {"sop_code": "sop_code", "رقم الإجراء": "sop_code", "step_no": "step_no",
              "رقم الخطوة": "step_no", "title_ar": "title_ar", "الخطوة": "title_ar",
              "mandate_code": "mandate_code", "رمز الاختصاص": "mandate_code",
              "task_class": "task_class", "نوع المهمة": "task_class"},
    "raci": {"sop_code": "sop_code", "رقم الإجراء": "sop_code", "step_no": "step_no",
             "رقم الخطوة": "step_no", "role": "role", "الدور": "role",
             "position_code": "position_code", "رمز الوظيفة": "position_code"},
}  # fmt: skip
REQUIRED: Mapping[Entity, tuple[str, ...]] = {
    "units": ("code", "name_ar", "level"), "positions": ("code", "title_ar", "unit_code"),
    "people": ("code", "name_ar"), "links": ("from_code", "kind", "to_code"),
    "mandates": ("code", "unit_code", "text_ar"), "sops": ("code", "title_ar", "unit_code"),
    "steps": ("sop_code", "step_no", "title_ar", "mandate_code", "task_class"),
    "raci": ("sop_code", "step_no", "role", "position_code"),
}  # fmt: skip
FIELD_AR = {
    "code": "الرمز", "name_ar": "الاسم", "name_en": "الاسم بالإنجليزية", "level": "المستوى",
    "parent_code": "رمز الوحدة الأم", "title_ar": "المسمى", "title_en": "المسمى بالإنجليزية",
    "unit_code": "رمز الوحدة", "reports_to_code": "يرفع إلى", "position_code": "رمز الوظيفة",
    "leadership_level": "المستوى القيادي", "from_code": "من", "kind": "العلاقة", "to_code": "إلى",
    "text_ar": "النص", "owner_position_code": "الوظيفة المالكة", "sop_code": "رقم الإجراء",
    "step_no": "رقم الخطوة", "mandate_code": "رمز الاختصاص", "task_class": "نوع المهمة",
    "role": "الدور", "status": "الحالة",
}  # fmt: skip
LEVELS = accepted("level")
LEVEL_RANK = {"sector": 0, "department": 1, "section": 2}
LEADERSHIP = accepted("leadership_level")
KINDS = accepted("kind")
# task_class (02 C2): الروتيني يبدأ ذاتياً، والاستثنائي أو الحساس ينتظر اعتماد صاحب A (DS-02.R001).
TASK_CLASSES = accepted("task_class")
RACI_ROLES = accepted("role")
STATUSES = accepted("status")
CODE = re.compile(r"^[A-Za-z0-9._-]{1,40}$")
MAX_NAME = 200
MAX_LENGTH = {"text_ar": 2000}  # organization-unit.mandates[].text_ar
MAX_STEP = 999
_CODES = ("code", "parent_code", "unit_code", "reports_to_code", "position_code", "from_code",
          "to_code", "owner_position_code", "sop_code", "mandate_code")  # fmt: skip


@dataclass(frozen=True)
class Unit:
    code: str
    name_ar: str
    level: str
    name_en: str | None = None
    parent_code: str | None = None
    status: str | None = "active"
    """``active`` أو ``inactive`` (Q-237). ``None`` من الملف = لم يُذكر: يبقى المحفوظ أو
    ``active``."""


@dataclass(frozen=True)
class Position:
    code: str
    title_ar: str
    unit_code: str
    title_en: str | None = None
    reports_to_code: str | None = None


@dataclass(frozen=True)
class Person:
    code: str
    name_ar: str
    name_en: str | None = None
    position_code: str | None = None
    leadership_level: str | None = None


@dataclass(frozen=True)
class Link:
    from_code: str
    kind: str
    to_code: str


@dataclass(frozen=True)
class Mandate:
    code: str
    unit_code: str
    text_ar: str


@dataclass(frozen=True)
class Sop:
    code: str
    title_ar: str
    unit_code: str
    owner_position_code: str | None = None


@dataclass(frozen=True)
class Step:
    sop_code: str
    step_no: int
    title_ar: str
    mandate_code: str
    task_class: str

    @property
    def key(self) -> tuple[str, int]:
        return (self.sop_code, self.step_no)


@dataclass(frozen=True)
class Assignment:
    sop_code: str
    step_no: int
    role: str
    position_code: str

    @property
    def step(self) -> tuple[str, int]:
        return (self.sop_code, self.step_no)


Record = Unit | Position | Person | Link | Mandate | Sop | Step | Assignment


@dataclass(frozen=True)
class Issue:
    """خطأ في الملف: الورقة (اسم الكيان بالعربية) والسطر (1 = الرؤوس) والرمز الثابت والرسالة."""

    sheet: str
    line: int
    code: str
    message: str

    def as_dict(self) -> dict[str, object]:
        return {"sheet": self.sheet, "line": self.line, "code": self.code,
                "message": f"{self.sheet}، السطر {self.line}: {self.message}"}  # fmt: skip


@dataclass(frozen=True)
class Graph:
    """الرسم بالرموز: كل كيان ← قاموس رمز ← سجل، والعلاقات مجموعة. الخطوات بمفتاح (الإجراء، الرقم)،
    و RACI مجموعة تعيينات (T-102)."""

    units: Mapping[str, Unit] = field(default_factory=dict)
    positions: Mapping[str, Position] = field(default_factory=dict)
    people: Mapping[str, Person] = field(default_factory=dict)
    links: frozenset[Link] = frozenset()
    mandates: Mapping[str, Mandate] = field(default_factory=dict)
    sops: Mapping[str, Sop] = field(default_factory=dict)
    steps: Mapping[tuple[str, int], Step] = field(default_factory=dict)
    raci: frozenset[Assignment] = frozenset()


@dataclass(frozen=True)
class Parsed:
    """صفوف الملف مع أرقام أسطرها، والأوراق التي لم تُقرأ."""

    units: tuple[tuple[int, Unit], ...] = ()
    positions: tuple[tuple[int, Position], ...] = ()
    people: tuple[tuple[int, Person], ...] = ()
    links: tuple[tuple[int, Link], ...] = ()
    ignored_sheets: tuple[str, ...] = ()
    mandates: tuple[tuple[int, Mandate], ...] = ()
    sops: tuple[tuple[int, Sop], ...] = ()
    steps: tuple[tuple[int, Step], ...] = ()
    raci: tuple[tuple[int, Assignment], ...] = ()

    @property
    def empty(self) -> bool:
        return not any(getattr(self, e) for e in ENTITIES)


def _cell(value: str) -> str | None:
    text = value.replace("﻿", "").strip()
    return text or None


class _Sheet:
    def __init__(self, entity: Entity, issues: list[Issue]) -> None:
        self.entity, self.name, self.issues = entity, ENTITY_AR[entity], issues

    def issue(self, line: int, code: str, message: str) -> None:
        self.issues.append(Issue(self.name, line, code, message))

    def header(self, line: int, row: Sequence[str]) -> dict[int, str] | None:
        columns: dict[int, str] = {}
        known = COLUMNS[self.entity]
        for index, raw in enumerate(row):
            name = (_cell(raw) or "").casefold()
            if name in known:
                if known[name] in columns.values():
                    self.issue(line, "duplicate_column", f"العمود {FIELD_AR[known[name]]} مكرر")
                columns[index] = known[name]
        missing = [f for f in REQUIRED[self.entity] if f not in columns.values()]
        for name in missing:
            self.issue(line, "missing_column", f"العمود الإلزامي {FIELD_AR[name]} غير موجود")
        return None if missing else columns

    def record(self, line: int, values: dict[str, str | None]) -> dict[str, str | None] | None:
        ok = True
        for name in REQUIRED[self.entity]:
            if values.get(name) is None:
                self.issue(line, "required", f"الحقل {FIELD_AR[name]} إلزامي")
                ok = False
        for name, value in values.items():
            if value is None:
                continue
            if name in _CODES and not CODE.match(value):
                self.issue(line, "invalid_code", f"{FIELD_AR[name]} «{value[:40]}» يجب أن يكون "
                           "من حروف لاتينية وأرقام و . _ - بطول 1 إلى 40")  # fmt: skip
                ok = False
            elif name not in _CODES and len(value) > (limit := MAX_LENGTH.get(name, MAX_NAME)):
                self.issue(line, "too_long", f"{FIELD_AR[name]} أطول من {limit} حرف")
                ok = False
            elif name == "step_no" and not (value.isascii() and value.isdigit()
                                            and 1 <= int(value) <= MAX_STEP):  # fmt: skip
                self.issue(line, "invalid_step_no", f"رقم الخطوة عدد صحيح من 1 إلى {MAX_STEP}")
                ok = False
        for name, table, code, labels in (
            ("level", LEVELS, "invalid_level", hint("level")),
            ("leadership_level", LEADERSHIP, "invalid_leadership", hint("leadership_level")),
            ("kind", KINDS, "invalid_kind", hint("kind")),
            ("task_class", TASK_CLASSES, "invalid_task_class", hint("task_class")),
            ("role", RACI_ROLES, "invalid_role", "R أو A أو C أو I"),
            ("status", STATUSES, "invalid_status", hint("status")),
        ):  # fmt: skip
            value = values.get(name)
            if value is not None:
                if value.casefold() not in table:
                    self.issue(line, code, f"قيمة {FIELD_AR[name]} غير معروفة؛ استخدم {labels}")
                    ok = False
                else:
                    values[name] = table[value.casefold()]
        return values if ok else None


def _build(entity: Entity, v: dict[str, str | None]) -> Record:
    def get(name: str) -> str:
        value = v[name]
        assert value is not None  # noqa: S101 - الإلزامي فُحص قبل البناء
        return value

    if entity == "units":
        return Unit(get("code"), get("name_ar"), get("level"), v.get("name_en"),
                    v.get("parent_code"), v.get("status"))  # fmt: skip
    if entity == "positions":
        return Position(get("code"), get("title_ar"), get("unit_code"), v.get("title_en"),
                        v.get("reports_to_code"))  # fmt: skip
    if entity == "people":
        return Person(get("code"), get("name_ar"), v.get("name_en"), v.get("position_code"),
                      v.get("leadership_level"))  # fmt: skip
    if entity == "mandates":
        return Mandate(get("code"), get("unit_code"), get("text_ar"))
    if entity == "sops":
        return Sop(get("code"), get("title_ar"), get("unit_code"), v.get("owner_position_code"))
    if entity == "steps":
        return Step(get("sop_code"), int(get("step_no")), get("title_ar"), get("mandate_code"),
                    get("task_class"))  # fmt: skip
    if entity == "raci":
        return Assignment(get("sop_code"), int(get("step_no")), get("role"), get("position_code"))
    return Link(get("from_code"), get("kind"), get("to_code"))


def _key(record: Record) -> str:
    """مفتاح التكرار داخل الورقة."""
    if isinstance(record, Link):
        return f"{record.from_code}|{record.kind}|{record.to_code}"
    if isinstance(record, Step):
        return f"{record.sop_code}|{record.step_no}"
    if isinstance(record, Assignment):
        return f"{record.sop_code}|{record.step_no}|{record.role}|{record.position_code}"
    return record.code


def parse(tables: Iterable[Table], csv_entity: Entity = "units") -> tuple[Parsed, list[Issue]]:
    """المرحلة الأولى: صفوف كل ورقة معروفة. جدول بلا اسم (CSV) كيانه ``csv_entity``."""
    issues: list[Issue] = []
    rows: dict[Entity, list[tuple[int, Record]]] = {e: [] for e in ENTITIES}
    ignored: list[str] = []
    seen: set[Entity] = set()
    for table in tables:
        name = table.name.strip()
        entity = csv_entity if name == "" else SHEETS.get(name.casefold())
        if entity is None or entity in seen:
            ignored.append(name)
            continue
        seen.add(entity)
        sheet = _Sheet(entity, issues)
        lines = [(i + 1, r) for i, r in enumerate(table.rows) if any(_cell(c) for c in r)]
        if not lines:
            continue
        columns = sheet.header(*lines[0])
        if columns is None:
            continue
        codes: dict[str, int] = {}
        for line, row in lines[1:]:
            values = {f: _cell(row[i]) if i < len(row) else None for i, f in columns.items()}
            checked = sheet.record(line, values)
            if checked is None:
                continue
            record = _build(entity, checked)
            key = _key(record)
            if key in codes:
                sheet.issue(line, "duplicate", f"السجل مكرر في الملف (سبق في السطر {codes[key]})")
                continue
            codes[key] = line
            rows[entity].append((line, record))
    if not seen:
        message = ("لا ورقة معروفة: الوحدات أو الوظائف أو الأشخاص أو العلاقات أو الاختصاصات أو "
                   "الإجراءات أو خطوات الإجراءات أو مصفوفة RACI")  # fmt: skip
        issues.append(Issue("الملف", 1, "no_known_sheet", message))
    parsed = Parsed(
        tuple((n, r) for n, r in rows["units"] if isinstance(r, Unit)),
        tuple((n, r) for n, r in rows["positions"] if isinstance(r, Position)),
        tuple((n, r) for n, r in rows["people"] if isinstance(r, Person)),
        tuple((n, r) for n, r in rows["links"] if isinstance(r, Link)),
        tuple(ignored),
        tuple((n, r) for n, r in rows["mandates"] if isinstance(r, Mandate)),
        tuple((n, r) for n, r in rows["sops"] if isinstance(r, Sop)),
        tuple((n, r) for n, r in rows["steps"] if isinstance(r, Step)),
        tuple((n, r) for n, r in rows["raci"] if isinstance(r, Assignment)),
    )
    if not issues and parsed.empty:
        issues.append(Issue("الملف", 1, "empty", "الملف بلا صفوف بيانات"))
    return parsed, issues


def _cycles(parents: Mapping[str, str | None]) -> list[list[str]]:
    """الدورات في رسم أب واحد لكل عقدة، كل دورة مرة واحدة بترتيب حتمي."""
    state: dict[str, int] = {}
    found: list[list[str]] = []
    for start in sorted(parents):
        path: list[str] = []
        node: str | None = start
        while node is not None and node in parents and state.get(node) is None:
            state[node] = 1
            path.append(node)
            node = parents[node]
        if node is not None and state.get(node) == 1:
            found.append(path[path.index(node) :])
        for item in path:
            state[item] = 2
    return found


def merge(existing: Graph, parsed: Parsed) -> tuple[Graph, list[Issue]]:
    """المرحلة الثانية: الرسم بعد تطبيق الملف على الموجود، وأخطاؤه بأسطر الملف."""
    issues: list[Issue] = []
    units = {**existing.units, **{u.code: _with_status(u, existing.units) for _, u in parsed.units}}
    positions = {**existing.positions, **{p.code: p for _, p in parsed.positions}}
    people = {**existing.people, **{p.code: p for _, p in parsed.people}}
    links = existing.links | {link for _, link in parsed.links}
    unit_line = {u.code: line for line, u in parsed.units}

    def add(entity: Entity, line: int, code: str, message: str) -> None:
        issues.append(Issue(ENTITY_AR[entity], line, code, message))

    for line, u in parsed.units:
        parent = units.get(u.parent_code) if u.parent_code else None
        if u.level == "sector" and u.parent_code is not None:
            add("units", line, "sector_with_parent", "القطاع لا يتبع وحدة أم")
        elif u.level != "sector" and u.parent_code is None:
            add("units", line, "parent_required", f"{LEVEL_AR[u.level]} يتبع وحدة أم إلزاماً")
        elif u.parent_code is not None and parent is None:
            add("units", line, "unknown_parent", f"الوحدة الأم «{u.parent_code}» غير موجودة")
        elif parent is not None and LEVEL_RANK[parent.level] > LEVEL_RANK[u.level]:
            add("units", line, "level_order", f"{LEVEL_AR[u.level]} لا يتبع "
                f"{LEVEL_AR[parent.level]} «{parent.code}»")  # fmt: skip
    for code, child in sorted(existing.units.items()):
        parent = units.get(child.parent_code) if child.parent_code else None
        if code not in unit_line and parent is not None and parent.code in unit_line \
                and LEVEL_RANK[parent.level] > LEVEL_RANK[child.level]:  # fmt: skip
            add("units", unit_line[parent.code], "level_order",
                f"المستوى الجديد يعلو الوحدة التابعة «{code}»")  # fmt: skip
    for code, child in sorted(units.items()):  # Q-237: لا وحدة نشطة تحت وحدة غير نشطة
        parent = units.get(child.parent_code) if child.parent_code else None
        if parent is None or parent.status != "inactive" or child.status == "inactive":
            continue
        if code in unit_line:
            add("units", unit_line[code], "inactive_parent",
                f"الوحدة الأم «{parent.code}» غير نشطة")  # fmt: skip
        elif parent.code in unit_line:
            add("units", unit_line[parent.code], "active_child",
                f"لا تُعطَّل الوحدة وتحتها وحدة نشطة «{code}»؛ عطّلها في الملف نفسه")  # fmt: skip
    for cycle in _cycles({c: u.parent_code for c, u in units.items()}):
        line = min(unit_line.get(c, 1 << 30) for c in cycle)
        add("units", line, "cycle", "دورة في تسلسل الوحدات: " + " ← ".join(cycle + cycle[:1]))
    position_line = {p.code: line for line, p in parsed.positions}
    for line, p in parsed.positions:
        if p.unit_code not in units:
            add("positions", line, "unknown_unit", f"الوحدة «{p.unit_code}» غير موجودة")
        elif units[p.unit_code].status == "inactive":
            add("positions", line, "inactive_unit", f"الوحدة «{p.unit_code}» غير نشطة")
        if p.reports_to_code is not None and p.reports_to_code not in positions:
            add("positions", line, "unknown_position",
                f"الوظيفة «{p.reports_to_code}» في خط الرفع غير موجودة")  # fmt: skip
    for cycle in _cycles({c: p.reports_to_code for c, p in positions.items()}):
        line = min(position_line.get(c, 1 << 30) for c in cycle)
        add("positions", line, "cycle", "دورة في خط الرفع: " + " ← ".join(cycle + cycle[:1]))
    for line, person in parsed.people:
        if person.position_code is not None and person.position_code not in positions:
            add("people", line, "unknown_position",
                f"الوظيفة «{person.position_code}» غير موجودة")  # fmt: skip
    for line, link in parsed.links:
        missing = [c for c in (link.from_code, link.to_code) if c not in units]
        if missing:
            add("links", line, "unknown_unit", f"الوحدة «{missing[0]}» غير موجودة")
        elif link.from_code == link.to_code:
            add("links", line, "self_link", "العلاقة بين الوحدة ونفسها غير مسموحة")
    issues.sort(key=lambda i: (ENTITIES.index(entity_of(i.sheet)), i.line, i.code))
    graph = Graph(units, positions, people, frozenset(links), existing.mandates, existing.sops,
                  existing.steps, existing.raci)  # fmt: skip
    return graph, issues


def _with_status(unit: Unit, existing: Mapping[str, Unit]) -> Unit:
    """حالة لم يذكرها الملف تبقى كما حُفظت، وللوحدة الجديدة ``active``."""
    if unit.status is not None:
        return unit
    old = existing.get(unit.code)
    return replace(unit, status=old.status if old is not None and old.status else "active")


def entity_of(sheet: str) -> Entity:
    return next(e for e, name in ENTITY_AR.items() if name == sheet)


def changed[K: (str, tuple[str, int]), T](
    before: Mapping[K, T], after: Mapping[K, T]
) -> tuple[list[K], list[K]]:
    """رموز المُنشأ والمُحدَّث بين نسختين، بترتيب ثابت."""
    created = sorted(set(after) - set(before))
    updated = sorted(c for c in set(after) & set(before) if after[c] != before[c])
    return created, updated
