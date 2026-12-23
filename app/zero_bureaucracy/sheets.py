"""تفكيك الإجراءات من XLSX (C25، T-201؛ DS-04.R003): من جداول ``read_tables`` (T-016) إلى كائن الطلب
نفسه الذي يرسله النموذج، ومعه سطر كل جزء، فيمران بفحص واحد (``content.parse``).

الأوراق: «الإجراءات» إلزامية، و«خطوات الإجراءات» و«متطلبات الخطوات» و«القياسات» عند الحاجة. الورقتان
الأوليان باسمي ورقتي الهيكل وعمود «رقم الإجراء» نفسه، فملف واحد يصلح للمستوردين. الأوراق والأعمدة
غير المعروفة لا تُقرأ، والأوراق المتروكة تُذكر في النتيجة.

- قياس بلا رقم خطوة للإجراء كله (الحجم السنوي). وقياس أو متطلب لخطوة ليست في ورقة الخطوات يضيفها،
  فيكفي ذلك لإجراء تأتي أسماء خطواته من دليله.
- إجراء موجود يلزمه عمود «بصمة المسودة» بما قرأه المحرر (Q-328 البند 11).
- متطلب اسمه «لا يوجد» يعني قائمة فارغة، وغياب الأسطر يعني أن المتطلبات لم تُحصر.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from app.integration.api import Table
from app.zero_bureaucracy.content import (
    BASIS_AR,
    CONFIDENCE_AR,
    MAX_STEP,
    METHOD_AR,
    METRIC_AR,
    PERFORMER_AR,
    RECORD_AR,
    STEP_TYPE_AR,
    VOLUME,
    Issue,
)

PROCEDURES, STEPS, REQUIREMENTS, FIGURES = (
    "الإجراءات",
    "خطوات الإجراءات",
    "متطلبات الخطوات",
    "القياسات",
)
SHEETS: Mapping[str, str] = {
    PROCEDURES: PROCEDURES, "procedures": PROCEDURES, "sops": PROCEDURES,
    STEPS: STEPS, "steps": STEPS, REQUIREMENTS: REQUIREMENTS, "requirements": REQUIREMENTS,
    FIGURES: FIGURES, "figures": FIGURES,
}  # fmt: skip
_CODE = {"رقم الإجراء": "code", "code": "code", "sop_code": "code"}
_STEP = {**_CODE, "رقم الخطوة": "step_no", "step_no": "step_no"}
COLUMNS: Mapping[str, Mapping[str, str]] = {
    PROCEDURES: {**_CODE, "العنوان": "title_ar", "title_ar": "title_ar",
                 "رمز الوحدة": "unit_code", "unit_code": "unit_code",
                 "بصمة المسودة": "base_sha256", "base_sha256": "base_sha256"},
    STEPS: {**_STEP, "الخطوة": "title_ar", "title_ar": "title_ar", "نوع الخطوة": "step_type",
            "step_type": "step_type", "المنفذ": "performer", "performer": "performer"},
    REQUIREMENTS: {**_STEP, "نوع المتطلب": "kind", "kind": "kind", "الاسم": "name",
                   "name": "name", "المصدر": "source", "source": "source",
                   "قرار فعلي": "decides", "decides": "decides"},
    FIGURES: {**_STEP, "المقياس": "metric", "metric": "metric", "القيمة": "value",
              "value": "value", "الأساس": "basis", "basis": "basis", "الثقة": "confidence",
              "confidence": "confidence", "الطريقة": "method", "method": "method",
              "المصدر": "source_ar", "source_ar": "source_ar", "السجل": "records",
              "records": "records", "عدد السجلات": "count", "count": "count",
              "أيام الفترة": "days", "days": "days",
              "السجلات لكل معاملة": "per_transaction", "per_transaction": "per_transaction"},
}  # fmt: skip
REQUIRED: Mapping[str, tuple[str, ...]] = {
    PROCEDURES: ("code",), STEPS: ("code", "step_no"),
    REQUIREMENTS: ("code", "step_no", "kind", "name"),
    FIGURES: ("code", "metric", "basis", "source_ar"),
}  # fmt: skip
KINDS: Mapping[str, str] = {"documents": "مستند", "approvals": "موافقة", "data_fields": "بيان"}
YES_NO: Mapping[str, bool] = {"نعم": True, "لا": False, "yes": True, "no": False}
NONE = "لا يوجد"
Line = tuple[str, int]


@dataclass
class Entry:
    """إجراء من الملف: كائن طلبه، وسطر كل موضع فيه."""

    body: dict[str, Any]
    lines: dict[str, Line] = field(default_factory=dict)
    steps: dict[int, int] = field(default_factory=dict)
    """رقم الخطوة ← موضعها في ``body["steps"]``."""
    closed: set[tuple[int, str]] = field(default_factory=set)

    def step(self, no: int, line: Line) -> dict[str, Any]:
        if no not in self.steps:
            self.steps[no] = len(self.body["steps"])
            self.body["steps"].append({"step_no": no})
            self.lines[self.path(no)] = line
        found: dict[str, Any] = self.body["steps"][self.steps[no]]
        return found

    def path(self, no: int) -> str:
        return f"steps[{self.steps[no]}]"

    def line_of(self, path: str) -> Line:
        """سطر أقرب جزء مذكور في الملف يحوي الموضع."""
        while path and path not in self.lines:
            cut = max(path.rfind("."), path.rfind("["))
            path = path[: max(cut, 0)]
        return self.lines[path]


@dataclass(frozen=True)
class SheetIssue:
    sheet: str
    line: int
    code: str
    message: str

    def as_dict(self) -> dict[str, Any]:
        return {"sheet": self.sheet, "line": self.line, "code": self.code,
                "message": f"{self.sheet}، السطر {self.line}: {self.message}"}  # fmt: skip


def located(entry: Entry, issue: Issue) -> SheetIssue:
    return SheetIssue(*entry.line_of(issue.path), issue.code, issue.message)


def _cell(value: str) -> str | None:
    return value.replace("﻿", "").strip() or None


def _choice(value: str | None, labels: Mapping[str, str]) -> str | None:
    """القيمة من وسمها العربي أو من رمزها؛ وغير المعروف يبقى كما كُتب ليرفضه الفحص."""
    if value is None:
        return None
    return next((k for k, label in labels.items() if value.casefold() in (k, label)), value)


class _Book:
    def __init__(self) -> None:
        self.issues: list[SheetIssue] = []
        self.entries: dict[str, Entry] = {}

    def fail(self, line: Line, code: str, message: str) -> None:
        self.issues.append(SheetIssue(*line, code, message))

    def rows(self, sheet: str, table: Table) -> Iterable[tuple[Line, dict[str, str | None]]]:
        lines = [(i + 1, r) for i, r in enumerate(table.rows) if any(_cell(c) for c in r)]
        if not lines:
            return
        columns = self._header((sheet, lines[0][0]), lines[0][1])
        if columns is None:
            return
        for no, row in lines[1:]:
            values = {name: _cell(row[i]) if i < len(row) else None for i, name in columns.items()}
            missing = [n for n in REQUIRED[sheet] if values.get(n) is None]
            for name in missing:
                self.fail((sheet, no), "required", f"العمود «{_label(sheet, name)}» إلزامي")
            if not missing:
                yield (sheet, no), values

    def _header(self, line: Line, row: Sequence[str]) -> dict[int, str] | None:
        known, columns = COLUMNS[line[0]], dict[int, str]()
        for index, raw in enumerate(row):
            name = known.get((_cell(raw) or "").casefold())
            if name is not None and name in columns.values():
                self.fail(line, "duplicate_column", f"العمود «{_label(line[0], name)}» مكرر")
            elif name is not None:
                columns[index] = name
        missing = [n for n in REQUIRED[line[0]] if n not in columns.values()]
        for name in missing:
            message = f"العمود الإلزامي «{_label(line[0], name)}» غير موجود"
            self.fail(line, "missing_column", message)
        return None if missing else columns

    def entry(self, line: Line, values: Mapping[str, str | None]) -> Entry | None:
        found = self.entries.get(str(values["code"]))
        if found is None:
            self.fail(line, "unknown_procedure", "رقم الإجراء ليس في ورقة «الإجراءات»")
        return found

    def step_no(self, line: Line, value: str) -> int | None:
        if not (value.isascii() and value.isdigit() and 1 <= int(value[:9]) <= MAX_STEP):
            self.fail(line, "invalid_step_no", f"رقم الخطوة عدد من 1 إلى {MAX_STEP}")
            return None
        return int(value)

    # --- الأوراق ---

    def procedure(self, line: Line, values: Mapping[str, str | None]) -> None:
        code = str(values["code"])
        if code in self.entries:
            self.fail(line, "duplicate", "رقم الإجراء مكرر في الملف")
            return
        body = {k: v for k, v in values.items() if v is not None}
        self.entries[code] = Entry({**body, "steps": []}, {"": line})

    def step(self, line: Line, values: Mapping[str, str | None]) -> None:
        entry, no = self.entry(line, values), self.step_no(line, str(values["step_no"]))
        if entry is None or no is None:
            return
        if no in entry.steps:
            self.fail(line, "duplicate", "رقم الخطوة مكرر في الإجراء")
            return
        step = entry.step(no, line)
        if values.get("title_ar") is not None:
            step["title_ar"] = values["title_ar"]
        if values.get("step_type") is not None:
            step["step_type"] = _choice(values["step_type"], STEP_TYPE_AR)
        if values.get("performer") is not None:
            step["performer"] = _choice(values["performer"], PERFORMER_AR)

    def requirement(self, line: Line, values: Mapping[str, str | None]) -> None:
        entry, no = self.entry(line, values), self.step_no(line, str(values["step_no"]))
        kind = _choice(values["kind"], KINDS)
        if kind is None or kind not in KINDS:
            self.fail(line, "unknown_value", "نوع المتطلب: " + " أو ".join(KINDS.values()))
            return
        if entry is None or no is None:
            return
        step, name = entry.step(no, line), values["name"]
        items = step.setdefault(kind, [])
        if (no, kind) in entry.closed or (name == NONE and items):
            self.fail(line, "none_with_items", f"«{NONE}» لا يجتمع مع متطلب آخر من النوع نفسه")
            return
        path = f"{entry.path(no)}.{kind}"
        entry.lines.setdefault(path, line)
        if name == NONE:
            entry.closed.add((no, kind))
            return
        entry.lines[f"{path}[{len(items)}]"] = line
        source, decides = values.get("source"), values.get("decides")
        if kind != "approvals" and decides is not None:
            self.fail(line, "misplaced", "«قرار فعلي» للموافقات وحدها")
        elif kind == "documents":
            items.append({"name_ar": name, "holder_ar": source})
        elif kind == "data_fields":
            items.append({"name_ar": name, "source_ar": source})
        elif source is not None:
            self.fail(line, "misplaced", "«المصدر» للمستندات والبيانات وحدها")
        else:
            flag = None if decides is None else YES_NO.get(decides.casefold(), decides)
            items.append({"approver_ar": name, "decides": flag})

    def figure(self, line: Line, values: Mapping[str, str | None]) -> None:
        entry, metric = self.entry(line, values), _choice(values["metric"], METRIC_AR)
        if metric is None or metric not in METRIC_AR:
            self.fail(line, "unknown_value", "المقياس: " + " أو ".join(METRIC_AR.values()))
            return
        raw = values.get("step_no")
        if (metric == VOLUME) != (raw is None):
            self.fail(line, "wrong_scope", "الحجم السنوي للإجراء كله بلا رقم خطوة، وغيره لخطوة")
            return
        no = None if raw is None else self.step_no(line, raw)
        if entry is None or (raw is not None and no is None):
            return
        target = entry.body if no is None else entry.step(no, line)
        path = metric if no is None else f"{entry.path(no)}.{metric}"
        if metric in target:
            self.fail(line, "duplicate", "المقياس مكرر")
            return
        entry.lines[path] = line
        place = ("code", "step_no", "metric")
        figure: dict[str, Any] = {k: v for k, v in values.items() if v is not None}
        figure = {k: v for k, v in figure.items() if k not in place}
        for name, labels in (("basis", BASIS_AR), ("confidence", CONFIDENCE_AR),
                             ("method", METHOD_AR), ("records", RECORD_AR)):  # fmt: skip
            if name in figure:
                figure[name] = _choice(figure[name], labels)
        target[metric] = figure


def _label(sheet: str, name: str) -> str:
    return next(label for label, column in COLUMNS[sheet].items() if column == name)


def read(tables: Iterable[Table]) -> tuple[list[Entry], list[SheetIssue], list[str]]:
    """إجراءات الملف، وأخطاؤه بأسطرها، والأوراق التي لم تُقرأ."""
    book, found, ignored = _Book(), dict[str, Table](), []
    for table in tables:
        name = table.name.strip()
        sheet = SHEETS.get(name.casefold())
        if sheet is None or sheet in found:
            ignored.append(name)
        else:
            found[sheet] = table
    if PROCEDURES not in found:
        book.fail(("الملف", 1), "no_known_sheet", f"الورقة «{PROCEDURES}» غير موجودة")
        return [], book.issues, ignored
    handlers = {PROCEDURES: book.procedure, STEPS: book.step,
                REQUIREMENTS: book.requirement, FIGURES: book.figure}  # fmt: skip
    for sheet, handle in handlers.items():
        if sheet in found:
            for line, values in book.rows(sheet, found[sheet]):
                handle(line, values)
    if not book.entries and not book.issues:
        book.fail((PROCEDURES, 1), "empty", "لا إجراء في الملف")
    return list(book.entries.values()), book.issues, ignored
