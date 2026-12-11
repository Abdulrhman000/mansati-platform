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
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Literal

from app.integration.api import Table

Entity = Literal["units", "positions", "people", "links"]
ENTITIES: tuple[Entity, ...] = ("units", "positions", "people", "links")
SHEETS: Mapping[str, Entity] = {
    "units": "units", "الوحدات": "units", "positions": "positions", "الوظائف": "positions",
    "people": "people", "الأشخاص": "people", "links": "links", "العلاقات": "links",
}  # fmt: skip
ENTITY_AR: Mapping[Entity, str] = {
    "units": "الوحدات", "positions": "الوظائف", "people": "الأشخاص", "links": "العلاقات",
}  # fmt: skip
# العمود ← (الحقل، الاسم العربي للرسائل). الإلزامي في REQUIRED.
COLUMNS: Mapping[Entity, Mapping[str, str]] = {
    "units": {"code": "code", "الرمز": "code", "name_ar": "name_ar", "الاسم": "name_ar",
              "name_en": "name_en", "الاسم بالإنجليزية": "name_en", "level": "level",
              "المستوى": "level", "parent_code": "parent_code", "رمز الوحدة الأم": "parent_code"},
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
}  # fmt: skip
REQUIRED: Mapping[Entity, tuple[str, ...]] = {
    "units": ("code", "name_ar", "level"), "positions": ("code", "title_ar", "unit_code"),
    "people": ("code", "name_ar"), "links": ("from_code", "kind", "to_code"),
}  # fmt: skip
FIELD_AR = {
    "code": "الرمز", "name_ar": "الاسم", "name_en": "الاسم بالإنجليزية", "level": "المستوى",
    "parent_code": "رمز الوحدة الأم", "title_ar": "المسمى", "title_en": "المسمى بالإنجليزية",
    "unit_code": "رمز الوحدة", "reports_to_code": "يرفع إلى", "position_code": "رمز الوظيفة",
    "leadership_level": "المستوى القيادي", "from_code": "من", "kind": "العلاقة", "to_code": "إلى",
}  # fmt: skip
LEVELS = {"sector": "sector", "قطاع": "sector", "department": "department", "إدارة": "department",
          "ادارة": "department", "section": "section", "قسم": "section"}  # fmt: skip
LEVEL_RANK = {"sector": 0, "department": 1, "section": 2}
LEVEL_AR = {"sector": "قطاع", "department": "إدارة", "section": "قسم"}
LEADERSHIP = {"top_leadership": "top_leadership", "قيادة عليا": "top_leadership",
              "department_head": "department_head", "مدير إدارة": "department_head",
              "executive_staff": "executive_staff", "موظف تنفيذي": "executive_staff"}  # fmt: skip
KINDS = {"depends_on": "depends_on", "يعتمد على": "depends_on", "provides_to": "provides_to",
         "يقدم إلى": "provides_to", "يزود": "provides_to"}  # fmt: skip
CODE = re.compile(r"^[A-Za-z0-9._-]{1,40}$")
MAX_NAME = 200
_CODES = ("code", "parent_code", "unit_code", "reports_to_code", "position_code", "from_code",
          "to_code")  # fmt: skip


@dataclass(frozen=True)
class Unit:
    code: str
    name_ar: str
    level: str
    name_en: str | None = None
    parent_code: str | None = None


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


Record = Unit | Position | Person | Link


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
    """الرسم بالرموز: كل كيان ← قاموس رمز ← سجل، والعلاقات مجموعة."""

    units: Mapping[str, Unit] = field(default_factory=dict)
    positions: Mapping[str, Position] = field(default_factory=dict)
    people: Mapping[str, Person] = field(default_factory=dict)
    links: frozenset[Link] = frozenset()


@dataclass(frozen=True)
class Parsed:
    """صفوف الملف مع أرقام أسطرها، والأوراق التي لم تُقرأ."""

    units: tuple[tuple[int, Unit], ...] = ()
    positions: tuple[tuple[int, Position], ...] = ()
    people: tuple[tuple[int, Person], ...] = ()
    links: tuple[tuple[int, Link], ...] = ()
    ignored_sheets: tuple[str, ...] = ()

    @property
    def empty(self) -> bool:
        return not (self.units or self.positions or self.people or self.links)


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
            elif name not in _CODES and len(value) > MAX_NAME:
                self.issue(line, "too_long", f"{FIELD_AR[name]} أطول من {MAX_NAME} حرف")
                ok = False
        for name, table, code, hint in (
            ("level", LEVELS, "invalid_level", "قطاع أو إدارة أو قسم"),
            ("leadership_level", LEADERSHIP, "invalid_leadership",
             "قيادة عليا أو مدير إدارة أو موظف تنفيذي"),
            ("kind", KINDS, "invalid_kind", "يعتمد على أو يقدم إلى"),
        ):  # fmt: skip
            value = values.get(name)
            if value is not None:
                if value.casefold() not in table:
                    self.issue(line, code, f"قيمة {FIELD_AR[name]} غير معروفة؛ استخدم {hint}")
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
                    v.get("parent_code"))  # fmt: skip
    if entity == "positions":
        return Position(get("code"), get("title_ar"), get("unit_code"), v.get("title_en"),
                        v.get("reports_to_code"))  # fmt: skip
    if entity == "people":
        return Person(get("code"), get("name_ar"), v.get("name_en"), v.get("position_code"),
                      v.get("leadership_level"))  # fmt: skip
    return Link(get("from_code"), get("kind"), get("to_code"))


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
            key = (f"{record.from_code}|{record.kind}|{record.to_code}"
                   if isinstance(record, Link) else record.code)  # fmt: skip
            if key in codes:
                sheet.issue(line, "duplicate", f"السجل مكرر في الملف (سبق في السطر {codes[key]})")
                continue
            codes[key] = line
            rows[entity].append((line, record))
    if not seen:
        message = "لا ورقة معروفة: الوحدات أو الوظائف أو الأشخاص أو العلاقات"
        issues.append(Issue("الملف", 1, "no_known_sheet", message))
    parsed = Parsed(
        tuple((n, r) for n, r in rows["units"] if isinstance(r, Unit)),
        tuple((n, r) for n, r in rows["positions"] if isinstance(r, Position)),
        tuple((n, r) for n, r in rows["people"] if isinstance(r, Person)),
        tuple((n, r) for n, r in rows["links"] if isinstance(r, Link)),
        tuple(ignored),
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
    units = {**existing.units, **{u.code: u for _, u in parsed.units}}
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
    for cycle in _cycles({c: u.parent_code for c, u in units.items()}):
        line = min(unit_line.get(c, 1 << 30) for c in cycle)
        add("units", line, "cycle", "دورة في تسلسل الوحدات: " + " ← ".join(cycle + cycle[:1]))
    position_line = {p.code: line for line, p in parsed.positions}
    for line, p in parsed.positions:
        if p.unit_code not in units:
            add("positions", line, "unknown_unit", f"الوحدة «{p.unit_code}» غير موجودة")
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
    issues.sort(key=lambda i: (ENTITIES.index(_entity(i.sheet)), i.line, i.code))
    return Graph(units, positions, people, frozenset(links)), issues


def _entity(sheet: str) -> Entity:
    return next(e for e, name in ENTITY_AR.items() if name == sheet)


def changed[T](before: Mapping[str, T], after: Mapping[str, T]) -> tuple[list[str], list[str]]:
    """رموز المُنشأ والمُحدَّث بين نسختين، بترتيب ثابت."""
    created = sorted(set(after) - set(before))
    updated = sorted(c for c in set(after) & set(before) if after[c] != before[c])
    return created, updated
